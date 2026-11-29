import os
import random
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
from planner import Planner
from tactics import TurnGraph
from strategy import Strategy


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

    def test_return_bfs_recovers_when_greedy_choice_dead_ends(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        floor = [k for k, tile in enumerate(game.map.tiles)
                 if tile != '#' and game.map.base[k] < 0]
        start, dead, branch, bend, home, ribbon_cell = floor[:6]
        own = 1 << home
        empty = (None, None, None, None)
        edges = [empty for _ in range(planner.cells)]

        def connect(source, direction, target):
            row = list(edges[source])
            row[direction] = (target, target, planner.bits[target])
            edges[source] = tuple(row)

        # Greedy is attracted to the dead-end at direction U. BFS must find
        # the alternative R -> D -> L route back to owned territory.
        connect(start, 0, dead)
        connect(start, 1, branch)
        connect(branch, 2, bend)
        connect(bend, 3, home)
        planner.steps = edges
        distance = [100] * planner.cells
        distance[dead] = 0
        distance[branch] = 10
        initial = (start, (0,), 1 << ribbon_cell, 100, False)
        result = planner._return(
            initial, own, distance, [100] * planner.cells, 0, 8,
            deadline=time.perf_counter() + 0.5)
        self.assertIsNotNone(result)
        self.assertEqual(result[0], (0, 1, 2, 3))
        self.assertTrue(result[1] & (1 << ribbon_cell))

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


    def test_departure_search_is_180_degree_rotation_equivariant(self):
        old = {key: os.environ.get(key) for key in
               ("TEAM121_SYMMETRY", "TEAM121_CONTROL", "TEAM121_MULTI_ARM")}
        os.environ["TEAM121_SYMMETRY"] = "1"
        os.environ["TEAM121_CONTROL"] = "off"
        os.environ["TEAM121_MULTI_ARM"] = "1"
        try:
            for seed in (31, 9501, 9502, 9503, 9504):
                game = Game(generate(seed))
                graph = TurnGraph(game.map)
                starts_by_side = []
                for side in (0, 1):
                    enemy = 1 - side
                    start = game.idx(*game.map.calib[side])
                    enemy_start = game.idx(*game.map.calib[enemy])
                    heading = 0 if side == 0 else 2
                    enemy_heading = 0 if enemy == 0 else 2
                    reach = graph.arrival(enemy_start, enemy_heading)
                    planner = Planner(game.map, side)
                    starts = planner._departures(
                        game, start, heading, reach, time.perf_counter() + 1.0)
                    starts_by_side.append(starts)
                rotated = [
                    (planner.cells - 1 - cell, (direction + 2) % 4,
                     tuple((move + 2) % 4 for move in route))
                    for cell, direction, route in starts_by_side[0]
                ]
                self.assertEqual(rotated, starts_by_side[1], f"seed={seed}")
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_initial_strategy_action_is_rotation_equivariant(self):
        old = {key: os.environ.get(key) for key in
               ("TEAM121_SYMMETRY", "TEAM121_CONTROL", "TEAM121_MULTI_ARM")}
        os.environ["TEAM121_SYMMETRY"] = "1"
        os.environ["TEAM121_CONTROL"] = "off"
        os.environ["TEAM121_MULTI_ARM"] = "1"
        rotate = {"U": "D", "R": "L", "D": "U", "L": "R"}
        try:
            for seed in (31, 9501, 9502):
                game = Game(generate(seed))
                scores = [game.score(0), game.score(1)]
                choices = []
                for side in (0, 1):
                    strategy = Strategy(SimpleNamespace(
                        map=game.map, seat=side, max_turns=game.max_turns))
                    state = SimpleNamespace(
                        game=game.copy(), turn=game.turn, score=scores)
                    choices.append(strategy.act(state))
                self.assertEqual(rotate[choices[0]], choices[1], f"seed={seed}")
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_expired_deadline_and_one_remaining_turn(self):
        game = Game(self.map)
        planner = Planner(game.map, 0)
        self.assertEqual([], planner.plan(game, [40]*planner.cells, 0))
        game.turn = game.max_turns - 1
        self.assertEqual([], planner.plan(game, [40]*planner.cells, time.perf_counter()+.04))


if __name__ == '__main__':
    unittest.main()
