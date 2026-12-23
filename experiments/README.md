# Local OpenTelemetry trace lab

This isolated lab uses synthetic HTTP services on loopback and the OpenTelemetry Python SDK. It does not send production data or require Docker. The SDK exports OTLP/HTTP protobuf to a local receiver. The receiver parses the official protobuf request and saves JSON-formatted OTLP fields for inspection.

From the repository root in WSL, install the lab-only dependencies and run it:

```bash
python -m venv .venv-otel-lab
.venv-otel-lab/bin/pip install -r experiments/requirements-otel-lab.txt
.venv-otel-lab/bin/python experiments/otel_local_services.py
```

The run writes `experiments/artifacts/otlp-http-decoded-traces.json` and `experiments/artifacts/otel-local-run-summary.json`. Five scenarios are exercised: a normal request, a payment HTTP 503, a client timeout against a deliberately slow service, two parallel calls, and one deliberately dropped server span while trace context continues to propagate.

The resource mapping in the summary is explicit and illustrative. `service-b`, `service-a`, and `service-c` are manually mapped to example catalog IDs. `payment` and `slow-service` remain unmapped. The lab does not implement an adapter into ServiceImpact, and it does not measure diagnostic accuracy or production performance. Missing spans demonstrate an incomplete submitted trace. They do not establish that a service call did not occur.
