#!/usr/bin/env python3
"""Compact CS2 demo export for coaching. Python 3.11/3.12 recommended.
Install: python -m pip install demoparser2 pandas polars pyarrow
Usage: python mini_demo_parser.py match.dem --player "YourNickname"
"""
import argparse
import json
import math
from pathlib import Path
from bisect import bisect_right
from importlib.metadata import version

EVENTS = ["round_start", "round_freeze_end", "round_end", "round_officially_ended",
          "round_announce_match_start", "begin_new_match", "player_death", "player_hurt",
          "weapon_fire", "player_blind", "grenade_thrown", "flashbang_detonate",
          "smokegrenade_detonate", "smokegrenade_expired", "hegrenade_detonate",
          "inferno_startburn", "inferno_expire", "bomb_planted", "bomb_defused", "bomb_exploded"]
BASE = ["X", "Y", "Z", "pitch", "yaw", "health", "team_num", "is_alive"]
EXTRA = ["velocity_X", "velocity_Y", "velocity_Z", "last_place_name", "active_weapon_name",
         "active_weapon_ammo", "armor_value", "is_scoped", "duck_amount", "flash_duration",
         "current_equip_value", "inventory", "is_airborne", "is_warmup_period", "total_rounds_played"]


def clean(x):
    if x is None or type(x).__name__ in ("NAType", "NaTType"):
        return None
    if hasattr(x, "tolist") and not isinstance(x, (str, bytes)):
        return clean(x.tolist())
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, float):
        return round(x, 3) if math.isfinite(x) else None
    if isinstance(x, (str, int, bool)):
        return x
    return str(x)


def records(frame):
    if hasattr(frame, "to_dicts"):
        return frame.to_dicts()
    if hasattr(frame, "to_dict"):
        return frame.to_dict(orient="records")
    if isinstance(frame, list):
        return frame
    raise TypeError(f"Unsupported parser output: {type(frame)}")


def tick(row):
    return int(row["tick"])


def involves(row, player):
    return any(str(row.get(k, "")).casefold() == player.casefold()
               for k in ("user_name", "attacker_name", "assister_name", "victim_name", "player_name", "name", "thrower_name"))


