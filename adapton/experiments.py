"""Native drivers for the six Adapton v4 experiments."""

from functools import lru_cache
from operator import itemgetter
from typing import NamedTuple

from .engine import Cell, Engine, Thunk, call


def _hash(s):
    mask = (1 << 64) - 1

    def rot(x, n):
        return ((x << n) | (x >> (64 - n))) & mask

    a, b, c, d = (
        0x736F6D6570736575,
        0x646F72616E646F6D,
        0x6C7967656E657261,
        0x7465646279746573,
    )

    def mix():
        nonlocal a, b, c, d
        a = (a + b) & mask
        b = rot(b, 13) ^ a
        a = rot(a, 32)
        c = (c + d) & mask
        d = rot(d, 16) ^ c
        a = (a + d) & mask
        d = rot(d, 21) ^ a
        c = (c + b) & mask
        b = rot(b, 17) ^ c
        c = rot(c, 32)

    data = s.encode()
    data += bytes(7 - len(data) % 8) + bytes([len(data) % 256])
    for i in range(0, len(data), 8):
        m = int.from_bytes(data[i : i + 8], "little")
        d ^= m
        mix()
        a ^= m
    c ^= 255
    for _ in range(3):
        mix()
    return a ^ b ^ c ^ d


@lru_cache(maxsize=4096)
def level(s):
    h = _hash(s)
    result = 0
    for i in range(4):
        v = h & 65535
        result += ((v & -v).bit_length() - 1 if v else 16) << (6 * i)
        h >>= 16
    return result


def boundary(s, k):
    return level(s) >= k * 262144


def raw(n, seed):
    for i in range(1, n + 1):
        seed = ((seed * 48271) & 0xFFFFFFFF) % 0x7FFFFFFF
        yield str(i), seed % (n * 137)


class Link(NamedTuple):
    s: str
    xs: tuple
    next: Cell


class More(NamedTuple):
    s: str
    xs: tuple
    next: Thunk


class Leaf(NamedTuple):
    s: str
    xs: tuple


class Fork(NamedTuple):
    s: str
    l: Cell
    r: Cell


