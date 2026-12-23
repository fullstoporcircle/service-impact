"""Deterministic, multi-topology synthetic benchmark for incident triage rules."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import random
import sys

import relate

from .evidence import canonical_bytes, sha256
from .graph_model import create_edge, create_node
from .investigation import IncidentInputError, investigate

SEED = 2107
BENCHMARK_VERSION = "serviceimpact-benchmark/1.1"


def event(ident, second, kind, source, target=None, **extra):
    value = {"id": ident, "timestamp": f"2026-12-22T04:00:{second:02d}Z", "type": kind, "source": source}
    if target:
        value["target"] = target
    value.update(extra)
    return value


def chain(prefix, services, resource, *, name=None):
    service_ids = [f"component:bench/{prefix}-{i}" for i in range(services)]
    rid = f"resource:bench/{resource}"
    nodes = [{"id": x, "kind": "Service", "name": name or x.rsplit('-', 1)[0]} for x in service_ids]
    nodes.append({"id": rid, "kind": "Resource", "name": name or resource})
    edges = [{"source": a, "target": b, "type": "DEPENDS_ON"} for a, b in zip(service_ids, service_ids[1:])]
    edges.append({"source": service_ids[-1], "target": rid, "type": "DEPENDS_ON"})
    return nodes, edges, service_ids[0], service_ids, rid


def make_scenarios():
    """Public method inputs. Ground truth is returned separately and never passed to methods."""
    rng = random.Random(SEED)
    cases, truth = [], {}

    def add(sid, title, nodes, edges, events, acceptable, *, abstain=False, groups=None, note=""):
        for item in events:
            if sid == "S04":
                item["incident_id"] = "d-api" if item["id"].startswith("d-db") or item["id"] == "d-api-alert" else "d-batch"
                item["request_id"] = item["incident_id"]
            elif sid not in {"S05", "S08", "S10"}:
                item["incident_id"] = sid
                item["request_id"] = sid
        rng.shuffle(events)
        cases.append({"id": sid, "title": title, "seed": SEED, "graph": {"nodes": nodes, "edges": edges}, "events": events})
        truth[sid] = {"root_cause": acceptable[0] if len(acceptable) == 1 and not abstain else None,
                      "acceptable_investigation_candidates": acceptable, "preferred_investigation_targets": acceptable,
                      "affected_resources": acceptable, "unique_root_cause_confirmable": bool(len(acceptable) == 1 and not abstain),
                      "evidence_insufficient": abstain,
                      "incident_groups": [{"group_id": f"{sid}-{i+1}", "acceptable_candidates": group} for i, group in enumerate(groups or [acceptable])],
                      "ground_truth_note": note}

    n,e,s,svc,r=chain("solo",3,"db-a")
    add("S01","Single upstream resource",n,e,[event("a-probe",1,"probe_failure",r),event("a-hop2",2,"dependency_error",svc[2],r),event("a-hop1",3,"dependency_error",svc[1],svc[2]),event("a-hop0",4,"dependency_error",svc[0],svc[1]),event("a-alert",5,"alert",s)], [r], note="Generated three-service chain.")

    n1,e1,s1,c1,r1=chain("storm-web",2,"cache-b")
    n2,e2,s2,c2,r2=chain("storm-db",3,"db-b")
    gateway="component:bench/storm-gateway";nodes=n1+n2+[{"id":gateway,"kind":"Service","name":"storm-gateway"}]
    edges=e1+e2+[{"source":gateway,"target":s1,"type":"DEPENDS_ON"},{"source":gateway,"target":s2,"type":"DEPENDS_ON"}]
    events=[event("b-alert-gateway",6,"alert",gateway),event("b-cache-probe",2,"probe_failure",r1),event("b-cache-hop",3,"dependency_error",c1[-1],r1),event("b-db-probe",1,"probe_failure",r2),event("b-db-hop2",2,"dependency_error",c2[-1],r2),event("b-db-hop1",3,"dependency_error",c2[-2],c2[-1]),event("b-db-hop0",4,"dependency_error",c2[0],c2[1]),event("b-db-gateway",5,"dependency_error",gateway,s2)]
    for i in range(7): events.append(event(f"b-web-alert-{i}",10+i,"alert",s1))
    for i in range(2): events.append(event(f"b-db-alert-{i}",20+i,"alert",s2))
    add("S02","Noisy downstream alerts with stronger DB chain",nodes,edges,events,[r2],note="Alert count on the cache branch exceeds the database branch.")

    n1,e1,s1,c1,r1=chain("two-cart",2,"cache-c");n2,e2,s2,c2,r2=chain("two-ledger",2,"db-c")
    symptom="component:bench/shared-checkout";nodes=n1+n2+[{"id":symptom,"kind":"Service","name":"shared-checkout"}]
    edges=e1+e2+[{"source":symptom,"target":s1,"type":"DEPENDS_ON"},{"source":symptom,"target":s2,"type":"DEPENDS_ON"}]
    events=[event("c-cache-probe",1,"probe_failure",r1),event("c-cache-hop",2,"dependency_error",c1[-1],r1),event("c-cache-hop2",3,"dependency_error",c1[0],c1[1]),event("c-cache-join",4,"dependency_error",symptom,s1),event("c-db-probe",1,"probe_failure",r2),event("c-db-hop",2,"dependency_error",c2[-1],r2),event("c-db-hop2",3,"dependency_error",c2[0],c2[1]),event("c-db-join",4,"dependency_error",symptom,s2),event("c-alert",5,"alert",symptom)]
    add("S03","Two supported upstream candidates",nodes,edges,events,[r1,r2],abstain=True,note="Both resources feed the same symptom and have valid chains. No unique first check is justified.")

    n1,e1,s1,c1,r1=chain("api",2,"db-d");n2,e2,s2,c2,r2=chain("batch",2,"queue-d")
    events=[event("d-db-probe",1,"probe_failure",r1),event("d-db-hop",2,"dependency_error",c1[-1],r1),event("d-db-hop2",3,"dependency_error",c1[0],c1[1]),event("d-api-alert",4,"alert",s1),event("d-queue-probe",5,"probe_failure",r2),event("d-queue-hop",6,"dependency_error",c2[-1],r2),event("d-queue-hop2",7,"dependency_error",c2[0],c2[1]),event("d-batch-alert",8,"alert",s2)]
    add("S04","Two independent simultaneous incidents",n1+n2,e1+e2,events,[r1,r2],abstain=True,groups=[[r1],[r2]],note="Two disconnected symptom components. Current investigation anchors to the earliest alert only.")

    n,e,s,svc,r=chain("declared",2,"object-e")
    add("S05","Declared dependency without runtime support",n,e,[event("e-alert",4,"alert",s)],[],abstain=True,note="Static dependency is not runtime failure evidence.")

    n,e,s,svc,r=chain("order",3,"db-f")
    add("S06","Out-of-order hop evidence",n,e,[event("f-probe",5,"probe_failure",r),event("f-hop2",3,"dependency_error",svc[2],r),event("f-hop1",2,"dependency_error",svc[1],svc[2]),event("f-hop0",4,"dependency_error",svc[0],svc[1]),event("f-alert",6,"alert",s)],[r],abstain=True,note="Graph and logical target are known, but observed timestamps violate strict ordering.")

    n,e,s,svc,r=chain("retry",2,"db-g")
    ev=[event("g-probe",1,"probe_failure",r),event("g-hop",2,"dependency_error",svc[1],r),event("g-hop0",3,"dependency_error",svc[0],svc[1]),event("g-alert",4,"alert",s)]
    ev.append(dict(ev[1]))
    add("S07","Duplicate event ID and retries",n,e,ev,[r],abstain=True,note="The duplicate event ID is rejected as a malformed request; no silent deduplication is performed.")

    n1,e1,s1,c1,r1=chain("same-left",2,"cache-h");n2,e2,s2,c2,r2=chain("same-right",2,"db-h")
    for node in n1+n2: node["name"]="worker"
    ev=[event("h-probe",1,"probe_failure",r1),event("h-hop",2,"dependency_error",c1[-1],r1),event("h-hop0",3,"dependency_error",c1[0],c1[1]),event("h-alert",4,"alert","worker")]
    add("S08","Duplicate display names and an ambiguous alias",n1+n2,e1+e2,ev,[r1,r2],abstain=True,note="Exact IDs distinguish same-name services; alias 'worker' is not a catalog ID and is rejected.")

    n,e,s,svc,r=chain("missing",4,"db-i")
    add("S09","Missing middle-hop event",n,e,[event("i-probe",1,"probe_failure",r),event("i-hop3",2,"dependency_error",svc[3],r),event("i-hop1",3,"dependency_error",svc[1],svc[2]),event("i-hop0",4,"dependency_error",svc[0],svc[1]),event("i-alert",5,"alert",s)],[r],abstain=True,note="The service-2 to service-3 intermediate edge has no matching runtime event.")

    n1,e1,s1,c1,r1=chain("clock-main",3,"db-j");n2,e2,s2,c2,r2=chain("clock-distractor",1,"cache-j")
    ev=[event("j-probe",1,"probe_failure",r1),event("j-hop2",2,"dependency_error",c1[-1],r1),event("j-hop1",11,"dependency_error",c1[-2],c1[-1]),event("j-hop0",3,"dependency_error",c1[0],c1[1]),event("j-cache-probe",2,"probe_failure",r2),event("j-alert",4,"alert",s1)]
    add("S10","Clock skew or delayed log",n1+n2,e1+e2,ev,[r1],abstain=True,note="Truth is intentionally not inferable from timestamps alone; strict ordering abstains.")
    return cases, truth


def add_graph(connection, graph):
    for node in graph["nodes"]:
        create_node(connection,node["kind"],{"id":node["id"],"name":node["name"],"namespace":"bench","description":"synthetic","entity_type":"synthetic"})
    for edge in graph["edges"]: create_edge(connection,edge["source"],edge["target"],"DEPENDS_ON")


def reverse_paths(graph, symptom):
    outgoing={}
    for edge in graph["edges"]: outgoing.setdefault(edge["source"],[]).append(edge["target"])
    found=[]; stack=[(symptom,)]
    while stack:
        path=stack.pop(); node=path[-1]
        if any(x["id"]==node and x["kind"]=="Resource" for x in graph["nodes"]): found.append(path); continue
        for target in outgoing.get(node,[]):
            if target not in path: stack.append(path+(target,))
    return found


def methods(case):
    graph=case["graph"]; events=case["events"]; alerts=[e for e in events if e["type"]=="alert"]
    symptom=min(alerts,key=lambda e:(e["timestamp"],e["id"]))["source"] if alerts else None
    known={node["id"] for node in graph["nodes"]}
    if symptom not in known:
        connection=relate.connect(":memory:")
        try:
            add_graph(connection,graph)
            try: investigate(connection,{"events":events})
            except (IncidentInputError,ValueError) as exc: error=str(exc)
            else: error=None
        finally: connection.close()
        reject={"ranking":[],"abstained":True,"status":"unresolved_symptom","evidence_ids":[],"error":error}
        return {"alert_count":dict(reject),"earliest_anomaly":dict(reject),"static_dependency":dict(reject),
                "service_impact":{**reject,"status":"input_rejected" if error else "unresolved_symptom","asserted_supported":[]}}
    paths=reverse_paths(graph,symptom) if symptom else []
    resources=sorted(n["id"] for n in graph["nodes"] if n["kind"]=="Resource")
    by_resource={r:[p for p in paths if p[-1]==r] for r in resources}
    alert_counts=Counter(e["source"] for e in events if e["type"]=="alert")
    alert_rank=sorted(resources,key=lambda r:(-sum(alert_counts.get(node,0) for p in by_resource[r] for node in p[:-1]),r))
    def earliest(r):
        nodes={node for p in by_resource[r] for node in p}
        times=[e["timestamp"] for e in events if e["type"]!="alert" and (e["source"] in nodes or e.get("target") in nodes)]
        return min(times) if times else "9999"
    earliest_rank=sorted(resources,key=lambda r:(earliest(r),r))
    static_rank=sorted((r for r in resources if by_resource[r]),key=lambda r:(min(len(p) for p in by_resource[r]),r))
    connection=relate.connect(":memory:")
    try:
        add_graph(connection,graph)
        try:
            result=investigate(connection,{"events":events})
            supported=[]; weak=[]
            for item in result["candidates"]:
                (supported if item["state"] in {"trace_correlated", "request_correlated"} else weak).append(item["resource"])
            d_rank=list(dict.fromkeys(supported+weak))
            serviceimpact={"ranking":d_rank,"abstained":result["status"]!="prioritize_investigation",
                           "status":result["status"],"evidence_ids":sorted({e["id"] for c in result["candidates"] if c["state"] in {"trace_correlated", "request_correlated"} for e in c["events"]}),
                           "asserted_supported":[c["resource"] for c in result["candidates"] if c["state"] in {"trace_correlated", "request_correlated"}],"error":None}
        except (IncidentInputError,ValueError) as exc:
            serviceimpact={"ranking":[],"abstained":True,"status":"input_rejected","evidence_ids":[],"asserted_supported":[],"error":str(exc)}
    finally: connection.close()
    return {
      "alert_count":{"ranking":alert_rank,"abstained":False,"status":"ranked","evidence_ids":[],"error":None},
      "earliest_anomaly":{"ranking":earliest_rank,"abstained":False,"status":"ranked","evidence_ids":[],"error":None},
      "static_dependency":{"ranking":static_rank,"abstained":False,"status":"potential_impact_only","evidence_ids":[],"error":None},
      "service_impact":serviceimpact,
    }


def score(ranking, expected, expects_no_unique_root, abstained, asserted_supported=None):
    correct=set(expected); distinct=list(dict.fromkeys(ranking)); rank=next((i+1 for i,x in enumerate(distinct) if x in correct),None)
    false=[x for x in distinct if x not in correct]
    return {"recall_at_1":int(rank==1) if correct else None,"recall_at_3":int(rank is not None and rank<=3) if correct else None,
            "reciprocal_rank":1/rank if rank and correct else 0.0 if correct else None,
            "false_lead_rate":len(false)/len(distinct) if distinct else 0.0,
            "insufficient_evidence_abstention":int(abstained) if expects_no_unique_root and asserted_supported is not None else None,
            "unsupported_assertions":None if asserted_supported is None else len([x for x in asserted_supported if x not in correct])}


def run_benchmark():
    cases,truth=make_scenarios(); per=[]; methods_order=("alert_count","earliest_anomaly","static_dependency","service_impact")
    totals={m:Counter() for m in methods_order}; denominators={m:Counter() for m in methods_order}
    for case in cases:
        outcomes=methods(case); gt=truth[case["id"]]; rows={}
        for method in methods_order:
            output=outcomes[method]; metrics=score(output["ranking"],gt["acceptable_investigation_candidates"],gt["evidence_insufficient"],output["abstained"],output.get("asserted_supported"))
            if output["status"] == "input_rejected":
                metrics["insufficient_evidence_abstention"] = None
            metrics["invalid_input_rejection"] = int(output["status"] == "input_rejected") if method == "service_impact" else None
            groups=gt["incident_groups"]
            metrics["incident_group_coverage"]=(sum(any(x in set(group["acceptable_candidates"]) for x in output["ranking"]) for group in groups)/len(groups)) if groups else None
            rows[method]={**output,"metrics":metrics}
            for key,val in metrics.items():
                if isinstance(val,(int,float)): totals[method][key]+=val;denominators[method][key]+=1
        per.append({"scenario":case,"ground_truth":gt,"methods":rows})
    summary={}
    for method in methods_order:
        summary[method]={key:(round(value/denominators[method][key],4)) for key,value in totals[method].items()}
        summary[method]["metric_scenario_counts"]={key:denominators[method][key] for key in totals[method]}
        summary[method]["scenario_count"]=len(cases)
    report={"benchmark_version":BENCHMARK_VERSION,"seed":SEED,"scenario_count":len(cases),"method_order":list(methods_order),
            "metric_definitions":{
                "recall_at_1":{"unit":"scenario","numerator":"scenarios whose first ranked candidate is acceptable","denominator":"scenarios with at least one acceptable investigation candidate","aggregation":"macro mean; synthetic suite only"},
                "recall_at_3":{"unit":"scenario","numerator":"scenarios with an acceptable candidate in top 3","denominator":"scenarios with at least one acceptable investigation candidate","aggregation":"macro mean; synthetic suite only"},
                "reciprocal_rank":{"unit":"scenario","numerator":"reciprocal of first acceptable rank, or zero when absent","denominator":"scenarios with at least one acceptable investigation candidate","aggregation":"macro mean"},
                "false_lead_rate":{"unit":"scenario","formula":"ranked candidates outside acceptable set / all ranked candidates","denominator":"scenarios with at least one ranked candidate","aggregation":"macro mean"},
                "incident_group_coverage":{"unit":"incident group","formula":"groups with an acceptable ranked candidate / labeled incident groups","denominator":"labeled incident groups","aggregation":"scenario-level group coverage macro mean"},
                "insufficient_evidence_abstention":{"unit":"scenario","formula":"correct abstentions / evidence-insufficient scenarios","denominator":"evidence-insufficient scenarios excluding invalid-input rejections","aggregation":"macro mean"},
                "invalid_input_rejection":{"unit":"scenario","formula":"rejected malformed inputs / all scenarios","denominator":"all scenarios","aggregation":"count indicator, not an algorithm-quality abstention"},
                "unsupported_assertions":{"unit":"candidate per scenario","formula":"supported candidates outside acceptable set","denominator":"not a rate; mean count per scenario"}},
            "summary":summary,"scenarios":per}
    report["report_sha256"]=sha256(canonical_bytes(report))
    return report


def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(prog="service-impact-benchmark")
    parser.add_argument("--output",default="benchmarks/results-2.1.1.json")
    args=parser.parse_args(argv)
    try:
        report=run_benchmark(); path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(report["summary"],ensure_ascii=False,indent=2));print(f"Wrote {path}")
        return 0
    except (OSError,ValueError,relate.Error) as exc:
        print(f"Benchmark failed: {exc}",file=sys.stderr);return 1


if __name__=="__main__": raise SystemExit(main())
