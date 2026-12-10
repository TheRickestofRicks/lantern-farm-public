"""Tests for the optional private overlay (personal/) and feature switches."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import config
import engine
import personal

ROOT = Path(__file__).resolve().parent


class OverlayPaths(unittest.TestCase):
    def test_without_the_folder_everything_stays_at_the_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope"
            with mock.patch.dict(os.environ, {personal.ENV_VAR: str(missing)}):
                self.assertFalse(personal.present())
                self.assertEqual(personal.data_dir(), ROOT)
                self.assertEqual(personal.config_local_path(), ROOT / "config.local.json")
                self.assertIsNone(personal.art_override("storybook/items/hoe.png"))

    def test_with_the_folder_private_files_live_inside_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with mock.patch.dict(os.environ, {personal.ENV_VAR: str(folder)}):
                self.assertTrue(personal.present())
                self.assertEqual(personal.data_dir(), folder.resolve())
                self.assertEqual(personal.config_local_path(), folder.resolve() / "config.local.json")
                self.assertEqual(personal.mcp_env_path(), folder.resolve() / "mcp.env")

    def test_art_overrides_are_pngs_inside_the_overlay_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            art = folder / "art" / "packs" / "storybook" / "items"
            art.mkdir(parents=True)
            (art / "hoe.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (art / "notes.txt").write_text("x")
            (folder / "secret.png").write_bytes(b"x")
            with mock.patch.dict(os.environ, {personal.ENV_VAR: str(folder)}):
                self.assertEqual(personal.art_override("storybook/items/hoe.png"), (art / "hoe.png").resolve())
                self.assertIsNone(personal.art_override("storybook/items/notes.txt"))
                self.assertIsNone(personal.art_override("../../secret.png"))
                from packs import safe_pack_file
                self.assertEqual(safe_pack_file("/static/packs/storybook/items/hoe.png"), (art / "hoe.png").resolve())

    def test_gitignore_covers_private_files(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
        for entry in ("personal/", "saves/", "backups/", "config.local.json", "*.log", "mcp.env", "state.json"):
            self.assertIn(entry, ignore)


class PromiseRingFeature(unittest.TestCase):
    """The Promise Ring pair and Ringbearer's Call are off unless the overlay turns them on."""

    def setUp(self):
        self._old = config._cache
        cfg = json.loads(config.EXAMPLE_PATH.read_text(encoding="utf-8"))
        cfg["players"][0]["name"], cfg["players"][1]["name"] = "Ada", "Bram"
        config._cache = cfg
        self.addCleanup(lambda: setattr(config, "_cache", self._old))
        self.crops = engine.load_crops()
        self.rules = engine.load_rules()
        self.state = engine.fresh_state(self.crops, weather_seed=7, rules=self.rules)

    def test_public_default_is_off(self):
        self.assertFalse(config.promise_rings_enabled())
        self.assertIs(json.loads(config.EXAMPLE_PATH.read_text())["features"]["promise_rings"], False)

    def test_carving_and_calling_are_refused_when_off(self):
        ok, msg = engine.do_action(self.state, self.crops, "carve promise ring", player="player1", rules=self.rules)
        self.assertFalse(ok)
        self.assertNotIn("promise", msg.lower())
        ok, _msg = engine.do_action(self.state, self.crops, "call ringbearer", player="player1", rules=self.rules)
        self.assertFalse(ok)

    def test_overlay_can_turn_it_on(self):
        cfg = copy.deepcopy(config._cache)
        cfg["features"] = {"promise_rings": True}
        config._cache = cfg
        self.assertTrue(config.promise_rings_enabled())
        ok, msg = engine.do_action(self.state, self.crops, "carve promise ring", player="player1", rules=self.rules)
        self.assertNotIn("Usage: carve ring of self-reliance", msg)


class RenamedWildflower(unittest.TestCase):
    def test_old_saves_get_the_pasque_flower(self):
        crops, rules = engine.load_crops(), engine.load_rules()
        state = engine.fresh_state(crops, weather_seed=7, rules=rules)
        state["players"]["player1"]["pack"] = [{"item": "prairie_crocus", "count": 2}]
        state["hills_tiles"] = [[{"forage": {"kind": "prairie_crocus", "day": 1}}]]
        engine.migrate_renamed_items(state, rules)
        blob = json.dumps(state)
        self.assertNotIn("prairie_crocus", blob)
        self.assertIn("pasque_flower", blob)


class WebBinding(unittest.TestCase):
    """The web server listens on 127.0.0.1 unless config opts in to more."""

    def setUp(self):
        import config
        self.config = config
        self._old = config._cache
        self.addCleanup(lambda: setattr(config, "_cache", self._old))

    def _bind(self, bind):
        cfg = json.loads(self.config.EXAMPLE_PATH.read_text(encoding="utf-8"))
        cfg["bind"] = bind
        self.config._cache = cfg

    def test_default_is_loopback_only(self):
        import web
        self._bind({"port": 8790, "allowed_hosts": ["127.0.0.1", "localhost"]})
        self.assertEqual(web.bind_hosts(), ["127.0.0.1"])

    def test_config_can_add_addresses(self):
        import web
        self._bind({"hosts": ["2001:db8::10"]})
        self.assertEqual(web.bind_hosts(), ["127.0.0.1", "2001:db8::10"])
        self._bind({"allowed_hosts": ["127.0.0.1", "localhost", "2001:db8::11", "farm.example"]})
        self.assertEqual(web.bind_hosts(), ["127.0.0.1", "2001:db8::11"])

    def test_no_tailscale_auto_detection(self):
        import web
        src = Path(web.__file__).read_text(encoding="utf-8")
        self.assertNotIn("tailscale", src.lower())


class StartingClothes(unittest.TestCase):
    """Starting clothes come only from a player's config `starting_clothes`."""

    def setUp(self):
        import config
        self.config = config
        self._old = config._cache
        self.addCleanup(lambda: setattr(config, "_cache", self._old))

    def _players(self, players):
        cfg = json.loads(self.config.EXAMPLE_PATH.read_text(encoding="utf-8"))
        cfg["players"] = players
        self.config._cache = cfg

    def test_no_name_grants_clothes(self):
        from gear import starting_clothes_item
        self._players([{"id": "player1", "name": "Ada"}, {"id": "player2", "name": "Bram"}])
        self.assertIsNone(starting_clothes_item("player1"))
        self.assertIsNone(starting_clothes_item("player2"))

    def test_config_starting_clothes(self):
        from gear import starting_clothes_item
        self._players([
            {"id": "player1", "name": "Ada", "starting_clothes": "green_hoodie"},
            {"id": "player2", "name": "Bram", "starting_clothes": "blue_sweater"},
        ])
        self.assertEqual(starting_clothes_item("player1"), "green_hoodie")
        self.assertEqual(starting_clothes_item("player2"), "blue_sweater")


if __name__ == "__main__":
    unittest.main()
