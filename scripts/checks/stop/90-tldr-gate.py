"""Stop check: a reply over WORD_LIMIT words (code, comments and header lines excluded) needs a
caveman-style TL;DR follow-up, and any TL;DR must be a numbered list plus a Conclusion line.
A reply with another TL;DR (e.g. a bold `TL;DR` list at the top) gets told to keep only the end one.
"""

import os
import re
import sys

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "tldr-gate"
WORD_LIMIT = 70
TLDR = "🥜 TL;DR:"
CODE_BLOCK = re.compile(r"```.*?(```|$)", re.DOTALL)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HEADER_LINE = re.compile(r"^\s*(🐣|🐥|📝|📇|🚩)")
INSTRUCTION = (
    f"Your last reply is over {WORD_LIMIT} words. Send one more message, with no reply header: "
    f"a line with only `---`, then a line with only `{TLDR}`, then the reply in caveman style: "
    "short fragments, no filler, no articles, no explanations, as a numbered list, one line each: "
    "concrete steps (exact command, click or file) if the user has something to do, otherwise 1 to 3 facts. "
    "End with an empty line, then one line `**Conclusion:** <status>`, condensed and citing item numbers when partial, "
    "e.g. `All done`, `Most done, pending 3 and 4`, `Can't do, Kiro doesn't allow it`. Nothing else."
)


STRAY_TLDR = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*|__)?\s*TL;?DR\b", re.IGNORECASE | re.MULTILINE)
STRAY_NOTE = (
    f" Your reply also has another TL;DR. A reply gets exactly one TL;DR, this `{TLDR}` block at the end: "
    "never write a TL;DR anywhere else (no top summary, no bold `TL;DR` heading or list) in this or later replies."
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


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    reply = kiro_session.unchecked_says(kiro_session.says(path), STATE_DIR / f"{session}.txt")
    content = "\n".join(say["content"] for say in reply)
    if not reply:
        return 0
    if TLDR in content:
        if tldr_format_ok(content):
            return 0
        print(FORMAT_INSTRUCTION, file=sys.stderr)
        return 1
    if prose_words(content) <= WORD_LIMIT:
        return 0
    print(INSTRUCTION + (STRAY_NOTE if has_stray_tldr(content) else ""), file=sys.stderr)
    return 1
