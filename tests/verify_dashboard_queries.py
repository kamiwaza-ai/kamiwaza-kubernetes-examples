"""Run the dashboard's actual PromQL with offline promtool input series."""
import json
import subprocess
import tempfile
from pathlib import Path

import yaml


DASHBOARDS = Path(__file__).resolve().parents[1] / "monitoring/grafana-prometheus/dashboards"


def check(dashboard, panel, series, expected):
    query = dashboard[panel]["spec"]["data"]["spec"]["queries"][0]["spec"]["query"]["spec"]["expr"]
    query = query.replace("$manager_namespace", "system").replace("$extension_namespace", "work")
    query = query.replace("$namespace", "lab").replace("$extension", "sample")
    query = query.replace("$__range", "2m").replace("$__rate_interval", "2m")
    return {
        "interval": "1m",
        "input_series": [{"series": name, "values": values} for name, values in series.items()],
        "promql_expr_test": [{
            "expr": query, "eval_time": "2m",
            "exp_samples": [] if expected is None else [{"labels": "{}", "value": expected}],
        }],
    }


def main():
    data = json.loads((DASHBOARDS / "kam-04-data-infrastructure.json").read_text())["spec"]["elements"]
    tomo = json.loads((DASHBOARDS / "kam-10-tomo-product.json").read_text())["spec"]["elements"]
    extensions = json.loads((DASHBOARDS / "kam-05-extensions-kaizen.json").read_text())["spec"]
    picker = next(v["spec"] for v in extensions["variables"] if v["spec"]["name"] == "extension")
    inventory = 'label_values(kamiwaza_extension_info{namespace="work"}, name)'
    for text in [picker["definition"], picker["query"]["spec"]["query"]]:
        if text.replace("$extension_namespace", "work").replace("$namespace", "lab") != inventory:
            raise ValueError("Named Extension picker does not use the workload namespace")
    auth = json.loads((DASHBOARDS / "kam-06-auth-identity.json").read_text())["spec"]["elements"]
    events = json.loads((DASHBOARDS / "kam-07-kubernetes-events.json").read_text())["spec"]["elements"]
    readiness = json.loads((DASHBOARDS / "kam-09-tomo.json").read_text())["spec"]["elements"]
    pg = {}
    for ns, instance, size, connections, capacity, commits in [
        ("lab", "a", 10, 9, 10, 60), ("lab", "b", 20, 20, 100, 120), ("other", "c", 50, 50, 50, 600),
    ]:
        labels = f'job="postgres-exporter",namespace="{ns}",instance="{instance}"'
        database = "{" + labels + ',datname="kamiwaza"}'
        pg["pg_database_size_bytes" + database] = f"{size}+0x2"
        pg["pg_stat_database_xact_commit" + database] = f"0+{commits}x2"
        pg["pg_stat_activity_count" + database] = f"{connections}+0x2"
        pg["pg_settings_max_connections{" + labels + "}"] = f"{capacity}+0x2"
    store = {}
    for instance, size, quota in [("a", 9, 10), ("b", 20, 100), ("c", 30, 0)]:
        labels = f'{{job="core-etcd",namespace="lab",instance="{instance}"}}'
        store["etcd_mvcc_db_total_size_in_bytes" + labels] = f"{size}+0x2"
        store["etcd_server_quota_backend_bytes" + labels] = f"{quota}+0x2"
    heap = {}
    for instance, pool, used, capacity in [("a", "old", 8, 10), ("a", "new", 4, 10),
                                           ("a", "unknown", 20, -1), ("b", "old", 25, 100)]:
        labels = f'{{job="datahub-gms",namespace="lab",area="heap",instance="{instance}",id="{pool}"}}'
        heap["jvm_memory_used_bytes" + labels] = f"{used}+0x2"
        heap["jvm_memory_max_bytes" + labels] = f"{capacity}+0x2"
    requests = 'kaizen_member_request_total{namespace="lab",extension="sample",outcome="success"}'
    errors = requests.replace("success", "server_error")
    ready = 'kamiwaza_extension_condition{namespace="work",name="sample",type="Ready"}'
    pool_available = 'kamiwaza_sandbox_pool_condition{namespace="lab",name="warm",type="Available",reason="Admitted"}'
    pool_unavailable = pool_available.replace('"warm"', '"cold"').replace("Admitted", "Refused")
    healthy = 'up{namespace="lab",instance="a"}'
    failed = 'up{namespace="lab",instance="b"}'
    tests = [
        check(extensions["elements"], "ext-ready", {ready: "1+0x2", ready.replace("work", "lab"): "1+0x2"}, 1),
        check(extensions["elements"], "sandboxes", {}, 0),
        check(extensions["elements"], "sandboxes", {pool_available: "1+0x2", pool_unavailable: "0+0x2",
                                                    pool_available.replace("lab", "other"): "1+0x2"}, 1),
        check(readiness, "ready", {}, None), check(readiness, "ready", {ready.replace("work", "lab"): "1+0x2"}, 1),
        check(events, "targets-down", {}, None), check(events, "targets-down", {healthy: "1+0x2"}, 0),
        check(events, "targets-down", {healthy: "1+0x2", failed: "0+0x2"}, 1),
        check(data, "pg-size", pg, 20), check(data, "pg-tx", pg, 3), check(data, "pg-connections", pg, 90),
        check(data, "etcd-quota", store, 90), check(data, "catalog-heap", heap, 60),
        check(tomo, "server-errors", {errors.replace("lab", "other"): "0 1 3"}, None),
        check(tomo, "server-errors", {requests: "0 1 3"}, 0),
        check(tomo, "server-errors", {requests: "0 1 3", errors: "0 1 3"}, 3),
    ]
    labels = 'namespace="lab",pod="api",container="server"'
    counter = 'kube_pod_container_status_restarts_total{' + labels + '}'
    waiting = 'kube_pod_container_status_waiting{' + labels + '}'
    for panel in ["restarts", "oom", "pending", "failed", "crashloop", "image-pull"]:
        tests.append(check(events, panel, {}, None))
    for panel in ["pending", "failed"]:
        phase = 'kube_pod_status_phase{' + labels + ',phase="' + panel.title() + '"}'
        for value in [0, 1]:
            tests.append(check(events, panel, {phase: f"{value}+0x2"}, value))
    for panel, reason in [("crashloop", "CrashLoopBackOff"), ("image-pull", "ImagePullBackOff")]:
        metric = 'kube_pod_container_status_waiting_reason{' + labels + ',reason="' + reason + '"}'
        tests.append(check(events, panel, {waiting: "0+0x2"}, 0))
        tests.append(check(events, panel, {waiting: "1+0x2", metric: "1+0x2"}, 1))
        other = metric.replace(reason, "ContainerCreating")
        tests.append(check(events, panel, {waiting: "1+0x2", other: "1+0x2"}, 0))
        tests.append(check(events, panel, {waiting: "1+0x2"}, None))
    for panel in ["restarts", "oom"]:
        reason = 'kube_pod_container_status_last_terminated_reason{' + labels + ',reason="OOMKilled"}'
        tests.append(check(events, panel, {counter: "0+0x2"}, 0))
        tests.append(check(events, panel, {counter: "0 0 1", reason: "1+0x2"}, 1))
    tests.append(check(events, "oom", {counter: "0 1 3", reason: "1+0x2"}, 1))
    tests.append(check(events, "oom", {counter: "0 1 3", reason: "1 1 0"}, None))
    error = 'kube_pod_container_status_last_terminated_reason{' + labels + ',reason="Error"}'
    tests.append(check(events, "oom", {counter: "0 1 3", error: "1+0x2"}, 0))
    second = counter.replace('"api"', '"worker"')
    tests.append(check(events, "oom", {counter: "0 1 3", error: "1+0x2", second: "0 1 3"}, None))
    auth_ok = 'grpc_server_handled_total{job="monitoring/authorization",namespace="lab",grpc_code="OK"}'
    auth_failure = auth_ok.replace('"OK"', '"Internal"')
    tests.extend([
        check(auth, "authz-errors", {}, None),
        check(auth, "authz-errors", {auth_ok: "0+0x2"}, None),
        check(auth, "authz-errors", {auth_ok: "0+60x2"}, 0),
        check(auth, "authz-errors", {auth_ok: "0+60x2", auth_failure: "0+60x2"}, 0.5),
    ])
    for panel, metric in [
        ("op-replicas", 'kube_deployment_status_replicas_ready{namespace="system",deployment="kamiwaza-platform-operator"}'),
        ("op-leader", 'leader_election_master_status{namespace="system",name="kamiwaza-platform-operator"}'),
    ]:
        other = metric.replace('"system"', '"other"')
        for value in [None, 0, 1]:
            series = {other: "1+0x2"}
            if value is not None:
                series[metric] = f"{value}+0x2"
            tests.append(check(extensions["elements"], panel, series, value))
    calls = 'kaizen_llm_request_total{namespace="lab",extension="sample",outcome="ok"}'
    backend = 'up{namespace="lab",extension="sample",job="tomo",component="api-backend"}'
    coverage = {backend: "1+0x2", backend.replace("api-backend", "background-worker"): "1+0x2"}
    tests.extend([
        check(readiness, "model-errors", {calls: "0+2x2"}, -2),
        check(readiness, "model-errors", coverage, -2),
        check(readiness, "model-errors", {**coverage, calls: "0+0x2"}, -1),
        check(readiness, "model-errors", {**coverage, calls: "0+1x2"}, 0),
        check(readiness, "model-errors", {**coverage, calls: "0+1x2", calls.replace('"ok"', '"error"'): "0+1x2"}, 50),
    ])
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "queries.yaml"
        path.write_text(yaml.safe_dump({"tests": tests}))
        subprocess.run(["promtool", "test", "rules", path.name], cwd=directory, check=True)


if __name__ == "__main__":
    main()
