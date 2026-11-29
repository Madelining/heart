import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import sweep


class OpponentRegistryTests(unittest.TestCase):
    def test_both_frozen_opponents_are_registered(self):
        self.assertIn('codex_v3', sweep.BOT_DIRS)
        self.assertIn('team121_opt', sweep.BOT_DIRS)
        self.assertTrue((sweep.BOT_DIRS['codex_v3'] / 'strategy.py').is_file())
        self.assertTrue((sweep.BOT_DIRS['team121_opt'] / 'strategy.py').is_file())

    def test_frozen_codex_v3_is_not_the_evolving_candidate(self):
        self.assertNotEqual(sweep.BOT_DIRS['codex_v3'], sweep.BOT_DIRS['evo'])
        self.assertEqual(sweep.BOT_DIRS['codex_v3'],
                         ROOT.parent / 'team121-v3' / 'bots' / 'team121_agent')

    def test_profiles_share_only_the_evolving_source(self):
        self.assertEqual(sweep.BOT_DIRS['no_intercept'], sweep.BOT_DIRS['evo'])
        self.assertEqual(sweep.BOT_DIRS['no_attack'], sweep.BOT_DIRS['evo'])


if __name__ == '__main__':
    unittest.main()
