from collections import deque
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1] / "player-kit"))
sys.path.insert(0, str(PROJECT / "bots"))
from engine.game import Game
from engine.maps import GameMap, generate
from team121_agent.tactics import DIRECTIONS, TurnGraph


class TacticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = generate(31)
        cls.board = GameMap.from_payload(cls.payload)
        cls.grid = TurnGraph(cls.board)

    def test_threat_field_agrees_with_oriented_bfs(self):
        board = self.board
        for coord, facing in [(board.calib[0], 0), (board.boost_zones[0].marker, 2)]:
            x, y = coord
            start = y * board.size + x
            expected = [255] * self.grid.cells
            expected[start] = 0
            seen = {(x, y, facing)}
            q = deque([(x, y, facing, 0)])
            while q:
                x, y, heading, t = q.popleft()
                for d, (dx, dy) in enumerate(((0,-1), (1,0), (0,1), (-1,0))):
                    if d == (heading ^ 2):
                        continue
                    nx, ny = x, y
                    for _ in range(board.move_steps(x, y)):
                        nx, ny = nx + dx, ny + dy
                        if not (0 <= nx < board.size and 0 <= ny < board.size) or board.terrain[ny][nx] == "#":
                            break
                        k = ny * board.size + nx
                        expected[k] = min(expected[k], t + 1)
                    else:
                        if (nx, ny, d) not in seen:
                            seen.add((nx, ny, d))
                            q.append((nx, ny, d, t + 1))
            self.assertEqual(list(self.grid.arrival(start, facing)), expected)

    def test_boost_touch_before_endpoint_and_reset(self):
        g = Game(self.board)
        start = g.idx(*self.board.boost_zones[0].marker)
        d = next(d for d, path in enumerate(self.grid.edges[start]) if len(path) == 2)
        first, last = self.grid.edges[start][d]
        g.trail[last] = 0
        self.assertNotIn(d, self.grid.safe_moves(g, 0, start, d))
        g.owner[first] = 0
        self.assertIn(d, self.grid.safe_moves(g, 0, start, d))
        self.assertEqual(self.grid.route(g, 0, start, d, {first}, [d], 1, float("inf")), [d])

    def test_sdk_inactive_and_invalid_state(self):
        from team121_agent.strategy import Strategy
        g = Game(self.board)
        bot = Strategy(SimpleNamespace(map=self.board, seat=1, max_turns=600))
        g.beams[1].alive = False
        self.assertEqual(bot.act(SimpleNamespace(game=g)), "D")
        self.assertEqual(bot.faults, 0)
        self.assertIn(bot.act(None), DIRECTIONS)
        self.assertEqual(bot.faults, 1)

    def test_contact_uses_real_owner_and_preserves_game(self):
        from team121_agent.strategy import Strategy
        g = Game(self.board)
        # Locate an ordinary horizontal corridor with a clear north escape.
        n = self.grid.n
        p = next(k for k in range(n+2, n*n-n-2) if k % n < n-3 and
                 all(self.board.tiles[j] == "." and self.board.move_steps(j%n,j//n)==1
                     for j in (k,k+1,k+2,k-n)))
        a,b = g.beams
        a.x,a.y,a.dir = p%n,p//n,"R"
        b.x,b.y,b.dir = (p+2)%n,(p+2)//n,"L"
        g.owner[p+1] = 1
        bot = Strategy(SimpleNamespace(map=self.board, seat=0, max_turns=600))
        self.assertEqual(bot._duel(g,[1,0],float("inf")), [0])
        self.assertTrue(a.alive and b.alive)
        self.assertEqual(g.turn, 0)

    def test_guaranteed_second_substep_cut_interrupts_cached_route(self):
        from team121_agent.strategy import Strategy
        for can_close in (False, True):
            with self.subTest(enemy_can_close_on_substep_one=can_close):
                g = Game(self.board)
                a, b = g.beams
                a.x, a.y, a.dir = 8, 7, 'R'
                b.x, b.y, b.dir = 10, 14, 'D'
                p = g.idx(8, 7)
                self.assertEqual(self.grid.edges[p][1], (g.idx(9, 7), g.idx(10, 7)))
                g.trail[p] = 0
                for y in range(7, 15):
                    g.trail[g.idx(10, y)] = 1
                if can_close:
                    g.owner[g.idx(10, 15)] = 1
                for reply in DIRECTIONS:
                    sim = g.copy()
                    sim.step(['R', reply])
                    self.assertTrue(sim.beams[0].alive)
                    self.assertEqual(sim.beams[1].alive, can_close and reply in ('D', 'U'))
                bot = Strategy(SimpleNamespace(map=self.board, seat=0, max_turns=600))
                bot.attack = True
                bot.plan = [DIRECTIONS.index('U')]
                bot.expected = (p, DIRECTIONS.index('R'))
                state = SimpleNamespace(game=g, turn=1, score=[g.score(0), g.score(1)])
                self.assertEqual(bot.act(state), 'U' if can_close else 'R')
                self.assertEqual(bot.faults, 0)


    def test_attack_and_intercept_switches_are_independent(self):
        from team121_agent.strategy import Strategy
        init = SimpleNamespace(map=self.board, seat=0, max_turns=600)
        with patch.dict("os.environ", {"TEAM121_ATTACK": "1", "TEAM121_INTERCEPT": "0"}):
            bot = Strategy(init)
            self.assertTrue(bot.attack)
            self.assertFalse(bot.intercept)
        with patch.dict("os.environ", {"TEAM121_ATTACK": "0", "TEAM121_INTERCEPT": "1"}):
            bot = Strategy(init)
            self.assertFalse(bot.attack)
            self.assertFalse(bot.intercept)


if __name__ == "__main__":
    unittest.main()
