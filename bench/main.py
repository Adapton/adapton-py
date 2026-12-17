"""Run against the local package with PYTHONPATH=."""
import sys
from time import perf_counter_ns
from adapton import Engine

def leaf(g, cell):
    return sorted(g.get(cell))

def join(g, left, right, cap):
    a, b = g.force(left), g.force(right)
    # Timsort can merge two ascending runs in native code.
    out = a + b
    out.sort()
    del out[cap:]
    return out

def incremental(xs, edits, cap):
    g = Engine()
    cells = [g.cell(f"x{i}", x) for i, x in enumerate(xs)]
    def build(i, lo, hi):
        if hi-lo == 1:
            return g.thunk(f"t{i}", leaf, g, cells[lo])
        mid = (lo+hi)//2
        return g.thunk(f"t{i}", join, g, build(2*i,lo,mid), build(2*i+1,mid,hi), cap)
    try:
        root = build(1,0,len(xs))
        rows = [g.force(root)]
        for i, x in edits:
            g.put(cells[i], x)
            rows.append(g.force(root))
        return rows
    finally:
        # This graph belongs to one trial. The recursive function holds itself
        # and g. The graph also owns thunks whose arguments include g.
        del build
        g._nodes.clear()
        g._readers.clear()

def plain(xs, edits):
    blocks = xs.copy()
    rows = [sorted(v for b in blocks for v in b)]
    for i, x in edits:
        blocks[i] = x
        rows.append(sorted(v for b in blocks for v in b))
    return rows

if __name__ == "__main__":
    for line in sys.stdin:
        n, seed, m, rot = map(int,line.split())
        data = []
        for _ in range(n):
            seed = seed * 48271 % 2147483647
            data.append(seed)
        xs = [data[i:i+256] for i in range(0,n,256)]
        edits = []
        for i in range(m):
            p = (11+37*i)%len(xs)
            edits.append((p, [-i-1]+xs[p][1:]))
        caps = [0,256,n//10,n]
        times, outputs = {}, {}
        for cap in caps[rot:]+caps[:rot]:
            start = perf_counter_ns()
            outputs[cap] = incremental(xs,edits,cap) if cap else plain(xs,edits)
            times[cap] = perf_counter_ns()-start
        for cap in caps[1:]:
            if outputs[cap] != [row[:cap] for row in outputs[0]]:
                raise ValueError("wrong prefix")
        print(*(times[k] for k in caps))
