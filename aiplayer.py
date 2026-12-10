"""Quality-of-life helpers for command-line (AI) players.

Everything here only reads the save, or works on a deep copy of it:

* split_actions   - `do "a; b; c"` splits into single actions (end-turn notes keep their semicolons)
* since_last_turn_lines - a digest of what happened since the viewer last acted
* bedtime_lines   - the night checklist (fire, fed, tea, together)
* locked_action_lines   - actions that are not listed, with the reason
* plan_actions    - dry run of a list of actions on a copy
* world_map       - a compact text map of the farm, hills and town
* state_json      - structured state for `look --json`
"""
from __future__ import annotations

import copy
import json
import re

_END_RE = re.compile(r"^(end[\s_-]*turn|pass[\s_-]*turn|end|pass)\b", re.IGNORECASE)


def split_actions(text: str) -> list[str]:
    """Split on ';'. An `end turn` / `pass turn` action takes the rest of the text, notes included."""
    parts = [p for p in str(text or "").split(";")]
    out: list[str] = []
    i = 0
    while i < len(parts):
        piece = parts[i].strip()
        if _END_RE.match(piece):
            out.append(";".join(parts[i:]).strip())
            break
        if piece:
            out.append(piece)
        i += 1
    return out


def is_turn_ender(action: str) -> bool:
    return bool(_END_RE.match((action or "").strip()))


# ---------------------------------------------------------------- since last turn

def _others(viewer):
    from engine import known_players, normalize_player
    me = normalize_player(viewer)
    return me, [n for n in known_players() if n and n != me]


def farm_crops_ready(state: dict) -> list[str]:
    from engine import ROWS, COLS, get_tile, position_name
    out = []
    for r in range(1, ROWS + 1):
        for c in range(1, COLS + 1):
            crop = (get_tile(state, r, c) or {}).get("crop")
            if crop and crop.get("stage") == "mature":
                out.append(f"{crop.get('kind', '?').replace('_', ' ')} at {position_name(r, c)}")
    return out


def since_last_turn_lines(state: dict, crops: dict | None, viewer: str | None, max_lines: int = 14) -> list[str]:
    from engine import compact_log_entries_for_look, display_name, normalize_player
    me, others = _others(viewer)
    current = normalize_player(state.get("current_player"))
    if not me or me != current:
        return []
    log = [e for e in (state.get("log") or []) if isinstance(e, dict)]
    last_mine = -1
    for i, entry in enumerate(log):
        if normalize_player(entry.get("player")) == me:
            last_mine = i
    since = log[last_mine + 1:]
    their = [e for e in since if normalize_player(e.get("player")) in others]
    world = [e for e in since if not normalize_player(e.get("player"))]
    ready = farm_crops_ready(state)
    day_then = log[last_mine].get("day") if last_mine >= 0 else None
    day_now = int(state.get("day") or 0)
    if not their and day_then in (None, day_now):
        return []
    lines = ["Since your last turn:"]
    if day_then is not None and day_then != day_now:
        lines.append(f"  Day {day_then} -> day {day_now}; it is {state.get('season')} and the weather is {state.get('weather')}.")
    if their:
        who = " and ".join(display_name(n) for n in others)
        lines.append(f"  {who} did:")
        merged: list[tuple[str, int]] = []
        for entry in compact_log_entries_for_look(their):
            text = str(entry.get("text") or "").strip()
            if merged and merged[-1][0] == text:
                merged[-1] = (text, merged[-1][1] + 1)
            else:
                merged.append((text, 1))
        shown = merged[:max_lines]
        for text, n in shown:
            lines.append(f"    - {text}" + (f" (x{n})" if n > 1 else ""))
        if len(merged) > len(shown):
            lines.append(f"    ... and {len(merged) - len(shown)} more (python3 cli.py look --log 50 for the full log)")
    for entry in compact_log_entries_for_look(world)[:5]:
        lines.append(f"  World: {str(entry.get('text') or '').strip()}")
    if ready:
        lines.append("  Ready to harvest: " + "; ".join(ready) + ".")
    return lines


# ---------------------------------------------------------------- bedtime

