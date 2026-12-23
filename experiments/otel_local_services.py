"""Run local HTTP services instrumented with the OpenTelemetry Python SDK.

Exports real SDK-created spans as OTLP/HTTP JSON to an in-process local receiver.
No external collector or production data is used.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from google.protobuf.json_format import MessageToDict
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from urllib.request import Request, urlopen

from opentelemetry import context, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import Decision, Sampler, SamplingResult
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.trace import SpanKind, Status, StatusCode

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
NAMESPACE = "serviceimpact-lab"
PROPAGATOR = TraceContextTextMapPropagator()
RECEIVED = []
RECEIVED_LOCK = threading.Lock()
SERVER_PORTS = {}


class ScenarioSampler(Sampler):
    def should_sample(self, parent_context, trace_id, name, kind=None, attributes=None, links=None, trace_state=None):
        if attributes and attributes.get("lab.drop_span") is True:
            return SamplingResult(Decision.DROP)
        return SamplingResult(Decision.RECORD_AND_SAMPLE)

    def get_description(self):
        return "always sample except explicitly marked partial-trace server spans"


class CollectorHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path != "/v1/traces" or self.headers.get_content_type() != "application/x-protobuf":
            self.send_error(415)
            return
        message = ExportTraceServiceRequest()
        message.ParseFromString(body)
        data = MessageToDict(message, preserving_proto_field_name=False)
        with RECEIVED_LOCK:
            RECEIVED.append(data)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *_args):
        pass


class ServiceHandler(BaseHTTPRequestHandler):
    service_name = ""

    def do_GET(self):
        url = urlsplit(self.path)
        params = parse_qs(url.query)
        scenario = params.get("scenario", ["normal"])[0]
        provider = PROVIDERS[self.service_name]
        tracer = provider.get_tracer("serviceimpact-local-lab")
        parent = PROPAGATOR.extract(dict(self.headers.items()))
        token = context.attach(parent)
        try:
            with tracer.start_as_current_span(
                f"GET {url.path}",
                kind=SpanKind.SERVER,
                attributes={"http.request.method": "GET", "url.path": url.path,
                            "lab.scenario": scenario,
                            **({"lab.drop_span": True} if scenario == "partial" and self.service_name == "service-a" else {})},
            ) as span:
                span.add_event("lab.request.accepted", {"lab.synthetic": True})
                if self.service_name == "slow-service":
                    time.sleep(0.18)
                if self.service_name == "payment" and scenario == "failure":
                    span.set_status(Status(StatusCode.ERROR, "synthetic payment failure"))
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"payment unavailable")
                    return
                self.send_response(200)
                self.end_headers()
                try:
                    self.wfile.write((self.service_name + " ok").encode())
                except BrokenPipeError:
                    pass  # Expected when the client-side timeout scenario closes first.
        finally:
            context.detach(token)

    def log_message(self, *_args):
        pass


def provider_for(service_name, endpoint):
    provider = TracerProvider(
        resource=Resource.create({"service.name": service_name, "service.namespace": NAMESPACE,
                                  "deployment.environment.name": "local-otel-lab"}),
        sampler=ScenarioSampler(),
    )
    provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    return provider


def call(service_name, scenario, timeout=1.0):
    tracer = PROVIDERS["service-b"].get_tracer("serviceimpact-local-lab")
    url = f"http://127.0.0.1:{SERVER_PORTS[service_name]}/work?scenario={scenario}"
    with tracer.start_as_current_span(
        f"GET {service_name}/work", kind=SpanKind.CLIENT,
        attributes={"server.address": "127.0.0.1", "server.port": SERVER_PORTS[service_name],
                    "url.path": "/work", "lab.scenario": scenario},
    ) as span:
        carrier = {}
        PROPAGATOR.inject(carrier)
        req = Request(url, headers=carrier)
        try:
            with urlopen(req, timeout=timeout) as response:
                span.set_attribute("http.response.status_code", response.status)
                if response.status >= 500:
                    span.set_status(Status(StatusCode.ERROR, "remote service returned error"))
                return response.status
        except HTTPError as error:
            span.set_attribute("http.response.status_code", error.code)
            span.set_status(Status(StatusCode.ERROR, "remote service returned error"))
            return error.code
        except (TimeoutError, URLError) as error:
            span.set_attribute("error.type", type(error).__name__)
            span.set_status(Status(StatusCode.ERROR, "local request timeout or connection error"))
            return "timeout"


def start_service(name, handler_type):
    cls = type(f"{name.title().replace('-', '')}Handler", (handler_type,), {"service_name": name})
    server = ThreadingHTTPServer(("127.0.0.1", 0), cls)
    SERVER_PORTS[name] = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def run_scenario(scenario):
    tracer = PROVIDERS["service-b"].get_tracer("serviceimpact-local-lab")
    results = {}
    with tracer.start_as_current_span(
        f"checkout {scenario}", kind=SpanKind.SERVER,
        attributes={"http.request.method": "GET", "lab.scenario": scenario},
    ) as root:
        if scenario == "parallel":
            parent_context = copy_context()
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(parent_context.copy().run, call, name, scenario) for name in ("service-a", "service-c")]
                results = {name: future.result() for name, future in zip(("service-a", "service-c"), futures)}
        elif scenario == "failure":
            results["payment"] = call("payment", scenario)
        elif scenario == "timeout":
            results["slow-service"] = call("slow-service", scenario, timeout=0.04)
        elif scenario == "partial":
            results["service-a"] = call("service-a", scenario)
        else:
            results["service-a"] = call("service-a", scenario)
        root.add_event("lab.scenario.completed", {"lab.synthetic": True})
    return results


def main():
    ARTIFACTS.mkdir(exist_ok=True)
    collector = ThreadingHTTPServer(("127.0.0.1", 0), CollectorHandler)
    collector_thread = threading.Thread(target=collector.serve_forever, daemon=True)
    collector_thread.start()
    endpoint = f"http://127.0.0.1:{collector.server_port}/v1/traces"
    global PROVIDERS
    PROVIDERS = {name: provider_for(name, endpoint) for name in ("service-b", "service-a", "service-c", "payment", "slow-service")}
    servers = [start_service(name, ServiceHandler) for name in ("service-a", "service-c", "payment", "slow-service")]
    outcomes = {}
    try:
        for scenario in ("normal", "failure", "timeout", "parallel", "partial"):
            outcomes[scenario] = run_scenario(scenario)
        # Let the deliberately slow server finish before shutting down its exporter.
        time.sleep(0.25)
        for provider in PROVIDERS.values():
            provider.force_flush()
            provider.shutdown()
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        collector.shutdown()
        collector.server_close()

    raw_path = ARTIFACTS / "otlp-http-decoded-traces.json"
    raw_path.write_text(json.dumps(RECEIVED, indent=2), encoding="utf-8")
    service_map = {
        "service-b": "component:default/service-b",
        "service-a": "component:default/service-a",
        "service-c": "component:default/service-c",
        "payment": None,
        "slow-service": None,
    }
    spans = [span for request in RECEIVED for rs in request.get("resourceSpans", [])
             for scope in rs.get("scopeSpans", []) for span in scope.get("spans", [])]
    assert outcomes == {
        "normal": {"service-a": 200},
        "failure": {"payment": 503},
        "timeout": {"slow-service": "timeout"},
        "parallel": {"service-a": 200, "service-c": 200},
        "partial": {"service-a": 200},
    }, "scenario outcomes changed"
    assert spans, "collector received no SDK spans"
    resource_names = {
        attribute["value"].get("stringValue")
        for request in RECEIVED for rs in request.get("resourceSpans", [])
        for attribute in rs.get("resource", {}).get("attributes", [])
        if attribute.get("key") == "service.name"
    }
    span_kinds = {span.get("kind") for span in spans}
    assert {"service-b", "service-a", "service-c", "payment", "slow-service"} <= resource_names
    assert "SPAN_KIND_CLIENT" in span_kinds and "SPAN_KIND_SERVER" in span_kinds
    partial_roots = [span for request in RECEIVED for rs in request.get("resourceSpans", [])
                     for scope in rs.get("scopeSpans", []) for span in scope.get("spans", [])
                     if any(attribute.get("key") == "lab.scenario"
                            and attribute.get("value", {}).get("stringValue") == "partial"
                            for attribute in span.get("attributes", []))
                     and rs.get("resource", {}).get("attributes")]
    assert partial_roots, "partial scenario root was not exported"
    partial_trace_id = partial_roots[0]["traceId"]
    partial_trace_spans = [span for request in RECEIVED for rs in request.get("resourceSpans", [])
                           for scope in rs.get("scopeSpans", []) for span in scope.get("spans", [])
                           if span.get("traceId") == partial_trace_id]
    partial_service_a = [span for request in RECEIVED for rs in request.get("resourceSpans", [])
                         if any(attribute.get("key") == "service.name"
                                and attribute.get("value", {}).get("stringValue") == "service-a"
                                for attribute in rs.get("resource", {}).get("attributes", []))
                         for scope in rs.get("scopeSpans", []) for span in scope.get("spans", [])
                         if span.get("traceId") == partial_trace_id]
    assert partial_trace_spans and not any(span.get("kind") == "SPAN_KIND_SERVER" for span in partial_service_a)
    assert any(span.get("kind") == "SPAN_KIND_CLIENT" for span in partial_trace_spans)
    result = {"sdk": "opentelemetry-sdk 1.46.2", "protocol": "OTLP/HTTP protobuf, decoded to OTLP JSON field names for inspection", "endpoint": "/v1/traces",
              "scenarios": outcomes, "export_requests": len(RECEIVED), "exported_spans": len(spans),
              "service_name_to_catalog_id": service_map,
              "unmapped_service_names": [name for name, entity in service_map.items() if entity is None],
              "checks": ["scenario outcomes", "Resource.service.name", "CLIENT and SERVER kinds",
                         "partial trace has client span but sampled-out service-a server span is absent"],
              "artifact": str(raw_path)}
    (ARTIFACTS / "otel-local-run-summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
