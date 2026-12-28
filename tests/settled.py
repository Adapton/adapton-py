"""Execute a standard settled-history plan with the Python engine."""
import json
from pathlib import Path
import sys

from adapton import Cell, Engine, Thunk

plan, output, mode = sys.argv[1:]
g = Engine(history=True)


def task(op, *args):
    def force(i):
        return g.force(Thunk(args[i]))

    if op == 'leaf':
        return g.get(Cell(args[0]))
    if op == 'end':
        return (int(args[0]),)
    if op == 'first':
        return (g.get(Cell('published'))[0],)
    if op == 'wrap':
        return force(0)
    if op == 'publish':
        xs = force(0)
        g.cell('published', xs)
        return xs
    if op == 'observe':
        xs = force(0)
        force(1)
        return xs
    if op == 'range':
        return tuple(x for x in force(0) if int(args[1]) <= x < int(args[2]))
    if op == 'gate':
        return force(1) + force(2) if g.get(Cell('present'))[0] else (int(args[0]),)
    if op == 'join':
        return force(0) + force(1)
    if op == 'merge':
        return tuple(sorted(force(0) + force(1)))
    raise ValueError(op)


for line in Path(plan).read_text().splitlines():
    cmd, name, *args = line.split()
    if cmd == 'cell':
        g.cell(name, tuple(map(int, args)))
    elif cmd == 'task':
        g.thunk(name, task, *args)
    else:
        root = Thunk(name)
        print('OUT', json.dumps(g.force(root)))
        if mode == 'on':
            g.checkpoint(root)
        print('COUNTS', json.dumps(g.counts_v8()))
Path(output).write_text(json.dumps(g.history()))
