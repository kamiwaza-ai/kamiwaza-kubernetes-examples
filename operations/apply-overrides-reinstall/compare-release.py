"""Write private ordinary-resource and hook diffs for a Helm upgrade preview."""

import difflib
import os
import sys
from pathlib import Path

def compare(directory):
    # Helm emits hooks after ordinary manifests. Never infer that boundary from YAML text.
    ordinary = (directory / "ordinary.yaml").read_text()
    combined = (directory / "next.yaml").read_text()
    if not ordinary.strip() or not combined.startswith(ordinary):
        raise ValueError("Inconsistent Helm renders")
    for name, candidate in (("live", ordinary), ("hooks", combined[len(ordinary):])):
        current = (directory / (name + ".yaml")).read_text()
        if name == "live" and not current.strip():
            raise ValueError("Empty manifest")
        target = directory / (name + ".diff")
        diff = difflib.unified_diff(current.splitlines(True), candidate.splitlines(True), name, "candidate")
        with target.open("w") as output:
            output.writelines(diff)
        print(target)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        compare(Path(sys.argv[1]))
    except (OSError, ValueError):
        sys.exit("Comparison failed. Inspect the private input files.")
