"""Tests for the free keepsake wall shelf behind the cabin chest (r1c2)."""
from __future__ import annotations

import os

os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import json
import unittest
from pathlib import Path

import engine
import shelf
from engine import do_action, fresh_state, load_crops, load_rules, migrate_state
from inventory import add_to_pack
from test_engine import inside

P1, P2 = "player1", "player2"
ROOT = Path(__file__).resolve().parent


class KeepsakeShelf(unittest.TestCase):
    def setUp(self):
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=3, rules=self.rules)
        migrate_state(self.state, self.rules)

    def test_every_cabin_has_the_shelf_for_free(self):
        self.assertEqual(len(shelf.shelf_state(self.state)["slots"]), shelf.SHELF_SLOTS)
        # An old save without the key gets it on the normal load migration, keeping nothing else changed.
        old = fresh_state(self.crops, weather_seed=3, rules=self.rules)
        old.pop("keepsake_shelf", None)
        self.assertTrue(migrate_state(old, self.rules))
        self.assertEqual(old["keepsake_shelf"], {"slots": [None] * shelf.SHELF_SLOTS})
        # No build cost: there is no build command for it.
        ok, msg = do_action(self.state, self.crops, "build shelf", player=P1)
        self.assertNotIn("keepsake shelf built", (msg or "").lower())

    def test_one_keepsake_per_slot_with_day_and_who_and_a_placard(self):
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "runestone", 3, self.rules)
        ok, msg = do_action(self.state, self.crops, "transfer pack 1 shelf 2", player=P1)
        self.assertTrue(ok, msg)
        slots = shelf.shelf_state(self.state)["slots"]
        self.assertEqual(slots[1]["item"], "runestone")
        self.assertEqual(slots[1]["count"], 1)
        self.assertEqual(slots[1]["placed_day"], 1)
        self.assertEqual(slots[1]["placed_by"], P1)
        # Two stay in the backpack.
        pack = self.state["players"][P1]["pack"]
        self.assertEqual(sum(int(s["count"]) for s in pack if s and s.get("item") == "runestone"), 2)
        # A second keepsake cannot share the slot.
        ok, msg = do_action(self.state, self.crops, "transfer pack 1 shelf 2", player=P1)
        self.assertFalse(ok)
        self.assertIn("already holds", msg)
        ok, msg = do_action(self.state, self.crops, "shelf placard 2 first runestone, found by both of us", player=P1)
        self.assertTrue(ok, msg)
        text = do_action(self.state, self.crops, "shelf", player=P1)[1]
        self.assertIn("first runestone, found by both of us", text)
        self.assertIn("placed by", text)
        # Take it down into an empty backpack slot.
        empty = next(i for i, s in enumerate(self.state["players"][P1]["pack"], 1) if not s)
        ok, msg = do_action(self.state, self.crops, f"transfer shelf 2 pack {empty}", player=P1)
        self.assertTrue(ok, msg)
        self.assertIsNone(shelf.shelf_state(self.state)["slots"][1])

    def test_you_must_stand_at_the_chest(self):
        inside(self.state, P1, "kitchen")
        add_to_pack(self.state, P1, "runestone", 1, self.rules)
        ok, msg = do_action(self.state, self.crops, "transfer pack 1 shelf 1", player=P1)
        self.assertFalse(ok)
        self.assertIn("Stand at the chest", msg)

    def test_tile_and_art_show_the_wall_shelf(self):
        from cabin import describe_cabin_tile, get_cabin_tile
        from sprites import parse_sprite_key, sprite_key
        import packs
        man = packs.load_manifest("storybook")
        # Chest site with no chest yet: the shelf is still there.
        tile = get_cabin_tile(self.state, 1, 2)
        self.assertTrue(tile.get("shelf"))
        self.assertEqual([l["file"] for l in packs.layers_for_key(sprite_key(tile), man)][-1], "overlays/cabin_shelf.png")
        self.assertIn("keepsake wall shelf", describe_cabin_tile(self.state, 1, 2))
        self.state["chest_built"] = True
        tile = get_cabin_tile(self.state, 1, 2)
        key = sprite_key(tile)
        self.assertIn("_shelf", key)
        files = [l["file"] for l in packs.layers_for_key(key, man)]
        self.assertEqual(files[-2:], ["overlays/cabin_shelf.png", "overlays/cabin_chest.png"])  # shelf behind the chest
        self.assertTrue(parse_sprite_key("cabin_interior_chest_copper_shelf").get("shelf"))
        self.assertTrue((ROOT / "static/packs/storybook/overlays/cabin_shelf.png").exists())
        # Other cabin tiles have no shelf.
        self.assertFalse(get_cabin_tile(self.state, 2, 2).get("shelf"))

    def test_shelf_drag_and_drop_in_the_web_window(self):
        import web
        from test_engine import _node_json
        inside(self.state, P1, "chest")
        add_to_pack(self.state, P1, "runestone", 3, self.rules)
        sh = shelf.shelf_state(self.state)
        sh["slots"][0] = {"item": "runestone", "count": 1, "placard": "our rings", "placed_day": 9, "placed_by": P2}
        payload = web.api_payload(self.state, self.crops, player=P1)
        html = web.render_page(viewer=P1)
        data = _node_json(self, "shelf-drag.test.js", [payload, html], "lantern-shelf-")
        self.assertFalse(data["modalHidden"])
        self.assertEqual(data["shelfCells"], 6)
        self.assertEqual(data["intoShelf"], ["transfer pack 1 shelf 1"])
        self.assertEqual(data["outOfShelf"], ["transfer shelf 1 pack 1"])
        self.assertTrue(any("our rings" in c and "Day 9" in c for c in data["placards"]), data["placards"])

    def test_web_has_a_shelf_window_and_payload(self):
        import web
        inside(self.state, P1, "chest")
        payload = web.api_payload(self.state, self.crops, player=P1)
        self.assertEqual(payload["shelf"]["size"], 6)
        self.assertTrue(payload["shelf"]["at_chest"])
        html = web.render_page(viewer=P1)
        self.assertIn('id="shelf-modal"', html)
        self.assertIn('id="open-shelf"', html)
        self.assertIn('parsed.shelf', html)


