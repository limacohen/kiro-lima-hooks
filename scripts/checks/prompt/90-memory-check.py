"""UserPromptSubmit check: asks the agent to check the memory index every turn, and adds an
error-tracking hint when the prompt looks like a correction.

Keyword matching of prompts or tool calls to memories was dropped: in audits it delivered
under 9% of the memories later fetched, and mostly unrelated ones.
"""

import re

MEMORY_CHECK = (
    "[memory-check] Before anything else in this turn: compare this message with the memory index in your "
    "context and `memory get` every memory that applies (skip ones already read this session). Then put "
    "one line right after the reply header naming the memories that apply: \U0001F4DD: `title` for ones "
    "fetched this turn, \U0001F4C7: `title` for ones read earlier (omit an empty part), or \U0001F4DD: - if none. "
    "When a confirmed model error is newly identified, do not call a logging tool: include "
    "\U0001F6A9: Error logged (LX, comma-separated applicable types) in the reply-header line and add the hidden "
    "KIRO_ERROR note from the steering rules."
)
CORRECTION_NOTICE = "[error-tracking] This looks like a correction. If your previous reply was wrong, log it as the steering rules say."
CORRECTION_PATTERN = re.compile(
    r"\b(?:another|a) mistake\b|\b(?:that|it|you) should\b|"
    r"\byou (?:missed|forgot|failed|didn't|did not|misunderstood)\b|"
    r"\b(?:yeah|yes|no|actually),?\s+but\b",
    re.IGNORECASE,
)


def check(payload):
    lines = [MEMORY_CHECK]
    if CORRECTION_PATTERN.search(str(payload.get("prompt") or "")):
        lines.append(CORRECTION_NOTICE)
    return "\n".join(lines), False
