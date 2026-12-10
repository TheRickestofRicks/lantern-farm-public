"""Keepsake display wall shelf: a free shelf on the wall behind the cabin chest (r1c2).

It takes no floor tile and costs nothing; every cabin has it, existing saves included
(the state is created on first use). It is opened like the chest. Each slot holds one
keepsake (no stacks) with a small placard that records what it is, who put it there
and on which day.
"""
from __future__ import annotations

SHELF_KEY = "keepsake_shelf"
SHELF_SLOTS = 6
PLACARD_MAX = 80


def shelf_state(state: dict) -> dict:
    shelf = state.get(SHELF_KEY)
    if not isinstance(shelf, dict):
        shelf = {}
        state[SHELF_KEY] = shelf
    slots = shelf.get("slots")
    if not isinstance(slots, list):
        slots = []
    slots = list(slots[:SHELF_SLOTS]) + [None] * (SHELF_SLOTS - len(slots))
    shelf["slots"] = slots
    return shelf


def migrate_shelf(state: dict) -> bool:
    """Give every cabin its shelf (free, no build). Keeps whatever is on it."""
    before = state.get(SHELF_KEY)
    snap = list(before.get("slots") or []) if isinstance(before, dict) else None
    shelf = shelf_state(state)
    return snap != list(shelf["slots"])


def at_chest(state: dict, player: str | None) -> bool:
    from cabin import CABIN_CHEST, is_cabin_interior
    from hills import player_area
    from engine import player_where
    if not player or not is_cabin_interior(player_area(state, player)):
        return False
    return tuple(player_where(state, player)) == tuple(CABIN_CHEST)


def _parts(slot):
    if not slot or not slot.get("item"):
        return None, 0, None, None
    from inventory import stack_tool_tier, stack_enchant
    return slot.get("item"), int(slot.get("count") or 1), stack_tool_tier(slot), stack_enchant(slot)


def _placard(slot) -> dict:
    return {k: slot[k] for k in ("placard", "placed_day", "placed_by") if slot and k in slot}


def move_shelf_slot(state, player, src, src_i, dest, dest_i, rules=None, crops=None) -> tuple[bool, str]:
    """Move one keepsake between the backpack and a shelf slot (1-indexed), like the chest."""
    from inventory import pack_of, sync_inventory_view, item_name
    from chest import _write_slot
    from engine import display_name, log_append

    src = (src or "").strip().lower()
    dest = (dest or "").strip().lower()
    if {src, dest} - {"pack", "shelf"} or src == dest:
        return False, "Move a keepsake between a backpack slot and a shelf slot."
    if not at_chest(state, player):
        return False, "Stand at the chest (cabin row 1 col 2) to reach the keepsake shelf on the wall behind it."
    shelf = shelf_state(state)["slots"]
    pack = pack_of(state, player, rules)
    try:
        si, di = int(src_i), int(dest_i)
    except (TypeError, ValueError):
        return False, "Use slot numbers starting at 1."
    src_list = pack if src == "pack" else shelf
    dest_list = pack if dest == "pack" else shelf
    if not 1 <= si <= len(src_list):
        return False, f"That {'backpack' if src == 'pack' else 'shelf'} slot is missing."
    if not 1 <= di <= len(dest_list):
        return False, f"That {'backpack' if dest == 'pack' else 'shelf'} slot is missing."
    src_slot = src_list[si - 1]
    item, count, tier, enchant = _parts(src_slot)
    if not item:
        return False, f"That {'backpack' if src == 'pack' else 'shelf'} slot is empty."
    dest_slot = dest_list[di - 1]
    d_item = dest_slot.get("item") if dest_slot else None

    def put(lst, idx, it, n, t, e, extra=None):
        _write_slot(lst, idx, it, n, t, rules, e)
        if extra and lst[idx]:
            lst[idx].update(extra)

    day = int(state.get("day") or 1)
    if dest == "shelf":
        if d_item:
            return False, "That shelf slot already holds a keepsake. Take it down first, or use another slot."
        # One keepsake per slot: one item leaves the backpack stack.
        put(shelf, di - 1, item, 1, tier, enchant, {"placed_day": day, "placed_by": player})
        put(pack, si - 1, item, count - 1, tier, enchant)
        msg = f"{display_name(player)} puts {item_name(item, 1, crops, rules, state=state)} on the keepsake shelf."
    else:
        # Take a keepsake down into the backpack. Either it lands in the pack, or the
        # move is refused and it stays on the shelf. Nothing is ever deleted.
        from inventory import max_stack_for
        pack = pack_of(state, player, rules)  # live list (pack_of rebuilds it)
        dest_slot = pack[di - 1]
        d_item, d_count, d_tier, d_enchant = _parts(dest_slot)
        cap = max_stack_for(item, in_chest=False, rules=rules)
        if not d_item:
            put(pack, di - 1, item, 1, tier, enchant)
        elif d_item == item and d_tier == tier and d_enchant == enchant and d_count < cap:
            put(pack, di - 1, item, d_count + 1, tier, enchant)
        else:
            # The chosen slot can't take it: use a matching stack or an empty slot elsewhere.
            target = None
            for i, other in enumerate(pack):
                o_item, o_count, o_tier, o_enchant = _parts(other)
                if o_item == item and o_tier == tier and o_enchant == enchant and o_count < cap:
                    target = i
                    break
            if target is None:
                for i, other in enumerate(pack):
                    if not (other and other.get("item")):
                        target = i
                        break
            if target is None:
                return False, "Your backpack is full, so the keepsake stays on the shelf."
            o_item, o_count, o_tier, o_enchant = _parts(pack[target])
            put(pack, target, item, (o_count + 1) if o_item else 1, tier, enchant)
        shelf[si - 1] = None
        msg = f"{display_name(player)} takes {item_name(item, 1, crops, rules, state=state)} down from the keepsake shelf."
    sync_inventory_view(state, rules)
    log_append(state, msg, player)
    return True, msg


