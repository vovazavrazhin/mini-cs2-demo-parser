# Mini CS2 Demo Parser

A small command-line tool that exports CS2 `.dem` files to JSON for match review and coaching. No database, Docker or FACEIT API key required.

## Installation

Python 3.11 or 3.12 recommended.

```bash
python -m pip install -r requirements.txt
```

## Usage

```bash
python mini_demo_parser.py "match.dem" --player "YourNickname"
```

`--player` (or `-p`) is required. Use the nickname recorded in the demo; matching is case-insensitive. If the player is not found, the tool lists names extracted from death events.

By default, the output is `match.analysis.json` next to the demo. To customize the path:

```bash
python mini_demo_parser.py "match.dem" -p "YourNickname" -o report.json
```

Other options: `--tick-rate` (default 64), `--interval` (default 2 seconds), `--help`.

## Export

JSON includes raw game events, candidate round windows, and sampled player states (coordinates, view angles, movement and inventory when supported). The selected player determines high-resolution sampling around contacts; snapshots still include all players. The JSON schema is unchanged from the original parser.

## Limitations

Raw events may include warmup, knife rounds and post-round events. The export is sampled, not a complete tick stream. It does not reconstruct map collision, smoke occlusion, client visibility or exact reaction times. Missing fields are not zero. Dependencies and parser compatibility may vary with CS2 updates.

**Privacy:** Demo and analysis files contain player nicknames, Steam IDs and game events. Do not publish these files without permission. The included `.gitignore` excludes common demo and generated report files.