def bedtime_lines(state: dict, viewer: str | None, rules: dict | None = None) -> list[str]:
    from engine import (
        display_name, fireplace_is_fueled, is_player_in_cabin, known_players, normalize_player,
        player_ate_today, player_drank_herbal_tea, together_rest_applies, together_rest_missed_reason,
        load_rules,
    )
    import daytime
    rules = rules or load_rules()
    me = normalize_player(viewer)
    if not me:
        return []
    view = daytime.time_view(state, me, rules)
    near = view.get("night") or view.get("past_midnight") or view.get("minute", 0) >= int(view.get("sunset", 10**9)) - 60
    if not near:
        return []
    names = [n for n in known_players() if n]

    def mark(ok):
        return "yes" if ok else "NO"

    bits = [f"fire lit: {mark(fireplace_is_fueled(state))}"]
    bits.append("fed: " + ", ".join(f"{display_name(n)} {mark(player_ate_today(state, n, rules))}" for n in names))
    bits.append("tea: " + ", ".join(f"{display_name(n)} {mark(player_drank_herbal_tea(state, n))}" for n in names))
    bits.append("in the cabin: " + ", ".join(f"{display_name(n)} {mark(is_player_in_cabin(state, n))}" for n in names))
    if len(names) > 1:
        together = together_rest_applies(state, rules)
        reason = "" if together else (together_rest_missed_reason(state, rules) or "")
        bits.append("sleeping close: " + ("yes" if together else ("NO" + (f" ({reason})" if reason else ""))))
    return ["Bedtime checklist: " + "; ".join(bits) + "."]


# ---------------------------------------------------------------- locked actions

