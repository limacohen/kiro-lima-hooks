"""Stop check: the only TL;DR in a turn is the follow-up block this check asks for.

A reply over WORD_LIMIT words (code, comments and header lines excluded) gets a request for a
caveman-style TL;DR follow-up. The check never asks for a block when the turn already shows a
TL;DR, so the user sees at most one. A TL;DR the agent wrote without being asked (in the reply
itself, as a 🥜 block or a bold `TL;DR` heading), or a requested block with the wrong format, is
logged to llm-errors.jsonl by this check; an unrequested one also gets a one-line 🚩 notice.
"""

import json
import os
import re
import sys

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "tldr-gate"
ERROR_LOG = kiro_session.KIRO_ROOT / "llm-errors.jsonl"
WORD_LIMIT = 70
TLDR = "🥜 TL;DR:"
CODE_BLOCK = re.compile(r"```.*?(```|$)", re.DOTALL)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HEADER_LINE = re.compile(r"^\s*(🐣|🐥|📝|📇|🚩)")
BLOCK_LINE = re.compile(rf"^[ \t]*{re.escape(TLDR)}", re.MULTILINE)
BLOCK_SPEC = (
    f"a line with only `---`, then a line with only `{TLDR}`, then the reply in caveman style: "
    "short fragments, no filler, no articles, no explanations, as a numbered list, one line each: "
    "concrete steps (exact command, click or file) if the user has something to do, otherwise 1 to 3 facts. "
    "End with an empty line, then one line `**Conclusion:** <status>`, condensed and citing item numbers when partial, "
    "e.g. `All done`, `Most done, pending 3 and 4`, `Can't do, Kiro doesn't allow it`. Nothing else."
)
INSTRUCTION = f"Your last reply is over {WORD_LIMIT} words. Send one more message, with no reply header: {BLOCK_SPEC}"
STRAY_TLDR = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*|__)?\s*TL;?DR\b", re.IGNORECASE | re.MULTILINE)
STRAY_LINE = "Unrequested TL;DR in the last reply; only the hook asks for one, after the reply. Logged."
STRAY_INSTRUCTION = (
    "Your last reply contains a TL;DR you wrote without being asked. Never write a TL;DR in a reply; "
    "this check asks for one as a separate follow-up when the reply is long. This was logged as an error. "
    f"Send one more message, with no reply header and no TL;DR: a line with only `🚩 {STRAY_LINE}`. Nothing else."
)
ITEM = re.compile(r"^\d+\.\s+\S")
CONCLUSION = re.compile(r"^\*\*Conclusion:\*\*\s+\S")
STUMBLE_LINE = re.compile(r"^(⚠️|⚠|✔️|✔|❗)")


def visible_text(content):
    return COMMENT.sub(" ", CODE_BLOCK.sub(" ", content))


def prose_words(content):
    lines = [line for line in visible_text(content).splitlines() if not HEADER_LINE.match(line)]
    return len(re.findall(r"\S+", "\n".join(lines)))


def has_block(content):
    return bool(BLOCK_LINE.search(visible_text(content)))


def has_stray_tldr(content):
    text = BLOCK_LINE.sub(" ", visible_text(content))
    return bool(STRAY_TLDR.search(text))


def tldr_format_ok(content):
    text = visible_text(content)
    last = list(BLOCK_LINE.finditer(text))[-1]
    lines = [line.strip() for line in text[last.end():].splitlines()]
    stumble = next((index for index, line in enumerate(lines) if STUMBLE_LINE.match(line)), None)
    if stumble is not None:
        lines = lines[:stumble]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) < 3 or not CONCLUSION.match(lines[-1]) or lines[-2]:
        return False
    items = [line for line in lines[:-2] if line]
    return bool(items) and all(ITEM.match(line) for line in items)


def turn_key(reply):
    first = reply[0]
    return f"{first.get('turn')}|{first.get('execution')}"


def was_requested(session, reply):
    path = STATE_DIR / f"{session}.requested"
    return path.exists() and path.read_text(encoding="utf-8").strip() == turn_key(reply)


def mark_requested(session, reply):
    path = STATE_DIR / f"{session}.requested"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(turn_key(reply), encoding="utf-8")


def log_error(reply, session, summary):
    model = next((say["model"] for say in reversed(reply) if say.get("model")), None)
    entry = {
        "datetime": reply[-1]["timestamp"],
        "model": model,
        "effort": None,
        "severity": 3,
        "types": ["instruction-following"],
        "summary": f"{summary} (logged by 90-tldr-gate)",
        "fixed_by": None,
        "session": session,
    }
    with open(ERROR_LOG, "a", encoding="utf-8", newline="\n") as log:
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    reply = kiro_session.unchecked_says(kiro_session.says(path), STATE_DIR / f"{session}.txt")
    if not reply:
        return 0
    content = "\n".join(say["content"] for say in reply)
    block = has_block(content)
    requested = was_requested(session, reply)
    if has_stray_tldr(content) or (block and not requested):
        log_error(reply, session, "Wrote a TL;DR without being asked")
        print(STRAY_INSTRUCTION, file=sys.stderr)
        return 1
    if block:
        if not tldr_format_ok(content):
            log_error(reply, session, "Requested TL;DR block has the wrong format")
        return 0
    if prose_words(content) > WORD_LIMIT and not requested:
        mark_requested(session, reply)
        print(INSTRUCTION, file=sys.stderr)
        return 1
    return 0
