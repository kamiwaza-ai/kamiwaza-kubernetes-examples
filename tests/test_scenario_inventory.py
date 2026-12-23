import html
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"(?<![!\\])\[[^]]+\]\(([^)#]+)\)")


# Reviewed retained identities. Record any retirement in VERIFICATION.md before changing these sets.
SCENARIOS = {
    "catalog/metadata-catalog",
    "extensions/http-webhook-connector",
    "extensions/isolated-tool-sandbox",
    "extensions/native-extension",
    "extensions/persistent-multiservice",
    "lifecycle/adoption",
    "lifecycle/adoption-rehearsal",
    "lifecycle/backup-restore",
    "lifecycle/configuration-changes",
    "lifecycle/deletion",
    "lifecycle/drift-repair",
    "lifecycle/operator-upgrade",
    "lifecycle/platform-upgrade",
    "lifecycle/retention-recovery",
    "models/declarative-serving",
    "models/hosted-provider",
    "models/local-serving",
    "models/offline-model-import",
    "monitoring/grafana-prometheus",
    "monitoring/platform-observability",
    "multi-tenancy/namespace-scopes",
    "multi-tenancy/shared-workrooms",
    "networking/external-access",
    "networking/outbound-access",
    "production/deployment-profiles",
    "production/image-inventory",
    "production/private-registry",
    "production/secure-deploy",
    "quickstart/first-chat",
    "quickstart/platform",
    "scheduling/api-autoscaling",
    "scheduling/multi-zone",
    "security/authentication",
    "security/certificate-lifecycle",
    "security/consent-banner",
    "security/external-edge",
    "security/ldap",
    "security/rebac",
    "security/tls-trust",
    "security/transport-adoption",
    "security/transport-egress",
    "security/transport-failure-modes",
    "security/transport-rotation",
    "security/transport-scopes",
    "troubleshooting/diagnostic-commands",
    "troubleshooting/failure-diagnosis",
    "troubleshooting/healthcheck-probe",
}
SUPPORTING = {
    "monitoring/grafana-prometheus/dashboards",
    "monitoring/grafana-prometheus/tomo",
    "security/ldap/keycloak-federation",
    "security/ldap/ldap-samples",
}


def visible(path):
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", path.read_text(), flags=re.S)
    return re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", "", text, flags=re.S | re.M)


def anchor(heading):
    return re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")


class ScenarioInventoryTest(unittest.TestCase):
    def test_every_guide_is_accounted_for_once(self):
        index = visible(ROOT / "README.md")
        report = visible(ROOT / "VERIFICATION.md")
        self.assertIn("VERIFICATION.md", LINK.findall(index))
        for source in ROOT.rglob("*.md"):
            if any(part.startswith(".") for part in source.relative_to(ROOT).parts):
                continue
            text = visible(source)
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if link.startswith(("https://", "http://", "mailto:")):
                    continue
                name, _, fragment = link.partition("#")
                path = (source.parent / name).resolve() if name else source
                self.assertTrue(path.is_relative_to(ROOT), link)
                if path.is_dir():
                    if not fragment:
                        continue
                    path /= "README.md"
                self.assertTrue(path.is_file(), link)
                if fragment:
                    target = visible(path)
                    headings = re.findall(r"^#+ (.+)$", target, re.M)
                    anchors = [anchor(re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", h)) for h in headings]
                    self.assertEqual(anchors.count(fragment), 1, link)
        self.assertIn(f"verification results for {len(SCENARIOS)} scenarios", index)
        self.assertIn(f"**{len(SCENARIOS)} scenarios and {len(SUPPORTING)} supporting guides.**", report)
        active_index = re.sub(r"(`+).*?\1", "code", index)
        index = index.split("## Scenario index\n")[1].split("## Scenario practices used here")[0]
        scenarios, supporting = report.split("## Platform and lifecycle\n")[1].split("## Supporting guides")
        guides = [
            path.relative_to(ROOT)
            for path in ROOT.glob("*/*/**/*.md")
            if not any(part.startswith(".") for part in path.relative_to(ROOT).parts)
        ]
        directories = [p.parent for p in guides if p.name == "README.md"]
        runbooks = [str(p) for p in guides if p.name != "README.md"]
        entries = self.entries(scenarios, require_limit=True)
        self.assertCountEqual(entries, SCENARIOS)
        self.assertCountEqual(self.entries(supporting, require_limit=False), SUPPORTING)
        index_paths = re.findall(r"^\|[^|]+\|\s*\[[^]]+\]\(([^)]+)\)", index, re.M)
        self.assertCountEqual(entries, [path.rstrip("/") for path in index_paths])
        self.assertCountEqual(entries, [str(p) for p in directories if len(p.parts) == 2])
        root_links = set(LINK.findall(active_index))
        for category in ROOT.glob("*/README.md"):
            name = category.parent.name
            if name.startswith("."):
                continue
            self.assertIn(f"{name}/README.md", root_links)
            # Code inside a link can be its label, but code containing a link is not clickable.
            links = re.sub(r"(`+).*?\1", "code", visible(category))
            destinations = {p.rstrip("/") for p in LINK.findall(links)}
            for path in directories:
                if len(path.parts) == 2 and path.parts[0] == name:
                    self.assertIn(path.name, destinations, str(category.relative_to(ROOT)))
        self.assertCountEqual(
            SUPPORTING,
            [str(p) for p in directories if len(p.parts) > 2],
        )
        self.assertCountEqual(runbooks, [p for p in LINK.findall(report) if p.endswith(".md")])

    def entries(self, section, require_limit):
        paths = []
        for block in re.split(r"^### ", section, flags=re.M)[1:]:
            heading, _, body = block.partition("\n")
            match = re.fullmatch(r"\[([^]]+)\]\(([^)]+)/\)", heading)
            self.assertIsNotNone(match, heading)
            title, path = match.groups()
            paths.append(path)
            guide = (ROOT / path / "README.md").read_text()
            target = "../" * len(Path(path).parts) + f"VERIFICATION.md#{anchor(title)}"
            # Only a standalone opening quote or the introductory verification paragraph counts.
            intro = guide.split("\n\n", 3)
            self.assertRegex(intro[0], r"^# [^\n]+$", path)
            quote = r"> \[[^\]\n]+\]\(" + re.escape(target) + r"\)"
            if not re.fullmatch(quote, intro[1]):
                self.assertNotRegex(intro[1], r"(?m)^(?:\s|`{3}|~{3}|<|\[|>)", path)
                paragraph = re.sub(r"(`+).*?\1", "", intro[2])
                self.assertRegex(paragraph, r"^\*\*Verification:\*\* [^<\n]*?(?<![!\\])\[[^\]\n]+\]\(" + re.escape(target) + r"\)[^<\n]*$", path)
            content = body.split("\n## ", 1)[0]
            evidence, _, limit = content.replace("**Scope:**", "**Still requires:**").partition("**Still requires:**")
            for text in (evidence, limit) if require_limit else (evidence,):
                text = re.sub(r"\*\*[^*\n]+:\*\*", "", text)
                text = re.sub(r"^\s*\[[^\]]+\]:.*$", "", text, flags=re.M)
                text = re.sub(r"\[([^]]*)\]\([^)]+\)", r"\1", text)
                text = html.unescape(re.sub(r"<[^>]*>", "", text))
                self.assertRegex(text, r"\w", path)
        return paths
