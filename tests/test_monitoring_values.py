import json
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
LOKI_VALUES = ROOT / "monitoring" / "grafana-prometheus" / "loki-values.yaml"
PROMETHEUS_VALUES = (
    ROOT
    / "monitoring"
    / "grafana-prometheus"
    / "kube-prometheus-stack-values.yaml"
)


class DashboardTest(unittest.TestCase):
    def test_grafana_v2_preserves_transform_ids(self):
        for path in (PROMETHEUS_VALUES.parent / "dashboards").glob("*.json"):
            panels = json.loads(path.read_text())["spec"]["elements"]
            for name, panel in panels.items():
                data = panel["spec"].get("data", {})
                for transform in data.get("spec", {}).get("transformations", []):
                    with self.subTest(dashboard=path.name, panel=name):
                        self.assertEqual(transform["kind"], "Transformation")
                        self.assertTrue(transform["group"].strip())
                        self.assertNotIn("id", transform["spec"])


class KubePrometheusValuesTest(unittest.TestCase):
    def test_does_not_require_runtime_dashboard_downloads(self):
        values = yaml.safe_load(PROMETHEUS_VALUES.read_text())

        self.assertFalse(values["grafana"].get("dashboards"))

    def test_exporter_never_reads_credential_bearing_extensions(self):
        state_metrics = yaml.safe_load(PROMETHEUS_VALUES.read_text())[
            "kube-state-metrics"
        ]
        listed = {
            resource
            for rule in state_metrics["rbac"]["extraRules"]
            for resource in rule["resources"]
        }
        exported = {
            resource["groupVersionKind"]["kind"]
            for resource in state_metrics["customResourceState"]["config"]["spec"][
                "resources"
            ]
        }

        self.assertNotIn("kamiwazaextensions", listed)
        self.assertNotIn("KamiwazaExtension", exported)




class LokiValuesTest(unittest.TestCase):
    def test_disables_canary_at_chart_contract_path(self):
        values = yaml.safe_load(LOKI_VALUES.read_text())

        self.assertIs(values["lokiCanary"]["enabled"], False)


if __name__ == "__main__":
    unittest.main()
