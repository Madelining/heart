import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / 'player-kit'))
sys.path.insert(0, str(ROOT / 'bots' / 'team121_agent'))

from engine.game import Game
from engine.maps import generate
from strategy import Strategy
from tactics import DIRECTIONS


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(generate(31))
        self.strategy = Strategy(SimpleNamespace(
            map=self.game.map, seat=0, max_turns=self.game.max_turns))

    def test_remote_frontier_returns_a_safe_route_inside_owned_cells(self):
        game = self.game
        game.beams[1].alive = False
        game.beams[1].respawn = 1000
        me = game.beams[0]
        p = game.idx(me.x, me.y)
        heading = DIRECTIONS.index(me.dir)
        allowed = self.strategy.graph.safe_moves(game, 0, p, heading)
        reach = [255] * len(game.owner)

        result = self.strategy._remote_frontier(
            game, p, heading, allowed, reach, game.max_turns,
            time.perf_counter() + 0.05)
        self.assertIsNotNone(result)
        route, target = result
        self.assertTrue(route)
        self.assertIn(route[0], allowed)
        self.assertNotEqual(target, p)

        sim = game.copy()
        for command in route:
            here = sim.idx(sim.beams[0].x, sim.beams[0].y)
            path = self.strategy.graph.edges[here][command]
            self.assertTrue(path)
            self.assertTrue(all(sim.owner[k] == 0 for k in path))
            self.assertTrue(all(sim.trail[k] == -1 for k in path))
            sim.step([DIRECTIONS[command], None])
            self.assertTrue(sim.beams[0].alive)

    def test_empty_planner_uses_relocation_before_local_patrol(self):
        game = self.game
        game.beams[1].alive = False
        game.beams[1].respawn = 1000
        self.strategy.planner.plan = lambda *args, **kwargs: []
        me = game.beams[0]
        p = game.idx(me.x, me.y)
        heading = DIRECTIONS.index(me.dir)
        allowed = self.strategy.graph.safe_moves(game, 0, p, heading)
        state = SimpleNamespace(turn=1, score=[game.score(0), game.score(1)])
        command = self.strategy._choose(
            game, state, p, heading, game.idx(*game.map.calib[1]),
            allowed, time.perf_counter() + 0.08)
        self.assertIn(command, allowed)
        self.assertEqual(self.strategy.mode, "relocate")
        self.assertEqual(self.strategy.relocations, 1)
        self.assertEqual(self.strategy.local_fallbacks, 0)


if __name__ == '__main__':
    unittest.main()
