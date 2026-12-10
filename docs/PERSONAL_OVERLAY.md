# The personal overlay (`personal/`)

Lantern Farm runs fully on the generic defaults in this repository. If you
want to keep your own farm, settings and touches apart from the code, make a
folder called `personal/` next to `cli.py`. It is gitignored, so nothing in it
is ever committed or pushed.

The game looks for the overlay once, at start-up. If `personal/` exists (or
the `LANTERN_FARM_PERSONAL` environment variable names a folder), private
files are read from and written to that folder instead of the repository root.
If it does not exist, nothing changes.

## What goes there

| Path | What it is |
|---|---|
| `personal/config.local.json` | Your config: player names, theme, flavor, web keys, turn notifications, optional features. Deep-merged over `config.example.json`. |
| `personal/saves/` | Your named farm slots and `saves/active.json`. |
| `personal/state.json` | An older single-file save, if you have one. |
| `personal/local/` | Older journal archives. |
| `personal/backups/` | Backups made by save migrations. |
| `personal/mcp.env` | The MCP server's HTTP bearer token. |
| `personal/art/packs/<pack>/...` | PNG files that replace the same path under `static/packs/<pack>/`. Only `.png` files are used. |
| `personal/notes/` | Anything else you want to keep with your farm. The game never reads it. |

`python3 cli.py setup` and `./setup.sh` write `config.local.json` into
`personal/` when the folder exists, so create the folder first if you want to
use it from day one:

```sh
mkdir personal
./setup.sh --name1 Ada --name2 Bram
```

`personal.example/` shows the layout with harmless placeholder files. Copy it
to start: `cp -r personal.example personal`, then run setup.

## Optional features

Some features are off in the public defaults and can be turned on from your
config:

```json
{ "features": { "promise_rings": true } }
```

`promise_rings` turns on a pair of matching rings for two players, a comfort
bonus for sleeping in the double bed while both wear them, and a once-a-year
call that brings one ringbearer to the other. While it is off those actions do
not exist and their hints are not shown. The ring of self-reliance is always
available.

## Moving an existing install into the overlay

1. Stop the web server and any MCP server.
2. `mkdir personal` and move `config.local.json`, `mcp.env`, `state.json`,
   `saves/`, `local/` and `backups/` into it (whichever you have). Keep the
   file modes (`config.local.json` and `mcp.env` should stay private, 600).
3. If your notify config names an env file by a relative path, check it still
   points at the right place.
4. Start the server again and check `python3 cli.py look`.

## Safety

`.gitignore` covers `personal/`, `saves/`, `backups/`, `local/`,
`config.local.json`, `mcp.env`, `.env`, `state.json` and `*.log`.
`scripts/privacy_scan.py` treats any of those paths in a commit as a failure,
and the pre-push hook (`scripts/install_hooks.sh`, installed by `./setup.sh`)
runs the scan on every commit you push and blocks the push on a hit.

## Starting clothes

A player can start wearing cosmetic clothes if their record in config sets
`starting_clothes` (for example `"blue_sweater"` or `"green_hoodie"`). Without
it a player starts with no clothes. The clothes are only put on when a farm is
first created or when an old save has no clothes slot yet.

## Web binding

The web server listens on 127.0.0.1 only. To reach it from another device on a
tailnet or LAN, list that address under `bind.hosts` in your
config.local.json. IP addresses in `bind.allowed_hosts` are listened on as
well, and are also accepted in the Host check. Nothing is detected
automatically.
