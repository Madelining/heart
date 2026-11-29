import hashlib
import os
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import sweep
from engine.game import Game
from engine.maps import generate


class OpponentRegistryTests(unittest.TestCase):
    def test_profile_environment_is_scoped_per_bot_instance(self):
        game = Game(generate(31))
        init = SimpleNamespace(map=game.map, seat=0, max_turns=600)
        old_attack = os.environ.get('TEAM121_ATTACK')
        old_intercept = os.environ.get('TEAM121_INTERCEPT')
        old_symmetry = os.environ.get('TEAM121_SYMMETRY')
        old_profile_env = {key: os.environ.get(key) for key in sweep.profile_settings('evo')}

        no_intercept = sweep.load_bot('no_intercept', init)
        self.assertTrue(no_intercept.attack)
        self.assertFalse(no_intercept.intercept)

        # The frozen v3 opponent must retain its own full attack profile even
        # when the candidate in the same match uses the no-intercept ablation.
        codex_v3 = sweep.load_bot('codex_v3', init)
        self.assertTrue(codex_v3.attack)
        # The frozen v3 predates the separate intercept switch; it must keep
        # its original attack-enabled behavior, without inheriting candidate flags.
        self.assertFalse(hasattr(codex_v3, 'intercept'))

        no_attack = sweep.load_bot('no_attack', init)
        self.assertFalse(no_attack.attack)
        self.assertFalse(no_attack.intercept)

        two_arm = sweep.load_bot('two_arm', init)
        self.assertFalse(two_arm.planner.multi_arm)
        self.assertEqual(two_arm.planner.baseline_share, 1.0)
        self.assertEqual(two_arm.planner.max_departures, 10)

        wide_two_arm = sweep.load_bot('wide_two_arm', init)
        self.assertFalse(wide_two_arm.planner.multi_arm)
        self.assertEqual(wide_two_arm.planner.max_departures, 14)

        multi_lite = sweep.load_bot('multi_lite', init)
        self.assertTrue(multi_lite.planner.multi_arm)
        self.assertAlmostEqual(multi_lite.planner.baseline_share, 0.82)

        adaptive_block = sweep.load_bot('adaptive', SimpleNamespace(
            map=Game(generate(9302)).map, seat=0, max_turns=600))
        self.assertTrue(adaptive_block.planner.adaptive_trigger)
        self.assertFalse(adaptive_block.planner.multi_arm)
        self.assertEqual(adaptive_block.planner.baseline_share, 1.0)

        adaptive_lane = sweep.load_bot('adaptive', SimpleNamespace(
            map=Game(generate(9304)).map, seat=0, max_turns=600))
        self.assertFalse(adaptive_lane.planner.adaptive_trigger)
        self.assertTrue(adaptive_lane.planner.multi_arm)

        adaptive_safe = sweep.load_bot('adaptive_no_intercept', init)
        self.assertTrue(adaptive_safe.planner.adaptive)
        self.assertFalse(adaptive_safe.intercept)

        self.assertTrue(sweep.profile_settings('evo')['TEAM121_SYMMETRY'] == '1')
        self.assertEqual(sweep.profile_settings('legacy_order')['TEAM121_SYMMETRY'], '0')
        self.assertEqual(sweep.profile_settings('symmetry_raid')['TEAM121_CONTROL'], 'raid')
        deep = sweep.load_bot('deep_search', init)
        self.assertAlmostEqual(deep.turn_budget_s, .130)
        self.assertEqual(deep.planner.max_departures, 14)
        self.assertEqual(deep.planner.extension_fronts, 6)
        self.assertAlmostEqual(deep.planner.baseline_share, .70)
        aggressive = sweep.load_bot('aggressive_intercept', init)
        self.assertEqual(aggressive.intercept_radius, 26)
        self.assertAlmostEqual(aggressive.intercept_factor, 3.0)
        self.assertAlmostEqual(aggressive.intercept_stake_factor, 1.5)
        self.assertEqual(aggressive.return_margin, 2)
        combined = sweep.load_bot('deep_aggressive', init)
        self.assertAlmostEqual(combined.turn_budget_s, .130)
        self.assertEqual(combined.intercept_route_limit, 18)
        for label, control, replan in (
                ('retain', 'retain', False), ('raid', 'raid', False),
                ('retain_replan', 'retain', True), ('replan', 'off', True),
                ('evo', 'off', False)):
            bot = sweep.load_bot(label, init)
            self.assertEqual(bot.planner.control, control)
            self.assertEqual(bot.replan_on_change, replan)
        self.assertEqual(os.environ.get('TEAM121_ATTACK'), old_attack)
        self.assertEqual(os.environ.get('TEAM121_INTERCEPT'), old_intercept)
        self.assertEqual(os.environ.get('TEAM121_SYMMETRY'), old_symmetry)
        for key, value in old_profile_env.items():
            self.assertEqual(os.environ.get(key), value, key)

    def test_both_frozen_opponents_are_registered(self):
        self.assertIn('codex_v3', sweep.BOT_DIRS)
        self.assertIn('team121_opt', sweep.BOT_DIRS)
        for label in ('two_arm', 'wide_two_arm', 'multi_lite', 'legacy_order',
                      'symmetry_raid', 'symmetry_two_arm', 'symmetry_wide',
                      'aggressive_intercept', 'deep_search', 'deep_aggressive'):
            self.assertIn(label, sweep.BOT_DIRS)
        self.assertTrue((sweep.BOT_DIRS['codex_v3'] / 'strategy.py').is_file())
        self.assertTrue((sweep.BOT_DIRS['team121_opt'] / 'strategy.py').is_file())

    def test_frozen_codex_v3_is_not_the_evolving_candidate(self):
        self.assertNotEqual(sweep.BOT_DIRS['codex_v3'], sweep.BOT_DIRS['evo'])
        self.assertEqual(sweep.BOT_DIRS['codex_v3'],
                         ROOT.parent / 'team121-v3' / 'baselines' / 'codex-v3' / 'bots' / 'team121_agent')
        baseline_hash = hashlib.sha256((sweep.BOT_DIRS['codex_v3'] / 'planner.py').read_bytes()).hexdigest()
        candidate_hash = hashlib.sha256((sweep.BOT_DIRS['evo'] / 'planner.py').read_bytes()).hexdigest()
        self.assertNotEqual(baseline_hash, candidate_hash)

    def test_profiles_share_only_the_evolving_source(self):
        self.assertEqual(sweep.BOT_DIRS['no_intercept'], sweep.BOT_DIRS['evo'])
        self.assertEqual(sweep.BOT_DIRS['no_attack'], sweep.BOT_DIRS['evo'])


if __name__ == '__main__':
    unittest.main()
