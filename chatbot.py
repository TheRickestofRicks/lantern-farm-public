"""Chatbot play: export a turn as text, import a chatbot's reply as actions.

For chatbots that cannot run a shell or call MCP tools. A human copies the
turn export into the chat, the chatbot answers with one ACTIONS line, and the
human pastes the reply back:

    python3 cli.py export                 # whole turn as one paste-able block
    python3 cli.py import --dry-run < reply.txt
    python3 cli.py import --export  < reply.txt

The reply format is documented in CHATBOT_PROMPT.md. Grammar of the line:

    ACTIONS: <action>, <action>, ... [, end turn[: <note>]]

- Actions are separated by commas (commas inside parentheses do not split).
- Each action is a command exactly as `python3 cli.py do "<action>"` takes it,
  for example `move w`, `move to 2 2`, `till`, `plant strawberry`, `water`.
  A label copied from "Legal actions", with its "(cost ...)" tail, is fine.
- `end turn` or `pass turn` may only come last. Everything after it, commas
  included, is the note (`end turn: water the beans tomorrow`).
- If the reply has more than one ACTIONS line, the last one is used.

Imports go through engine.do_action, the same code path as `cli.py do`, one
action at a time, and stop at the first action that cannot be parsed or that
the game refuses. A dry run plays the actions on a copy of the save and
writes nothing.
"""

from __future__ import annotations

import copy
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

EXPORT_VERSION = 1
MAX_ACTIONS = 40

REPLY_FORMAT = """\
Think briefly, then end your reply with exactly ONE line in this format:

ACTIONS: <action>, <action>, ..., end turn: <short note>

- Use the commands as written under "Legal actions" (the "(...)" cost tail is optional).
- Separate actions with commas. They run in order; the first refused action stops the rest.
- Moves: move n, move s, move e, move w (or up/down/left/right), move to <row> <col>, go cabin.
- `end turn: <note>` (or `pass turn`) is optional and must be last. The note may contain commas.
- No other text on the ACTIONS line, and only one ACTIONS line."""

# Things a chatbot may not do through an import: they are not farm actions.
BLOCKED_VERBS = {
    "dev": "developer commands are not allowed in a chatbot import",
    "look": "`look` is not needed; the export already shows the farm",
    "new": "starting a new farm is not a turn action",
    "reset": "resetting the farm is not a turn action",
    "load": "switching saves is not a turn action",
    "rename": "renaming saves is not a turn action",
    "saves": "save management is not a turn action",
    "export": "`export` is not a turn action",
    "import": "`import` is not a turn action",
    "help": "`help` is not a turn action",
}

_ACTIONS_LINE = re.compile(r"^[\s>*_`#\-]*actions[\s*_`]*:(.*)$", re.IGNORECASE)
_END_RE = re.compile(r"^(?:end[\s_-]?turn|pass[\s_-]?turn)\b", re.IGNORECASE)
_NUMBERING = re.compile(r"^(?:\d+[.)]|[-*•])\s+")


# --------------------------------------------------------------------- export

def _state_text(state: dict, crops: dict, viewer: str, *, with_notes: bool) -> str:
    from describe import describe_state

    text = describe_state(state, crops, viewer=viewer, extras=True)
    if with_notes:
        return text.rstrip("\n")
    # The long "Notes:" rules paragraph at the end of look is in CHATBOT_PROMPT.md.
    lines = text.rstrip("\n").split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("Notes:"):
            lines = lines[:i]
            break
    return "\n".join(lines).rstrip()


def export_turn(
    state: dict,
    crops: dict,
    player: str | None = None,
    *,
    with_notes: bool = False,
) -> str:
    """The whole turn as one plain-text block. Deterministic; never includes
    tokens, config values or file paths. Does not modify `state`."""
    from config import display_name, player_ids
    from engine import normalize_player

    state = copy.deepcopy(state)
    current = normalize_player(state.get("current_player"))
    who = normalize_player(player) or current or player_ids()[0]
    name = display_name(who)
    others = [display_name(p) for p in player_ids() if p != who]
    if who == current:
        turn_line = f"It is your turn, {name}."
    else:
        turn_line = (
            f"It is NOT your turn ({display_name(current)} is playing). "
            "Reply with no ACTIONS line, or wait for the next export."
        )
    out = [
        f"=== LANTERN FARM TURN EXPORT (format v{EXPORT_VERSION}) ===",
        f"You are {name} (player id {who}). Other player: {', '.join(others) or 'none'}.",
        turn_line,
        "Rows and columns are 1-indexed; row 1 is the top. "
        "The rules are in your instructions (CHATBOT_PROMPT.md).",
        "",
        "--- FARM STATE ---",
        _state_text(state, crops, who, with_notes=with_notes),
        "",
        "--- REPLY FORMAT ---",
        REPLY_FORMAT,
        "=== END OF EXPORT ===",
    ]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------- parse

