"""Stop check: ask for a TL;DR after a long reply, at most once per turn.

It never asks when the turn already shows one.
"""

import os
import re
import sys

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "tldr-gate"
WORD_LIMIT = 70
TLDR = "🥜 TL;DR:"
MID_TURN_REASONS = {"steering-injection", "max-tokens-recovery", "fallback-continuation"}
CODE_BLOCK = re.compile(r"```.*?(```|$)", re.DOTALL)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HEADER_LINE = re.compile(r"^\s*(🐣|🐥|📝|📇|🚩)")
ANY_TLDR = re.compile(r"^[ \t]*(?:(?:[#>*_\-🥜🐣🐥]|\d+\.)[ \t]*)*TL;?DR(?![\w-])", re.IGNORECASE | re.MULTILINE)
INSTRUCTION = (
    f"Your last reply is over {WORD_LIMIT} words. Send one more message, with no reply header: "
    f"a line with only `---`, then a line with only `{TLDR}`, then the reply in caveman style: "
    "short fragments, no filler, no articles, no explanations, as a numbered list, one line each: "
    "concrete steps (exact command, click or file) if the user has something to do, otherwise 1 to 3 facts. "
    "End with an empty line, then one line `**Conclusion:** <status>`, condensed and citing item numbers when partial, "
    "e.g. `All done`, `Most done, pending 3 and 4`, `Can't do, Kiro doesn't allow it`. "
    "Add nothing else, except what another check asked for in this same message, which goes before the `---`."
)


def starts_turn(body):
    """A prompt that starts a new reply, not a record Kiro injects into a running one."""
    if body.get("type") != "user" or body.get("source") == "steer":
        return False
    reason = ((body.get("_meta") or {}).get("kiro") or {}).get("syntheticUserMessageReason")
    return reason not in MID_TURN_REASONS


def current_turn(path):
    """(record id of the turn's prompt, everything the agent said in it)."""
    turn, said = "", []
    for record_id, _, body in kiro_session.records(path):
        if starts_turn(body):
            turn, said = record_id, []
        elif body.get("type") == "assistant" and body.get("operationType") == "Say":
            said.append(body.get("content") or "")
    return turn, "\n".join(said)


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    turn, content = current_turn(path)
    asked = STATE_DIR / f"{session}.turn"
    if asked.exists() and asked.read_text(encoding="utf-8").strip() == turn:
        return 0
    text = COMMENT.sub(" ", CODE_BLOCK.sub(" ", content))
    prose = "\n".join(line for line in text.splitlines() if not HEADER_LINE.match(line))
    if ANY_TLDR.search(text) or len(prose.split()) <= WORD_LIMIT:
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    asked.write_text(turn, encoding="utf-8")
    print(INSTRUCTION, file=sys.stderr)
    return 1
