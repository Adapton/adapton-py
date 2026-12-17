"""Check reachability at the end of a trial, independently of GC scheduling."""
import gc
import runpy
import sys
import unittest
import weakref
from pathlib import Path
from unittest.mock import patch

from adapton import Engine


class Block(list):
    """A real input block that can be watched without retaining it."""


class LifetimeTests(unittest.TestCase):
    def setUp(self):
        was_enabled = gc.isenabled()
        self.addCleanup(gc.enable if was_enabled else gc.disable)
        gc.disable()

    @unittest.skipUnless(sys.implementation.name == "cpython", "requires reference counting")
    def test_disposable_sort_drops_graph_and_inputs(self):
        sort = runpy.run_path(str(Path(__file__).resolve().parents[1] / "bench/main.py"))
        incremental = sort["incremental"]
        engines = []
        inputs = []

        def make_engine():
            g = Engine(history=logging)
            engines.append(weakref.ref(g))
            return g

        def trial(cap, fail):
            blocks = [Block(range(j, j + 256)) for j in range(0, 4096, 256)]
            replacement = Block([-1] + blocks[2][1:])
            inputs.extend(weakref.ref(b) for b in blocks + [replacement])
            edits = [(2, replacement), (0, blocks[0])]
            if fail:
                edits.append((len(blocks), replacement))
                with self.assertRaises(IndexError):
                    incremental(blocks, edits, cap)
                return
            rows = incremental(blocks, edits, cap)
            self.assertEqual(rows, [r[:cap] for r in sort["plain"](blocks, edits)])
            return rows

        # Keep all returned rows alive. No manual collection may mask a cycle.
        outputs = []
        with patch.dict(incremental.__globals__, Engine=make_engine), patch.object(
            gc, "collect", side_effect=AssertionError("trial forced collection")
        ):
            for logging in (False, True):
                for cap in (256, 409, 4096):
                    for fail in (False, True):
                        with self.subTest(history=logging, cap=cap, failure=fail):
                            engines.clear()
                            inputs.clear()
                            outputs.append(trial(cap, fail))
                            self.assertFalse(gc.isenabled())
                            self.assertEqual(len(engines), 1)
                            self.assertIsNone(engines[0](), "trial retained its engine")
                            self.assertTrue(all(r() is None for r in inputs), "trial retained input blocks")

    def test_reusable_engine_survives_collection_then_becomes_collectible(self):
        def session(logging):
            g = Engine(history=logging)
            x = g.cell("x", Block([1]))
            t = g.thunk("t", lambda: g.get(x)[0])
            self.assertEqual(g.force(t), 1)
            gc.collect()
            g.put(x, Block([2]))
            self.assertEqual(g.force(t), 2)
            return weakref.ref(g), weakref.ref(g.peek(x)), g.history()

        for logging in (False, True):
            engine, payload, snapshot = session(logging)
            gc.collect()
            self.assertIsNone(engine())
            self.assertIsNone(payload())
            self.assertEqual(bool(snapshot["events"]), logging)
