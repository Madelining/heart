"""Verify the published schedules, check strategy fingerprints, and rebuild result tables."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from sweep import OPT, ROOT, SEEDS, summarize_directory

SCHEDULE = {
    'baseline': ('train', ['v2/bot002', 'opt/bot002']),
    'train-first': ('train', ['v3/bot002', 'v3/bot003', 'v3/v2', 'v3/opt', 'no_attack/bot002']),
    'attack-ablation': ('train', ['no_attack/opt', 'no_attack/bot003']),
    'control': ('holdout', ['v2/bot002', 'opt/bot002']),
    'holdout': ('holdout', ['v3/bot001', 'v3/bot002', 'v3/bot003', 'v3/v2', 'v3/opt']),
    'final-train': ('train', ['v3/bot002', 'no_attack/bot002', 'v3/opt', 'no_attack/opt',
                              'v3/bot003', 'no_attack/bot003', 'v3/v2']),
    'final': ('holdout', ['v3/bot001', 'v3/bot002', 'v3/bot003', 'v3/v2', 'v3/opt']),
}


def check_group(folder, split, pairs, replay):
    seeds = SEEDS[split]
    wanted = {f"{pair.replace('/', '-')}-{seed}-s{seat}" for pair in pairs for seed in seeds
              for seat in (0, 1)}
    found = {p.parent.name for p in folder.glob('*/result.json')}
    if found != wanted:
        raise ValueError(f'{folder.name}: missing {sorted(wanted-found)}, unexpected {sorted(found-wanted)}')
    signature = None
    count = decisions = 0
    modes = Counter()
    maps = {}
    for name in sorted(wanted):
        path = folder / name
        game = json.loads((path / 'result.json').read_text(encoding='utf8'))
        board = {k: game[k] for k in ('map_sha256', 'map_style', 'defects', 'key_cells')}
        if maps.setdefault(game['seed'], board) != board:
            raise ValueError(f'Multiple maps for seed {game["seed"]}')
        src = path / 'source.json'
        candidate = next((i for i, label in enumerate(game['names']) if label in ('v3', 'no_attack')), None)
        if candidate is None:
            continue
        source = json.loads(src.read_text(encoding='utf8'))
        current = source['bots'][game['names'][candidate]]
        if signature is None:
            signature = current
        if signature != current:
            raise ValueError(f'Candidate changed at {path}')
        diag = json.loads((path / 'diagnostics.json').read_text(encoding='utf8'))[candidate]
        modes.update(diag['modes'])
        with gzip.open(path / 'turns.json.gz', 'rt', encoding='utf8') as f:
            rows = json.load(f)
        decisions += len(rows)
        count += 1
        for i in (0, 1):
            for row in rows:
                actual = row['raw_us'][i]
                status = row['status'][i]
                if status == 'timeout' and actual <= 200000:
                    raise ValueError(f'Spurious timeout in {path}')
                if status == 'ok' and actual > 200000:
                    raise ValueError(f'Uncharged timeout in {path}')
                if row['us'][i] != (200000 if status == 'timeout' else actual):
                    raise ValueError(f'Elapsed time mismatch in {path}')
    if replay:
        subprocess.run([sys.executable, str(OPT / 'tools/verification.py'), str(folder)], check=True)
    return dict(games=len(found), candidate_games=count, candidate_decisions=decisions,
                candidate_sources=signature, candidate_modes=dict(modes), maps=maps)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay', action='store_true', help='Rebuild all paired matches with original Game.step.')
    args = parser.parse_args()
    base = ROOT / 'results'
    audit = {name: check_group(base/name, split, pairs, args.replay)
             for name, (split, pairs) in SCHEDULE.items()}
    for groups, directory in [(('train-first', 'attack-ablation', 'holdout'), 'baselines/pre-fix'),
                              (('final-train', 'final'), 'bots/team121_agent')]:
        signatures = [audit[g]['candidate_sources'] for g in groups]
        if any(s != signatures[0] for s in signatures[1:]):
            raise ValueError(f'Candidate changes across {groups}.')
        # Native worktrees may convert LF to CRLF. The frozen strategies use LF.
        for name, digest in signatures[0].items():
            data = (ROOT / directory / name).read_bytes()
            if digest not in (hashlib.sha256(data).hexdigest(), hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()):
                raise ValueError(f'Published bot changed: {directory}/{name}')
    for group, related in [('train-first', ['baseline', 'attack-ablation']), ('holdout', ['control']),
                           ('final-train', ['baseline']), ('final', ['control'])]:
        for other in related:
            if audit[group]['maps'] != audit[other]['maps']:
                raise ValueError(f'Maps differ across {group} and {other}')
        summarize_directory(base / group, [base / name for name in related])
    for group in ('baseline', 'control', 'attack-ablation'):
        summarize_directory(base / group)
    destination = base / 'evidence.json'
    destination.write_text(json.dumps(audit, indent=2, sort_keys=True), encoding='utf8')
    print(f'Checked {sum(g["games"] for g in audit.values())} games. Wrote {destination}.')


if __name__ == '__main__':
    main()
