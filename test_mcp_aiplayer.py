"""MCP server and chat export carry the AI-player features from the command line."""
from __future__ import annotations

import os

os.environ["LANTERN_FARM_NO_NOTIFY"] = "1"

import json
import tempfile
import unittest
from pathlib import Path


class McpAiPlayerTests(unittest.TestCase):
    def setUp(self):
        from engine import fresh_state, load_crops, save_state
        import mcp_server
        from config import player_ids, starting_player

        self.mcp = mcp_server
        self.path = Path(tempfile.mkdtemp(prefix="lantern-farm-mcp-ai-")) / "state.json"
        save_state(fresh_state(load_crops()), self.path)
        mcp_server._STATE_PATH = self.path
        self.addCleanup(lambda: setattr(mcp_server, "_STATE_PATH", None))
        self.p1 = starting_player()
        self.p2 = [p for p in player_ids() if p != self.p1][0]

    def _saved(self):
        return self.path.read_text(encoding="utf-8")

    def test_tool_list_has_the_new_tools(self):
        names = {t["name"] for t in self.mcp.TOOL_SPECS}
        for name in ("farm_look", "farm_do", "farm_plan", "farm_map", "farm_rules_text", "farm_rules"):
            self.assertIn(name, names)
        look = next(t for t in self.mcp.TOOL_SPECS if t["name"] == "farm_look")
        for prop in ("full", "json", "log"):
            self.assertIn(prop, look["inputSchema"]["properties"])

    def test_look_is_short_and_full_and_json_work(self):
        short, bad = self.mcp.call_tool("farm_look", {"player": self.p1})
        self.assertFalse(bad)
        self.assertNotIn("\nNotes: a crop puts on growth", short)
        self.assertIn("left out of this short view", short)
        full, _ = self.mcp.call_tool("farm_look", {"player": self.p1, "full": True})
        self.assertIn("\nNotes: a crop puts on growth", full)
        text, bad = self.mcp.call_tool("farm_look", {"player": self.p1, "json": True})
        self.assertFalse(bad)
        data = json.loads(text)
        self.assertEqual(data["viewer"], self.p1)
        _, bad = self.mcp.call_tool("farm_look", {"player": self.p1, "log": "many"})
        self.assertTrue(bad)

    def test_rules_text_map_and_plan(self):
        text, bad = self.mcp.call_tool("farm_rules_text", {})
        self.assertFalse(bad)
        self.assertIn("Notes: a crop puts on growth", text)
        text, bad = self.mcp.call_tool("farm_map", {"player": self.p1})
        self.assertFalse(bad)
        self.assertIn("FARM", text)
        before = self._saved()
        text, bad = self.mcp.call_tool("farm_plan", {"player": self.p1, "actions": "enter cabin; fly away"})
        self.assertTrue(bad)
        self.assertIn("dry run", text)
        text, bad = self.mcp.call_tool("farm_plan", {"player": self.p1, "actions": "enter cabin"})
        self.assertFalse(bad)
        self.assertEqual(before, self._saved(), "a plan must not change the save")

    def test_do_runs_several_actions_and_stops_at_the_first_failure(self):
        ok, msg = self.mcp.farm_do(self.p1, "enter cabin; fly away; move to 1 2", path=self.path)
        self.assertFalse(ok)
        self.assertIn("[1/3] enter cabin:", msg)
        self.assertIn("Stopped: action 2 (fly away) failed", msg)
        self.assertIn("Not run: move to 1 2", msg)
        self.assertNotIn("[3/3]", msg)
        # The first action was applied, the third was not.
        text, _ = self.mcp.call_tool("farm_look", {"player": self.p1, "json": True})
        self.assertEqual(json.loads(text)["viewer"], self.p1)
        ok, msg = self.mcp.farm_do(self.p1, "move to 1 2; take hoe", path=self.path)
        self.assertTrue(ok, msg)
        self.assertIn("[2/2] take hoe:", msg)


class ChatExportExtrasTests(unittest.TestCase):
    def test_export_carries_the_ai_player_extras(self):
        import chatbot
        import aiplayer
        from engine import fresh_state, load_crops, load_rules

        state = fresh_state(load_crops())
        crops = load_crops()
        rules = load_rules()
        who = state.get("current_player")
        text = chatbot.export_turn(state, crops, who)
        for block in (
            aiplayer.since_last_turn_lines(state, crops, who),
            aiplayer.bedtime_lines(state, who, rules),
            aiplayer.locked_action_lines(state, crops, who, rules),
        ):
            for line in block:
                self.assertIn(line, text)


if __name__ == "__main__":
    unittest.main()
