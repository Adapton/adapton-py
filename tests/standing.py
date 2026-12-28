"""Compile the pinned v8 counter probe and v9 command fixture into native tests."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

consensus = Path(sys.argv[1]).resolve()
windows = (consensus / 'standard/counts-v8.txt').read_text().strip().splitlines()
scripts = json.loads((consensus / 'experiments/standing/observer.json').read_text())['scripts']
scripts = [dict(s, mode=mode) for s in scripts for mode in ('plain', 'capture', 'span')]
setup = """e = Engine(history=True)
g, h = e.standing_group(), e.standing_group()
branch = e.cell("branch", True)
x = e.cell("left-input", 2)
y = e.cell("right-input", 2)
pick = e.thunk("pick-input", lambda: e.get(x if e.get(branch) else y))
lhs = e.thunk("left-root", lambda: e.force(pick) + 1)
rhs = e.thunk("right-root", lambda: e.force(pick) * 2)
rows = []"""
parity = """e = Engine(history=logging)
x = e.cell("x", 0)
p = e.thunk("parity", lambda: e.get(x) % 2)
outer = e.thunk("outer", lambda: e.force(p))"""
names = {'left-input': 'x', 'right-input': 'y', 'branch': 'branch',
         'left-root': 'lhs', 'right-root': 'rhs'}
put = 'e.put({x}, {v})'
force = 'test.assertEqual(e.force({r}), {v})'
check = 'test.assertEqual(list(e.counts_v8()), {row})'


def probe():
    yield parity
    for edits, answer, row in zip([[], [2], [], [], [3], [4, 3]],
                                   [0, None, 0, 0, 1, 1], windows, strict=True):
        for v in edits:
            yield put.format(x='x', v=v)
        if answer is not None:
            yield force.format(r='outer', v=answer)
        yield check.format(row='[' + ','.join(row.split()) + ']')
        yield 'e.reset_stats()'


def replay(script, auto):
    yield setup
    for index, step in enumerate(script['steps']):
        op, *args = step['command']
        demands = step['demands']
        timed = op == 'stabilize' and script['mode'] == 'span'
        if timed:
            g = args[0]
            yield f'with e.timed("{g}"):'
        prefix = '    ' if timed else ''
        if op == 'put':
            key, v = args
            yield put.format(x=names[key], v=str(v))
        elif not auto or op == 'force':
            for root, v in demands:
                yield prefix + force.format(r=names[root], v=v)
        elif op == 'observe':
            g, h, root = args
            r = names[root]
            yield f'{h} = {g}.observe({r})'
        elif op == 'release':
            h, = args
            yield f'{h}.release()'
        elif op == 'value':
            h, = args
            if step['error'] == 'released':
                yield f'test.assertRaisesRegex(RuntimeError, "released observer", {h}.value)'
            else:
                v = demands[0][1]
                yield f'test.assertEqual({h}.value(), {v})'
        elif op == 'stabilize':
            g, = args
            yield prefix + f'{g}.stabilize()'
        else:
            raise ValueError(step)
        if timed:
            yield '    pass'
            yield ''
        if demands and script['mode'] == 'capture':
            r = names[demands[-1][0]]
            yield f'e.checkpoint({r})'
        yield f'rows.append(e.counts_v8())'


header = r"""from adapton import Engine
from unittest import TestCase
test = TestCase()
"""
from textwrap import indent
source = header + 'for logging in (True, False):\n' + indent('\n'.join(probe()), '    ') + '\n'
source += parity.replace("Engine(history=logging)", "Engine(history=False, counts=False)") + '\n' + force.format(r="outer",v=0) + '\n' + 'test.assertEqual(e.counts_v8(), (0,)*10)' + '\n'
for script in scripts:
    for auto in (False, True):
        source += '\n'.join(replay(script, auto)) + '\n'
        source += ('test.assertEqual((rows,e.history()), expected)' if auto else
                   'expected = rows,e.history()') + '\n'
with tempfile.TemporaryDirectory(dir='.') as tmp:
    path = Path(tmp) / 'main.py'
    path.write_text(source)
    subprocess.run([sys.executable, '-I', path], check=True)