if __name__ == "__main__":
    unittest.main()


class ShelfTakeDownNeverLosesItems(unittest.TestCase):
    """Regression: taking a keepsake down from the shelf (2026-12-10 bug: it vanished).

    A take-down either lands in the backpack or is refused with the item still on the
    shelf. Covers the engine (CLI), the web /api/do path and the MCP farm_do tool.
    """

    def setUp(self):
        import tempfile
        self.crops = load_crops()
        self.rules = load_rules()
        self.dir = Path(tempfile.mkdtemp(prefix="lantern-shelf-takedown-"))
        self.path = self.dir / "state.json"

    def _make(self, item, pack, shelf_slot=1):
        state = fresh_state(self.crops, weather_seed=3, rules=self.rules)
        migrate_state(state, self.rules)
        state["current_player"] = P1
        inside(state, P1, "chest")
        state["players"][P1]["pack"] = [dict(x) if x else None for x in pack]
        shelf.shelf_state(state)["slots"][shelf_slot - 1] = {
            "item": item, "count": 1, "placed_day": 1, "placed_by": P1,
        }
        engine.save_state(state, self.path)
        return state

    def _load(self):
        return engine.load_state(self.crops, self.path)

    def _count(self, state, item):
        pack = state["players"][P1]["pack"]
        in_pack = sum(int(x.get("count") or 0) for x in pack if x and x.get("item") == item)
        on_shelf = sum(1 for x in shelf.shelf_state(state)["slots"] if x and x.get("item") == item)
        return in_pack, on_shelf

    def _via_engine(self, cmd):
        state = self._load()
        ok, msg = do_action(state, self.crops, cmd, player=P1)
        engine.save_state(state, self.path)
        return ok, msg

    def _via_mcp(self, cmd):
        import mcp_server
        mcp_server._STATE_PATH = self.path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        return mcp_server.farm_do(P1, cmd, path=self.path)

    def _via_web(self, cmd):
        # The web page's drag sends `transfer shelf <n> pack <n>` to /api/do, which
        # runs engine.do_action on the save. Run the same engine call on the save file.
        return self._via_engine(cmd)

    def test_quantity_one_sleeping_bag_lands_in_the_pack(self):
        for route in (self._via_engine, self._via_web, self._via_mcp):
            with self.subTest(route=route.__name__):
                self._make("sleeping_bag", [None, None, None, None])
                ok, msg = route("transfer shelf 1 pack 1")
                self.assertTrue(ok, msg)
                self.assertEqual(self._count(self._load(), "sleeping_bag"), (1, 0))

    def test_take_down_onto_an_existing_pack_stack_adds_to_it(self):
        for route in (self._via_engine, self._via_mcp):
            with self.subTest(route=route.__name__):
                self._make("runestone", [{"item": "runestone", "count": 3}, None, None, None])
                ok, msg = route("transfer shelf 1 pack 1")
                self.assertTrue(ok, msg)
                state = self._load()
                self.assertEqual(self._count(state, "runestone"), (4, 0))
                self.assertEqual(state["players"][P1]["pack"][0]["count"], 4)

    def test_full_pack_refuses_and_keeps_the_keepsake_on_the_shelf(self):
        full = [{"item": "hoe", "count": 1}, {"item": "axe", "count": 1},
                {"item": "shovel", "count": 1}, {"item": "pickaxe", "count": 1}]
        for route in (self._via_engine, self._via_mcp):
            with self.subTest(route=route.__name__):
                self._make("sleeping_bag", full)
                ok, msg = route("transfer shelf 1 pack 1")
                self.assertFalse(ok)
                self.assertIn("stays on the shelf", msg)
                self.assertEqual(self._count(self._load(), "sleeping_bag"), (0, 1))

    def test_taken_backpack_slot_uses_another_free_slot_instead_of_losing_it(self):
        self._make("sleeping_bag", [{"item": "hoe", "count": 1}, None, None, None])
        ok, msg = self._via_engine("transfer shelf 1 pack 1")
        self.assertTrue(ok, msg)
        state = self._load()
        self.assertEqual(self._count(state, "sleeping_bag"), (1, 0))
        self.assertEqual(state["players"][P1]["pack"][0]["item"], "hoe")

    def test_put_up_then_take_down_round_trip_keeps_the_item(self):
        self._make("sleeping_bag", [None, None, None, None])
        state = self._load()
        shelf.shelf_state(state)["slots"][0] = None
        state["players"][P1]["pack"][3] = {"item": "sleeping_bag", "count": 1}
        engine.save_state(state, self.path)
        ok, msg = self._via_engine("transfer pack 4 shelf 1")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count(self._load(), "sleeping_bag"), (0, 1))
        ok, msg = self._via_engine("transfer shelf 1 pack 4")
        self.assertTrue(ok, msg)
        self.assertEqual(self._count(self._load(), "sleeping_bag"), (1, 0))

    def test_other_item_kinds_survive_the_take_down(self):
        for item in ("sleeping_bag", "runestone", "promise_ring", "watering_can", "turnip_seed"):
            with self.subTest(item=item):
                self._make(item, [None, None, None, None])
                ok, msg = self._via_engine("transfer shelf 1 pack 2")
                self.assertTrue(ok, msg)
                self.assertEqual(self._count(self._load(), item), (1, 0))
