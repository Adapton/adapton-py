import json
import unittest
from operator import itemgetter

from adapton import Engine


class EngineTests(unittest.TestCase):
    def test_one_leaf_does_not_accumulate_readers(self):
        g = Engine(history=False)
        x, y = g.cell("x", 0), g.cell("y", 0)
        total = g.thunk("sum", lambda: g.get(x) + g.get(y))
        root = g.thunk("root", lambda: g.force(total))
        self.assertEqual(g.force(root), 0)
        for i in range(1, 101):
            g.put(x, i % 2)
            self.assertEqual(g.force(root), i % 2)
            self.assertEqual(sum(map(len, g._readers.values())), 3)
        g.put(y, 7)
        self.assertEqual(g.force(root), 7)

    def test_type_changes_survive_repair(self):
        g = Engine()
        x = g.cell("x", (1,))
        child = g.thunk("child", lambda: g.get(x)[0])
        view = g.thunk("view", lambda: type(g.force(child)).__name__)
        self.assertEqual(g.force(view), "int")
        g.put(x, (True,))
        self.assertEqual(g.force(view), "bool")
        self.assertEqual(g.memo("key", str, 1), "1")
        self.assertEqual(g.memo("key", str, True), "True")

    def test_active_replacement(self):
        g = Engine()
        with self.assertRaisesRegex(ValueError, "active thunk"):
            g.memo("self", lambda: g.thunk("self", int))

    def test_projected_repair(self):
        for logging in (False, True):
            with self.subTest(history=logging):
                g = Engine(history=logging)
                x = g.cell("input", (2, "a"))

                def odd(g=g, x=x):
                    return bool(g.get_at(x, itemgetter(0), "first") % 2)

                child = g.thunk("parity", odd)
                view = g.thunk(
                    "render",
                    lambda g=g, child=child: "odd" if g.force(child) else "even",
                )
                self.assertEqual(g.force(view), "even")
                for edit, expected, counts in [
                    ((2, "b"), "even", (0, 0, 1, 0, 0, 1)),
                    ((4, "b"), "even", (0, 1, 1, 0, 1, 1)),
                    ((5, "b"), "odd", (0, 1, 2, 0, 2, 1)),
                ]:
                    g.put(x, edit)
                    before = g.counts()
                    with g.timed("read"):
                        self.assertEqual(g.force(view), expected)
                    self.assertEqual(
                        tuple(a - b for a, b in zip(g.counts(), before)), counts
                    )
                h = json.loads(json.dumps(g.history()))
                self.assertEqual(bool(h["events"]), logging)
                if logging:
                    self.assertEqual(h["events"][-1]["counts"], list(counts))

    def test_none_and_snapshot(self):
        g = Engine(history=True)
        t = g.thunk("none", lambda: None)
        self.assertIsNone(g.force(t))
        h = g.history()
        h["events"].clear()
        self.assertIsNone(g.force(t))
        self.assertEqual(g.counts()[3:], (1, 0, 1))
        self.assertEqual(g.history()["events"][0]["type"], "addNode")

    def test_scope_and_cycle(self):
        g = Engine()
        with self.assertRaisesRegex(ValueError, "Cyclic"), g.within("inner"):
            t = g.thunk("cycle", lambda: g.force(t))
            g.force(t)
        self.assertEqual(g.cell("x", 1).name, "x")

    def test_reallocation_and_invalidation(self):
        g = Engine()

        def plus_one(x):
            return x + 1

        t = g.thunk("child", plus_one, 1)
        parent = g.thunk("parent", g.force, t)
        self.assertEqual(g.force(parent), 2)
        self.assertEqual(g.thunk("child", plus_one, 4), t)
        self.assertEqual(g.force(parent), 5)
