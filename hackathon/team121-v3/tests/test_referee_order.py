"""Small positions for the movement-order assumptions that change a tactical reply."""
from pathlib import Path
import sys
import unittest


KIT = Path(__file__).resolve().parents[3] / "player-kit"
sys.path.insert(0, str(KIT))
from engine.game import Game
from engine.maps import GameMap, validate
from engine.rules import apply_turn, compare_metrics


def place(game, seat, x, y, heading):
    beam = game.beams[seat]
    beam.x, beam.y, beam.dir = x, y, heading


class RefereeOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        markers = [[19, 19], [20, 20], [21, 21]]
        cls.board = GameMap.from_payload({
            "id": "order-fixture", "stage": "prelim", "size": 41,
            "terrain": ["." * 41] * 41, "calib": [[8, 32], [32, 8]],
            "boost_zones": [{"marker": p, "cells": [p]} for p in markers],
        })
        if validate(cls.board):
            raise ValueError(validate(cls.board))

    def test_swapping_beams_each_checks_its_destination_owner(self):
        for dest0, dest1, alive in ((0, 1, [True, True]),
                                    (0, -1, [True, False]),
                                    (-1, -1, [False, False])):
            with self.subTest(dest0=dest0, dest1=dest1):
                game = Game(self.board)
                place(game, 0, 10, 10, "R")
                place(game, 1, 11, 10, "L")
                game.owner[game.idx(11, 10)] = dest0
                game.owner[game.idx(10, 10)] = dest1
                events = game.step(["R", "L"])
                self.assertIn({"t": "collide"}, events)
                self.assertEqual([b.alive for b in game.beams], alive)

    def test_boost_second_step_can_share_a_stationary_beams_owned_cell(self):
        game = Game(self.board)
        place(game, 0, 19, 19, "R")
        place(game, 1, 22, 19, "L")
        target = game.idx(21, 19)
        game.owner[target] = 1
        events = game.step(["R", "L"])
        self.assertNotIn({"t": "collide"}, events)
        self.assertEqual([(b.x, b.y, b.alive) for b in game.beams],
                         [(21, 19, True), (21, 19, True)])
        self.assertEqual(game.trail[target], 0)

    def test_enemy_cut_on_same_step_prevents_home_closure(self):
        game = Game(self.board)
        place(game, 0, 10, 10, "R")
        place(game, 1, 9, 11, "U")
        game.owner[game.idx(11, 10)] = 0
        for x in (9, 10):
            game.trail[game.idx(x, 10)] = 0
        events = game.step(["R", "U"])
        self.assertIn({"t": "cut", "s": 1}, events)
        self.assertFalse(any(event["t"] == "close" for event in events))
        self.assertFalse(game.beams[0].alive)
        self.assertEqual(game.owner[game.idx(9, 10)], -1)

    def test_simultaneous_claims_intersection_stays_neutral(self):
        game = Game(self.board)
        # Both rings have their own returning beam. Their interiors overlap,
        # and the second ring is itself capturable by the first player.
        for seat, near, far in ((0, 4, 12), (1, 6, 10)):
            for xy in range(near, far + 1):
                for x, y in ((xy, near), (xy, far), (near, xy), (far, xy)):
                    game.owner[game.idx(x, y)] = seat
        place(game, 0, 3, 7, "R")
        place(game, 1, 7, 8, "L")
        game.trail[game.idx(3, 7)] = 0
        game.trail[game.idx(7, 8)] = 1
        events = game.step(["R", "L"])
        self.assertEqual({e["s"] for e in events if e["t"] == "close"}, {0, 1})
        self.assertEqual(game.owner[game.idx(8, 8)], -1)
        self.assertEqual(game.owner[game.idx(5, 8)], 0)
        self.assertEqual(game.owner[game.idx(6, 8)], 0)
        self.assertEqual(game.trail[game.idx(6, 8)], 1)

    def test_restart_sweeps_opposing_trail_before_final_marking(self):
        game = Game(self.board)
        game.beams[0].alive = False
        game.beams[0].respawn = 1
        game.trail[game.idx(*game.map.calib[0])] = 1
        place(game, 1, 10, 14, "D")
        events = game.step(["R", "D"])
        self.assertEqual([e["t"] for e in events], ["respawn", "down"])
        self.assertTrue(game.beams[0].alive)
        self.assertEqual(game.beams[1].respawn, 5)
        self.assertNotIn(1, game.trail)

    def test_tiebreaks_and_simultaneous_forfeit_are_distinct(self):
        metrics = {"score": [10, 10], "lead_turns": [2, 2], "time_us": [90, 110]}
        self.assertEqual(compare_metrics(metrics), (0, "time_us"))
        metrics["lead_turns"][1] += 1
        self.assertEqual(compare_metrics(metrics), (1, "lead_turns"))
        metrics["score"][0] += 1
        self.assertEqual(compare_metrics(metrics), (0, "score"))
        game = Game(self.board)
        errors = [9, 9]
        apply_turn(game, errors, ["connection", "timeout"], [200000, 200000], [False, False])
        self.assertEqual((game.winner, game.reason, errors), (None, "double_loss", [10, 10]))
        self.assertEqual(game.turn, 0)


if __name__ == "__main__":
    unittest.main()
