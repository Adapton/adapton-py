# Follow a type error through three edits

Run this small example from the repository root. It uses the same checker as the standard’s `typecheck` experiment with the first three edits. Eight pairs give sixteen definitions. Each `b` uses its corresponding `a` and the preceding `b`, starting with zero.

```sh
python3 - <<'PYTHON'
import json
from adapton.experiments import run_experiment
rows, history = run_experiment({"name":"typecheck","kind":"typecheck","shape":"small","n":8,"k":0,"edits":[[0,"same"],[0,"new"],[0,"orig"]]})
for row in rows:
    print("OUT", row)
with open("history.json", "w") as out:
    json.dump(history, out)
PYTHON
```

Read the first two entries of each answer. The checker encodes each definition as `100 × type code + error count`. Int has code 0 and Float has code 1.

| Demand | Definition of `a0` | `a0`, `b0` | What changed |
|---|---|---|---|
| Initial | `0` | `0, 0` | Both are integers. |
| Same type | `0 + 1000` | `0, 0` | The expression changed, but its type stayed Int. |
| New type | `1.5` | `100, 1` | Integer addition flags the Float operand. Its result is still Int. |
| Restore | `0` | `0, 0` | The error disappears. |

The driver writes the graph history to `history.json`.

## Read the implementation

Start at `run_experiment`, which creates one history-enabled engine. Inside `typecheck`, follow a copied `Branch` from the root to the bucket containing the binding.

- [Type checker and hash trie](adapton/experiments.py)
- [Driver](tests/check.py)
- [List trees and merge sort](adapton/experiments.py)
- [Chunking and trie grid](adapton/chunking.py)
- [Agreement runner](tests/check.py)

The [shared manifest](https://github.com/Adapton/adapton-consensus/blob/6100b0d81a0299af1ea570226327404397ffd49e/experiments.json) also covers two rename workloads and scope changes. The [trie grid](https://github.com/Adapton/adapton-consensus/blob/6100b0d81a0299af1ea570226327404397ffd49e/standard/general-chunking.md) varies the chunk boundaries and the branching layout. [Watch type checking after an edit](https://adapton.github.io/adapton-reports/026/#movie).
