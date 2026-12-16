"""Compare native Python runs with the selected upstream standard."""

import json
import sys
import tempfile
from pathlib import Path

from adapton.experiments import run_experiment


def main(repo, *names):
    root = Path(repo).resolve()
    sys.path.insert(0, str(root / "tools"))
    import compare

    compare.IMPLS = ("python",)
    seen = set()
    failed = False
    experiments = json.loads((root / "experiments.json").read_text())
    if (root / "standard" / "VERSION").read_text().strip() == "4":
        required = {
            "typecheck": ("typecheck", None),
            "listtree-list": ("listtree", "list"),
            "listtree-tree": ("listtree", "tree"),
            "mergesort-list": ("listtree", "sort-list"),
            "mergesort-tree": ("listtree", "sort-tree"),
        }
        actual = {e["name"]: (e["kind"], e.get("mode")) for e in experiments}
        if len(actual) != len(experiments) or not required.items() <= actual.items():
            sys.exit("Incomplete, duplicate or misconfigured v4 experiments")

    for ex in experiments:
        name = ex["name"]
        if names and name not in names:
            continue
        seen.add(name)
        outputs, history = run_experiment(ex)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "python.json").write_text(json.dumps(history))
            (d / "python.out").write_text(
                "".join("OUT " + json.dumps(row) + "\n" for row in outputs)
            )
            ok, report, summary = compare.against_standard(
                ex, tmp, str(root / "standard")
            )
            print(report, flush=True)
            failed |= not ok or summary.get("python") != "agrees"
    return failed or not seen or bool(set(names) - seen)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
