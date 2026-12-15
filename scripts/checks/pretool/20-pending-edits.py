"""Blocks execute_bash while a file edit sent in the same batch hasn't finished.

Kiro runs the tool calls of one batch in parallel, so a shell command batched with the
fs_write or str_replace it depends on can run before the edit lands (an audit of 129 sessions
found 54 cases in 14 of them, some failing, others silently using the old file). Kiro logs every
tool_call record as pending before it runs and an "assistant" record before each batch, so
an edit call after the last assistant record without a tool_result is still running.
"""

import json
import os

import kiro_session

EDIT_TOOLS = {"fs_write", "str_replace"}
TAIL_BYTES = 4 * 1024 * 1024


def tail_records(path):
    with open(path, "rb") as history:
        history.seek(0, os.SEEK_END)
        size = history.tell()
        history.seek(max(0, size - TAIL_BYTES))
        lines = history.read().split(b"\n")
    if size > TAIL_BYTES:
        lines = lines[1:]
    parsed = []
    for line in lines:
        try:
            record = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(record, dict):
            parsed.append(record.get("payload") or {})
    return parsed


def pending_edits(bodies):
    pending = {}
    for body in bodies:
        kind = body.get("type")
        if kind in ("assistant", "user"):
            pending.clear()
        elif kind == "tool_call" and body.get("toolName") in EDIT_TOOLS:
            pending[body.get("toolCallId")] = (body.get("args") or {}).get("path") or "?"
        elif kind == "tool_result":
            pending.pop(body.get("toolCallId"), None)
    return list(pending.values())


def check(payload):
    return None, block_message(payload)


def block_message(payload):
    if payload.get("tool_name") != "execute_bash":
        return None
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return None
    pending = pending_edits(tail_records(path))
    if not pending:
        return None
    files = ", ".join(sorted(set(pending)))
    return (
        f"pending-edits: blocked. This shell command was sent in the same batch as an edit that hasn't finished ({files}). "
        "Batched tool calls run in parallel, so the command could see the old file. "
        "Wait for the edit results, then re-run this command in a separate call."
    )
