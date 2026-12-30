"""Stop check: a Markdown quote whose single line breaks will be joined (signatures, addresses).

Markdown merges consecutive `>` lines into one paragraph unless the next line starts a new block
(list item, heading, nested quote) or the previous one ends with a hard break. A paste-ready draft
in such a quote loses its line breaks when displayed and copied. Fenced code keeps them.
"""

import os
import re
import sys

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "quote-breaks"
FENCE = re.compile(r"```.*?(?:```|$)", re.DOTALL)
QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
NEW_BLOCK = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|#{1,6}\s|>|\|)")
HARD_BREAK = re.compile(r"(?:  |\\|<br\s*/?>)$")
INSTRUCTION = (
    "Your reply has a `>` quote with single line breaks that Markdown joins into one line:\n{pairs}\n"
    "Send one more message, with no reply header, that repeats each affected draft in a fenced code block "
    "(it keeps every line break and has a copy button). Put it before any `🥜 TL;DR:`."
)


def joined_lines(content):
    pairs = []
    previous = None
    for line in FENCE.sub("\n", content).splitlines():
        match = QUOTE.match(line)
        if not match:
            previous = None
            continue
        text = match.group(1).rstrip("\n")
        if previous and text.strip() and not NEW_BLOCK.match(text):
            pairs.append(f"{previous.strip()} / {text.strip()}")
        previous = text if text.strip() and not HARD_BREAK.search(text) and not re.match(r"^\s*#{1,6}\s", text) else None
    return pairs


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    pairs = []
    for say in kiro_session.unchecked_says(kiro_session.says(path), STATE_DIR / f"{session}.txt"):
        pairs += [pair for pair in joined_lines(say["content"]) if pair not in pairs]
    if not pairs:
        return 0
    print(INSTRUCTION.format(pairs="\n".join(f"- {pair[:120]}" for pair in pairs[:6])), file=sys.stderr)
    return 1