class Trees:
    def __init__(self, g, ex):
        self.g, self.ex, self.k = g, ex, ex["k"]
        self.data = list(raw(ex["n"], ex["seed"]))
        self.counters = {}

    def build(self, items):
        tail = None
        with self.g.within("inputList"):
            for s, xs in reversed(items):
                tail = Link(s, tuple(xs), self.g.cell(s, tail))
            return self.g.cell("inputHead", tail)

    def bump(self, name, amount):
        self.counters[name] = self.counters.get(name, 0) + amount
        self.g.poke(Cell(name), self.counters[name])

    def sort_leaf(self, s, xs):
        self.bump("chunkElements", len(xs))
        self.bump("chunks", 1)
        return More(s, tuple(sorted(xs, key=itemgetter(1))), self.nil)

    def advance(self, x, i):
        return (x, i + 1) if i + 1 < len(x.xs) else (self.g.force(x.next), 0)

    def merge(self, x, i, y, j):
        acc = []
        while x or y:
            left = not y or (x and x.xs[i][1] <= y.xs[j][1])
            e = x.xs[i] if left else y.xs[j]
            if acc and boundary(e[0], self.k):
                self.bump("chunkMerged", len(acc))
                return More(
                    acc[0][0], tuple(acc), self.g.thunk(e[0], self.merge, x, i, y, j)
                )
            acc.append(e)
            if left:
                x, i = self.advance(x, i)
            else:
                y, j = self.advance(y, j)
        if acc:
            self.bump("chunkMerged", len(acc))
            return More(acc[0][0], tuple(acc), self.nil)

    def out_leaf(self, c):
        return self.g.cell(c.s + "-oelement", Leaf(c.s, c.xs))

    def grow_rest(self, c, l, parent):
        return self.grow(self.g.force(c.next), l, parent)

    def grow(self, c, l, parent):
        if not c or level(c.s) > parent:
            return l, c
        r, rest = self.g.memo(
            c.s + "-orec1", self.grow_rest, c, self.out_leaf(c), level(c.s)
        )
        f = self.g.cell(c.s + "-obinary", Fork(c.s, l, r))
        return self.g.memo(c.s + "-orec2", self.grow, rest, f, parent)

    def output(self, c):
        if c:
            return self.grow(self.g.force(c.next), self.out_leaf(c), float("inf"))[0]

    def values(self, t, read):
        if not t:
            return []
        a = read(t)
        if isinstance(a, Leaf):
            return [v for _, v in a.xs]
        return self.values(a.l, read) + self.values(a.r, read)

    def balanced(self, x, n):
        g = self.g
        if not x or n <= 1:
            return (
                g.memo(call("chunkSort", x.s), self.sort_leaf, x.s, x.xs)
                if x and x.xs
                else None
            )
        lo = max(1, n // 3)
        best, ys, c = 0, None, x.next
        for i in range(1, n - lo + 1):
            z = g.get(c)
            if i >= lo and (not ys or level(z.s) >= level(ys.s)):
                best, ys = i, z
            c = z.next
        l = g.memo(call(ys.s, "CL"), self.balanced, x, best)
        r = g.memo(call(ys.s, "CR"), self.right_run, ys, n, best)
        with g.within(call("cmerge", ys.s)):
            return self.merge(l, 0, r, 0)

    def right_run(self, x, n, best):
        return self.balanced(x, n - best)

    def balanced_result(self, head):
        c = first = self.g.get(head)
        n = 0
        while c:
            n += 1
            c = self.g.get(c.next)
        return self.balanced(first, n)

    def sort_output(self, t):
        with self.g.within("outputTree"):
            return self.output(self.g.force(t))

    def sort(self):
        g = self.g
        limit = self.k + self.ex["sticky_above"]
        g.cell("levelTree(stickyLevel)", limit * 262144)

        def name(s):
            if not boundary(s, limit):
                return s
            i = 1
            while boundary(call(s, str(i)), limit):
                i += 1
            return call(s, str(i))

        chunks = []
        for s, v in self.data:
            if boundary(s, limit):
                chunks.append((s, []))
            x = name(s)
            if not chunks or boundary(s, self.k):
                chunks.append((x, []))
            chunks[-1][1].append((x, v))
        head = self.build(chunks)
        with g.within("mergeSort"):
            self.nil = g.thunk("(nilChunks)", lambda: None)
            sorted_stream = g.thunk("balancedChunkResult", self.balanced_result, head)
        result = g.thunk("OutTree", self.sort_output, sorted_stream)

        def replace(c, xs):
            g.put(c, g.get(c)._replace(xs=xs))

        def drop(c):
            g.put(c, g.get(g.get(c).next))

        def remove(target):
            c, prev = head, None
            while True:
                s, xs, t = g.get(c)
                if s == target:
                    rest = xs[1:]
                    if prev and not boundary(g.get(prev).s, limit):
                        replace(prev, g.get(prev).xs + rest)
                        drop(c)
                    elif rest:
                        g.put(c, Link(rest[0][0], rest, t))
                    else:
                        drop(c)
                    return
                if any(u == target for u, _ in xs):
                    replace(c, tuple(e for e in xs if e[0] != target))
                    return
                prev, c = c, g.get(c).next

        yield self.values(g.force(result), g.get)
        for p in self.ex["removals"]:
            remove(name(str(p + 1)))
            yield self.values(g.force(result), g.get)

    def chunk(self, x):
        xs, c = x.xs, x.next
        while (y := self.g.get(c)) and not boundary(y.s, self.k):
            xs += y.xs
            c = y.next
        return self.g.cell(x.s + "-leaf", Leaf(x.s, xs)), c

    def from_list(self, c, l, parent, end):
        x = self.g.get(c)
        if not x:
            return l, end
        h = level(x.s)
        if h > parent:
            return l, c
        leaf, rest = self.chunk(x)
        r, t = self.g.memo(x.s + "-rec1", self.from_list, rest, leaf, h, end)
        f = self.g.cell(x.s + "-binary", Fork(x.s, l, r))
        return self.g.memo(x.s + "-rec2", self.from_list, t, f, parent, end)

    def input_tree(self, head):
        with self.g.within("inputTree"):
            x = self.g.get(head)
            if x:
                end = self.g.cell("(nilList)", None)
                l, c = self.chunk(x)
                return self.from_list(c, l, float("inf"), end)[0]

    def append(self, a, b):
        if not a:
            return b
        return More(a.s, a.xs, self.g.thunk(a.s, self.append_rest, a, b))

    def append_rest(self, a, b):
        return self.append(self.g.force(a.next), b)

    def reduce(self, t):
        node = self.g.get(t)
        if isinstance(node, Leaf):
            if self.sorting:
                return self.g.memo(
                    call("chunkSort", node.s), self.sort_leaf, node.s, node.xs
                )
            return More(node.s, node.xs, self.nil)
        return self.g.memo(node.s, self.reduce_gap, node)

    def reduce_gap(self, node):
        a, b = self.reduce(node.l), self.reduce(node.r)
        with self.g.within(call("cmerge" if self.sorting else "append", node.s)):
            return self.merge(a, 0, b, 0) if self.sorting else self.append(a, b)

    def out_tree(self, tree, root):
        with self.g.within("outputTree"):
            t = self.g.get(root) if root else self.g.force(tree)
            return self.output(self.reduce(t) if t else None)

    def first(self, t):
        a = self.g.get(t)
        return a.xs if isinstance(a, Leaf) else self.first(a.l)

    def join(self, l, r, tail):
        a, b = self.g.get(l), self.g.get(r)
        if isinstance(a, Leaf) and isinstance(b, Leaf):
            self.g.put(l, Leaf(a.s, a.xs + tail))
            return l
        if isinstance(a, Fork) and (isinstance(b, Leaf) or level(a.s) >= level(b.s)):
            self.g.put(l, a._replace(r=self.join(a.r, r, tail)))
            return l
        self.g.put(r, b._replace(l=self.join(l, b.l, tail)))
        return r

    def edit_tree(self, root, p, v):
        g = self.g
        path = []
        target = str(p + 1)

        def replace(sub):
            if not path:
                g.put(root, sub)
            else:
                parent, node, left = path[-1]
                g.put(parent, node._replace(l=sub) if left else node._replace(r=sub))

        t = g.get(root)
        while True:
            a = g.get(t)
            if isinstance(a, Leaf):
                if v != "remove":
                    g.put(
                        t,
                        Leaf(a.s, tuple((x, v if x == target else y) for x, y in a.xs)),
                    )
                elif a.s != target:
                    g.put(t, Leaf(a.s, tuple(e for e in a.xs if e[0] != target)))
                elif len(a.xs) > 1:
                    s = a.xs[1][0]
                    with g.within("inputTree"):
                        leaf = g.cell(s + "-leaf", Leaf(s, a.xs[1:]))
                    replace(leaf)
                else:
                    replace(path.pop()[1].r if path else None)
                return
            if v == "remove" and a.s == target:
                replace(self.join(a.l, a.r, self.first(a.r)[1:]))
                return
            left = p + 1 < int(a.s)
            path.append((t, a, left))
            t = a.l if left else a.r

    def list_tree(self):
        g = self.g
        mode = self.ex["mode"]
        self.sorting = mode.startswith("sort-")
        head = self.build([(s, ((s, v),)) for s, v in self.data])
        self.nil = g.thunk("(nilChunks)", lambda: None)
        tree = g.thunk("InTree", self.input_tree, head)
        with g.timed("inputTree"):
            t = g.force(tree)
            root = g.cell("treeRoot", t) if mode.endswith("tree") else None
        out = g.thunk("OutTree", self.out_tree, tree, root)

        def observe(span):
            with g.timed(span):
                t = g.force(out)
            return self.values(t, g.peek)

        yield observe("outputTree")
        n = len(self.data)
        prev, nxt = list(range(-1, n - 1)), list(range(1, n + 1))

        def cursor(i):
            return head if i < 0 else Cell(call("inputList", str(i + 1)))

        for p, v in self.ex["edits"]:
            with g.timed("edit"):
                if root:
                    self.edit_tree(root, p, v)
                elif v == "remove":
                    g.put(cursor(prev[p]), g.get(cursor(p)))
                else:
                    s = str(p + 1)
                    g.put(cursor(prev[p]), Link(s, ((s, v),), cursor(p)))
            yield observe("repair")
            if v == "remove":
                if prev[p] >= 0:
                    nxt[prev[p]] = nxt[p]
                if nxt[p] < n:
                    prev[nxt[p]] = prev[p]


def run_experiment(ex):
    g = Engine(history=True)
    if ex["name"] == "typecheck":
        rows = typecheck(g, ex)
    elif ex["name"] == "mergesort":
        rows = Trees(g, ex).sort()
    elif ex["kind"] == "listtree":
        rows = Trees(g, ex).list_tree()
    else:
        raise ValueError(ex["name"])
    return list(rows), g.history()


class Branch(NamedTuple):
    left: Cell
    right: Cell


def typecheck(g, ex):
    """Small type-checking language with a path-copied context per definition."""
    if ex["shape"] != "small":
        raise ValueError("Only the small typecheck workload is supported")
    n, k = ex["n"], ex["k"]
    depth = (n - 1).bit_length()

    def empty(path):
        if len(path) == depth + 1:
            value = ()
        else:
            right = empty(path + "1")
            value = Branch(empty(path + "0"), right)
        return g.cell(call("ctx", path), value)

    def insert(root, x, ty):
        h = _hash(x)

        def go(c, path):
            node = g.get(c)
            if not isinstance(node, Branch):
                value = node + ((x, ty),)
            elif (h >> (len(path) - 1)) & 1:
                value = Branch(node.left, go(node.right, path + "1"))
            else:
                value = Branch(go(node.left, path + "0"), node.right)
            return g.cell(call("ctx-" + x, path), value)

        return go(root, "/")

    def find(c, x):
        h = _hash(x)
        for i in range(depth):
            bit = (h >> i) & 1
            c = g.get_at(c, itemgetter(bit), "right" if bit else "left")
        return g.get_at(c, lambda bucket: dict(bucket).get(x, 3), "key " + x)

    def infer(root, e):
        if isinstance(e, str):
            ty = find(root, e)
            return ty, int(ty == 3)
        if isinstance(e, tuple):

            def errors(operand):
                ty, errs = infer(root, operand)
                return errs + int(ty in (1, 2))

            return 0, errors(e[0]) + errors(e[1])
        return int(isinstance(e, float)), 0

    def dest(x):
        return Cell(call("defs", "def-" + x + "-value"))

    def errors(x):
        return Cell(call("errors", x))

    def run_chunk(ss):
        for x, e, before in ss:
            prev = g.get(before)
            ty, errs = g.memo("check-" + x, infer, prev, e)
            g.put(errors(x), errs)
            g.put(dest(x), insert(prev, x, ty))

    def run_node(left, t, right):
        if left:
            g.force(left)
        g.force(t)
        if right:
            g.force(right)

    init = g.cell("defs(init)", empty("/"))
    steps = []
    for i in range(n):
        a, b = f"a{i}", f"b{i - 1}"
        steps.append((a, i, dest(b) if i else init))
        steps.append((f"b{i}", (a, b if i else 0), dest(a)))

    def symbol(i):
        return "def-" + steps[i][0]

    starts = [i for i in range(len(steps)) if i == 0 or boundary(symbol(i), k)]
    ranges = list(zip(starts, starts[1:] + [len(steps)]))

    def make(a, b):
        s = symbol(a)
        return s, g.thunk(call("defs", s + "-step"), run_chunk, tuple(steps[a:b]))

    def tree(items):
        if items:
            i = max(range(len(items)), key=lambda j: level(items[j][0]))
            s, t = items[i]
            left, right = tree(items[:i]), tree(items[i + 1 :])
            return g.thunk(call("defs", s + "-node"), run_node, left, t, right)

    root = tree([make(a, b) for a, b in ranges])
    last = dest(steps[-1][0])

    def observe():
        g.force(root)
        g.get(last)
        ctx = g.get(last)
        return [100 * find(ctx, x) + g.get(errors(x)) for x, _, _ in steps]

    yield observe()
    for i, kind in ex["edits"]:
        x, _, before = steps[i * 2]
        e = {"same": (i, 1000), "new": 1.5, "orig": i}[kind]
        steps[i * 2] = (x, e, before)
        for a, b in ranges:
            if a <= i * 2 < b:
                make(a, b)
                break
        yield observe()
