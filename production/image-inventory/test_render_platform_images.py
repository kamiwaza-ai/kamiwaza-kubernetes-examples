import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("render-platform-images.py")
MODULE_SPEC = importlib.util.spec_from_file_location("render_platform_images", SCRIPT)
RENDERER = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(RENDERER)


class RenderPlatformImagesTest(unittest.TestCase):
    def setUp(self):
        self.metadata = {
            "schemaVersion": "platform.kamiwaza.ai/release-metadata-v3",
            "platformVersion": "1.3.0",
            "reviewedImages": [
                {
                    "capability": "durableData",
                    "role": "database",
                    "reference": "ghcr.io/example/images/database@sha256:" + "a" * 64,
                },
                {
                    "capability": "durableData",
                    "role": "coordination",
                    "reference": "ghcr.io/example/images/coordination@sha256:" + "b" * 64,
                },
                {
                    "capability": "metadataCatalog",
                    "role": "application",
                    "reference": "ghcr.io/example/images/catalog@sha256:" + "c" * 64,
                },
            ],
        }

    def test_renders_only_selected_release_pins(self):
        patch = RENDERER.render(self.metadata, ["durableData"])
        self.assertEqual(patch["spec"]["version"], "1.3.0")
        self.assertEqual(
            [(pin["capability"], pin["role"]) for pin in patch["spec"]["images"]["pinned"]],
            [("durableData", "database"), ("durableData", "coordination")],
        )

    def test_refuses_unreviewable_inventory(self):
        tagged = json.loads(json.dumps(self.metadata))
        tagged["reviewedImages"][0]["reference"] = "ghcr.io/example/database:latest"
        placeholder = json.loads(json.dumps(self.metadata))
        placeholder["reviewedImages"][0]["reference"] = (
            "ghcr.io/example/images/database@sha256:" + "0" * 64
        )
        duplicate = json.loads(json.dumps(self.metadata))
        duplicate["reviewedImages"].append(dict(duplicate["reviewedImages"][0]))
        malformed = json.loads(json.dumps(self.metadata))
        malformed["reviewedImages"].append("not-an-image")
        cases = [
            ("unknown capability", self.metadata, ["missing"]),
            ("operator infrastructure", self.metadata, ["platformTransport"]),
            ("mutable tag", tagged, ["durableData"]),
            ("placeholder digest", placeholder, ["durableData"]),
            ("duplicate role", duplicate, ["durableData"]),
            ("malformed image", malformed, ["durableData"]),
        ]
        for name, metadata, selection in cases:
            with self.subTest(name=name), self.assertRaises(ValueError):
                RENDERER.render(metadata, selection)

    def test_cli_rejects_malformed_capability_even_on_unselected_images(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            for malformed in ([], "", "  ", None):
                with self.subTest(capability=malformed):
                    self.metadata["reviewedImages"][1]["capability"] = malformed
                    path.write_text(json.dumps(self.metadata), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, str(SCRIPT), str(path), "--capability", "durableData"],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr.strip(), "error: reviewedImages[1].capability must be a nonempty string")

    def test_cli_rejects_blank_version_and_role(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            for field in ("platformVersion", "role"):
                data = json.loads(json.dumps(self.metadata))
                target = data if field == "platformVersion" else data["reviewedImages"][0]
                target[field] = "  "
                path.write_text(json.dumps(data), encoding="utf-8")
                result = subprocess.run([sys.executable, str(SCRIPT), str(path), "--capability", "durableData"],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn(field, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_cli_output_matches_platform_values_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata_path = Path(directory) / "compatibility.json"
            metadata_path.write_text(json.dumps(self.metadata), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(metadata_path), "--capability", "durableData"],
                check=True,
                capture_output=True,
                text=True,
            )
        values = json.loads(result.stdout)
        self.assertEqual(sorted(values), ["spec"])
        self.assertEqual(sorted(values["spec"]), ["images", "version"])
        for pin in values["spec"]["images"]["pinned"]:
            # The KamiwazaPlatform CRD names the digest reference `ref`.
            self.assertEqual(sorted(pin), ["capability", "ref", "role"])

    def test_refuses_other_schema_version(self):
        stale = json.loads(json.dumps(self.metadata))
        stale["schemaVersion"] = "platform.kamiwaza.io/release-metadata-v3"
        with self.assertRaises(ValueError):
            RENDERER.render(stale, ["durableData"])


if __name__ == "__main__":
    unittest.main()
