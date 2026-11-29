"""Play both seats through the official HTTP referee and verify both replays."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
OPT = ROOT.parent / "team121-opt"
sys.path.insert(0, str(OPT / "tools"))
import arena


def fingerprint(directory):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.glob("*.py"))}


def play(kit, mode, opponent, seed, seat, target):
    from engine.maps import generate

    target.mkdir(parents=True, exist_ok=False)
    names = ["v3", opponent] if seat == 0 else [opponent, "v3"]
    folders = {**arena.directories(kit), "v3": ROOT / "bots/team121_agent"}
    source = {name: fingerprint(folders[name]) for name in names}
    probes = {folders[name].resolve(): [] for name in names}

    def measure(client):
        class TimedClient(client):
            def turn(self, run_id, message, limit_s):
                started = time.perf_counter_ns()
                reply = super().turn(run_id, message, limit_s)
                elapsed = (time.perf_counter_ns() - started) // 1000
                # The referee later sets timeout/connection to exactly 200,000 µs.
                probes[self.directory.resolve()].append((message["turn"], reply[3], elapsed))
                return reply
        return TimedClient

    payload = generate(seed)
    game, errors, history = arena.http_game(kit, names, payload, target, native=mode == "native",
                                            bot_dirs=folders, client_adapter=measure)
    if source != {name: fingerprint(folders[name]) for name in names}:
        raise RuntimeError("Bot sources changed during the match")
    raw = [probes[folders[name].resolve()] for name in names]
    referee_turns = [row["turn"] for row in history]
    if any([t[0] for t in stream] != referee_turns for stream in raw):
        raise RuntimeError("HTTP timing samples do not match the referee log")
    result = arena.summary(game, errors, history, "http" if mode == "native" else "http-compat",
                           seed, payload, names)
    measurements = [{}, {}]
    for s, stream in enumerate(raw):
        for field, column in (("transport", 1), ("wall", 2)):
            samples = [row[column] for row in stream]
            measurements[s][field + "_sum_us"] = sum(samples)
            measurements[s][field + "_max_us"] = max(samples, default=0)
    metadata = dict(v3_seat=seat, replay_verified=True, python=platform.python_version(),
                    timing=measurements, bot_sha256=source, engine_sha256=fingerprint(kit / "engine"))
    with gzip.open(target / "rtt.jsonl.gz", "wt", encoding="utf8") as f:
        for i, turn in enumerate(referee_turns):
            fields = {"turn": turn, "transport_us": [s[i][1] for s in raw],
                      "wall_us": [s[i][2] for s in raw]}
            f.write(json.dumps(fields, separators=(",", ":")) + "\n")
    (target / "http.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    (target / "result.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    side = result["sides"][seat]
    print(f"seed={seed} v3 seat={seat} turns={game.turn} score={side['score']}-"
          f"{result['sides'][1-seat]['score']} errors={side['errors']} "
          f"wall_max={measurements[seat]['wall_max_us'] / 1000:.3f} ms", flush=True)
    return game.turn == 600 and side["errors"] == 0 and side["crash"] == 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, default=ROOT.parents[1] / "player-kit")
    p.add_argument("--mode", choices=("compat", "native"), default="compat")
    p.add_argument("--opponent", choices=("bot001", "bot002", "bot003", "opt", "v2"), required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    kit = args.kit.resolve()
    if args.mode == "native" and not (kit / "sdk/submission.py").is_file():
        p.error("native mode requires the original player-kit/sdk/submission.py; supply --kit")
    sys.path.insert(0, str(kit))
    os.environ["ARENA_SEED"] = str(args.seed)
    os.environ.pop("ARENA_NO_BUDGET", None)
    os.environ.pop("TEAM121_ATTACK", None)
    targets = [args.out / f"v3-{args.opponent}-{args.seed}-s{s}" for s in (0, 1)]
    if any(target.exists() for target in targets):
        p.error("choose a fresh output path for this pair")
    passed = [play(kit, args.mode, args.opponent, args.seed, s, target)
              for s, target in enumerate(targets)]
    return 0 if all(passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
