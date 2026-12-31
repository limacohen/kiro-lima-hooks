"""Stop check: a reply over WORD_LIMIT words (code, comments and header lines excluded) needs a
caveman-style TL;DR follow-up, and any TL;DR must be a numbered list plus a Conclusion line.
A reply with another TL;DR (e.g. a bold `TL;DR` list at the top) always fails, with or without the
end block, and is logged to llm-errors.jsonl by this check itself.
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
BLOCK_SPEC = (
    f"a line with only `---`, then a line with only `{TLDR}`, then the reply in caveman style: "
    "short fragments, no filler, no articles, no explanations, as a numbered list, one line each: "
    "concrete steps (exact command, click or file) if the user has something to do, otherwise 1 to 3 facts. "
    "End with an empty line, then one line `**Conclusion:** <status>`, condensed and citing item numbers when partial, "
    "e.g. `All done`, `Most done, pending 3 and 4`, `Can't do, Kiro doesn't allow it`. Nothing else."
)
INSTRUCTION = f"Your last reply is over {WORD_LIMIT} words. Send one more message, with no reply header: {BLOCK_SPEC}"
STRAY_TLDR = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*|__)?\s*TL;?DR\b", re.IGNORECASE | re.MULTILINE)
STRAY_LINE = "Extra TL;DR in the last reply; only the 🥜 block at the end counts."
STRAY_INSTRUCTION = (
    f"Your last reply has a TL;DR besides the `{TLDR}` block at the end (e.g. a bold `TL;DR` heading or list). "
    f"A reply gets exactly one TL;DR, the end block; never write one anywhere else. This was logged as an error. "
    f"Send one more message, with no reply header: a line with only `🚩 {STRAY_LINE}`"
)
ITEM = re.compile(r"^\d+\.\s+\S")
CONCLUSION = re.compile(r"^\*\*Conclusion:\*\*\s+\S")
STUMBLE_LINE = re.compile(r"^(⚠️|⚠|✔️|✔|❗)")
FORMAT_INSTRUCTION = (
    f"Your `{TLDR}` section has the wrong format. Send one more message, with no reply header, "
    f"repeating it correctly: a line with only `---`, then a line with only `{TLDR}`, "
    "then a numbered list (`1.`, `2.`, ...), one line each, then an empty line, "
    "then one line `**Conclusion:** <status>`. Nothing else."
)


def prose_words(content):
    text = COMMENT.sub(" ", CODE_BLOCK.sub(" ", content))
    lines = [line for line in text.splitlines() if not HEADER_LINE.match(line)]
    return len(re.findall(r"\S+", "\n".join(lines)))


def has_stray_tldr(content):
    return bool(STRAY_TLDR.search(COMMENT.sub(" ", CODE_BLOCK.sub(" ", content))))


def tldr_format_ok(content):
    section = COMMENT.sub("", content.rsplit(TLDR, 1)[1])
    lines = [line.strip() for line in section.splitlines()]
    stumble = next((index for index, line in enumerate(lines) if STUMBLE_LINE.match(line)), None)
    if stumble is not None:
        lines = lines[:stumble]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) < 3 or not CONCLUSION.match(lines[-1]) or lines[-2]:
        return False
    items = [line for line in lines[:-2] if line]
    return bool(items) and all(ITEM.match(line) for line in items)


def log_stray(reply, session):
    model = next((say["model"] for say in reversed(reply) if say["model"]), None)
    entry = {
        "datetime": reply[-1]["timestamp"],
        "model": model,
        "effort": None,
        "severity": 3,
        "types": ["instruction-following"],
        "summary": "Wrote a second TL;DR besides the end block (logged by 90-tldr-gate)",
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
    content = "\n".join(say["content"] for say in reply)
    if not reply:
        return 0
    has_block = TLDR in content
    block_ok = has_block and tldr_format_ok(content)
    needs_block = (has_block and not block_ok) or (not has_block and prose_words(content) > WORD_LIMIT)
    if has_stray_tldr(content):
        log_stray(reply, session)
        print(STRAY_INSTRUCTION + (f", then {BLOCK_SPEC}" if needs_block else ". Nothing else."), file=sys.stderr)
        return 1
    if has_block and not block_ok:
        print(FORMAT_INSTRUCTION, file=sys.stderr)
        return 1
    if needs_block:
        print(INSTRUCTION, file=sys.stderr)
        return 1
    return 0
