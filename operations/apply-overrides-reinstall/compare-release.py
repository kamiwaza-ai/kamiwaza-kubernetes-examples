"""Write private ordinary-resource and hook diffs for a Helm upgrade preview."""

import difflib
import os
import sys
from pathlib import Path

import yaml


def documents(path):
    with path.open() as stream:
        return [item for item in yaml.safe_load_all(stream) if item is not None]


def compare(directory):
    ordinary, hooks = [], []
    for item in documents(directory / "next.yaml"):
        annotations = item["metadata"].get("annotations") or {}
        (hooks if "helm.sh/hook" in annotations else ordinary).append(item)
    for name, candidate in (("live", ordinary), ("hooks", hooks)):
        current = documents(directory / (name + ".yaml"))
        if name == "live" and (not current or not candidate):
            raise ValueError("Empty manifest")
        target = directory / (name + ".diff")
        diff = difflib.unified_diff(yaml.safe_dump_all(current).splitlines(True),
                                    yaml.safe_dump_all(candidate).splitlines(True), name, "candidate")
        with target.open("w") as output:
            output.writelines(diff)
        print(target)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        compare(Path(sys.argv[1]))
    except (OSError, yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
        sys.exit("Comparison failed. Inspect the private input files.")
