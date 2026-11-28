import random
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / 'player-kit'))
sys.path.insert(0, str(ROOT / 'bots' / 'team121_agent'))
from engine.game import Game
from engine.maps import generate
from planner import Planner


class PlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.map = generate(31)

    def test_flood_and_edges_match_referee_on_fragmented_ownership(self):
        rng = random.Random(2121)
        game = Game(self.map)
        for k, terrain in enumerate(game.map.tiles):
            if game.map.base[k] < 0 and terrain != '#':
                game.owner[k] = rng.choice((-1, -1, 0, 1))
                if game.owner[k] < 0 and rng.random() < .15:
                    game.trail[k] = rng.randrange(2)
        for side in (0, 1):
            planner = Planner(game.map, side)
            own = sum(bit for bit, s in zip(planner.bits, game.owner) if s == side)
            ribbon = sum(bit for bit, s in zip(planner.bits, game.trail) if s == side)
            claim = sum(1 << k for k in game.fill_cells(side))
            self.assertEqual(claim, planner._flood_claim(own, ribbon))
            self.assertEqual(game.score(side), planner._score(own, side))

    def test_routes_complete_using_actual_engine(self):
        for side in (0, 1):
            game = Game(self.map)
            planner = Planner(game.map, side)
            opponent = game.beams[1-side]
            opponent.alive, opponent.respawn = False, 1000
            for _ in range(5):
                route = planner.plan(game, [100]*planner.cells, time.perf_counter()+.09)
                self.assertTrue(route)
                closed = False
                for d in route:
                    cmds = ['U', 'D']
                    cmds[side] = d
                    events = game.step(cmds)
                    self.assertTrue(game.beams[side].alive)
                    closed |= any(e['t'] == 'close' and e['s'] == side for e in events)
                self.assertTrue(closed)
                if side in game.trail:  # closure can be the first boost substep
                    break

    def test_expired_deadline_and_one_remaining_turn(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        self.assertEqual([], planner.plan(game, [40]*planner.cells, 0))
        game.turn = game.max_turns - 1
        self.assertEqual([], planner.plan(game, [40]*planner.cells, time.perf_counter()+.04))


if __name__ == '__main__':
    unittest.main()
