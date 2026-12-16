# adapton-py

Pure Python, demand-driven incremental computation. Requires Python 3.10+
and has no runtime dependencies. Install this checkout with
`python -m pip install .`. The [reuse notebook](examples/reuse.ipynb)
shows which computations run again across three different edits.

```python
from adapton import Engine

g = Engine(history=True)
source = g.cell("source", 20)

def twice(c):
    return 2 * g.get(c)

result = g.thunk("double", twice, source)
assert g.force(result) == 40
g.put(source, 21)
assert g.force(result) == 42
print(g.counts())
```

Each engine owns a graph. Give cells and thunks distinct names. Scope
allocations with `with g.within("phase"):`. Use immutable values, stable
functions and explicit arguments. Equal function and argument pairs under
the same name reuse the earlier body. Values must support scalar Python
equality. Avoid in-place mutation and changing hidden captures.
Reserve parentheses for scoped names.

A `get_at(cell, projection, label)` records a dependency on the projected
value. Use pure projections that work for every subsequent value. A
dirty thunk first checks the observations in its trace. An unchanged
child result can spare its parent a re-evaluation. `peek` bypasses tracking.
Use synchronous, single-threaded computations and keep handles within
their originating graph.

History is optional. `g.history()` returns a detached JSON-compatible
snapshot. `g.counts()` reports puts, gets, forces, misses, re-evaluations
and reuses. `with g.timed("observe"):` records those deltas in a history
span. This research implementation uses Python recursion and retains
the graph for the engine lifetime. It has no graph garbage collector.

## Consensus v4

```sh
git clone https://github.com/Adapton/adapton-consensus.git ../consensus
git -C ../consensus checkout db1d6eec3a7b597cdb40956d34e5b89cebe279af
python -m pip install .
python -I -m unittest discover -s tests
python -I tests/check.py ../consensus
```

Version 4 checks five experiments, the small type-checking example and
both list-tree edit paths with and without sorting. The original linear-scan
merge sort remains available for v3. The driver passes
the resulting histories and outputs to the upstream checker. Only the
implementation name list changes in memory. The experiments receive the
input specification alone. CI follows `consensus-ref` and checks all five
experiments at the pinned v4 revision above when main is still v3.

The experiment algorithms are adapted to Python from
[adapton-ml](https://github.com/Adapton/adapton-ml) and the
[shared drivers](https://github.com/Adapton/adapton-consensus).
Apache-2.0, see LICENSE.
