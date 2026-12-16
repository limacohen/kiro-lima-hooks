"""UserPromptSubmit check. When a sub-agent ended with an error in the previous turn (usually
because the user cancelled the turn), the parent only received "Sub-agent execution was
cancelled", although the sub-agent's work and any final answer are saved in
sessions/<hash>/<session>/sub-executions/<subSessionId>.jsonl and the user can see them in the UI.
This check appends that saved output to the next prompt so the agent uses it instead of
claiming nothing was produced or redoing the work.
"""

import json
import re
from pathlib import Path

import kiro_session

MAX_CHARS = 8000
NARRATION_TAIL = 3
SUB_ID = re.compile(r"[A-Za-z0-9-]+")


def last_turn(records):
    """Records of the newest turn that has content; skips a just-written prompt record."""
    turns = [[]]
    for record in records:
        if record[2].get("type") == "user":
            turns.append([])
        else:
            turns[-1].append(record)
    for turn in reversed(turns):
        if any(body.get("type") not in ("turn_start", "session_metadata") for _, _, body in turn):
            return turn
    return []


def sub_agent_text(path):
    """Says after the sub-agent's last tool call are its final answer; else its last notes."""
    final, notes, tool_calls = [], [], 0
    with open(path, encoding="utf-8") as history:
        for line in history:
            try:
                body = json.loads(line).get("payload") or {}
            except json.JSONDecodeError:
                continue
            kind = body.get("type")
            if kind == "tool_call":
                tool_calls += 1
                final = []
            elif kind == "assistant":
                content = body.get("content")
                if not isinstance(content, str) or not content.strip():
                    continue
                notes.append(content.strip())
                if body.get("operationType") == "Say":
                    final.append(content)
    if final:
        return "final answer", "".join(final), tool_calls
    return "last notes (it never wrote a final answer)", "\n".join(notes[-NARRATION_TAIL:]), tool_calls


def reports(records, session_dir):
    started = {}
    found = []
    for _, _, body in records:
        kind = body.get("type")
        sub_id = str(body.get("subSessionId") or "")
        if kind == "sub_agent_start":
            started[sub_id] = body
        elif kind == "sub_agent_complete" and body.get("status") == "error" and SUB_ID.fullmatch(sub_id):
            path = session_dir / "sub-executions" / f"{sub_id}.jsonl"
            if not path.is_file():
                continue
            label, text, tool_calls = sub_agent_text(path)
            if not text.strip():
                continue
            start = started.get(sub_id, {})
            task = " ".join(str(start.get("prompt") or "").split())[:160]
            if len(text) > MAX_CHARS:
                text = text[:MAX_CHARS] + f"\n[... cut at {MAX_CHARS} chars; read the rest in the file above]"
            found.append(
                f"Sub-agent {start.get('subAgentName') or 'unknown'} ({body.get('errorMessage') or 'error'}) "
                f"after {tool_calls} tool calls. Task: {task}\nTranscript: {path}\nIts {label}:\n<<<\n{text.strip()}\n>>>"
            )
    return found


def check(payload):
    path = kiro_session.messages_file(str(payload.get("session_id") or ""))
    if not path:
        return None, False
    found = reports(last_turn(kiro_session.records(path)), Path(path).parent)
    if not found:
        return None, False
    text = (
        "[subagent-recovery] In the previous turn these sub-agents ended with an error, so their results "
        "never reached you; the user can see this output in the UI. Use it as their result before "
        "redoing any of their work, and say which parts are partial:\n\n" + "\n\n".join(found)
    )
    return text, False