def set_placard(state, player, index, text, rules=None, crops=None) -> tuple[bool, str]:
    if not at_chest(state, player):
        return False, "Stand at the chest (cabin row 1 col 2) to write a placard for the keepsake shelf."
    shelf = shelf_state(state)["slots"]
    try:
        i = int(index)
    except (TypeError, ValueError):
        return False, "Usage: shelf placard <slot> <words>"
    if not 1 <= i <= len(shelf):
        return False, f"The shelf has slots 1 to {len(shelf)}."
    slot = shelf[i - 1]
    if not slot or not slot.get("item"):
        return False, f"Shelf slot {i} is empty."
    words = " ".join(str(text or "").split())
    if not words:
        slot.pop("placard", None)
        return True, f"Cleared the placard on shelf slot {i}."
    if len(words) > PLACARD_MAX:
        words = words[:PLACARD_MAX - 1].rstrip() + "…"
    slot["placard"] = words
    return True, f'Placard on shelf slot {i}: "{words}".'


def _who(player):
    from engine import display_name
    return display_name(player) if player else "?"


def shelf_lines(state, crops=None, rules=None) -> list[str]:
    from inventory import item_name
    shelf = shelf_state(state)["slots"]
    lines = [f"Keepsake shelf (wall behind the chest, cabin row 1 col 2), {SHELF_SLOTS} slots, one keepsake each:"]
    for i, slot in enumerate(shelf, 1):
        if not slot or not slot.get("item"):
            lines.append(f"  {i}. (empty)")
            continue
        text = f"  {i}. {item_name(slot['item'], 1, crops, rules, state=state)}"
        bits = []
        if slot.get("placed_day") is not None:
            bits.append(f"placed by {_who(slot.get('placed_by'))}, Day {slot['placed_day']}")
        if slot.get("placard"):
            bits.append(f'"{slot["placard"]}"')
        if bits:
            text += " — " + "; ".join(bits)
        lines.append(text)
    lines.append("Move: transfer pack <n> shelf <n> / transfer shelf <n> pack <n>. Placard: shelf placard <n> <words>.")
    return lines


def public_shelf(state: dict, viewer: str | None = None, crops=None, rules=None) -> dict:
    from inventory import item_label
    slots = []
    for s in shelf_state(state)["slots"]:
        if s and s.get("item"):
            d = {"item": s["item"], "count": 1}
            d.update(_placard(s))
            if d.get("placed_by"):
                d["placed_by_name"] = _who(d["placed_by"])
            try:
                d["label"] = item_label(s["item"], crops, rules, state=state)
            except Exception:
                d["label"] = s["item"].replace("_", " ")
            slots.append(d)
        else:
            slots.append(None)
    return {"slots": slots, "size": SHELF_SLOTS, "at_chest": at_chest(state, viewer)}
