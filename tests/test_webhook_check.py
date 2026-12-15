import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml


JOB = Path(__file__).resolve().parents[1] / "extensions/http-webhook-connector/webhook-check.yaml"
SCRIPT = yaml.safe_load(JOB.read_text())["spec"]["template"]["spec"]["containers"][0]["args"][0]


class WebhookCheckTest(unittest.TestCase):
    def run_phase(self, phase, counts, statuses, key="new-event"):
        env = dict(PLATFORM_DOMAIN="example.invalid", EDGE_ADDRESS="edge.invalid",
                   EVENT_KEY=key, CHECK_PHASE=phase)
        results = [io.BytesIO(json.dumps({"idempotencyKey": "new-event", "accepted": n, "total": n}).encode())
                   for n in counts]
        with (
            patch.dict(os.environ, env),
            patch.object(Path, "read_bytes", return_value=b"test"),
            patch.object(Path, "read_text", return_value="test"),
            patch("ssl.create_default_context"),
            patch("time.sleep"),
            patch("urllib.request.urlopen", side_effect=results),
            patch("http.client.HTTPSConnection") as edge,
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            responses = edge.return_value.getresponse
            responses.side_effect = [SimpleNamespace(status=n) for n in statuses]
            exec(SCRIPT, {})
            self.assertEqual(responses.call_count, len(statuses))
            self.assertTrue(all(result.closed for result in results))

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
