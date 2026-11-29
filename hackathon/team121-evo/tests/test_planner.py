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

    def test_departures_keep_heading_in_the_search_state(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        here = game.idx(*game.map.calib[0])
        floor = [k for k, tile in enumerate(game.map.tiles)
                 if tile != '#' and game.map.base[k] < 0 and k != here]
        a, b, c, d, k, first, last = floor[:7]

        # Two owned routes reach k. The first arrives facing down, where an
        # upward exit is forbidden; the second arrives facing right, where it
        # is legal. A cell-only visited set incorrectly loses this state.
        game.owner = [-1 if tile == '#' else 0 for tile in game.map.tiles]
        game.owner[first] = game.owner[last] = -1
        empty = (None, None, None, None)
        edges = [empty for _ in range(planner.cells)]

        def connect(source, direction, one, two):
            row = list(edges[source])
            row[direction] = (one, two, planner.bits[one] | planner.bits[two])
            edges[source] = tuple(row)

        connect(here, 0, a, a)
        connect(here, 1, c, c)
        connect(a, 1, b, b)
        connect(b, 2, k, k)       # arrival heading: down
        connect(c, 2, d, d)
        connect(d, 1, k, k)       # arrival heading: right
        connect(k, 0, first, last)
        planner.steps = edges

        starts = planner._departures(game, here, 0, [40] * planner.cells, float('inf'))
        self.assertIn((k, 0, (1, 2, 1)), starts)

    def test_control_value_distinguishes_stolen_and_vulnerable_neutral(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        n = planner.n
        planner.stars = 0
        a = 1 << (2*n+2)
        b = 1 << (2*n+3)
        planner.control = "retain"
        self.assertLess(planner._control_value(a, 0, a, a, 0.0), 0)
        self.assertGreater(planner._control_value(b, b, a, a, 0.0), 0)
        self.assertEqual(planner._control_value(a, 0, a, b, 0.0), 0)
        planner.control = "raid"
        self.assertGreater(planner._control_value(b, b, a, a, 1.0),
                           planner._control_value(b, b, a, a, 0.0))

    def test_dilate_does_not_wrap_rows(self):
        planner = Planner(Game(self.map).map, 0)
        n = planner.n
        self.assertEqual(planner._dilate(1 << (n-1), 1),
                         (1 << (n-1)) | (1 << (n-2)) | (1 << (2*n-1)))

    def test_return_stops_at_expired_deadline(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        own = sum(bit for bit, side in zip(planner.bits, game.owner) if side == 0)
        here = game.idx(game.beams[0].x, game.beams[0].y)
        reach = [100] * planner.cells
        initial, preferred = None, 0
        for direction, step in enumerate(planner.steps[here]):
            if step is None:
                continue
            candidate = planner._outward(
                game, here, direction, 3, own, reach,
                (here, (), 0, 10000, False))
            if candidate[1] and candidate[2] and not candidate[4]:
                initial, preferred = candidate, direction ^ 2
                break
        self.assertIsNotNone(initial)
        self.assertIsNone(planner._return(
            initial, own, planner._home_field(game.owner), reach,
            preferred, 57, deadline=0))

    def test_expired_deadline_and_one_remaining_turn(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        self.assertEqual([], planner.plan(game, [40]*planner.cells, 0))
        game.turn = game.max_turns - 1
        self.assertEqual([], planner.plan(game, [40]*planner.cells, time.perf_counter()+.04))


if __name__ == '__main__':
    unittest.main()
