"""Paired matches on the official Game. Each match gets a fresh interpreter.

Run from any directory. Full HTTP round trips are measured separately.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from types import ModuleType, SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
OPT = ROOT.parent / 'team121-opt'
KIT = ROOT.parents[1] / 'player-kit'
sys.path.insert(0, str(OPT / 'tools'))
sys.path.insert(0, str(KIT))
import arena
from official_sweep import summarize
from engine.game import Game
from engine.maps import generate
from engine.protocol import turn_message
from engine.rules import PARAMS, apply_turn, valid_command

BOT_DIRS = {**arena.directories(KIT),
            'evo': ROOT / 'bots/team121_agent',
            'no_intercept': ROOT / 'bots/team121_agent',
            'no_attack': ROOT / 'bots/team121_agent',
            'two_arm': ROOT / 'bots/team121_agent',
            'wide_two_arm': ROOT / 'bots/team121_agent',
            'multi_lite': ROOT / 'bots/team121_agent',
            'adaptive': ROOT / 'bots/team121_agent',
            'adaptive_no_intercept': ROOT / 'bots/team121_agent',
            'retain': ROOT / 'bots/team121_agent',
            'raid': ROOT / 'bots/team121_agent',
            'retain_replan': ROOT / 'bots/team121_agent',
            'replan': ROOT / 'bots/team121_agent',
            'legacy_order': ROOT / 'bots/team121_agent',
            'symmetry_raid': ROOT / 'bots/team121_agent',
            'symmetry_two_arm': ROOT / 'bots/team121_agent',
            'symmetry_wide': ROOT / 'bots/team121_agent',
            'aggressive_intercept': ROOT / 'bots/team121_agent',
            'deep_search': ROOT / 'bots/team121_agent',
            'deep_aggressive': ROOT / 'bots/team121_agent',
            # Frozen previous v3 candidate; never edit this baseline in evo.
            'codex_v3': ROOT.parent / 'team121-v3' / 'baselines' / 'codex-v3' / 'bots' / 'team121_agent',
            # Frozen independent optimized branch.
            'team121_opt': OPT / 'bots/team121_agent'}
SEEDS = {'train': range(31, 35), 'holdout': range(801, 813)}


def hashes(directory):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(directory.glob('*.py'))}


def profile_settings(label):
    return {
        'TEAM121_SYMMETRY': '0' if label == 'legacy_order' else '1',
        'TEAM121_BUDGET_MS': '130' if label in ('deep_search', 'deep_aggressive') else '85',
        'TEAM121_RETURN_MARGIN': '2' if label in ('aggressive_intercept', 'deep_aggressive') else '1',
        'TEAM121_INTERCEPT_RADIUS': '26' if label in ('aggressive_intercept', 'deep_aggressive') else '18',
        'TEAM121_INTERCEPT_FACTOR': '3.0' if label in ('aggressive_intercept', 'deep_aggressive') else '2.0',
        'TEAM121_INTERCEPT_STAKE': '1.5' if label in ('aggressive_intercept', 'deep_aggressive') else '3.0',
        'TEAM121_INTERCEPT_ROUTE': '18' if label in ('aggressive_intercept', 'deep_aggressive') else '12',
        'TEAM121_INTERCEPT_BUDGET_MS': '10' if label in ('aggressive_intercept', 'deep_aggressive') else '5',
        'TEAM121_ATTACK': '0' if label == 'no_attack' else '1',
        'TEAM121_INTERCEPT': '0' if label in ('no_attack', 'no_intercept', 'adaptive_no_intercept') else '1',
        'TEAM121_MULTI_ARM': '0' if label in ('two_arm', 'wide_two_arm', 'symmetry_two_arm') else '1',
        'TEAM121_ADAPTIVE': '1' if label in ('adaptive', 'adaptive_no_intercept') else '0',
        'TEAM121_BASELINE_SHARE': (
            '1.0' if label in ('two_arm', 'wide_two_arm', 'symmetry_two_arm') else
            '0.82' if label in ('multi_lite', 'symmetry_wide') else
            '0.70' if label in ('deep_search', 'deep_aggressive') else '0.62'),
        'TEAM121_MAX_DEPARTURES': '14' if label in ('wide_two_arm', 'symmetry_wide', 'deep_search', 'deep_aggressive') else '10',
        'TEAM121_EXTENSION_FRONTS': '6' if label in ('deep_search', 'deep_aggressive') else '4',
        'TEAM121_CONTROL': ('retain' if label in ('retain', 'retain_replan') else
                            'raid' if label in ('raid', 'symmetry_raid') else 'off'),
        'TEAM121_REPLAN': '1' if label in ('retain_replan', 'replan') else '0',
    }


def identity(labels):
    return {'bots': {name: hashes(BOT_DIRS[name]) for name in labels},
            'profiles': {name: profile_settings(name) for name in labels},
            'engine': hashes(KIT / 'engine'), 'python': platform.python_version(),
            'runtime': platform.python_compiler(),
            'runner': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def load_class(label):
    folder = BOT_DIRS[label]
    if not (folder / 'strategy.py').is_file():
        raise ValueError(f'Missing strategy at {folder}')
    if (folder / '__init__.py').is_file():
        # A separate package per strategy keeps v3, opt and their relative
        # board/search/config imports isolated in head-to-head matches.
        package = '_entrant_' + label
        spec = importlib.util.spec_from_file_location(
            package, folder / '__init__.py', submodule_search_locations=[str(folder)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        spec.loader.exec_module(module)
        return importlib.import_module(package + '.strategy').Strategy
    return arena.load_strategy(folder)


def load_bot(label, init):
    """Instantiate each entrant with its own strategy profile.

    The legacy v3 reads these settings from os.environ during construction.
    Since both entrants share a process, scope the environment around each
    constructor so an ablation can never silently alter its opponent.
    """
    settings = profile_settings(label)
    previous = {key: os.environ.get(key) for key in settings}
    try:
        os.environ.update(settings)
        return load_class(label)(init)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def play(subject, opponent, seed, seat, folder):
    labels = [subject, opponent] if seat == 0 else [opponent, subject]
    if 'no_attack' in labels and 'v3' in labels:
        raise ValueError('Compare these profiles against the same third-party opponent.')
    if importlib.util.find_spec('sdk') is None:
        module = ModuleType('sdk')
        module.InitState = module.TurnState = SimpleNamespace
        sys.modules['sdk'] = module
    os.environ['ARENA_SEED'] = str(seed)
    os.environ.pop('ARENA_NO_BUDGET', None)
    info = identity(labels)
    if (folder / 'result.json').exists():
        old = json.loads((folder / 'source.json').read_text())
        if old != info:
            raise ValueError(f'Entrant or runtime changed; use a fresh --out: {folder}')
        return
    folder.mkdir(parents=True, exist_ok=True)
    payload = generate(seed)
    game = Game(payload)
    bots = [load_bot(name, SimpleNamespace(map=game.map, seat=i, max_turns=game.max_turns))
            for i, name in enumerate(labels)]
    errors = [0, 0]
    history = []
    modes = [Counter(), Counter()]
    while not game.done:
        data = turn_message(game)
        beams = [SimpleNamespace(**beam) for beam in data['beams']]
        commands, statuses, charged_us, raw_us = [], [], [], []
        for i, bot in enumerate(bots):
            state = SimpleNamespace(**{**data, 'beams': beams}, me=beams[i], enemy=beams[1-i],
                                    seat=i, map=game.map, game=game.copy())
            before = time.perf_counter_ns()
            try:
                command = bot.act(state)
                status = 'ok' if valid_command(command) else 'invalid'
            except Exception:
                import traceback
                with (folder / 'exception.log').open('a', encoding='utf8') as log:
                    traceback.print_exc(file=log)
                command, status = None, 'crash'
            elapsed = (time.perf_counter_ns() - before) // 1000
            if hasattr(bot, 'mode'):
                modes[i][bot.mode] += 1
            limit = PARAMS['turn_ms'] * 1000
            if elapsed > limit and status != 'crash':
                status = 'timeout'
            commands.append(command if status == 'ok' else None)
            statuses.append(status)
            raw_us.append(elapsed)
            charged_us.append(limit if status == 'timeout' else elapsed)
        apply_turn(game, errors, statuses, charged_us, [False, False])
        events = [] if game.done else game.step(commands)
        history.append(dict(cmds=commands, status=statuses, us=charged_us, raw_us=raw_us, events=events))
    result = arena.summary(game, errors, history, 'engine', seed, payload, labels)
    with gzip.open(folder / 'turns.json.gz', 'wt', encoding='utf8') as log:
        json.dump(history, log, separators=(',', ':'))
    (folder / 'source.json').write_text(json.dumps(info, indent=2), encoding='utf8')
    diagnostics = [{'modes': dict(modes[i]), 'fallback_exceptions': getattr(bot, 'faults', None),
                    'internal_deadlines': getattr(bot, 'deadlines', None),
                    'replans': getattr(bot, 'replans', None),
                    'planner_empty': getattr(bot, 'planner_empty', None),
                    'remote_frontier_empty': getattr(bot, 'remote_frontier_empty', None),
                    'local_fallbacks': getattr(bot, 'local_fallbacks', None),
                    'relocations': getattr(bot, 'relocations', None),
                    'cycle_hits': getattr(bot, 'cycle_hits', None),
                    'no_progress_turns': getattr(bot, 'no_progress_turns', None),
                    'max_no_progress_turns': getattr(bot, 'max_no_progress_turns', None)}
                   for i, bot in enumerate(bots)]
    (folder / 'diagnostics.json').write_text(json.dumps(diagnostics, indent=2), encoding='utf8')
    partial = folder / 'result.tmp'
    partial.write_text(json.dumps(result, indent=2), encoding='utf8')
    partial.replace(folder / 'result.json')


def summarize_directory(folder, also=()):
    records = []
    inputs = [path for directory in (folder, *also) for path in directory.glob('*/result.json')]
    if len({path.parent.name for path in inputs}) != len(inputs):
        raise ValueError('Overlapping pair, seed and seat across result folders')
    for path in sorted(inputs):
        subject, opponent, seed_text, seat_text = path.parent.name.rsplit('-', 3)
        seat = int(seat_text[1:])
        r = json.loads(path.read_text(encoding='utf8'))
        names = [subject, opponent] if seat == 0 else [opponent, subject]
        if r['names'] != names or r['seed'] != int(seed_text) or r['mode'] != 'engine':
            raise ValueError(f'Mismatched game identity: {path}')
        with gzip.open(path.with_name('turns.json.gz'), 'rt', encoding='utf8') as log:
            history = json.load(log)
        diag_file = path.with_name('diagnostics.json')
        diag = json.loads(diag_file.read_text()) if diag_file.exists() else [{}, {}]
        for i, side in enumerate(r['sides']):
            # Legacy logs contain referee-charged time only. At a timeout its
            # true duration is unknown, so never silently label a clipped peak.
            censored = any('raw_us' not in row and row['status'][i] == 'timeout' for row in history)
            times = [row.get('raw_us', row['us'])[i] for row in history]
            side.update(sum_ms=sum(times)/1000, max_ms=max(times, default=0)/1000,
                        censored=censored, over_200=side['timeouts'], **diag[i])
        winner = r['winner']
        if winner is None:
            winner = 'double_loss' if r['reason'] == 'double_loss' else 'draw'
        records.append(dict(r, subject=subject, opponent=opponent, seat=seat, winner=winner, status='parsed'))
    if not records:
        raise ValueError(f'No completed games: {folder}')
    rows = summarize(records)
    for row in rows:
        games = [r for r in records if (r['subject'], r['opponent']) == (row['subject'], row['opponent'])]
        row['map_count'] = len({g['map_sha256'] for g in games})
        row['styles'] = ','.join(sorted({g['map_style'] for g in games}))
        row['double_loss'] = sum(g['reason'] == 'double_loss' for g in games)
        for name, who in [('our', 0), ('their', 1)]:
            sides = [g['sides'][who ^ g['seat']] for g in games]
            for key in ['errors', 'timeouts', 'crash', 'connections']:
                row[f'{name}_{key}'] = sum(side[key] for side in sides)
            for key in ['fallback_exceptions', 'internal_deadlines', 'planner_empty',
                        'remote_frontier_empty', 'local_fallbacks', 'relocations', 'cycle_hits']:
                values = [side.get(key) for side in sides]
                row[f'{name}_{key}'] = sum(values) if all(v is not None for v in values) else None
            values = [side.get('max_no_progress_turns') for side in sides]
            row[f'{name}_max_no_progress_turns'] = max(values) if all(v is not None for v in values) else None
            row[f'{name}_timing_censored'] = any(side['censored'] for side in sides)
    with (folder / 'summary.csv').open('w', newline='', encoding='utf8') as out:
        w = csv.DictWriter(out, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    paired = {}
    by_seed = {}
    for record in records:
        key = (record['subject'], record['opponent'], record['seed'])
        by_seed.setdefault(key, {})[record['seat']] = record
    for (subject, opponent, seed), seats in sorted(by_seed.items()):
        if set(seats) != {0, 1}:
            continue
        margins = [seats[seat]['sides'][seat]['score']
                   - seats[seat]['sides'][1-seat]['score'] for seat in (0, 1)]
        wins = sum(seats[seat]['winner'] == seat for seat in (0, 1))
        draws = sum(seats[seat]['winner'] == 'draw' for seat in (0, 1))
        entry = paired.setdefault(f'{subject}_vs_{opponent}', {
            'subject': subject, 'opponent': opponent, 'complete_seeds': 0,
            'by_seed': [], 'wins': 0, 'draws': 0, 'losses': 0})
        entry['complete_seeds'] += 1
        entry['wins'] += wins
        entry['draws'] += draws
        entry['losses'] += 2 - wins - draws
        entry['by_seed'].append({'seed': seed, 'seat0_margin': margins[0],
                                 'seat1_margin': margins[1],
                                 'paired_mean_margin': sum(margins) / 2})
    for entry in paired.values():
        values = [row['paired_mean_margin'] for row in entry['by_seed']]
        entry['mean_paired_margin'] = sum(values) / len(values) if values else None
        entry['min_paired_margin'] = min(values) if values else None
    (folder / 'paired.json').write_text(json.dumps(paired, indent=2), encoding='utf8')
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--pairs', nargs='+', default=['v3/bot002'])
    parser.add_argument('--split', choices=SEEDS, default='train')
    parser.add_argument('--seeds', type=int, nargs='+')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--summary-only', action='store_true')
    parser.add_argument('--also', type=Path, nargs='+', default=[],
                        help='Include separate control folders in paired comparisons and summary.')
    parser.add_argument('--one', nargs=4, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        subject, opponent, seed, seat = args.one
        play(subject, opponent, int(seed), int(seat), args.out)
        return
    if not args.summary_only:
        seeds = args.seeds or SEEDS[args.split]
        pairs = [p.split('/') for p in args.pairs]
        if any(len(p) != 2 or p[0] == p[1] or any(name not in BOT_DIRS for name in p) for p in pairs):
            parser.error('Choose two distinct named entrants per pair: ' + ', '.join(BOT_DIRS))
        if args.jobs < 1 or len(set(seeds)) != len(seeds) or len(set(args.pairs)) != len(pairs):
            parser.error('Seed/pair duplicates or invalid worker count.')

        def run(job):
            subject, opponent, seed, seat = job
            dest = args.out / f'{subject}-{opponent}-{seed}-s{seat}'
            subprocess.run([sys.executable, str(Path(__file__).resolve()), '--out', str(dest),
                            '--one', subject, opponent, str(seed), str(seat)], check=True, timeout=360)
            print(dest.name, flush=True)

        jobs = [(a, b, seed, seat) for seed in seeds for a, b in pairs for seat in [0, 1]]
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(run, jobs))
    args.out.mkdir(parents=True, exist_ok=True)
    for row in summarize_directory(args.out, args.also):
        print(row['subject'], row['opponent'], row['wins'], row['draws'], row['losses'],
              round(row['score_diff'], 2), 'max_ms', row['our_max_ms'], flush=True)


if __name__ == '__main__':
    main()
