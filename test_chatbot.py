"""Tests for chatbot play (export / import), onboarding, and the n/s/e/w moves.

Everything runs on a temporary save and a temporary config; the real farm
and config.local.json are never read or written.
"""

from __future__ import annotations

import os

os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import copy
import io
import json
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import engine

import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="lantern-chatbot-tests-"))
_CFG = json.loads(config.EXAMPLE_PATH.read_text(encoding="utf-8"))
_CFG["players"][0]["name"] = "Ada"
_CFG["players"][1]["name"] = "Bram"
_SAVED: dict = {}


def setUpModule():
    # Point the engine at a temp save only while these tests run, and put the
    # other test modules' settings back afterwards (unittest discover shares
    # one process).
    _SAVED.update(
        state=engine.STATE_PATH, lock=engine.LOCK_PATH,
        archive=engine.JOURNAL_ARCHIVE_PATH, cache=config._cache,
    )
    engine.STATE_PATH = _TMP / "state.json"
    engine.LOCK_PATH = _TMP / ".state.lock"
    engine.JOURNAL_ARCHIVE_PATH = _TMP / "journal-archive.json"
    config._cache = copy.deepcopy(_CFG)


def tearDownModule():
    engine.STATE_PATH = _SAVED["state"]
    engine.LOCK_PATH = _SAVED["lock"]
    engine.JOURNAL_ARCHIVE_PATH = _SAVED["archive"]
    config._cache = _SAVED["cache"]

import chatbot  # noqa: E402
import cli  # noqa: E402
from engine import fresh_state, load_crops, load_rules  # noqa: E402

P1, P2 = "player1", "player2"


def run_cli(*argv: str, stdin: str = "") -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        config._cache = copy.deepcopy(_CFG)
        self.crops = load_crops()
        self.rules = load_rules()
        self.state = fresh_state(self.crops, weather_seed=7, rules=self.rules)
        self.assertEqual(self.state["current_player"], P1)


class Export(Base):
    def test_export_is_deterministic_and_does_not_change_the_state(self):
        before = json.dumps(self.state, sort_keys=True)
        a = chatbot.export_turn(self.state, self.crops)
        b = chatbot.export_turn(copy.deepcopy(self.state), self.crops)
        self.assertEqual(a, b)
        self.assertEqual(json.dumps(self.state, sort_keys=True), before)

    def test_export_has_every_section_a_turn_needs(self):
        text = chatbot.export_turn(self.state, self.crops)
        for part in (
            "LANTERN FARM TURN EXPORT", "You are Ada", "It is your turn", "Day 1",
            "Spring", "Forecast", "Backpack:", "Wearing:", "Mini map", "Tiles:",
            "Legal actions", "Recent log", "Bram", "REPLY FORMAT", "ACTIONS:",
            "END OF EXPORT",
        ):
            self.assertIn(part, text, part)
        self.assertNotIn("Notes: a crop", text)  # the long rules paragraph is opt-in
        self.assertIn("Notes:", chatbot.export_turn(self.state, self.crops, with_notes=True))

    def test_export_has_no_paths_keys_or_config(self):
        cfg = copy.deepcopy(_CFG)
        cfg["web_tokens"] = {P1: "SECRETtokenAAA111", P2: "SECRETtokenBBB222"}
        config._cache = cfg
        text = chatbot.export_turn(self.state, self.crops)
        for bad in ("SECRETtoken", str(engine.ROOT), "/home/", "config.local", "web_tokens", str(_TMP)):
            self.assertNotIn(bad, text)

    def test_export_for_the_waiting_player_says_it_is_not_their_turn(self):
        text = chatbot.export_turn(self.state, self.crops, P2)
        self.assertIn("You are Bram", text)
        self.assertIn("NOT your turn", text)


