"""Native conformance drivers for name changes, scope edits and general chunks."""

from .engine import Engine, Cell, Thunk, call
from .experiments import boundary, level


def loop(g, name, k, states):
    current = states[0].copy()
    symbols = [f"slot{i}" for i in range(len(current))]
    cells = [Cell(call(name, s + "-value")) for s in symbols]
    init = g.cell(
        call(name, "init"), ((0, 0), (0, 0, 0, 0)) if name == "scope" else (0, 0)
    )

    def operand(use):
        i, spelling = use
        actual, code = g.get(cells[i])
        if actual != spelling:
            raise ValueError("stale spelling")
        return int(code >= 100)

    def check(rhs):
        if rhs in ("I", "F"):
            return 100 if rhs == "F" else 0
        return operand(rhs[0]) + operand(rhs[1])

    def scope(before, tag):
        (target, ty), _ = g.get(before)
        cost = int(ty != 1)
        env = {1: (1, 1), 2: (2, 1), 3: (2, 2), 5: (3, 1)}.get(tag, (target, ty))
        code = {
            3: 100,
            4: cost * 2,
            5: cost,
            6: 301 if not target else (ty - 1) * 100,
        }.get(tag, 0)
        return env, (
            tag,
            target if tag in (4, 5, 6) else 0,
            target if tag == 4 else 0,
            code,
        )

    def chunk(start, items):
        for i, item in enumerate(items, start):
            if name == "scope":
                value = scope(cells[i - 1] if i else init, item)
            else:
                spelling, rhs = item
                value = spelling, g.memo(symbols[i] + "-check", check, rhs)
            g.put(cells[i], value)

    def node(left, body, right):
        if left:
            g.force(left)
        g.force(body)
        if right:
            g.force(right)

    starts = [i for i, s in enumerate(symbols) if i == 0 or boundary(s, k)]
    ranges = list(zip(starts, starts[1:] + [len(current)]))

    def install(a, b):
        return g.thunk(call(name, symbols[a] + "-step"), chunk, a, tuple(current[a:b]))

    def tree(items):
        if not items:
            return None
        i = max(range(len(items)), key=lambda j: level(items[j][0]))
        s, body = items[i]
        return g.thunk(
            call(name, s + "-node"), node, tree(items[:i]), body, tree(items[i + 1 :])
        )

    root = tree([(symbols[a], install(a, b)) for a, b in ranges])
    for state in states:
        for i, item in enumerate(state):
            if current[i] != item:
                current[i] = item
                install(*next(r for r in ranges if r[0] <= i < r[1]))
        g.force(root)
        g.get(cells[-1])
        row = []
        for i, c in enumerate(cells):
            spelling, code = g.get(c)
            if name == "scope":
                row.extend(code)
            else:
                rhs = current[i][1]
                a, b = (0, 0) if isinstance(rhs, str) else (rhs[0][1], rhs[1][1])
                row.extend([spelling, a, b, code])
        yield row


def history_case(ex, rename_input):
    g = Engine(history=True)
    if ex["kind"] == "scope":
        states = [list(map(int, s)) for s in ex["states"]]
    else:
        terms, edits = rename_input(ex)
        names = list(range(1, len(terms) + 1))
        states = []
        for turn, target in enumerate([None] + edits):
            if turn:
                names[target] = len(names) + turn
            states.append(
                [
                    (
                        names[i],
                        (
                            s
                            if s in ("I", "F")
                            else tuple((j, names[j]) for j in map(int, s.split(".")))
                        ),
                    )
                    for i, s in enumerate(terms)
                ]
            )
    return list(loop(g, ex["kind"], ex["k"], states)), g.history()


def grid_case(program):
    g = Engine(history=True)

    def execute(line):
        words = iter(line.split())
        next(words)
        result = int(next(words))
        regs = []

        def read():
            return regs[int(next(words))]

        for op in words:
            if op == "N":
                v = int(next(words))
            elif op == "P":
                v = read(), read()
            elif op in ("F", "S"):
                v = read()[int(op == "S")]
            elif op == "C":
                a, b, x, y = read(), read(), read(), read()
                v = x if a == b else y
            elif op == "A":
                v = read() + read()
            elif op == "G":
                v = g.get(read())
            elif op == "R":
                v = Cell(next(words))
            elif op == "W":
                v = g.cell(next(words), read())
            else:
                raise ValueError(op)
            regs.append(v)
        return regs[result]

    rows = []
    for line in program.splitlines():
        tag, rest = line.split(" ", 1)
        if tag == "I":
            execute(line)
        elif tag == "D":
            row = []
            for i in rest.split():
                values = g.force(Thunk("chunk" + i))
                while values:
                    x, values = values
                    row.append(x)
            rows.append(row)
        else:
            g.thunk("chunk" + tag, execute, line)
    return rows, g.history()
