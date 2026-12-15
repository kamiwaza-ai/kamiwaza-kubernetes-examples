import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^]]+\]\(([^)#]+)\)")


def visible(path):
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", path.read_text(), flags=re.S)
    return re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.S | re.M)


def column_links(text, column):
    for line in text.splitlines():
        if line.startswith("|"):
            for target in LINK.findall(line.split("|")[column]):
                yield target.rstrip("/")


class ScenarioInventoryTest(unittest.TestCase):
    def test_every_guide_is_accounted_for_once(self):
        index = visible(ROOT / "README.md")
        report = visible(ROOT / "VERIFICATION.md")
        self.assertIn("VERIFICATION.md", LINK.findall(index))
        for source, text in (("README.md", index), ("VERIFICATION.md", report)):
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if link.startswith(("https://", "http://", "mailto:")):
                    continue
                name, _, fragment = link.partition("#")
                path = ROOT / (name or source)
                if path.is_dir():
                    path /= "README.md"
                self.assertTrue(path.is_file(), link)
                if fragment:
                    target = visible(path)
                    anchors = set(re.findall(r'<a id="([^"]+)">', target))
                    for heading in re.findall(r"^#+ (.+)$", target, re.M):
                        anchors.add(re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-"))
                    self.assertIn(fragment, anchors, link)
        index = index.split("## Scenario index\n")[1].split("## Scenario practices used here")[0]
        scenarios, supporting = report.split("## Platform and lifecycle\n")[1].split("## Supporting guides")
        guides = [
            path.relative_to(ROOT)
            for path in ROOT.glob("*/*/**/*.md")
            if not any(part.startswith(".") for part in path.relative_to(ROOT).parts)
        ]
        directories = [p.parent for p in guides if p.name == "README.md"]
        runbooks = [str(p) for p in guides if p.name != "README.md"]
        for section, width in ((scenarios, 3), (supporting, 2)):
            for line in section.splitlines():
                if line.startswith("|"):
                    cells = line.strip("|").split("|")
                    self.assertEqual(len(cells), width, line)
                    self.assertTrue(all(cell.strip() for cell in cells), line)
        rows = list(column_links(scenarios, 1))
        self.assertCountEqual(rows, column_links(index, 2))
        self.assertCountEqual(rows, [str(p) for p in directories if len(p.parts) == 2])
        self.assertCountEqual(
            column_links(supporting, 1), [str(p) for p in directories if len(p.parts) > 2]
        )
        self.assertCountEqual(runbooks, [p for p in LINK.findall(report) if p.endswith(".md")])