@dataclass
class ParsedAction:
    text: str                 # the cleaned action, as passed to do_action
    raw: str                  # what the reply said
    error: str | None = None  # why it cannot run (parse-level), if any
    ends_turn: bool = False


@dataclass
class ParsedReply:
    found: bool
    line: str = ""
    actions: list[ParsedAction] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def _split_top_level(text: str) -> list[tuple[int, str]]:
    """Split on commas (and semicolons) outside parentheses. Returns (start, part)."""
    parts: list[tuple[int, str]] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch in ",;" and depth == 0:
            parts.append((start, text[start:i]))
            start = i + 1
    parts.append((start, text[start:]))
    return parts


def _clean(part: str) -> str:
    from engine import strip_action_descriptor

    text = " ".join(part.replace("\u2019", "'").split())
    text = text.strip().strip("`\"'").strip()
    text = _NUMBERING.sub("", text).strip()
    text = text.rstrip(".!").strip()
    text = strip_action_descriptor(text)
    return " ".join(text.split())


def find_actions_line(reply: str) -> tuple[str | None, int]:
    """The payload of the last ACTIONS line, and how many ACTIONS lines there were."""
    found: list[str] = []
    in_fence = False
    for line in (reply or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            # a one-line fenced block like ```ACTIONS: ...``` still counts
            stripped = stripped.strip("`").strip()
            if not stripped:
                continue
        m = _ACTIONS_LINE.match(stripped)
        if m:
            found.append(m.group(1))
    if not found:
        return None, 0
    return found[-1], len(found)


def parse_reply(reply: str) -> ParsedReply:
    payload, count = find_actions_line(reply)
    if payload is None:
        return ParsedReply(
            found=False,
            error="No ACTIONS line found. The reply must end with a line like "
                  "`ACTIONS: move w, water, end turn: goodnight`.",
        )
    result = ParsedReply(found=True)
    if count > 1:
        result.warnings.append(f"The reply had {count} ACTIONS lines; the last one was used.")
    payload = payload.strip().strip("*_").strip().strip("`").strip()
    if payload.endswith("```"):
        payload = payload[:-3].strip()
    result.line = payload
    if not payload or payload.lower() in {"none", "nothing", "(none)", "-"}:
        result.error = "The ACTIONS line is empty."
        return result

    parts = _split_top_level(payload)
    for idx, (start, part) in enumerate(parts):
        raw = part.strip()
        probe = _clean(raw)
        if _END_RE.match(probe):
            # Everything from here on is the end/pass command and its note.
            tail = payload[start:].strip()
            text = " ".join(tail.split()).strip().strip("`\"'").strip()
            text = re.sub(r"^(end|pass)[\s_-]?turn", lambda m: m.group(1).lower() + " turn", text, flags=re.I)
            result.actions.append(ParsedAction(text=text, raw=tail, ends_turn=True))
            break
        if not raw:
            if idx < len(parts) - 1 or len(parts) == 1:
                result.warnings.append("Skipped an empty action (two commas in a row).")
            continue
        if not probe:
            result.actions.append(ParsedAction(text="", raw=raw, error="could not read this action"))
            continue
        verb = probe.split()[0].lower()
        if verb in BLOCKED_VERBS:
            result.actions.append(ParsedAction(text=probe, raw=raw, error=BLOCKED_VERBS[verb]))
            continue
        if not re.match(r"^[A-Za-z]", probe):
            result.actions.append(ParsedAction(text=probe, raw=raw, error="an action starts with a command word"))
            continue
        result.actions.append(ParsedAction(text=probe, raw=raw))
    if len(result.actions) > MAX_ACTIONS:
        extra = len(result.actions) - MAX_ACTIONS
        result.actions = result.actions[:MAX_ACTIONS]
        result.warnings.append(f"Only the first {MAX_ACTIONS} actions are used; {extra} more were ignored.")
    if not result.actions:
        result.error = "The ACTIONS line has no actions."
    return result


# --------------------------------------------------------------------- import

@dataclass
class StepResult:
    index: int
    action: str
    ok: bool
    message: str


@dataclass
class ImportResult:
    parsed: ParsedReply
    dry_run: bool
    player: str | None = None
    steps: list[StepResult] = field(default_factory=list)
    stopped: bool = False
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.parsed.found and not self.parsed.error and not self.stopped

    @property
    def ran(self) -> int:
        return sum(1 for s in self.steps if s.ok)


@contextmanager
def _sandboxed_files():
    """During a dry run, any side file the engine might write goes to a temp dir."""
    import engine

    old = engine.JOURNAL_ARCHIVE_PATH
    with tempfile.TemporaryDirectory(prefix="lantern-dry-") as tmp:
        engine.JOURNAL_ARCHIVE_PATH = Path(tmp) / "journal-archive.json"
        try:
            yield
        finally:
            engine.JOURNAL_ARCHIVE_PATH = old


def apply_reply(
    state: dict,
    crops: dict,
    reply: str,
    player: str | None = None,
    *,
    dry_run: bool = False,
    rules: dict | None = None,
    on_end_turn=None,
) -> ImportResult:
    """Parse `reply` and run its actions in order through engine.do_action.

    With dry_run the actions run on a deep copy and `state` is untouched.
    Otherwise `state` is changed in place (the caller saves it).
    `on_end_turn(player, state)` is called after a successful end/pass turn
    on a real run (the CLI uses it for the optional notify hook).
    """
    from engine import do_action, load_rules, normalize_player

    rules = rules or load_rules()
    parsed = parse_reply(reply)
    who = normalize_player(player) or normalize_player(state.get("current_player"))
    result = ImportResult(parsed=parsed, dry_run=dry_run, player=who)
    if not parsed.found or parsed.error:
        result.stopped = True
        result.reason = parsed.error or "No ACTIONS line found."
        return result

    target = copy.deepcopy(state) if dry_run else state
    ctx = _sandboxed_files() if dry_run else _nullcontext()
    with ctx:
        for i, action in enumerate(parsed.actions, 1):
            if action.error:
                result.steps.append(StepResult(i, action.text or action.raw, False, action.error))
                result.stopped = True
                result.reason = f"action {i} ({action.raw or action.text!r}) could not be parsed: {action.error}"
                break
            ok, message = do_action(target, crops, action.text, player=who, rules=rules)
            message = (message or "").strip() or ("Done." if ok else "Couldn't do that.")
            result.steps.append(StepResult(i, action.text, bool(ok), message))
            if not ok:
                result.stopped = True
                result.reason = f"action {i} ({action.text}) was refused: {message.splitlines()[0]}"
                break
            if action.ends_turn and on_end_turn and not dry_run:
                on_end_turn(who, target)
    return result


@contextmanager
def _nullcontext():
    yield


def format_import_report(result: ImportResult) -> str:
    from config import display_name

    lines: list[str] = []
    parsed = result.parsed
    if result.dry_run:
        lines.append("DRY RUN: the actions were checked on a copy of the farm. Nothing was saved.")
    if parsed.found:
        lines.append(f"ACTIONS line: {parsed.line}")
    for w in parsed.warnings:
        lines.append(f"Note: {w}")
    if not parsed.found or parsed.error:
        lines.append(f"Nothing ran. {result.reason}")
        return "\n".join(lines) + "\n"
    if result.player:
        lines.append(f"Playing as {display_name(result.player)}.")
    for step in result.steps:
        mark = "ok  " if step.ok else "FAIL"
        msg_lines = step.message.splitlines() or [""]
        lines.append(f"{step.index:>2}. {mark} {step.action}")
        for m in msg_lines:
            lines.append(f"      {m}")
    total = len(parsed.actions)
    verb = "would run" if result.dry_run else "ran"
    if result.stopped:
        skipped = total - len(result.steps)
        lines.append(f"Stopped: {result.reason}")
        if skipped > 0:
            first = len(result.steps) + 1
            span = f"{first}" if skipped == 1 else f"{first}-{total}"
            lines.append(f"Not run: action{'s' if skipped != 1 else ''} {span}.")
        lines.append(f"Result: {result.ran} of {total} actions {verb}.")
    else:
        lines.append(f"Result: all {total} actions {verb}.")
    return "\n".join(lines) + "\n"
