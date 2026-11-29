import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import sweep


class OpponentRegistryTests(unittest.TestCase):
    def test_team121_opt_is_explicitly_registered(self):
        self.assertIn('team121_opt', sweep.BOT_DIRS)
        self.assertEqual(
            sweep.BOT_DIRS['team121_opt'],
            sweep.OPT / 'bots' / 'team121_agent',
        )
        self.assertTrue((sweep.BOT_DIRS['team121_opt'] / 'strategy.py').is_file())

    def test_codex_v3_is_the_frozen_original_submission(self):
        self.assertIn('codex_v3', sweep.BOT_DIRS)
        baseline = sweep.BOT_DIRS['codex_v3']
        candidate = sweep.BOT_DIRS['v3']
        self.assertEqual(
            baseline,
            ROOT / 'baselines' / 'codex-v3' / 'bots' / 'team121_agent',
        )
        self.assertTrue((baseline / 'strategy.py').is_file())
        old_planner = hashlib.sha256((baseline / 'planner.py').read_bytes()).hexdigest()
        new_planner = hashlib.sha256((candidate / 'planner.py').read_bytes()).hexdigest()
        self.assertNotEqual(old_planner, new_planner)


    def test_legacy_opt_alias_is_preserved(self):
        self.assertIn('opt', sweep.BOT_DIRS)
        self.assertEqual(sweep.BOT_DIRS['team121_opt'], sweep.BOT_DIRS['opt'])


if __name__ == '__main__':
    unittest.main()
