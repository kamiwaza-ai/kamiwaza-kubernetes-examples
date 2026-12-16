import io
import json
import os
import unittest
import urllib.request
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml


JOB = Path(__file__).resolve().parents[1] / "extensions/http-webhook-connector/webhook-check.yaml"
SCRIPT = yaml.safe_load(JOB.read_text())["spec"]["template"]["spec"]["containers"][0]["args"][0]


class WebhookCheckTest(unittest.TestCase):
    def test_unstarted_check_expires_before_client_timeout(self):
        spec = yaml.safe_load(JOB.read_text())["spec"]
        self.assertTrue(0 < spec["activeDeadlineSeconds"] < 300)
        self.assertGreater(spec["ttlSecondsAfterFinished"], 0)

    def test_concurrent_receiver_replays_are_atomic(self):
        for filename in ("receiver.yaml", "receiver-unavailable.yaml"):
            docs = yaml.safe_load_all((JOB.parent / filename).read_text())
            deployment = next(item for item in docs if item["kind"] == "Deployment")
            code = deployment["spec"]["template"]["spec"]["containers"][0]["args"][0]
            with tempfile.TemporaryDirectory() as tmp, patch("http.server.ThreadingHTTPServer"):
                scope = {}
                exec(code.replace("/data/", tmp + "/"), scope)
                handler = scope["Handler"]
                ready = Barrier(2, timeout=5)

                def submit(_):
                    statuses = []
                    request = SimpleNamespace(headers={"Idempotency-Key": "retry"}, rfile=io.BytesIO(),
                                              send_response=statuses.append, end_headers=lambda: None)
                    ready.wait()
                    handler.do_POST(request)
                    return statuses[0]

                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertCountEqual(pool.map(submit, range(2)), [200, 201])
                output = io.BytesIO()
                handler.do_GET(SimpleNamespace(path="/retry", wfile=output, send_response=lambda code: None,
                                               end_headers=lambda: None))
                self.assertEqual(json.loads(output.getvalue()), dict(idempotencyKey="retry", accepted=1, total=1))

    def run_phase(self, phase, counts, statuses, key="new-event", receiver_status=200):
        env = dict(PLATFORM_DOMAIN="example.invalid", EDGE_ADDRESS="edge.invalid",
                   EVENT_KEY=key, CHECK_PHASE=phase)
        results = [io.BytesIO(json.dumps({"idempotencyKey": "new-event", "accepted": n, "total": n}).encode())
                   for n in counts]
        for result in results:
            result.status = receiver_status
        def receive(client, url, timeout):
            self.assertEqual(url, "http://webhook-receiver:8080/results/" + key)
            self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler) for h in client.handlers))
            redirect = next(h for h in client.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
            self.assertIsNone(redirect.redirect_request(urllib.request.Request(url), None, 302, "Found", {}, "http://other.invalid/"))
            return next(responses_iter)
        responses_iter = iter(results)
        with (
            patch.dict(os.environ, env | dict(http_proxy="http://proxy.invalid", HTTP_PROXY="http://proxy.invalid")),
            patch.object(Path, "read_bytes", return_value=b"test"),
            patch.object(Path, "read_text", return_value="test"),
            patch("ssl.create_default_context"),
            patch("time.sleep"),
            patch.object(urllib.request.OpenerDirector, "open", receive),
            patch("http.client.HTTPSConnection") as edge,
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            responses = edge.return_value.getresponse
            responses.side_effect = [SimpleNamespace(status=n) for n in statuses]
            exec(SCRIPT, {})
            self.assertEqual(responses.call_count, len(statuses))
            self.assertTrue(all(result.closed for result in results))

    def test_receiver_refuses_redirect_and_partial_response(self):
        for status in (302, 206):
            with self.subTest(status=status), self.assertRaisesRegex(SystemExit, "receiver status"):
                self.run_phase("after", [1], [], receiver_status=status)

    def test_recovery_requires_valid_shared_key_and_expected_responses(self):
        for key in ("", "bad/key", "a" * 65):
            with self.subTest(key=key), self.assertRaisesRegex(SystemExit, "key"):
                self.run_phase("submit", [], [], key)
        for statuses in ([202], [401, 202], [401, 401, 500], [403, 401, 202, 500]):
            with self.subTest(statuses=statuses), self.assertRaisesRegex(SystemExit, "Expected"):
                self.run_phase("submit", [], statuses)
        with self.assertRaisesRegex(SystemExit, "one receiver record"):
            self.run_phase("after", [0] * 20, [])

    def test_preexisting_record_cannot_pass_as_delivery(self):
        with self.assertRaisesRegex(SystemExit, "already recorded"):
            self.run_phase("normal", [1], [])
        self.run_phase("normal", [0, 1], [401, 401, 202, 202])

    def test_submit_does_not_contact_receiver_and_after_does_not_resubmit(self):
        self.run_phase("before", [0], [])
        self.run_phase("submit", [], [403, 401, 202, 202])
        self.run_phase("after", [1], [])
        with self.assertRaisesRegex(SystemExit, "one receiver record"):
            self.run_phase("after", [2], [])
