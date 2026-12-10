"""First-run setup: write config.local.json with player names and web keys.

    python3 cli.py setup --name1 Ada --name2 Bram [--first 1|2] [--cli-player 1|2] [--port 8790]
    python3 cli.py links      # your private play links (they contain your keys)

config.local.json is gitignored and written with mode 600. Setup never prints
the web keys; `links` does, on purpose, for the person at the keyboard.
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

import config

MAX_NAME = 24


def clean_name(raw: str | None) -> str | None:
    text = " ".join(str(raw or "").split())
    text = "".join(ch for ch in text if ch.isprintable())
    if not text:
        return None
    return text[:MAX_NAME]


def resolve_player(token: str | None, ids: list[str], names: list[str]) -> str | None:
    """'1', '2', a player id, or a display name -> player id."""
    text = str(token or "").strip().lower()
    if not text:
        return None
    if text.isdigit() and 1 <= int(text) <= len(ids):
        return ids[int(text) - 1]
    for pid, name in zip(ids, names):
        if text in {pid.lower(), name.lower()}:
            return pid
    return None


def _read_local() -> dict:
    path = Path(config.LOCAL_PATH)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _write_local(data: dict) -> None:
    path = Path(config.LOCAL_PATH)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    config.load_config(force=True)


def configure(
    *,
    name1: str | None = None,
    name2: str | None = None,
    first: str | None = None,
    cli_player: str | None = None,
    port: int | None = None,
) -> tuple[bool, str]:
    """Create or update config.local.json. Keeps existing keys; adds missing ones."""
    example = json.loads(Path(config.EXAMPLE_PATH).read_text(encoding="utf-8"))
    local = _read_local()
    players = local.get("players") or [dict(p) for p in example.get("players") or []]
    players = [dict(p) for p in players if isinstance(p, dict) and p.get("id")]
    if len(players) < 2:
        return False, "config.local.json needs two players; fix or remove it and run setup again."
    for idx, raw in ((0, name1), (1, name2)):
        if raw is None:
            continue
        name = clean_name(raw)
        if not name:
            return False, f"Player {idx + 1}'s name is empty."
        players[idx]["name"] = name
    names = [str(p.get("name") or p["id"]) for p in players]
    if names[0].strip().lower() == names[1].strip().lower():
        return False, "The two players need different names."
    ids = [str(p["id"]).strip().lower() for p in players]
    local["players"] = players

    if first is not None:
        pid = resolve_player(first, ids, names)
        if not pid:
            return False, f"--first must be 1, 2, or a player's name (got {first!r})."
        local["starting_player"] = pid
    if cli_player is not None:
        pid = resolve_player(cli_player, ids, names)
        if not pid:
            return False, f"--cli-player must be 1, 2, or a player's name (got {cli_player!r})."
        other = ids[1] if pid == ids[0] else ids[0]
        local["defaults"] = {"cli_player": pid, "web_player": other}
    if port is not None:
        if not (1024 <= int(port) <= 65535):
            return False, "--port must be between 1024 and 65535."
        bind = dict(local.get("bind") or {})
        bind["port"] = int(port)
        local["bind"] = bind

    tokens = dict(local.get("web_tokens") or {})
    made = 0
    for pid in ids:
        if not str(tokens.get(pid) or "").strip():
            tokens[pid] = secrets.token_urlsafe(24)
            made += 1
    local["web_tokens"] = tokens
    _write_local(local)

    from config import display_name, starting_player, default_cli_player, default_web_player
    lines = [
        "Saved config.local.json (private, not in git).",
        f"Players: {display_name(ids[0])} ({ids[0]}) and {display_name(ids[1])} ({ids[1]}).",
        f"{display_name(starting_player())} goes first on a new farm.",
        f"The command line plays as {display_name(default_cli_player())}; "
        f"the browser link is for {display_name(default_web_player())} by default.",
    ]
    if made:
        lines.append(f"Made {made} private web key{'s' if made != 1 else ''}. "
                     "Run `python3 cli.py links` to see the play links (keep them private).")
    return True, "\n".join(lines)


def play_links() -> list[tuple[str, str]]:
    """(display name, URL with key) for each player. The URLs contain secrets."""
    from config import display_name, load_config, player_ids

    cfg = load_config(force=True)
    port = int((cfg.get("bind") or {}).get("port") or 8790)
    tokens = cfg.get("web_tokens") or {}
    out = []
    for pid in player_ids():
        token = str(tokens.get(pid) or "").strip()
        if token:
            out.append((display_name(pid), f"http://127.0.0.1:{port}/?player={pid}&key={token}"))
    return out
