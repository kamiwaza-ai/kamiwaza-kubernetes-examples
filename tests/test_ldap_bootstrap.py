import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml


JOB = Path(__file__).resolve().parents[1] / "security/ldap/jobs/ldap-bootstrap-job.yaml"


class BootstrapTest(unittest.TestCase):
    def test_only_insufficient_access_proves_write_denial(self):
        pod = yaml.safe_load(JOB.read_text())["spec"]["template"]["spec"]
        script = pod["containers"][0]["command"][-1]
        # Exercise the embedded shell without a directory or mounted credentials.
        with tempfile.TemporaryDirectory() as scratch:
            script = script.replace("/tmp/", scratch + "/")
            commands = """
                cat() { if [ $# = 0 ]; then /bin/cat; fi; }
                ldapsearch() { printf '%s\\n' "$ENTRIES"; }
                ldapadd() { return 0; }
                ldappasswd() { return 0; }
                ldapmodify() { return "$WRITE_RESULT"; }
            """
            users = "uid: alice\nuid: bob\nuid: carol"
            cases = [(users, code, code == 50) for code in (0, 49, 50, 81, 255)]
            cases.extend([("", 50, False), (users + "\nuserPassword:: hidden", 50, False)])
            for entries, result, passed in cases:
                with self.subTest(entries=entries, result=result):
                    run = subprocess.run(
                        ["sh", "-c", commands + script],
                        env={"ENTRIES": entries, "WRITE_RESULT": str(result), "PATH": "/usr/bin:/bin"},
                        capture_output=True,
                        timeout=5,
                    )
                    self.assertNotIn(b"hidden", run.stdout + run.stderr)
                    self.assertEqual(run.returncode, 0 if passed else 1)
