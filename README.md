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

## Install v0.1.0

This release targets [Adapton consensus v4](https://github.com/Adapton/adapton-consensus/tree/v4).

Install directly from the tagged source with Git and pip.

```sh
python -m pip install 'adapton-py @ git+https://github.com/Adapton/adapton-py.git@v0.1.0'
```

## Crossover plots

For 32,768 values and 16 edits, the DCG ran 2.95× as fast as repeated sorting for **full output**
(46.75 vs 138.08 ms). Requesting just the first 256 took 29.98 ms.

Each point includes the initial demand and all subsequent edits and demands.
The dashed orange line sorts the whole input from scratch each time.
Solid blue lines use the demanded computation graph (DCG). Lines connect
measured medians. The vertical scale varies by panel.

| 4,096 values | 8,192 values |
|---|---|
| ![4,096 values](bench/4096.svg) | ![8,192 values](bench/8192.svg) |
| **16,384 values** | **32,768 values** |
| ![16,384 values](bench/16384.svg) | ![32,768 values](bench/32768.svg) |

The first three result columns give the earliest **measured edit count**
at which the median DCG time beats a full sort and stays ahead at every
later sample. Zero includes the initial build. A dash means no sustained
crossover through edit 16. The last four columns are total milliseconds at edit 16.

| Values | First 256 | First 10% | All | Sort ms | 256 ms | 10% ms | All ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,096 | 1 | 2 | 1 | 11.58 | 3.88 | 7.40 | 5.28 |
| 8,192 | 2 | 2 | 1 | 25.11 | 6.47 | 9.33 | 9.53 |
| 16,384 | 1 | 2 | 1 | 62.04 | 14.33 | 20.26 | 24.15 |
| 32,768 | 2 | 2 | 2 | 138.08 | 29.98 | 44.20 | 46.75 |

This [benchmark](bench/) uses a balanced merge tree with 256-value leaves.
It follows the [Rust crossover plots](https://github.com/Adapton/adapton-rs#crossover-plots)
in presentation. The fixed blocks and point replacements differ from report 94
and the v4 consensus experiments. Prefix comparisons combine reduced demand
and reuse. Only the full-output comparison asks both strategies for the same result.

<details>
<summary>Method, raw timings and reproduction</summary>

Each leaf sorts its block. Each internal thunk merges up to the requested
prefix length. Each edit replaces one block with a copy whose first value is
a new minimum. This changes every requested prefix. The baseline uses
sorted. Both start with prepared blocks and edits.
Timing includes applying edits and retaining each output, excludes input
generation and verification, and uses history off. Every prefix was checked
element for element against the corresponding fresh sort after timing.

For each size, [the runner](bench/run.py) discards one warm-up round and measures
five seeds (11–15), rotating strategy order and shuffling checkpoints.
Each checkpoint starts a fresh graph. Input values follow the Park–Miller
recurrence (multiplier 48271). Edit i, starting at zero, writes −i−1 to
block (11 + 37i) modulo the block count. The 10% demand rounds down.
[Raw nanoseconds](bench/samples.csv) include runtime and GC noise.
When both sorted child runs fit within the demand, the benchmark uses
`sorted(a + b)` to merge them with Python's adaptive sort. Otherwise it takes
only the requested prefix from `heapq.merge`. The from-scratch baseline
still sorts the entire input at each step.

Measured on a shared Linux Xeon Platinum 8573C host with CPython 3.12.16.
Use these results for comparisons within this port. Near ties can change
across runs. From the repository root, with Python 3.12 available, run

```sh
PYTHONPATH=. python3 bench/run.py python3 bench/main.py
python3 bench/plot.py
```

The plot script regenerates the SVGs and prints the replacement table rows.
</details>

## Consensus v4

```sh
git clone https://github.com/Adapton/adapton-consensus.git ../consensus
git -C ../consensus checkout 13f25038fbc65cb9e0bd8f425cfeee2b8fafd87b
python -m pip install .
python -I -m unittest discover -s tests
python -I tests/check.py ../consensus
```

Version 4 checks five experiments, the small type-checking example and
both list-tree edit paths with and without sorting. The original linear-scan
merge sort remains available for v3. The driver passes
the resulting histories and outputs to the upstream checker. Only the
implementation name list changes in memory. The experiments receive the
input specification alone. CI follows `consensus-ref` and requires v4
with all five experiment names and modes.

The experiment algorithms are adapted to Python from
[adapton-ml](https://github.com/Adapton/adapton-ml) and the
[shared drivers](https://github.com/Adapton/adapton-consensus).
Apache-2.0, see LICENSE.