def _first_sentence(text: str, limit: int = 150) -> str:
    text = " ".join(str(text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    out = m.group(1) if m else text
    return out if len(out) <= limit else out[: limit - 1].rstrip() + "…"


def _candidates(state: dict, crops: dict, actor: str, rules: dict) -> list[str]:
    from engine import ROWS, COLS, get_tile, known_players, display_name, player_where, is_player_in_cabin
    from hills import (
        AREA_FARM, AREA_HILLS, AREA_CABIN, get_hills_tile, hills_tiles, has_grown_tree, has_forage,
        can_unearth_hills_tile, is_mine_entrance_tile, player_area,
    )
    out: list[str] = []
    area = player_area(state, actor)
    r, c = player_where(state, actor)
    if area == AREA_FARM:
        tile = get_tile(state, r, c)
        if tile and tile.get("type") != "cabin":
            crop = tile.get("crop")
            if crop:
                out += [f"harvest {r} {c}", f"unearth {r} {c}"]
            elif not tile.get("tilled"):
                out.append(f"till {r} {c}")
            else:
                held = state.get("inventory") or {}
                for kind in (crops.get("crops") or {}):
                    from engine import stock_key
                    key = stock_key(kind, crops["crops"][kind])
                    if int(held.get(key, 0) or 0) > 0:
                        out.append(f"plant {r} {c} {kind}")
            if tile.get("weed") or tile.get("weedy"):
                out.append(f"pluck {r} {c}")
    elif area == AREA_HILLS and hills_tiles(state):
        tile = get_hills_tile(state, r, c)
        if has_grown_tree(tile):
            out.append("chop")
        if has_forage(tile):
            out.append("forage")
        if can_unearth_hills_tile(tile):
            out.append(f"unearth {r} {c}")
        if is_mine_entrance_tile(r, c):
            out.append("enter mine")
        if tile.get("type") == "pond":
            out.append("fish")
    elif area == AREA_CABIN:
        out += ["build pantry", "build kotatsu", "build chest", "build cellar"]
    for partner in known_players():
        if partner and partner != actor and not is_player_in_cabin(state, partner):
            out.append(f"carry {display_name(partner)} to bed")
    return out


def locked_actions(state: dict, crops: dict, viewer: str | None, rules: dict | None = None) -> list[tuple[str, bool, str]]:
    """(command, would_work, text) for actions that are not in the legal list but are relevant here.

    Each candidate is tried on a deep copy of the save, so nothing changes. would_work True means the
    game would accept it although it is not listed.
    """
    from engine import do_action, legal_actions, load_rules, normalize_player
    rules = rules or load_rules()
    me = normalize_player(viewer)
    if not me or normalize_player(state.get("current_player")) != me:
        return []
    legal = set(legal_actions(state, crops, me, rules))
    out = []
    for command in _candidates(state, crops, me, rules):
        if command in legal:
            continue
        trial = copy.deepcopy(state)
        try:
            ok, message = do_action(trial, crops, command, player=me, rules=rules)
        except Exception as exc:  # a probe must never break look
            continue
        out.append((command, bool(ok), _first_sentence(message)))
    return out


def locked_action_lines(state: dict, crops: dict, viewer: str | None, rules: dict | None = None) -> list[str]:
    items = locked_actions(state, crops, viewer, rules)
    if not items:
        return []
    lines = ["Not listed above (and why):"]
    for command, works, text in items:
        if works:
            lines.append(f"  {command}: possible, though not in the list")
        else:
            lines.append(f"  {command}: {text}")
    return lines


# ---------------------------------------------------------------- plan (dry run)

def plan_actions(state: dict, crops: dict, viewer: str, actions: list[str], rules: dict | None = None) -> dict:
    """Try the actions in order on a copy. Nothing is applied to `state`."""
    from engine import do_action, load_rules, player_slot
    rules = rules or load_rules()
    trial = copy.deepcopy(state)
    start = int(player_slot(trial, viewer).get("energy") or 0)
    steps = []
    failed = None
    for index, action in enumerate(actions, 1):
        if is_turn_ender(action):
            steps.append({"n": index, "action": action, "status": "stop", "message": "Ends your turn; planning stops here (not simulated).",
                          "energy_before": int(player_slot(trial, viewer).get("energy") or 0), "energy_after": None})
            break
        before = int(player_slot(trial, viewer).get("energy") or 0)
        ok, message = do_action(trial, crops, action, player=viewer, rules=rules)
        after = int(player_slot(trial, viewer).get("energy") or 0)
        steps.append({"n": index, "action": action, "status": "ok" if ok else "fail",
                      "message": " ".join(str(message or "").split()), "energy_before": before, "energy_after": after})
        if not ok:
            failed = index
            break
    end = int(player_slot(trial, viewer).get("energy") or 0)
    return {"start_energy": start, "end_energy": end, "steps": steps, "failed_step": failed,
            "valid": failed is None}


def format_plan(plan: dict, total: int) -> str:
    lines = ["Plan (dry run, nothing was applied):"]
    for step in plan["steps"]:
        if step["status"] == "ok":
            delta = step["energy_after"] - step["energy_before"]
            lines.append(f"  {step['n']}. {step['action']}: ok, energy {step['energy_before']} -> {step['energy_after']} ({delta:+d}). {step['message']}")
        elif step["status"] == "stop":
            lines.append(f"  {step['n']}. {step['action']}: {step['message']}")
        else:
            lines.append(f"  {step['n']}. {step['action']}: WOULD FAIL. {step['message']}")
    if plan["failed_step"]:
        lines.append(f"Invalid: step {plan['failed_step']} would fail, so the steps after it were not checked.")
    else:
        used = plan["start_energy"] - plan["end_energy"]
        lines.append(f"Valid: {len(plan['steps'])} of {total} steps checked, energy {plan['start_energy']} -> {plan['end_energy']} (net {-used:+d}).")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- map

def _farm_code(tile: dict) -> str:
    if tile.get("type") == "cabin":
        return "CAB"
    crop = tile.get("crop")
    weed = "*" if (tile.get("weedy") or tile.get("weed")) else ""
    if crop:
        name = str(crop.get("kind", "?")).replace("_", "")[:3]
        stage = crop.get("stage")
        if stage == "mature":
            return name.upper() + weed
        if stage in {"withered", "frost_bitten"}:
            return "x" + name[:2] + weed
        if stage == "dormant":
            return "z" + name[:2] + weed
        return name.lower() + weed
    if tile.get("tilled"):
        return "til" + weed
    return "..." + weed


def world_map(state: dict, viewer: str | None = None) -> str:
    from engine import ROWS, COLS, get_tile, display_name, known_players, player_where, normalize_player
    from hills import (
        AREA_FARM, AREA_HILLS, AREA_TOWN, AREA_MINE, AREA_CABIN, AREA_CELLAR, HILLS_GATE, get_hills_tile, hills_tiles,
        map_cell_lines as hills_cell, player_area,
    )
    from town import TOWN_ENTRANCE, ensure_town, get_town_tile, map_cell_lines as town_cell
    ensure_town(state)
    where = {n: (player_area(state, n), player_where(state, n)) for n in known_players() if n}

    initials = [(display_name(n) or n)[:1].upper() for n in where]
    clash = len(set(initials)) < len(initials)

    def tag(n):
        name = display_name(n) or n
        return name.strip()[-1:] if clash else name[:1].upper()

    def mark(area, r, c):
        marks = "".join(tag(n) for n, (a, rc) in where.items() if a == area and rc == (r, c))
        return f"[{marks}]" if marks else ""

    def grid(area, cell):
        rows = []
        for r in range(1, ROWS + 1):
            cells = []
            for c in range(1, COLS + 1):
                text = (cell(r, c) + mark(area, r, c))
                cells.append(f"{text:<8}")
            rows.append(" ".join(cells).rstrip())
        return rows

    def hills_code(r, c):
        if not hills_tiles(state):
            return "?"
        return hills_cell(get_hills_tile(state, r, c))[0][:7]

    blocks = [
        ("FARM", grid(AREA_FARM, lambda r, c: _farm_code(get_tile(state, r, c)))),
        ("HILLS", grid(AREA_HILLS, hills_code)),
        ("TOWN", grid(AREA_TOWN, lambda r, c: town_cell(get_town_tile(state, r, c))[0][:7])),
    ]
    out = []
    for title, rows in blocks:
        out.append(f"{title} (row 1 on top, col 1 on the left)")
        out += ["  " + r for r in rows]
    others = []
    for n, (a, (r, c)) in where.items():
        if a in {AREA_MINE, AREA_CABIN, AREA_CELLAR}:
            others.append(f"{display_name(n)} is in the {a} (row {r} col {c})")
    if others:
        out.append("Elsewhere: " + "; ".join(others) + ".")
    out.append(f"Hills gate: row {HILLS_GATE[0]} col {HILLS_GATE[1]}. Town entrance: row {TOWN_ENTRANCE[0]} col {TOWN_ENTRANCE[1]}. "
               "CAB = cabin, ... = bare soil, til = tilled, abc = growing crop, ABC = ready, xab = withered, zab = dormant, * = weeds, [R] = a player.")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- json

def state_json(state: dict, crops: dict, viewer: str | None, rules: dict | None = None, log_lines: int | None = None) -> dict:
    from engine import (
        ROWS, COLS, get_tile, known_players, legal_actions, load_rules, normalize_player, player_slot, player_where,
        recent_log_for_look, display_name,
    )
    from hills import player_area, player_hp
    from inventory import pack_of
    import daytime
    rules = rules or load_rules()
    me = normalize_player(viewer)
    current = normalize_player(state.get("current_player"))
    players = {}
    for n in known_players():
        if not n:
            continue
        slot = player_slot(state, n)
        r, c = player_where(state, n)
        hp, hp_cap = player_hp(state, n, rules)
        players[n] = {"name": display_name(n), "energy": int(slot.get("energy") or 0), "hp": hp, "hp_cap": hp_cap,
                      "area": player_area(state, n), "row": r, "col": c, "ended_turn": bool(slot.get("ended_turn"))}
    tiles = []
    for r in range(1, ROWS + 1):
        for c in range(1, COLS + 1):
            t = get_tile(state, r, c) or {}
            crop = t.get("crop")
            tiles.append({"row": r, "col": c, "type": t.get("type"), "tilled": bool(t.get("tilled")),
                          "watered": bool(t.get("watered")), "weeds": bool(t.get("weed") or t.get("weedy")),
                          "crop": ({"kind": crop.get("kind"), "stage": crop.get("stage")} if crop else None)})
    pack = [{"item": s.get("item"), "count": s.get("count")} for s in pack_of(state, me, rules) if s and s.get("item")] if me else []
    view = daytime.time_view(state, me, rules) if me else {}
    legal = legal_actions(state, crops, me, rules) if me else []
    locked = [{"command": cmd, "possible": works, "reason": ("" if works else text)}
              for cmd, works, text in locked_actions(state, crops, me, rules)]
    return {
        "day": int(state.get("day") or 0), "season": state.get("season"), "weather": state.get("weather"),
        "gold": int(state.get("gold") or 0), "current_player": current, "viewer": me, "your_turn": bool(me and me == current),
        "players": players, "clock": view.get("clock"), "sunrise": view.get("sunrise_clock"), "sunset": view.get("sunset_clock"),
        "farm_tiles": tiles, "backpack": pack, "legal_actions": legal, "locked_actions": locked,
        "crops_ready": farm_crops_ready(state),
        "since_last_turn": since_last_turn_lines(state, crops, me),
        "bedtime": bedtime_lines(state, me, rules),
        "recent_log": [{"day": e.get("day"), "player": e.get("player"), "text": e.get("text")}
                       for e in recent_log_for_look(state, me, log_lines)],
    }


def state_json_text(*args, **kwargs) -> str:
    return json.dumps(state_json(*args, **kwargs), indent=2, default=str) + "\n"
