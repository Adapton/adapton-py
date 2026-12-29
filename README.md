# adapton-py

[Run the type checker and explore the experiment drivers](EXAMPLES.md)

Pure Python, demand-driven incremental computation. Requires Python 3.10+
and has no runtime dependencies. Install this checkout with
`python -m pip install .`. The [reuse notebook](https://github.com/Adapton/adapton-py/blob/v0.2.0/examples/reuse.ipynb)
shows which computations run again across three different edits.

Version 0.2.0 supports [Adapton consensus v9](https://github.com/Adapton/adapton-consensus/tree/v9), including Standing Demand.

```sh
python -m pip install adapton-py==0.2.0
```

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

## Install from source

Install directly from the source with Git and pip.

```sh
python -m pip install 'adapton-py @ git+https://github.com/Adapton/adapton-py.git'
```

## Crossover plots

For 32,768 values and 16 edits, the DCG produced **full output** in
39.20 ms versus 139.19 ms for repeated sorting (3.55× speedup).
Requesting just the first 256 took 21.13 ms.
[Report 013](https://adapton.github.io/adapton-reports/013/#cumulative)
compares the original and revised merge strategies in a separate run.

Each point includes the initial demand and all subsequent edits and demands.
The dashed orange line sorts the whole input from scratch each time.
Solid blue lines use the demanded computation graph (DCG). Lines connect
measured medians. The vertical scale varies by panel.

| 4,096 values | 8,192 values |
|---|---|
| ![4,096 values](https://raw.githubusercontent.com/Adapton/adapton-py/v0.2.0/bench/4096.svg) | ![8,192 values](https://raw.githubusercontent.com/Adapton/adapton-py/v0.2.0/bench/8192.svg) |
| **16,384 values** | **32,768 values** |
| ![16,384 values](https://raw.githubusercontent.com/Adapton/adapton-py/v0.2.0/bench/16384.svg) | ![32,768 values](https://raw.githubusercontent.com/Adapton/adapton-py/v0.2.0/bench/32768.svg) |

The first three result columns give the earliest **measured edit count**
at which the median DCG time beats a full sort and stays ahead at every
later sample. Zero includes the initial build. A dash means no sustained
crossover through edit 16. The last four columns are total milliseconds at edit 16.

| Values | First 256 | First 10% | All | Sort ms | 256 ms | 10% ms | All ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,096 | 1 | 1 | 1 | 12.94 | 2.72 | 3.03 | 5.61 |
| 8,192 | 2 | 2 | 1 | 35.04 | 5.78 | 9.20 | 12.75 |
| 16,384 | 1 | 1 | 1 | 69.68 | 16.32 | 9.37 | 26.24 |
| 32,768 | 1 | 1 | 1 | 139.19 | 21.13 | 23.81 | 39.20 |

This [benchmark](https://github.com/Adapton/adapton-py/tree/v0.2.0/bench/) uses a balanced merge tree with 256-value leaves.
It follows the [Rust crossover plots](https://github.com/Adapton/adapton-rs#crossover-plots)
in presentation. The fixed blocks and point replacements differ from report 94
and the shared consensus experiments. Prefix comparisons combine reduced demand
and reuse. Only the full-output comparison asks both strategies for the same result.

<details>
<summary>Method, raw timings and reproduction</summary>

Each leaf sorts its block. Each internal thunk concatenates its two sorted
children into a new list, calls `list.sort()` to merge the runs in native
code, then trims the result to the requested length. Even a short prefix
requires merging both child lists.
Each edit replaces one block with a copy whose first value is
a new minimum. This changes every requested prefix. The baseline uses
`sorted`. Both start with prepared blocks and edits.
Timing includes applying edits and retaining each output, excludes input
generation and verification, and uses history off. Every prefix was checked
element for element against the corresponding fresh sort after timing.

For each size, [the runner](https://github.com/Adapton/adapton-py/blob/v0.2.0/bench/run.py) discards one warm-up round and measures
five seeds (11–15), rotating strategy order and shuffling checkpoints.
Each checkpoint starts a fresh graph. Input values follow the Park–Miller
recurrence (multiplier 48271). Edit i, starting at zero, writes −i−1 to
block (11 + 37i) modulo the block count. The 10% demand rounds down.
[Raw nanoseconds](https://github.com/Adapton/adapton-py/blob/v0.2.0/bench/samples.csv) include runtime and GC noise.

Measured on a shared Linux Xeon Platinum 8573C host with CPython 3.12.16.
Use these results for comparisons within this port. Near ties can change
across runs. From the repository root, with Python 3.12 available, run

```sh
PYTHONPATH=. python3 bench/run.py python3 bench/main.py
python3 bench/plot.py
```

The plot script regenerates the SVGs and prints the replacement table rows.
</details>

## Consensus

```sh
git clone https://github.com/Adapton/adapton-consensus.git ../consensus
git -C ../consensus checkout "$(cat consensus-ref)"
python -m pip install .
python -I -m unittest discover -s tests
python -I tests/check.py ../consensus
```

CI uses [`consensus-ref`](https://github.com/Adapton/adapton-py/blob/v0.2.0/consensus-ref) to select the [adapton-consensus](https://github.com/Adapton/adapton-consensus) checkout.
Run the shared experiments with that checkout to reproduce the check. The checker compares
outputs with fresh computations and normalized DCG histories with the standard.
Timing and crossover points are measured separately.

This port is a **Secondary** member. Once the Core implementations agree on a change,
Secondary ports can advance independently by updating their reference and rerunning the checks.
See the [adoption process](https://github.com/Adapton/adapton-consensus/blob/main/WORKFLOW.md) and [member status](https://github.com/Adapton/adapton-consensus/blob/main/members.json).

Pass experiment names after the checkout path to run just those manifest cases.

The experiment algorithms are adapted to Python from
[adapton-ml](https://github.com/Adapton/adapton-ml) and the
[shared drivers](https://github.com/Adapton/adapton-consensus).
Apache-2.0, see LICENSE.


## Standing Demand (v9)

Create a group with `engine.standing_group()`. Use `group.observe(root)`, `handle.value()`, `group.stabilize()` and `handle.release()`. Read `engine.counts_v8()` or capture `engine.checkpoint(root)` after an outer force. Observe forces a root before registering it. Stabilization forces live registrations in order, including duplicates. Release affects just one registration. Discard a failed session. Keep published values immutable for settled comparisons.

Run `python3 tests/standing.py ../consensus` after the normal build with the consensus checkout at v9. The driver checks the six v8 count windows and both v9 observer scripts against ordinary demands.

For timing without counters, use `counts=False` with history disabled. Run `python3 tests/v8.py ../consensus` for the settled fixtures and `python3 tests/mixed.py ../consensus` for ordered failures and the shared Problems panel. The mixed checker uses a flat context with one input cell per definition. It checks both programs against fresh answers, and compares histories and counts with ordinary demand on the same graph.