class Parse(unittest.TestCase):
    def acts(self, reply):
        return [a.text for a in chatbot.parse_reply(reply).actions]

    def test_plain_line(self):
        self.assertEqual(
            self.acts("Short plan.\nACTIONS: move w, move n, water, end turn: goodnight"),
            ["move w", "move n", "water", "end turn: goodnight"],
        )

    def test_the_end_turn_note_keeps_its_commas(self):
        parsed = chatbot.parse_reply("ACTIONS: till, end turn: water it, then rest, ok?")
        self.assertEqual(parsed.actions[-1].text, "end turn: water it, then rest, ok?")
        self.assertTrue(parsed.actions[-1].ends_turn)
        self.assertEqual(len(parsed.actions), 2)

    def test_pass_turn_is_also_a_final_action(self):
        self.assertEqual(self.acts("ACTIONS: water, pass turn"), ["water", "pass turn"])

    def test_messy_markdown_and_copied_labels(self):
        reply = (
            "I'll go water.\n\n"
            "**ACTIONS:** `move to 2 2 (1 step, 5 energy, 5 min)`, \"Water.\" ,  1. till ,"
            " take watering can (copper)\n"
        )
        self.assertEqual(self.acts(reply), ["move to 2 2", "Water", "till", "take watering can (copper)"])

    def test_fenced_block_and_lowercase_label(self):
        self.assertEqual(self.acts("```\nactions: move s, harvest\n```"), ["move s", "harvest"])

    def test_the_last_actions_line_wins_with_a_warning(self):
        parsed = chatbot.parse_reply("ACTIONS: move w\nOn second thought:\nACTIONS: move e")
        self.assertEqual([a.text for a in parsed.actions], ["move e"])
        self.assertTrue(parsed.warnings)

    def test_semicolons_and_double_commas(self):
        self.assertEqual(self.acts("ACTIONS: move w;; water,, till"), ["move w", "water", "till"])

    def test_missing_or_empty_line(self):
        self.assertFalse(chatbot.parse_reply("I would water the plants.").found)
        self.assertTrue(chatbot.parse_reply("ACTIONS:").error)
        self.assertTrue(chatbot.parse_reply("ACTIONS: none").error)

    def test_meta_and_dev_commands_are_unparseable(self):
        parsed = chatbot.parse_reply("ACTIONS: move w, dev give gold 999, water")
        self.assertIsNone(parsed.actions[0].error)
        self.assertIn("developer", parsed.actions[1].error)
        self.assertEqual(chatbot.parse_reply("ACTIONS: look").actions[0].error is not None, True)
        self.assertIsNotNone(chatbot.parse_reply("ACTIONS: <action>").actions[0].error)

    def test_action_cap(self):
        parsed = chatbot.parse_reply("ACTIONS: " + ", ".join(["move w"] * 60))
        self.assertEqual(len(parsed.actions), chatbot.MAX_ACTIONS)
        self.assertTrue(parsed.warnings)


class Apply(Base):
    def test_dry_run_validates_without_applying(self):
        before = json.dumps(self.state, sort_keys=True)
        result = chatbot.apply_reply(
            self.state, self.crops, "ACTIONS: move s, move w, end turn: night", dry_run=True, rules=self.rules
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.ran, 3)
        self.assertEqual(json.dumps(self.state, sort_keys=True), before)
        self.assertIn("DRY RUN", chatbot.format_import_report(result))

    def test_real_run_applies_in_order(self):
        result = chatbot.apply_reply(self.state, self.crops, "ACTIONS: move s, move w", rules=self.rules)
        self.assertTrue(result.ok)
        self.assertEqual(engine.player_where(self.state, P1), (2, 2))
        self.assertEqual(self.state["players"][P1]["energy"], 90)

    def test_stops_at_the_first_illegal_action(self):
        result = chatbot.apply_reply(
            self.state, self.crops, "ACTIONS: move s, till, move w, end turn", rules=self.rules
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.stopped)
        self.assertEqual([s.ok for s in result.steps], [True, False])
        self.assertEqual(engine.player_where(self.state, P1), (2, 3))  # move w never ran
        self.assertEqual(self.state["current_player"], P1)             # end turn never ran
        report = chatbot.format_import_report(result)
        self.assertIn("FAIL till", report)
        self.assertIn("Not run: actions 3-4", report)
        self.assertIn("1 of 4 actions ran", report)

    def test_stops_at_the_first_unparseable_action(self):
        result = chatbot.apply_reply(self.state, self.crops, "ACTIONS: move s, dev give gold 9, move w",
                                     rules=self.rules)
        self.assertEqual(len(result.steps), 2)
        self.assertIn("could not be parsed", result.reason)
        self.assertEqual(engine.player_where(self.state, P1), (2, 3))

    def test_end_turn_hands_over_and_keeps_the_note(self):
        calls = []
        result = chatbot.apply_reply(
            self.state, self.crops, "ACTIONS: end turn: see you, Bram",
            rules=self.rules, on_end_turn=lambda pid, st: calls.append(pid),
        )
        self.assertTrue(result.ok)
        self.assertEqual(self.state["current_player"], P2)
        self.assertEqual(calls, [P1])
        self.assertIn("see you, Bram", json.dumps(self.state["journal"]))

    def test_not_your_turn_is_refused(self):
        result = chatbot.apply_reply(self.state, self.crops, "ACTIONS: move s", P2, rules=self.rules)
        self.assertFalse(result.ok)

    def test_no_actions_line_runs_nothing(self):
        result = chatbot.apply_reply(self.state, self.crops, "Let me think.", rules=self.rules)
        self.assertFalse(result.ok)
        self.assertEqual(result.steps, [])
        self.assertIn("No ACTIONS line", chatbot.format_import_report(result))


