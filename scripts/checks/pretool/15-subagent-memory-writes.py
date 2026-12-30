"""Blocks sub-agent tasks that ask the sub-agent to write memories.

A sub-agent's `memory` tool is read-only ("memory is read-only for subagents"): only list
and get work. A delegated merge or cleanup then writes nothing and the parent redoes it.
A line of the prompt counts as a write request when it names `memory` and one of the
write commands (add, update, delete) without a negation such as "do not" or "never".
"""

import re

TOOL = "invoke_sub_agent"
MEMORY = re.compile(r"\bmemor(y|ies)\b", re.IGNORECASE)
WRITE = re.compile(r"\b(add|update|delete)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(not|never|no|don't|dont|without)\b|n't\b", re.IGNORECASE)
MESSAGE = (
    "pretool-hook: blocked. Sub-agents' memory tool is read-only (list and get only), so this "
    "task can't add, update or delete memories. Delegate only reading or drafting, then apply "
    "the memory writes yourself in this session."
)


def asks_for_memory_writes(prompt):
    for line in re.split(r"[\n.;]", prompt):
        if MEMORY.search(line) and WRITE.search(line) and not NEGATION.search(line):
            return True
    return False


def check(payload):
    tool_input = payload.get("tool_input")
    if payload.get("tool_name") != TOOL or not isinstance(tool_input, dict):
        return None, None
    prompt = tool_input.get("prompt")
    if isinstance(prompt, str) and asks_for_memory_writes(prompt):
        return None, MESSAGE
    return None, None
