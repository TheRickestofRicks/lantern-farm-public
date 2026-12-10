"""The optional private overlay: a gitignored `personal/` folder.

When `personal/` exists next to this file (or LANTERN_FARM_PERSONAL points
at a folder), the game keeps everything private there instead of at the
repository root:

    personal/config.local.json   names, theme, flavor, web keys, notify, features
    personal/mcp.env             the MCP HTTP bearer token
    personal/saves/              named farm slots (and saves/active.json)
    personal/state.json          a pre-slots snapshot, if any
    personal/local/              older journal archives
    personal/backups/            backups made by migrations
    personal/art/packs/<pack>/   PNG overrides for static/packs/<pack>/ files

Without the folder the game runs entirely on the generic defaults at the
repository root. See docs/PERSONAL_OVERLAY.md.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_VAR = "LANTERN_FARM_PERSONAL"


def personal_dir() -> Path:
    raw = (os.environ.get(ENV_VAR) or "").strip()
    return Path(raw).expanduser().resolve() if raw else ROOT / "personal"


def present() -> bool:
    return personal_dir().is_dir()


def data_dir() -> Path:
    """Where saves, state.json, local/ and backups/ live."""
    return personal_dir() if present() else ROOT


def config_local_path() -> Path:
    """personal/config.local.json when the overlay exists, else ./config.local.json."""
    return (personal_dir() if present() else ROOT) / "config.local.json"


def mcp_env_path() -> Path:
    return (personal_dir() if present() else ROOT) / "mcp.env"


def art_override(rel: str) -> Path | None:
    """A PNG in personal/art/packs/<rel> that replaces static/packs/<rel>, or None."""
    if not present() or not rel:
        return None
    base = (personal_dir() / "art" / "packs").resolve()
    candidate = (base / rel).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if candidate.suffix.lower() != ".png" or not candidate.is_file():
        return None
    return candidate