class CompassMoves(Base):
    def test_one_letter_moves(self):
        ok, _ = engine.do_action(self.state, self.crops, "move s", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, _ = engine.do_action(self.state, self.crops, "move w", player=P1, rules=self.rules)
        self.assertTrue(ok)
        ok, _ = engine.do_action(self.state, self.crops, "move n", player=P1, rules=self.rules)
        self.assertTrue(ok)
        self.assertEqual(engine.player_where(self.state, P1), (1, 2))


class Cli(unittest.TestCase):
    """cli.py new / export / import against a temporary save folder."""

    def setUp(self):
        config._cache = copy.deepcopy(_CFG)
        self.local = _TMP / "config.local.json"
        if self.local.exists():
            self.local.unlink()
        patcher = mock.patch.object(config, "LOCAL_PATH", self.local)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_new_export_dry_run_and_import(self):
        code, out, _ = run_cli("new", f"Chatbot Farm {id(self)}")
        self.assertEqual(code, 0, out)
        code, exp1, _ = run_cli("export")
        code2, exp2, _ = run_cli("export")
        self.assertEqual((code, code2), (0, 0))
        self.assertEqual(exp1, exp2)
        self.assertIn("It is your turn, Ada", exp1)

        code, out, _ = run_cli("import", "--dry-run", stdin="ACTIONS: move s, end turn: hi")
        self.assertEqual(code, 0, out)
        self.assertIn("DRY RUN", out)
        _, after_dry, _ = run_cli("export")
        self.assertEqual(after_dry, exp1)

        code, out, _ = run_cli("import", "--export", stdin="Plan.\nACTIONS: move s, end turn: hi")
        self.assertEqual(code, 0, out)
        self.assertIn("all 2 actions ran", out)
        self.assertIn("It is your turn, Bram", out)  # the fresh export for the next player

        code, out, _ = run_cli("import", stdin="ACTIONS: move w, till")
        self.assertEqual(code, 1)
        self.assertIn("Stopped", out)
        code, out, _ = run_cli("import", stdin="no actions here")
        self.assertEqual(code, 2)

    def test_new_with_names_first_player_and_order(self):
        code, out, err = run_cli("new", f"Named Farm {id(self)}", "--name1", "Cleo", "--name2", "Dov",
                                 "--first", "2")
        self.assertEqual(code, 0, out + err)
        self.assertIn("Dov's turn", out)
        data = json.loads(self.local.read_text())
        self.assertEqual([p["name"] for p in data["players"]], ["Cleo", "Dov"])
        self.assertEqual(data["starting_player"], P2)
        code, out, err = run_cli("new", f"Ordered Farm {id(self)}", "--order", "human_first")
        self.assertEqual(code, 0, out + err)
        code, out, err = run_cli("new", f"Bad Farm {id(self)}", "--order", "sideways")
        self.assertEqual(code, 2)

    def test_setup_writes_private_config_and_never_prints_keys(self):
        code, out, err = run_cli("setup", "--name1", "Ada", "--name2", "Bram", "--first", "1", "--port", "8811")
        self.assertEqual(code, 0, out + err)
        data = json.loads(self.local.read_text())
        tokens = data["web_tokens"]
        self.assertTrue(all(len(v) >= 24 for v in tokens.values()))
        for v in tokens.values():
            self.assertNotIn(v, out + err)
        self.assertEqual(stat.S_IMODE(self.local.stat().st_mode), 0o600)
        self.assertEqual(data["bind"]["port"], 8811)
        # Running setup again keeps the keys.
        run_cli("setup", "--name2", "Bo")
        self.assertEqual(json.loads(self.local.read_text())["web_tokens"], tokens)
        code, out, _ = run_cli("links")
        self.assertEqual(code, 0)
        self.assertIn("127.0.0.1:8811", out)
        code, _, err = run_cli("setup", "--name1", "Same", "--name2", "same")
        self.assertEqual(code, 1)
        self.assertIn("different names", err)


if __name__ == "__main__":
    unittest.main()
