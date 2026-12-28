from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

T = TypeVar("T")
U = TypeVar("U")
Id = tuple[str, str, int]
TOP = ("Here", "Now", 0)


def call(outer: str, name: str) -> str:
    return f"{outer}({name})" if outer else name


def _same(a, b):
    """Python equality alone conflates 1 and True, even inside thunk keys."""
    if type(a) is not type(b):
        return False
    if a is b:
        return True
    if isinstance(a, tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def identity(x):
    return x


@dataclass(frozen=True, slots=True)
class Cell(Generic[T]):
    name: str


@dataclass(frozen=True, slots=True)
class Thunk(Generic[T]):
    name: str


@dataclass(slots=True, eq=False)
class Edge:
    id: int
    source: Id
    target: Id
    kind: str
    seen: Any
    start: int
    end: int
    project: Callable = identity
    label: str | None = None
    dirty: bool = False


@dataclass(slots=True, eq=False)
class Node:
    id: Id
    key: Any
    scope: str
    body: Callable | None
    trace: list[Edge] = field(default_factory=list)
    result: tuple[int, Any] | None = None


class Engine:
    """One synchronous graph. Store immutable values and use explicit demand.

    A thunk is identified by its resolved name and compared by (function,
    arguments). Pass changing captures explicitly to a stable function.
    """

    def __init__(self, *, history: bool = False, counts: bool = True, show: Callable = repr):
        self._logging = history
        self._counting = history or counts
        self._show = show
        self._log = {"events": [], "nodes": [], "edges": []}
        self._nodes: dict[str, Node] = {}
        self._readers: dict[str, dict[int, Edge]] = defaultdict(dict)
        self._stack: list[Node] = []
        self._scope = ""
        self._clock = 0
        self._serial = 1000
        self._counts = [0] * 10
        self._pending = None
        self._baselines = {}

    def standing_group(self):
        return StandingGroup(self)

    def counts(self) -> tuple[int, ...]:
        """Puts, gets, forces, misses, re-evaluations and reuses."""
        return tuple(self._counts[:6])

    def counts_v8(self):
        return tuple(self._counts)

    def reset_stats(self):
        self._counts[:] = [0] * 10

    def history(self) -> dict:
        """Detached, JSON-serializable snapshot of all three streams."""
        return deepcopy(self._log)

    @contextmanager
    def within(self, name: str):
        old = self._scope
        self._scope = call(old, name)
        try:
            yield
        finally:
            self._scope = old

    @contextmanager
    def timed(self, span: str):
        before = self.counts()
        self._event("timeBegin", span=span)
        try:
            yield
        finally:
            self._event(
                "timeEnd",
                span=span,
                counts=[x - y for x, y in zip(self._counts, before)],
            )

    def cell(self, name: str, value: T) -> Cell[T]:
        c = Cell(call(self._scope, name))
        self.put(c, value)
        return c

    def put(self, c: Cell[T], value: T) -> None:
        self._allocate(c.name, value)

    def poke(self, c: Cell[T], value: T) -> None:
        """Instrumentation write without an allocation edge."""
        self._allocate(c.name, value, poke=True)

    def peek(self, c: Cell[T]) -> T:
        n = self._nodes[c.name]
        if n.body is not None:
            raise TypeError(f"Expected cell {c.name}")
        return n.key

    def get(self, c: Cell[T]) -> T:
        return self.get_at(c, identity)

    def get_at(
        self, c: Cell[T], project: Callable[[T], U], label: str | None = None
    ) -> U:
        self._clock += 1
        v = project(self.peek(c))
        if self._logging or self._stack:
            e = self._link((c.name, "Now", self._clock), "get", v, project, label)
            self._event("addEdge", edgeId=e.id)
        if self._counting:
            self._counts[1] += 1
        return v

    def thunk(self, name: str, fn: Callable[..., T], *args) -> Thunk[T]:
        x = call(self._scope, name)
        self._allocate(x, (fn, args), lambda: fn(*args))
        return Thunk(x)

    def memo(self, name: str, fn: Callable[..., T], *args) -> T:
        return self.force(self.thunk(name, fn, *args))

    def force(self, t: Thunk[T]) -> T:
        v = self._demand(self._nodes[t.name])
        if self._counting:
            self._counts[2] += 1
        if self._logging and not self._stack:
            self._pending = t.name
        return v

    def checkpoint(self, root: Thunk):
        if not self._logging:
            return None
        if self._stack or root.name != self._pending:
            raise ValueError("expected last completed outer force")
        self._pending = None
        previous, old = self._baselines.get(root.name, (None, {}))
        rows, current = [], {}
        for name, n in self._nodes.items():
            cell = n.body is None
            ready = cell or n.result is not None
            value = n.key if cell else n.result[1] if ready else None
            current[name] = (n.id, ready, value)
            before, known, prior = old.get(name, (None, False, None))
            relation = ("unevaluated" if not ready else "new" if before is None
                        else "unknown" if not known else "same" if _same(prior, value)
                        else "changed")
            rows.append(dict(before=before, after=n.id, kind="cell" if cell else "result",
                             relation=relation))
        end = len(self._log["events"])
        self._baselines[root.name] = end, current
        cp = dict(eventCount=end, previousEventCount=previous,
                  root=self._nodes[root.name].id, comparisons=rows)
        self._log.setdefault("checkpoints", []).append(cp)
        return deepcopy(cp)

    def _event(self, kind, **fields):
        if self._logging:
            self._log["events"].append(dict(metaTime=self._clock, type=kind, **fields))

    def _body_text(self, key):
        fn, args = key
        return getattr(fn, "__qualname__", type(fn).__name__) + self._show(args)

    def _node_record(self, n):
        if not self._logging:
            return
        if n.body is None:
            node = {"type": "nonThunk", "value": self._show(n.key)}
        else:
            node = {
                "type": "thunk",
                "body": self._body_text(n.key),
                "trace": [e.id for e in n.trace],
                "space": n.scope or "Here",
                "result": None
                if n.result is None
                else [n.result[0], self._show(n.result[1])],
            }
        self._log["nodes"].append(
            {"metaTime": self._clock, "nodeId": n.id, "node": node}
        )

    def _edge_record(self, e):
        if not self._logging:
            return
        action = {"type": e.kind}
        if e.kind.startswith("force"):
            action["thunk"] = self._body_text(self._nodes[e.target[0]].key)
        if e.kind != "forceBegin":
            is_body = e.kind == "put" and self._nodes[e.target[0]].body is not None
            action["value"] = self._body_text(e.seen) if is_body else self._show(e.seen)
        if e.label is not None:
            action["projection"] = e.label
        edge = {
            "source": e.source,
            "target": e.target,
            "action": action,
            "metaTimes": e.start if e.start == e.end else [e.start, e.end],
            "status": "signaled" if e.dirty else "aligned",
        }
        self._log["edges"].append(
            {"metaTime": self._clock, "edgeId": e.id, "edge": edge}
        )

    def _link(self, dst, kind, seen, project=identity, label=None):
        self._serial += 1
        src = self._stack[-1].id if self._stack else TOP
        e = Edge(
            self._serial, src, dst, kind, seen, self._clock, self._clock, project, label
        )
        if self._stack:
            self._stack[-1].trace.append(e)
        if self._logging or self._stack:
            self._readers[dst[0]][e.id] = e
            self._edge_record(e)
        return e

    def _unlink(self, n):
        for e in n.trace:
            del self._readers[e.target[0]][e.id]
            self._event("removeEdge", edgeId=e.id)
        n.trace.clear()

    def _mark(self, e, dirty):
        if e.source is not TOP:
            if self._counting:
                self._counts[6 if dirty else 7] += 1
        e.dirty = dirty
        self._event("edgeSignaled" if dirty else "edgeAligned", edgeId=e.id)
        self._edge_record(e)

    @staticmethod
    def _holds(e, n):
        if e.kind == "put":
            return _same(e.seen, n.key)
        return e.kind == "get" and n.body is None and _same(e.seen, e.project(n.key))

    def _signal(self, n):
        # Visit each reader set in insertion order, then follow force edges
        # through the pending sources in LIFO order.
        work = [(n.id[0], True)]
        started = False
        while work:
            name, direct = work.pop()
            for e in self._readers[name].values():
                if e.kind == "put" and e.source is TOP:
                    continue
                if not started:
                    self._event("signalingBegin", nodeId=n.id)
                    started = True
                if e.dirty or (
                    self._holds(e, n) if direct else not e.kind.startswith("force")
                ):
                    continue
                self._mark(e, True)
                if e.source is not TOP:
                    work.append((e.source[0], False))
        if started:
            self._event("signalingEnd", nodeId=n.id)

    def _allocate(self, x, key, body=None, poke=False):
        self._clock += 1
        old = self._nodes.get(x)
        if old and (old.body is None) != (body is None):
            raise TypeError(f"Conflicting node kinds for {x}")
        changed = old is None or not _same(old.key, key)
        if changed:
            n = Node((x, "Now", self._clock), key, self._scope, body)
            if old:
                if old in self._stack:
                    raise ValueError(f"Cannot replace active thunk {x}")
                for e in self._readers[x].values():
                    if (
                        e.kind == "put"
                        and not _same(e.seen, key)
                        and any(f.id == e.source for f in self._stack)
                    ):
                        raise ValueError(f"Conflicting allocation of {x}")
                if not self._logging:
                    self._unlink(old)
            self._nodes[x] = n
            self._node_record(n)
            self._event("pokeNode" if poke else "addNode", nodeId=n.id)
        else:
            n = old
        if not poke:
            if self._logging or self._stack:
                self._event("addEdge", edgeId=self._link(n.id, "put", key).id)
            if self._counting:
                self._counts[0] += 1
        if old and changed:
            self._signal(n)

    def _repair(self, n):
        while True:
            for e in n.trace:
                if not e.dirty:
                    continue
                if self._counting:
                    self._counts[9] += 1
                target = self._nodes[e.target[0]]
                if e.kind == "force":
                    # Recursive demand may replace this observation.
                    seen = e.seen
                    if not _same(self._demand(target, e), seen) or any(
                        a.dirty for a in target.trace
                    ):
                        return False
                elif not self._holds(e, target):
                    return False
                self._mark(e, False)
            if not any(e.dirty for e in n.trace):
                return True

    def _demand(self, n, reuse=None):
        if n.body is None:
            raise TypeError(f"Expected thunk {n.id[0]}")
        self._clock += 1
        x = n.id[0]
        cached = n.result
        e = reuse or self._link(
            (x, "Now", self._clock),
            "force" if cached else "forceBegin",
            cached and cached[1],
        )
        if not cached:
            if reuse is None:
                self._event("addEdge", edgeId=e.id)
            self._event("forceBegin", edgeId=e.id, cacheMiss=True)
            if self._counting:
                self._counts[3] += 1
        else:
            self._event("forceBegin", edgeId=e.id, cacheHit=cached[0])
            stale = any(a.dirty for a in n.trace)
            if stale:
                self._event("repairBegin", nodeId=n.id)
            if not stale or self._repair(n):
                if stale:
                    if self._counting:
                        self._counts[8] += 1
                    self._event("repairEnd", nodeId=n.id, outcome="aligned")
                self._event("forceEnd", edgeId=e.id)
                if self._counting:
                    self._counts[5] += 1
                return cached[1]
            self._unlink(n)
            old_id = n.id
            self._clock += 1
            n.id = (x, "Now", self._clock)
            n.result = None
            self._node_record(n)
            self._event("addNode", nodeId=n.id)
            self._event("repairEnd", nodeId=old_id, outcome="reevaluated")
            if self._counting:
                self._counts[4] += 1
        if n in self._stack:
            raise ValueError(f"Cyclic demand for {x}")
        start = self._clock
        outer = self._scope
        self._scope = n.scope
        self._stack.append(n)
        try:
            v = n.body()
        except BaseException:
            self._unlink(n)
            raise
        finally:
            self._stack.pop()
            self._scope = outer
        self._clock += 1
        n.result = (self._clock, v)
        self._node_record(n)
        self._event("forceEnd", edgeId=e.id)
        e.kind, e.seen, e.start, e.end, e.dirty = "force", v, start, self._clock, False
        if any(a.dirty for a in n.trace):
            self._mark(e, True)
        self._event("updateEdge", edgeId=e.id)
        self._edge_record(e)
        return v


class Observer(Generic[T]):
    def __init__(self, group, root: Thunk[T]):
        self._group = group
        self._root = root

    def release(self):
        self._group._live.pop(self, None)

    def value(self) -> T:
        if self not in self._group._live:
            raise RuntimeError("released observer")
        return self._group._engine.force(self._root)


class StandingGroup:
    def __init__(self, engine):
        self._engine = engine
        self._live = {}

    def observe(self, root: Thunk[T]) -> Observer[T]:
        self._engine.force(root)
        handle = Observer(self, root)
        self._live[handle] = root
        return handle

    def stabilize(self):
        for root in self._live.values():
            self._engine.force(root)
