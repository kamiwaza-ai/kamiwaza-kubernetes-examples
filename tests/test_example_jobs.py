import base64
import io
import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import mock_open, patch

import yaml


ROOT = Path(__file__).resolve().parents[1]
SECURE = ROOT / "operator/production-secure"


def response(data, status=200):
    stream = io.BytesIO(json.dumps(data).encode())
    stream.status = status
    return stream


def run_check(path, replies):
    docs = yaml.safe_load_all((ROOT / path).read_text())
    job = next(doc for doc in docs if doc["kind"] == "Job")
    script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
    with (
        patch.dict(os.environ, PLATFORM_UID="platform-one", EXTENSION_UID="app", WORKER_UID="deploy", KUBERNETES_SERVICE_HOST="api.invalid", KUBERNETES_SERVICE_PORT_HTTPS="443", KUBERNETES_SERVICE_PORT="443"),
        patch("time.sleep"), patch("ssl.create_default_context"),
        patch("builtins.open", mock_open(read_data="test")),
        patch("urllib.request.urlopen", side_effect=replies) as fetch,
        patch.object(urllib.request.OpenerDirector, "open", side_effect=replies),
        patch("sys.stdout", new_callable=io.StringIO) as output,
    ):
        exec(script, {})
        return output.getvalue(), fetch.call_args_list


