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

    if op == 'bad':
        if not g.get(Cell('guard'))[0]:
            raise RuntimeError('root-failure-'+args[0])
        return (1,)
    if op == 'panel':
        force(0)
        return g.get(Cell('published'))
    if op == 'checker':
        codes = []
        for j in range(int(args[0])):
            stack = []
            for token in g.get(Cell('d'+str(j))):
                if token > 0:
                    stack.append((codes[token-1]//100,0))
                elif token in (-1,-2):
                    stack.append((-token-1,0))
                else:
                    b, eb = stack.pop()
                    a, ea = stack.pop()
                    if token == -5:
                        c, ec = stack.pop()
                        stack.append((a,ea+eb+ec+(c!=2)+(a!=b)))
                    else:
                        stack.append((2 if token == -4 else 0,ea+eb+(a!=0)+(b!=0)))
            (ty,errs), = stack
            codes.append(100*ty+errs)
        return tuple(codes)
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


group = g.standing_group()
for line in Path(plan).read_text().splitlines():
    cmd, name, *args = line.split()
    if cmd == 'cell':
        g.cell(name, tuple(map(int, args)))
    elif cmd == 'task':
        g.thunk(name, task, *args)
    elif cmd == 'read':
        handle.value()
    elif cmd == 'sample':
        print('SAMPLE',json.dumps(g.counts_v8()))
    elif cmd == 'inspect':
        print('OUT',json.dumps(g.get(Cell(name))))
    elif cmd == 'observe':
        handle = group.observe(Thunk(name))
        g.checkpoint(Thunk(name))
    elif cmd == 'batch':
        group.stabilize()
        if name != 'paused':
            g.checkpoint(Thunk(name))
    elif cmd == 'release':
        handle.release()
    elif cmd == 'manual':
        g.force(Thunk(name))
        g.checkpoint(Thunk(name))
    elif cmd == 'idle':
        continue
    else:
        root = Thunk(name)
        print('OUT', json.dumps(g.force(root)))
        if mode == 'on':
            g.checkpoint(root)
        print('COUNTS', json.dumps(g.counts_v8()))
Path(output).write_text(json.dumps(g.history()))
