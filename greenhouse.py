"""Greenhouse plots: a 500G glass kit from the honour store turns one farm plot
into a greenhouse plot for good.

Under the glass (see docs/RULES.md, "Greenhouse plots"):

- Any crop can be planted in any season, and annuals grow as if it were one of
  their own seasons: no off-season wilting, no frost, and snow days do not pause
  growth. Perennials still keep their yearly rest (they go dormant out of season
  and need a winter before they fruit), so the glass mostly helps annuals.
- Rain, storms and snow do NOT water a greenhouse plot. Water it by hand, or
  with a sprinkler standing under glass.
- Glass separates water: a sprinkler on a greenhouse plot waters only the
  greenhouse plots in its reach, all year (the pipes don't freeze under glass,
  so it runs in winter too); a sprinkler outdoors waters only outdoor plots and,
  as before, not in winter. Neighbouring greenhouse plots read as one glasshouse.
- No new dandelions or weeds sprout under glass, so herbicide is refused there.
  Weeds already on the plot stay until plucked.
- While the farm has a greenhouse plot, the honour store sells every annual seed
  in every season.

The state is one flag on the soil tile, ``tile["greenhouse"] = True``. Older
saves have no flag, which means no greenhouse, so no save migration is needed.
"""
from __future__ import annotations

GREENHOUSE_KIT = "greenhouse_kit"
DEFAULT_KIT_PRICE = 500
SPRITE_SUFFIX = "_gh"


def is_greenhouse(tile: dict | None) -> bool:
    return bool(isinstance(tile, dict) and tile.get("type") == "soil" and tile.get("greenhouse"))


def farm_has_greenhouse(state: dict | None) -> bool:
    if not isinstance(state, dict):
        return False
    from engine import iter_tiles

    try:
        return any(is_greenhouse(tile) for _r, _c, tile in iter_tiles(state))
    except (KeyError, TypeError):
        return False


def kit_price(rules: dict | None = None) -> int:
    from inventory import equipment_info

    info = equipment_info(GREENHOUSE_KIT, rules) or {}
    try:
        return max(0, int(info.get("price") or DEFAULT_KIT_PRICE))
    except (TypeError, ValueError):
        return DEFAULT_KIT_PRICE


RAIN_SUFFIX = "_gh_rain"


def sprite_suffix(tile: dict | None, weather: str | None = None) -> str:
    """`_gh`, or `_gh_rain` on a rainy or stormy day (the glass keeps the rain off the soil).

    Snow rides the ordinary `_snow` suffix. Both are weather only the footprint
    of the glass masks out; see greenhouse_footprint_phrase and the pack art.
    """
    if not is_greenhouse(tile):
        return ""
    if (weather or "").strip().lower() in {"rain", "storm"}:
        return RAIN_SUFFIX
    return SPRITE_SUFFIX


def parse_sprite_suffix(key: str) -> tuple[str, bool, bool]:
    """(remaining key, is greenhouse, rainy day)."""
    if key.endswith(RAIN_SUFFIX):
        return key[: -len(RAIN_SUFFIX)], True, True
    if key.endswith(SPRITE_SUFFIX):
        return key[: -len(SPRITE_SUFFIX)], True, False
    return key, False, False


def mask_weather(parsed: dict) -> str | None:
    """The weather the glass masks on a parsed greenhouse tile key: "snow", "rain" or None."""
    if not parsed.get("greenhouse"):
        return None
    if parsed.get("snow"):
        return "snow"
    if parsed.get("gh_rain"):
        return "rain"
    return None


def plain_ground_name(parsed: dict) -> str:
    """The ground under the glass: the soil's real state, never weather."""
    tilled = bool(parsed.get("tilled")) if parsed.get("kind") == "soil" else True
    watered = bool(parsed.get("watered"))
    if tilled and watered:
        return "soil_watered"
    if tilled:
        return "soil_tilled"
    if watered:
        return "soil_wet"
    return "soil"