class JobTest(unittest.TestCase):
    def test_source_service_check_finishes_before_workstation_deadline(self):
        job = yaml.safe_load((ROOT / "operator/lifecycle-journeys/adoption/pre-change-check.yaml").read_text())
        deadline = job["spec"]["activeDeadlineSeconds"]
        self.assertTrue(0 < deadline < 300)
        check = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
        for option in ("--connect-timeout", "--max-time", "--retry-max-time"):
            value = re.search(rf"{option} (\d+)\b", check)
            self.assertIsNotNone(value, option)
            self.assertTrue(0 < int(value[1]) < deadline)

    def test_catalog_jobs_reject_redirects_and_unexpected_statuses(self):
        jobs = yaml.safe_load_all((ROOT / "operator/metadata-catalog/base/catalog-checks.yaml").read_text())
        for job in jobs:
            script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
            readback = "def read(kind)" in script
            environment = dict(RUN_ID="a" * 32, CATALOG_URL="https://catalog.invalid/api/catalog", TOKEN="test",
                               RECEIPT=json.dumps({"dataset": "urn:dataset", "container": "urn:container"}))
            scope = {}
            replies = [] if readback else [response([]), response([])]
            with patch.dict(os.environ, environment), patch("ssl.create_default_context"), \
                    patch.object(urllib.request.OpenerDirector, "open", side_effect=[*replies, SystemExit("stop")]) as request:
                with self.assertRaisesRegex(SystemExit, "stop"), patch("sys.stdout", new_callable=io.StringIO):
                    exec(script, scope)
                handlers = [h for h in scope["opener"].handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
                self.assertEqual(len(handlers), 1)
                for status in (301, 302, 307, 308):
                    self.assertIsNone(handlers[0].redirect_request(
                        request.call_args.args[0], None, status, "", {}, "https://other.invalid/"))
                request.side_effect = None
                for status in (200, 201, 204, 302):
                    request.return_value = response({}, status)
                    read = (lambda: scope["read"]("dataset")) if readback else (lambda: scope["listing"]("/datasets/"))
                    if status == 200:
                        self.assertEqual(read(), {})
                    else:
                        with self.assertRaises(SystemExit):
                            read()
                    if not readback:
                        request.return_value = response("urn:dataset", status)
                        if status in (200, 201):
                            self.assertEqual(scope["create"]("/datasets/", "sample"), "urn:dataset")
                        else:
                            with self.assertRaises(SystemExit):
                                scope["create"]("/datasets/", "sample")
    def test_partial_catalog_ingest_keeps_created_container(self):
        job = next(yaml.safe_load_all((ROOT / "operator/metadata-catalog/base/catalog-checks.yaml").read_text()))
        script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
        replies = [response([]), response([]), response("urn:created", 201), response({}, 503)]
        with patch.dict(os.environ, RUN_ID="a" * 32, CATALOG_URL="https://catalog.invalid/api/catalog", TOKEN="test"), \
                patch("ssl.create_default_context"), patch.object(urllib.request.OpenerDirector, "open", side_effect=replies), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaisesRegex(SystemExit, "unexpected catalog API status"):
                exec(script, {})
        self.assertEqual(json.loads(output.getvalue().splitlines()[-1]), {"run": "a" * 32, "container": "urn:created"})

    def test_worker_isolation_applies_to_every_container(self):
        job = "extensions/isolated-tool-sandbox/tool-check.yaml"
        labels = {"kamiwaza.io/sandbox": "true", "kamiwaza.io/parent-extension": "isolated-tool"}
        context = dict(runAsNonRoot=True, runAsUser=65532, seccompProfile=dict(type="RuntimeDefault"))
        restrictions = dict(readOnlyRootFilesystem=True, allowPrivilegeEscalation=False, capabilities=dict(drop=["ALL"]))
        spec = dict(serviceAccountName="sandbox-runner", hostUsers=False, automountServiceAccountToken=False,
                    activeDeadlineSeconds=120, securityContext=context, containers=[dict(securityContext=restrictions)])

        def check():
            return run_check(job, [response(dict(distinct=True, markerEchoed=True, sandbox="worker")),
                                   response(dict(metadata=dict(labels=labels), spec=spec)),
                                   urllib.error.HTTPError("", 404, "gone", {}, None)])

        self.assertIn("teardown verified", check()[0])
        for host_users in (True, None):
            with self.subTest(hostUsers=host_users), self.assertRaises(AssertionError):
                if host_users is None:
                    del spec["hostUsers"]
                else:
                    spec["hostUsers"] = host_users
                check()
        spec["hostUsers"] = False
        for change in (dict(readOnlyRootFilesystem=False), dict(runAsUser=0), dict(capabilities=dict(add=["ALL"])),
                       dict(seccompProfile=dict(type="Unconfined")), dict(allowPrivilegeEscalation=True)):
            spec["initContainers"] = [dict(securityContext=restrictions | change)]
            with self.assertRaises(AssertionError):
                check()

    def test_saml_reports_only_the_two_measured_refusals(self):
        job = yaml.safe_load((ROOT / "security/authentication/variants/saml/auth-checks.yaml").read_text())
        script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
        errors = [urllib.error.HTTPError("https://example.invalid", code, "refused", {}, None) for code in (401, 400)]
        with patch.dict(os.environ, PUBLIC_BASE_URL="https://example.invalid"), \
                patch.object(urllib.request.OpenerDirector, "open", side_effect=errors) as request, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            exec(script, {})
        self.assertEqual(request.call_count, 2)
        self.assertEqual(output.getvalue().strip(), "saml fail-closed checks passed")

    def test_builtin_discovery_matches_the_selected_realm(self):
        job = "security/authentication/variants/built-in/auth-checks.yaml"
        base = "https://auth.example.invalid"
        issuer = base + "/realms/kamiwaza"
        discovery = dict(issuer=issuer, jwks_uri=issuer + "/protocol/openid-connect/certs")
        keys = [dict(kid="one", use="sig", kty="RSA", alg="RS256", e="AQAB",
                     n=base64.urlsafe_b64encode(bytes([255]) * 256).decode().strip("="))]

        def check(document, signing_keys, status):
            with patch.dict(os.environ, PUBLIC_BASE_URL=base), patch("urllib.request.build_opener") as opener:
                opener.return_value.open.side_effect = [response(document), response(dict(keys=signing_keys)),
                                                        urllib.error.HTTPError("", status, "denied", {}, None)]
                return run_check(job, [])[0]

        self.assertIn("fail-closed checks passed", check(discovery, keys, 401))
        for document, provided, status in [(discovery | dict(issuer="other"), keys, 401),
                                            (discovery | dict(jwks_uri="other"), keys, 401),
                                            (discovery, [], 401), (discovery, keys, 400)]:
            with self.assertRaises(AssertionError):
                check(document, provided, status)

    def test_check_jobs_finish_before_client_wait(self):
        files = [SECURE / "policy-check.yaml", ROOT / "networking/controlled-outbound-access/egress-checks.yaml"]
        files.extend((ROOT / "security/authentication/variants").glob("*/auth-checks.yaml"))
        files.extend([ROOT / "extensions/isolated-tool-sandbox/tool-check.yaml",
                      ROOT / "extensions/persistent-multiservice/workflow-check.yaml"])
        self.assertEqual(len(files), 8)
        for path in files:
            with self.subTest(path=path):
                job = next(item for item in yaml.safe_load_all(path.read_text()) if item["kind"] == "Job")
                self.assertTrue(0 < job["spec"]["activeDeadlineSeconds"] < (1800 if path.parent == SECURE else 300))

    def test_quickstart_manager_handoff_rejects_same_revision_reinstall(self):
        quickstart = (ROOT / "operator/quickstart/README.md").read_text()
        start = quickstart.index('test "$(kubectl --request-timeout=15s get namespace kamiwaza-examples-system')
        producer = quickstart[start:quickstart.index('revision=$(helm -n kamiwaza-examples status', start)]
        clients = r"""
set -euo pipefail
context=approved; EXPECTED_CONTEXT=approved; record=.; MANAGER_RECORD=manager.json
manager_ns_uid=ns; manager_uid=first; manager_revision=1; platform_ns_uid=tenant
kubectl() {
  case "$*" in
    *'get namespace kamiwaza-examples-system'*) echo ns ;;
    *'get namespace kamiwaza-examples '*) echo tenant ;;
    *'get deployment kamiwaza-platform-operator'*) echo "${current:-first}" ;;
    *) return 1 ;;
  esac
}
helm() {
  case "$*" in
    *' status '*) echo '{"name":"kamiwaza-platform-operator","namespace":"kamiwaza-examples-system","version":1,"info":{"status":"deployed"}}' ;;
    *' history '*) echo '[{"revision":1,"status":"deployed"}]' ;;
    *) return 1 ;;
  esac
}
"""
        for guide in ["persistent-multiservice", "isolated-tool-sandbox"]:
            text = (ROOT / "extensions" / guide / "README.md").read_text()
            block = text.split('manager_record=${MANAGER_RECORD', 1)[1].split('check_package()', 1)[0]
            guard = textwrap.dedent('   manager_record=${MANAGER_RECORD' + block)
            for current in ["first", "replacement"]:
                with self.subTest(guide=guide, current=current), tempfile.TemporaryDirectory() as work:
                    script = clients + producer + '\ncurrent=' + current + '\n' + guard
                    result = subprocess.run(["bash", "-c", script], cwd=work, timeout=8, capture_output=True,
                                            env={"PATH": "/usr/bin:/bin", "KUBECONFIG": "/dev/null"})
                    self.assertEqual(result.returncode == 0, current == "first", result.stderr)

    def test_secure_platform_and_unpinned_image(self):
        platform = yaml.safe_load((SECURE / "platform.yaml").read_text())
        platform["metadata"].update(generation=2, uid="platform-one")
        platform["status"] = {"conditions": [dict(type="Ready", status="True", observedGeneration=2, reason="Ready")]}
        job = SECURE / "policy-check.yaml"
        output, _ = run_check(job, [response(platform)])
        self.assertEqual(json.loads(output), {"platformUID": "platform-one", "observedGeneration": 2, "readyReason": "Ready"})
        with self.assertRaisesRegex(SystemExit, "platform identity changed"):
            replacement = {**platform, "metadata": {"generation": 2, "uid": "replacement"}}
            run_check(job, [response(replacement)])
        platform["spec"]["images"]["pinned"][0]["ref"] = "example.invalid/image@sha256:abc"
        with self.assertRaisesRegex(SystemExit, "digest-pinned"):
            run_check(job, [response(platform)])

    def test_health_and_metrics_jobs_refuse_redirects(self):
        for path in ["monitoring/platform-observability/telemetry-check.yaml",
                     "scheduling/multi-zone/service-continuity-check.yaml",
                     "scheduling/application-api-autoscaling/autoscaling.yaml"]:
            docs = yaml.safe_load_all((ROOT / path).read_text())
            job = next(doc for doc in docs if doc["kind"] == "Job")
            script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
            scope = {}
            with self.subTest(path=path), patch.dict(os.environ, {"http_proxy": "http://proxy.invalid:3128"}, clear=True), \
                    patch.object(urllib.request.OpenerDirector, "open", side_effect=RuntimeError("stop")) as opened:
                with self.assertRaisesRegex(RuntimeError, "stop"):
                    exec(script, scope)
                self.assertIn(urllib.parse.urlparse(opened.call_args.args[0]).netloc, ("core-api:7777", "otel-collector:8888"))
                self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in scope["opener"].handlers))
                redirect = next(h for h in scope["opener"].handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
                request = urllib.request.Request("http://core-api:7777/healthz")
                self.assertIsNone(redirect.redirect_request(request, None, 302, "", {}, "http://core-api:7777/signin"))

    def test_continuity_reports_only_successful_samples(self):
        job = "scheduling/multi-zone/service-continuity-check.yaml"
        with self.assertRaisesRegex(SystemExit, "sample 2: 503"):
            run_check(job, [response({}), response({}, 503)])
        with patch("time.monotonic_ns", side_effect=range(1001, 1301)):
            output, _ = run_check(job, [response({}, 204) for _ in range(300)])
        self.assertEqual(output.splitlines()[:-1], [f"healthy {n} {1000+n}" for n in range(1, 301)])

    def test_only_new_telemetry_counts(self):
        job = "monitoring/platform-observability/telemetry-check.yaml"

        def scrape(count):
            stream = io.BytesIO(f'otelcol_receiver_accepted_spans_total{{receiver="otlp"}} {count}\n'.encode())
            stream.status = 200
            return stream

        with self.assertRaisesRegex(SystemExit, "HTTP 200"):
            run_check(job, [response({}, 204)])

        with self.assertRaisesRegex(SystemExit, "no new"):
            run_check(job, [scrape(9) for _ in range(61)])
        with self.assertRaisesRegex(SystemExit, "reset"):
            run_check(job, [scrape(9), scrape(1)])
        output, _ = run_check(job, [scrape(9), scrape(10)])
        self.assertIn("accepted new telemetry", output)

    @patch("uuid.uuid4")
    def test_only_new_workflow_survives_replacement(self, identifier):
        identifier.return_value.hex = "fresh"
        job = "extensions/persistent-multiservice/workflow-check.yaml"
        task = {"id": "fresh", "result": "tluser-elbarud"}
        missing = urllib.error.HTTPError("", 404, "absent", {}, None)
        with self.assertRaisesRegex(SystemExit, "already exists"):
            run_check(job, [response(task)])
        with self.assertRaisesRegex(SystemExit, "creation"):
            run_check(job, [missing, response(task), response(task)])
        old = {"metadata": {"name": "worker", "uid": "old"}}
        new = {"metadata": {"uid": "new"}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}
        old["status"] = new["status"]
        with self.assertRaisesRegex(SystemExit, "stable Ready worker"):
            run_check(job, [missing, response(task, 201), response(task), response({"items": [old, new]})])
        def owned(uid, kind, name, owner):
            return {"metadata": {"uid": uid, "ownerReferences": [
                {"controller": True, "kind": kind, "name": name, "uid": owner}]}}

        for pod in (old, new):
            pod["metadata"].update(owned(pod["metadata"]["uid"], "ReplicaSet", "workers", "rs")["metadata"])
        replica = owned("rs", "Deployment", "worker", "deploy")
        deployment = owned("deploy", "Extension", "persistent-workflow", "app")
        foreign = owned("deploy", "Extension", "persistent-workflow", "other")

        def exercise(before, after):
            return run_check(job, [
                missing, response(task, 201), response(task), response({"items": [old]}),
                response(replica), response(before), response({}), response({"items": [old, new]}),
                response({"items": [new]}), response(replica), response(after), response(task),
            ])

        for before, after in [(foreign, deployment), (deployment, foreign)]:
            with self.assertRaisesRegex(SystemExit, "wrong worker Extension"):
                exercise(before, after)
        output, calls = exercise(deployment, deployment)
        self.assertIn("survived worker replacement", output)
        self.assertEqual(calls[-1].args[0].selector, "/tasks/fresh")
        eviction = json.loads(calls[6].args[0].data)
        self.assertEqual(eviction["deleteOptions"]["preconditions"], {"uid": "old"})
