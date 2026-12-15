import io
import json
import os
import unittest
import urllib.error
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
        patch.dict(os.environ, KUBERNETES_SERVICE_HOST="api.invalid", KUBERNETES_SERVICE_PORT_HTTPS="443"),
        patch("time.sleep"), patch("ssl.create_default_context"),
        patch("builtins.open", mock_open(read_data="test")),
        patch("urllib.request.urlopen", side_effect=replies) as fetch,
        patch("sys.stdout", new_callable=io.StringIO) as output,
    ):
        exec(script, {})
        return output.getvalue(), fetch.call_args_list


class JobTest(unittest.TestCase):
    def test_secure_platform_and_unpinned_image(self):
        platform = yaml.safe_load((SECURE / "platform.yaml").read_text())
        platform["metadata"].update(generation=2, uid="platform-one")
        platform["status"] = {"conditions": [dict(type="Ready", status="True", observedGeneration=2, reason="Ready")]}
        job = SECURE / "policy-check.yaml"
        output, _ = run_check(job, [response(platform)])
        self.assertEqual(json.loads(output), {"platformUID": "platform-one", "observedGeneration": 2, "readyReason": "Ready"})
        platform["spec"]["images"]["pinned"][0]["ref"] = "example.invalid/image@sha256:abc"
        with self.assertRaisesRegex(SystemExit, "digest-pinned"):
            run_check(job, [response(platform)])

    def test_continuity_reports_only_successful_samples(self):
        job = "scheduling/multi-zone/service-continuity-check.yaml"
        with self.assertRaisesRegex(SystemExit, "sample 2: 503"):
            run_check(job, [response({}), response({}, 503)])
        output, _ = run_check(job, [response({}, 204) for _ in range(300)])
        self.assertEqual(output.splitlines()[:-1], [f"healthy {n}" for n in range(1, 301)])

    def test_only_new_telemetry_counts(self):
        job = "monitoring/platform-observability/telemetry-check.yaml"

        def scrape(count):
            return io.BytesIO(f'otelcol_receiver_accepted_spans_total{{receiver="otlp"}} {count}\n'.encode())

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
        output, calls = run_check(job, [
            missing, response(task, 201), response(task), response({"items": [old]}),
            response({}), response({"items": [old, new]}), response({"items": [new]}), response(task),
        ])
        self.assertIn("survived worker replacement", output)
        self.assertEqual(calls[-1].args[0].selector, "/tasks/fresh")
        eviction = json.loads(calls[4].args[0].data)
        self.assertEqual(eviction["deleteOptions"]["preconditions"], {"uid": "old"})