def outside_ground_name(parsed: dict) -> str:
    """The ground around the glass: the real state in the day's weather (rain wets it; snow is the _snow variant)."""
    base = plain_ground_name(parsed)
    if mask_weather(parsed) == "rain":
        return "soil_watered" if base in {"soil_tilled", "soil_watered"} else "soil_wet"
    if mask_weather(parsed) == "snow":
        return base + "_snow"
    return base


def greenhouse_phrase(tile: dict | None) -> str:
    if not is_greenhouse(tile):
        return ""
    return (
        " A glass greenhouse covers it: crops grow in any season here, rain and snow"
        " don't water it (water by hand or with a sprinkler under the glass), and no weeds blow in."
    )


def greenhouse_component(state: dict, row: int, col: int) -> set[tuple[int, int]]:
    """The greenhouse a plot belongs to: the greenhouse plots joined to it edge to edge.

    A lone greenhouse plot is a greenhouse of one tile.
    """
    from engine import get_tile, in_bounds

    start = (int(row), int(col))
    try:
        if not is_greenhouse(get_tile(state, *start)):
            return set()
    except (KeyError, TypeError, IndexError):
        return set()
    seen = {start}
    todo = [start]
    while todo:
        r, c = todo.pop()
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if (rr, cc) in seen or not in_bounds(rr, cc):
                continue
            if is_greenhouse(get_tile(state, rr, cc)):
                seen.add((rr, cc))
                todo.append((rr, cc))
    return seen


def under_glass_limited(placed: dict | None, src_tile: dict | None) -> bool:
    """Iron and gold sprinklers under glass only water their own greenhouse."""
    return bool(is_greenhouse(src_tile) and (placed or {}).get("tier") in {"iron", "gold"})


def sprinkler_waters(src_tile: dict | None, dst_tile: dict | None, season: str | None) -> bool:
    """Whether a sprinkler on src_tile waters dst_tile this dawn."""
    inside = is_greenhouse(src_tile)
    if inside != is_greenhouse(dst_tile):
        return False
    if inside:
        return True
    return (season or "") != "winter"


def can_place(state: dict, player: str | None, row: int, col: int, rules: dict | None = None) -> bool:
    from engine import get_tile
    from inventory import pack_has

    tile = get_tile(state, row, col)
    if tile.get("type") != "soil" or is_greenhouse(tile):
        return False
    if player and not pack_has(state, player, GREENHOUSE_KIT, 1, rules):
        return False
    return True


def place_greenhouse(
    state: dict,
    crops: dict,
    row,
    col,
    player: str | None = None,
    rules: dict | None = None,
) -> tuple[bool, str]:
    from engine import parse_row_col, farm_action_refused, get_tile, position_name, who, log_append
    from inventory import pack_has, take_available, item_name

    r, c, err = parse_row_col(row, col)
    if err:
        return False, err
    refused = farm_action_refused(state, player, "place_greenhouse")
    if refused:
        return False, refused
    tile = get_tile(state, r, c)
    here = position_name(r, c)
    if tile.get("type") != "soil":
        return False, f"A greenhouse goes on a farm plot. {here[0].upper() + here[1:]} is {tile.get('type')}."
    if is_greenhouse(tile):
        return False, f"The plot at {here} already has a greenhouse."
    kit = item_name(GREENHOUSE_KIT, 1, crops, rules, state=state)
    if player and not pack_has(state, player, GREENHOUSE_KIT, 1, rules):
        return False, f"You need {kit} in your backpack. The honour store sells them for {kit_price(rules)}G."
    taken = take_available(state, GREENHOUSE_KIT, 1, player, pack_only=bool(player), rules=rules)
    if taken < 1:
        return False, f"You need {kit} in your backpack."
    tile["greenhouse"] = True
    msg = (
        f"{who(player, 'put', 'puts')} up a glass greenhouse over the plot at {here}. "
        "Crops grow here in any season now, but rain and snow won't water it: "
        "water it by hand or with a sprinkler under the glass."
    )
    log_append(state, msg, player)
    return True, msg
