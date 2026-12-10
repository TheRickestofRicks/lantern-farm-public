"""Tests for the command-line (AI) player quality-of-life pass.

Runs on a temporary save and config; the real farm and config.local.json are never touched.
"""
from __future__ import annotations

import os

os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import config
import engine

_TMP = Path(tempfile.mkdtemp(prefix="lantern-aiplayer-tests-"))
_CFG = json.loads(config.EXAMPLE_PATH.read_text(encoding="utf-8"))
_CFG["players"][0]["name"] = "Ada"
_CFG["players"][1]["name"] = "Bram"
_SAVED: dict = {}


def setUpModule():
    _SAVED.update(state=engine.STATE_PATH, lock=engine.LOCK_PATH, archive=engine.JOURNAL_ARCHIVE_PATH, cache=config._cache)
    engine.STATE_PATH = _TMP / "state.json"
    engine.LOCK_PATH = _TMP / ".state.lock"
    engine.JOURNAL_ARCHIVE_PATH = _TMP / "journal-archive.json"
    config._cache = copy.deepcopy(_CFG)


def tearDownModule():
    engine.STATE_PATH = _SAVED["state"]
    engine.LOCK_PATH = _SAVED["lock"]
    engine.JOURNAL_ARCHIVE_PATH = _SAVED["archive"]
    config._cache = _SAVED["cache"]


import aiplayer  # noqa: E402
import cli  # noqa: E402
import describe  # noqa: E402
from engine import fresh_state, get_tile, load_crops, load_rules, player_slot, save_state  # noqa: E402

P1, P2 = "player1", "player2"


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def stand_on_farm(state, player, row, col):
    slot = player_slot(state, player)
    slot["area"] = "farm"
    slot["row"], slot["col"] = row, col


class Base(unittest.TestCase):
    def setUp(self):
        config._cache = copy.deepcopy(_CFG)
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.assertEqual(self.state["current_player"], P1)

    def kit(self, player=P1):
        from inventory import add_to_pack
        add_to_pack(self.state, player, "hoe", 1, self.rules)
        add_to_pack(self.state, player, "watering_can", 1, self.rules)

    def save(self):
        save_state(self.state)