def sample_ticks(events, player, rate, interval):
    """Coarse paths + fine windows around target contacts + shot samples."""
    freezes = sorted({tick(r) for r in events.get("round_freeze_end", [])})
    ends = sorted({tick(r) for r in events.get("round_end", [])})
    windows = []
    for i, start in enumerate(freezes):
        j = bisect_right(ends, start)
        if j < len(ends) and (i+1 == len(freezes) or ends[j] < freezes[i+1]):
            windows.append((start, ends[j]))
    points = set()
    for start, end in windows:
        points.update(range(start, end+1, max(1, round(interval*rate))))
        points.update((start, end, max(start, end-1)))
    # All kills are useful for opening duels and alive counts.
    for r in events.get("player_death", []):
        t = tick(r)
        points.update((t, t-1))
    for name in ("player_death", "player_hurt", "weapon_fire"):
        for r in events.get(name, []):
            if not involves(r, player):
                continue
            t = tick(r)
            if name == "weapon_fire":
                points.update((t-4, t-1, t))
            else:
                points.update(range(t-2*rate, t+rate+1, max(1, rate//16)))
                points.update((t-1, t))
    return sorted(t for t in points if t >= 0), windows


def parse(path, player, rate, interval, output):
    from demoparser2 import DemoParser
    parser = DemoParser(str(path))
    print("[1/3] Reading events...", flush=True)
    warnings = []
    try:
        result = parser.parse_events(EVENTS, player=["X", "Y", "Z", "team_num"],
                                     other=["total_rounds_played", "is_warmup_period"])
    except Exception as exc:
        warnings.append(f"Enriched events unavailable: {exc}")
        result = parser.parse_events(EVENTS)
    pairs = result.items() if isinstance(result, dict) else result
    events = {name: sorted((clean(r) for r in records(frame) if r.get("tick") is not None), key=tick)
              for name, frame in pairs}
    if not events.get("player_death"):
        raise ValueError("No player_death events found; check demo/parser compatibility.")
    if not any(involves(r, player) for name in ("player_death", "player_hurt", "weapon_fire") for r in events.get(name, [])):
        names = sorted({str(r[k]) for r in events["player_death"] for k in ("user_name", "attacker_name") if r.get(k)})
        raise ValueError(f"Player {player!r} not found. Names: {', '.join(names)}")
    ticks, windows = sample_ticks(events, player, rate, interval)
    if not windows:
        warnings.append("No complete freeze/end pairs; round-path samples unavailable.")
    print(f"[2/3] Reading {len(ticks):,} selected ticks for all players...", flush=True)
    props = BASE + EXTRA
    try:
        frame = parser.parse_ticks(props, ticks=ticks)
    except Exception as exc:
        warnings.append(f"Full tick properties unavailable: {exc}; retrying with basic properties and velocity.")
        props = BASE + ["velocity_X", "velocity_Y", "velocity_Z"]
        frame = parser.parse_ticks(props, ticks=ticks)
    # Keep columnar rows compact, and support pandas as well as Polars.
    columns = list(frame.columns)
    if hasattr(frame, "iter_rows"):
        rows = [clean(r) for r in frame.iter_rows()]
    else:
        rows = [clean(r) for r in frame.itertuples(index=False, name=None)]
    if not rows or "tick" not in columns:
        raise ValueError("No sampled player states returned by parser.")
    actual = {r[columns.index("tick")] for r in rows}
    missing = sorted(set(ticks)-actual)
    if missing:
        warnings.append(f"{len(missing)} requested ticks absent; no interpolation applied.")
    print("[3/3] Writing JSON...", flush=True)
    report = {"schema_version": 1, "demo": path.name, "header": clean(parser.parse_header()),
              "parser_version": version("demoparser2"), "player": player,
              "tick_rate_assumed": rate, "path_sample_seconds": interval,
              "notes": ["Raw event stream may include warmup, knife round, restarts or post-round kills; filter before calculating stats.",
                        "Round windows are candidate freeze-end/round-end pairs, not validated competitive rounds.",
                        "Coordinates and angles are server samples; no map collision, smoke occlusion, client visibility or actual reaction-time model.",
                        "Tick table is sampled, not complete. Missing event types/fields are not zero."],
              "warnings": warnings, "event_counts": {k: len(v) for k,v in events.items()},
              "missing_or_empty_events": [k for k in EVENTS if not events.get(k)],
              "candidate_round_windows": windows, "events": events,
              "snapshots": {"columns": columns, "rows": rows, "requested_ticks": len(ticks), "returned_ticks": len(actual)}}
    with output.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    print(f"Done: {output} ({output.stat().st_size/1024**2:.2f} MiB)")
    for w in warnings:
        print("WARNING:", w)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("demo", type=Path)
    cli.add_argument("-p", "--player", required=True, help="Player nickname exactly as recorded in the demo (case-insensitive)")
    cli.add_argument("--tick-rate", type=int, default=64)
    cli.add_argument("--interval", type=float, default=2.0, help="Coarse sample seconds")
    cli.add_argument("-o", "--output", type=Path)
    args = cli.parse_args()
    if not args.player.strip():
        cli.error("Player nickname must not be empty.")
    if not args.demo.is_file():
        cli.error(f"Demo not found: {args.demo}")
    if args.tick_rate <= 0 or not math.isfinite(args.interval) or args.interval <= 0:
        cli.error("Tick rate and interval must be positive.")
    output = args.output or args.demo.with_suffix(".analysis.json")
    if output.resolve() == args.demo.resolve():
        cli.error("Output cannot overwrite the demo.")
    parse(args.demo, args.player, args.tick_rate, args.interval, output)


if __name__ == "__main__":
    main()
