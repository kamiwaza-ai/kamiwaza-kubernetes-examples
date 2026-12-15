import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^]]+\]\(([^)#]+)\)")


def column_links(text, column):
    for line in text.splitlines():
        if line.startswith("|"):
            for target in LINK.findall(line.split("|")[column]):
                yield target.rstrip("/")


class ScenarioInventoryTest(unittest.TestCase):
    def test_every_guide_is_accounted_for_once(self):
        index = (ROOT / "README.md").read_text()
        report = (ROOT / "VERIFICATION.md").read_text()
        anchors = set(re.findall(r'<a id="([^"]+)">', report))
        self.assertIn("VERIFICATION.md", LINK.findall(index))
        for fragment in re.findall(r"\]\(VERIFICATION\.md#([^)]+)\)", index):
            self.assertIn(fragment, anchors)
        scenarios, supporting = report.split("## Supporting guides")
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
