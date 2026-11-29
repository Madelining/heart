# Frozen Codex v3 baseline provenance

This directory is the immutable opponent snapshot for the earlier Codex-authored team121 v3 submission.

- Repository: `Madelining/heart`
- Source commit: `d82861b6012943588eb929e52821dae5aa45e39c`
- Commit message: `Ship paired league runs, verified referee replays and reproducible SDK checks`
- Author: Codex
- Original source directory: `hackathon/team121-v3/bots/team121_agent`
- Snapshot directory: `hackathon/team121-v3/baselines/codex-v3/bots/team121_agent`

The original Codex planner is intentionally retained here. Later changes to the evolving candidate—including the three/four-arm expansion and heading-aware departure search—must not be copied into this directory.

Key Git blob IDs from the source commit:

| File | Git blob SHA |
|---|---|
| `planner.py` | `b315a3e29f7075721efd6f419d94db5b719e4f29` |
| `strategy.py` | `dd6fd022de7bea3c7c1092ba0bd26727a1c79a7b` |
| `tactics.py` | `a2901402bf639dd48f59a75616d622de31dd5bcd` |
| `__init__.py` | `49e89a06bd964b7527c8d281007f62e8c42af3f8` |
| `bot.json` | `bad837594b08808f31d6668c58f6438bbd9bc683` |
| `requirements.txt` | `821e76faacc895bd2f29b914c67b339d3264abc8` |

The frozen baseline is used only as an opponent. Do not edit it to tune the candidate.
