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

    def test_legacy_opt_alias_is_preserved(self):
        self.assertIn('opt', sweep.BOT_DIRS)
        self.assertEqual(sweep.BOT_DIRS['team121_opt'], sweep.BOT_DIRS['opt'])


if __name__ == '__main__':
    unittest.main()
