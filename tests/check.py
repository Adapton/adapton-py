"""Compare native Python runs with the selected upstream standard."""

import json
import sys
import tempfile
from pathlib import Path

from adapton.chunking import history_case, grid_case
from adapton.experiments import run_experiment


def main(repo, *names):
    root = Path(repo).resolve()
    sys.path.insert(0, str(root / "tools"))
    import compare

    compare.IMPLS = ("python",)
    seen = set()
    failed = False
    experiments = json.loads((root / "experiments.json").read_text())
    version = (root / "standard" / "VERSION").read_text().strip()
    if version in ("4", "6", "7", "8", "9"):
        required = {
            "typecheck": ("typecheck", None),
            "listtree-list": ("listtree", "list"),
            "listtree-tree": ("listtree", "tree"),
            "mergesort-list": ("listtree", "sort-list"),
            "mergesort-tree": ("listtree", "sort-tree"),
        }
        if version in ("6", "7", "8", "9"):
            required.update(
                {
                    "typecheck-rename-8": ("rename", None),
                    "typecheck-rename-17": ("rename", None),
                    "typecheck-scope": ("scope", None),
                }
            )
        actual = {e["name"]: (e["kind"], e.get("mode")) for e in experiments}
        if len(actual) != len(experiments) or not required.items() <= actual.items():
            sys.exit("Incomplete, duplicate or misconfigured experiments")

    for ex in experiments:
        name = ex["name"]
        if names and name not in names:
            continue
        seen.add(name)
        if ex["kind"] in ("rename", "scope"):
            import rename_ref

            outputs, history = history_case(ex, rename_ref.generate)
        else:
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
    if version in ("6", "7", "8", "9") and not names:
        import check_grid, grid

        cases = list(grid.standard_cases() if version in ("7", "8", "9") else grid.cases())
        fixtures = grid.standard_fixtures() if version in ("7", "8", "9") else json.loads((root / "standard" / "grid.json").read_text())
        count, demands = (167, 4831) if version in ("7", "8", "9") else (155, 4499)
        if len(fixtures) != count or sum(c[-1] for c in cases) != demands or set(fixtures) != {c[0] for c in cases}:
            raise ValueError("incomplete grid")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "python.json"
            for case in cases:
                program, expected = grid.compile_case(case)
                rows, history = grid_case(program)
                if rows != expected:
                    raise ValueError(f"{case[0]}: wrong output")
                path.write_text(json.dumps(history))
                if check_grid.fingerprint(path) != fixtures[case[0]]:
                    raise ValueError(f"{case[0]}: history mismatch")
        print(f"{count} bounded histories and {demands} demands agree.")
    return failed or not seen or bool(set(names) - seen)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