class MultiAction(Base):
    def test_split_keeps_the_note_of_an_end_turn_whole(self):
        self.assertEqual(aiplayer.split_actions("till 1 1; plant 1 1 turnip ; water 1 1"),
                         ["till 1 1", "plant 1 1 turnip", "water 1 1"])
        self.assertEqual(aiplayer.split_actions("water 1 1; end turn all done; see you; bye"),
                         ["water 1 1", "end turn all done; see you; bye"])
        self.assertEqual(aiplayer.split_actions(" ; ; "), [])
        self.assertEqual(aiplayer.split_actions("chop"), ["chop"])

    def test_do_runs_in_order_prints_each_result_and_state_once(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        code, out, err = run_cli("--player", P1, "do", "till 1 1; water 1 1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("[1/2] till 1 1:", out)
        self.assertIn("[2/2] water 1 1:", out)
        self.assertEqual(out.count("Lantern Farm"), 1)
        self.assertLess(out.index("[1/2]"), out.index("[2/2]"))
        tile = get_tile(engine.load_state(self.crops), 1, 1)
        self.assertTrue(tile["tilled"] and tile["watered"])

    def test_do_stops_at_the_first_failure_and_names_it(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        code, out, err = run_cli("--player", P1, "do", "till 1 1; plant 1 1 nothingium; water 1 1")
        self.assertEqual(code, 1)
        self.assertIn("[1/3] till 1 1:", out)
        self.assertIn("Stopped: action 2 (plant 1 1 nothingium) failed:", out)
        self.assertIn("Not run: water 1 1", out)
        self.assertNotIn("[3/3]", out)
        self.assertEqual(out.count("Lantern Farm"), 1)
        # The first action stayed applied.
        self.assertTrue(get_tile(engine.load_state(self.crops), 1, 1)["tilled"])

    def test_a_single_action_prints_as_before(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        code, out, _ = run_cli("--player", P1, "do", "till 1 1")
        self.assertEqual(code, 0)
        self.assertNotIn("[1/1]", out)
        self.assertTrue(out.startswith("Ada tills") or "till" in out.splitlines()[0].lower())
        code, out, _ = run_cli("--player", P1, "do", "till 1 1")
        self.assertEqual(code, 1)
        self.assertNotIn("Stopped", out)
        self.assertNotIn("Lantern Farm", out)  # a failed single action prints only the refusal, as before


class SinceLastTurn(Base):
    def test_digest_of_the_other_players_turn_and_ready_crops(self):
        self.state["day"] = 5
        self.state["log"] = (
            [{"day": 4, "text": "Ada waters the turnip.", "player": P1}]
            + [{"day": 4, "text": "Bram chops a tree.", "player": P2}] * 3
            + [{"day": 4, "text": "Bram unearths the stump.", "player": P2}]
            + [{"day": 5, "text": "Dawn broke."}]
        )
        tile = get_tile(self.state, 1, 1)
        tile["crop"] = {"kind": "turnip", "stage": "mature", "days_grown": 9, "growth": 100, "health": 100}
        lines = aiplayer.since_last_turn_lines(self.state, self.crops, P1)
        text = "\n".join(lines)
        self.assertEqual(lines[0], "Since your last turn:")
        self.assertIn("Day 4 -> day 5", text)
        self.assertIn("Bram chops a tree. (x3)", text)
        self.assertIn("Bram unearths the stump.", text)
        self.assertIn("World: Dawn broke.", text)
        self.assertIn("Ready to harvest: turnip", text)
        # It appears at the top of the extras look, not for the other player or when nothing happened.
        full = describe.describe_state(self.state, self.crops, viewer=P1, extras=True)
        self.assertLess(full.index("Since your last turn:"), full.index("Forecast"))
        self.assertEqual(aiplayer.since_last_turn_lines(self.state, self.crops, P2), [])
        self.state["log"] = [{"day": 5, "text": "Ada waters.", "player": P1}]
        self.assertEqual(aiplayer.since_last_turn_lines(self.state, self.crops, P1), [])


class ShortLook(Base):
    def test_short_view_has_no_rules_paragraph_and_rules_command_prints_it(self):
        self.save()
        code, out, _ = run_cli("--player", P1, "look")
        self.assertEqual(code, 0)
        self.assertNotIn("\nNotes: a crop puts on growth", out)
        self.assertIn("python3 cli.py rules", out)
        code, full, _ = run_cli("--player", P1, "look", "--full")
        self.assertIn("\nNotes: a crop puts on growth", full)
        self.assertLess(len(out), len(full) - 5000)
        code, rules, _ = run_cli("rules")
        self.assertEqual(code, 0)
        self.assertTrue(rules.startswith("Notes: a crop puts on growth"))
        self.assertIn("pantry", rules)
        # The web page and chat prompt still get the rules paragraph.
        self.assertIn("\nNotes: a crop puts on growth", describe.describe_state(self.state, self.crops, viewer=P1))
        # do prints the short state.
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        code, out, _ = run_cli("--player", P1, "do", "till 1 1; water 1 1")
        self.assertNotIn("Notes: a crop puts on growth", out)

    def test_look_flags_still_parse(self):
        opts, err = cli._parse_look_args(["--full", "--log", "5"])
        self.assertIsNone(err)
        self.assertEqual((opts["full"], opts["log"], opts["json"]), (True, 5, False))
        opts, err = cli._parse_look_args(["--json"])
        self.assertTrue(opts["json"])
        self.assertIsNotNone(cli._parse_look_args(["--wat"])[1])


class Bedtime(Base):
    def test_checklist_shows_near_night_only(self):
        self.assertEqual(aiplayer.bedtime_lines(self.state, P1, self.rules), [])
        import daytime
        view = daytime.time_view(self.state, P1, self.rules)
        with mock.patch.object(daytime, "time_view", return_value=dict(view, night=True)):
            lines = aiplayer.bedtime_lines(self.state, P1, self.rules)
        self.assertEqual(len(lines), 1)
        text = lines[0]
        self.assertTrue(text.startswith("Bedtime checklist:"))
        for part in ("fire lit: NO", "fed: Ada NO, Bram NO", "tea: Ada NO, Bram NO", "in the cabin: Ada yes, Bram yes", "sleeping close:"):
            self.assertIn(part, text)
        # It starts an hour before sunset.
        with mock.patch.object(daytime, "time_view", return_value=dict(view, night=False, minute=view["sunset"] - 60)):
            self.assertEqual(len(aiplayer.bedtime_lines(self.state, P1, self.rules)), 1)
        with mock.patch.object(daytime, "time_view", return_value=dict(view, night=False, minute=view["sunset"] - 61)):
            self.assertEqual(aiplayer.bedtime_lines(self.state, P1, self.rules), [])
        self.state["fireplace_fueled"] = True
        self.state["players"][P1]["herbal_tea"] = True
        with mock.patch.object(daytime, "time_view", return_value=dict(view, night=True)):
            text = aiplayer.bedtime_lines(self.state, P1, self.rules)[0]
        self.assertIn("fire lit: yes", text)
        self.assertIn("tea: Ada yes, Bram NO", text)


class LockedActions(Base):
    def test_stump_without_a_shovel_says_why(self):
        import hills
        from inventory import add_to_pack
        slot = player_slot(self.state, P1)
        slot["area"] = "hills"
        slot["row"], slot["col"] = 1, 1
        tile = hills.get_hills_tile(self.state, 1, 1)
        tile["tree"] = {"stage": "stump", "planted_day": 1, "days_grown": 99, "species": "maple"}
        self.assertTrue(hills.can_unearth_hills_tile(tile))
        items = aiplayer.locked_actions(self.state, self.crops, P1, self.rules)
        by_cmd = {cmd: (works, text) for cmd, works, text in items}
        self.assertIn("unearth 1 1", by_cmd)
        works, text = by_cmd["unearth 1 1"]
        self.assertFalse(works)
        self.assertIn("shovel", text.lower())
        lines = "\n".join(aiplayer.locked_action_lines(self.state, self.crops, P1, self.rules))
        self.assertIn("unearth 1 1:", lines)
        self.assertTrue(lines.startswith("Not listed above (and why):"))
        # With a shovel the action is simply legal, so it is not in the locked list.
        add_to_pack(self.state, P1, "shovel", 1, self.rules)
        slot["energy"] = 100
        legal = engine.legal_actions(self.state, self.crops, P1, self.rules)
        if "unearth 1 1" in legal:
            self.assertNotIn("unearth 1 1", {c for c, _w, _t in aiplayer.locked_actions(self.state, self.crops, P1, self.rules)})

    def test_probing_never_changes_the_save(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        # Reading the legal actions refreshes the inventory view once; after that nothing may move.
        engine.legal_actions(self.state, self.crops, P1, self.rules)
        before = json.dumps(self.state, sort_keys=True)
        with mock.patch.object(engine, "legal_actions", return_value=[]):
            items = aiplayer.locked_actions(self.state, self.crops, P1, self.rules)
        self.assertIn("till 1 1", [c for c, w, _t in items if w])  # it would really work...
        self.assertEqual(json.dumps(self.state, sort_keys=True), before)  # ...but was only tried on a copy
        aiplayer.locked_action_lines(self.state, self.crops, P1, self.rules)
        self.assertFalse(get_tile(self.state, 1, 1)["tilled"])

    def test_an_action_that_works_but_is_not_listed_is_called_out(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        with mock.patch.object(engine, "legal_actions", return_value=[]):
            items = aiplayer.locked_actions(self.state, self.crops, P1, self.rules)
            lines = aiplayer.locked_action_lines(self.state, self.crops, P1, self.rules)
        self.assertIn(("till 1 1", True, mock.ANY), items)
        self.assertTrue(any("till 1 1: possible, though not in the list" in l for l in lines))

    def test_carry_probe_only_for_a_partner_who_is_out(self):
        stand_on_farm(self.state, P2, 2, 2)
        cmds = [c for c, _w, _t in aiplayer.locked_actions(self.state, self.crops, P1, self.rules)]
        self.assertIn("carry Bram to bed", cmds)
        inside = [c for c in aiplayer._candidates(self.state, self.crops, P1, self.rules)]
        self.assertIn("carry Bram to bed", inside)
        other = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.assertNotIn("carry Bram to bed", aiplayer._candidates(other, self.crops, P1, self.rules))

    def test_not_shown_on_the_other_players_turn(self):
        self.assertEqual(aiplayer.locked_actions(self.state, self.crops, P2, self.rules), [])


class Plan(Base):
    def test_plan_previews_energy_and_validity_without_applying(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        before = json.dumps(engine.load_state(self.crops), sort_keys=True)
        code, out, _ = run_cli("--player", P1, "plan", "till 1 1; water 1 1")
        self.assertEqual(code, 0, out)
        self.assertIn("Plan (dry run, nothing was applied):", out)
        self.assertIn("1. till 1 1: ok, energy 100 -> 90 (-10)", out)
        self.assertIn("2. water 1 1: ok", out)
        self.assertIn("Valid: 2 of 2 steps checked", out)
        self.assertEqual(json.dumps(engine.load_state(self.crops), sort_keys=True), before)

    def test_plan_reports_the_first_invalid_step(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        plan = aiplayer.plan_actions(self.state, self.crops, P1, ["till 1 1", "water 2 2", "water 1 1"], self.rules)
        self.assertFalse(plan["valid"])
        self.assertEqual(plan["failed_step"], 2)
        self.assertEqual(len(plan["steps"]), 2)
        text = aiplayer.format_plan(plan, 3)
        self.assertIn("2. water 2 2: WOULD FAIL.", text)
        self.assertIn("Invalid: step 2 would fail", text)
        # Later steps see earlier ones (water needs the soil tilled first? till then water works).
        self.assertEqual(plan["steps"][0]["status"], "ok")
        self.assertFalse(get_tile(self.state, 1, 1)["tilled"])  # the real state is untouched

    def test_plan_stops_at_end_turn_without_simulating_it(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        plan = aiplayer.plan_actions(self.state, self.crops, P1, ["till 1 1", "end turn bye; ok"], self.rules)
        self.assertTrue(plan["valid"])
        self.assertEqual(plan["steps"][-1]["status"], "stop")
        self.assertEqual(self.state["current_player"], P1)

    def test_plan_without_actions_is_a_usage_error(self):
        self.save()
        code, _out, err = run_cli("--player", P1, "plan", " ; ")
        self.assertEqual(code, 2)
        self.assertIn("Usage", err)


class WorldMap(Base):
    def test_map_shows_farm_hills_town_players_and_ready_crops(self):
        tile = get_tile(self.state, 2, 2)
        tile["crop"] = {"kind": "turnip", "stage": "mature", "days_grown": 9, "growth": 100, "health": 100}
        get_tile(self.state, 1, 1)["tilled"] = True
        stand_on_farm(self.state, P1, 2, 2)
        text = aiplayer.world_map(self.state, P1)
        for part in ("FARM", "HILLS", "TOWN", "CAB", "TUR[A]", "til", "Hills gate: row 3 col 3", "Town entrance: row 1 col 1"):
            self.assertIn(part, text)
        self.assertLessEqual(len(text.splitlines()), 20)
        self.assertLessEqual(max(len(l) for l in text.splitlines()[:12]), 80)
        self.save()
        code, out, _ = run_cli("--player", P1, "map")
        self.assertEqual(code, 0)
        self.assertIn("FARM", out)


class JsonLook(Base):
    def test_look_json_is_structured_and_matches_the_state(self):
        self.kit()
        stand_on_farm(self.state, P1, 1, 1)
        self.save()
        code, out, err = run_cli("--player", P1, "look", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["day"], 1)
        self.assertEqual(data["viewer"], P1)
        self.assertTrue(data["your_turn"])
        self.assertEqual(data["players"][P1]["energy"], 100)
        self.assertEqual(len(data["farm_tiles"]), 9)
        self.assertIn("till 1 1", data["legal_actions"])
        self.assertIsInstance(data["locked_actions"], list)
        self.assertIn("hoe", {s["item"] for s in data["backpack"]})
        for key in ("season", "weather", "gold", "clock", "recent_log", "since_last_turn", "bedtime", "crops_ready"):
            self.assertIn(key, data)
        self.assertNotIn("token", out.lower())


if __name__ == "__main__":
    unittest.main()
