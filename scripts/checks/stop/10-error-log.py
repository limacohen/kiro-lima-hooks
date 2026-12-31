"""Stop check: logs the hidden <!-- KIRO_ERROR {json} --> notes of the reply to llm-errors.jsonl.

Kiro doesn't run Stop hooks after a hook-forced follow-up message, so notes in one are logged
at the end of the next turn. Valid types come from the `- Types:` line of a steering file. A note with invalid JSON or an
unknown type logs nothing and asks the agent to resend every note of that reply fixed.
"""

import json
import os
import re
import sys

import kiro_session

KIRO_ROOT = kiro_session.KIRO_ROOT
LOG_PATH = KIRO_ROOT / "llm-errors.jsonl"
STATE_DIR = KIRO_ROOT / "cache" / "error-log"
MARKER = re.compile(r"<!--\s*KIRO_ERROR\s+(\{.*?\})\s*-->", re.DOTALL)
START = re.compile(r"<!--\s*KIRO_ERROR")
CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.DOTALL)


def note_texts(content):
    """JSON texts of notes outside code, and how many note starts are outside code."""
    masked = MARKER.sub(lambda match: " " * len(match.group(0)), content)
    spans = [match.span() for match in CODE.finditer(masked)]

    def quoted(position):
        return any(start <= position < end for start, end in spans)

    raws = [match.group(1) for match in MARKER.finditer(content) if not quoted(match.start())]
    starts = sum(1 for match in START.finditer(content) if not quoted(match.start()))
    return raws, starts


def models_for(history, say):
    """(model of the reply holding say, model of the reply before it)."""
    reply = [other["model"] for other in history if other["execution"] == say["execution"] and other["model"]]
    current = say["model"] or (reply[-1] if reply else None)
    before = history[: history.index(say)]
    earlier = [other["model"] for other in before if other["execution"] != say["execution"] and other["model"]]
    return current, (earlier[-1] if earlier else current)


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    history = kiro_session.says(path)
    reply = kiro_session.unchecked_says(history, STATE_DIR / f"{session}.txt", earlier_turns=True)
    if not reply:
        return 0
    raws, starts = [], 0
    for say in reply:
        found, count = note_texts(say["content"])
        raws += [(raw, say) for raw in found]
        starts += count
    if not starts:
        return 0
    types_line = None
    for rules_file in sorted((KIRO_ROOT / "steering").glob("*.md")):
        types_line = re.search(r"^- Types:(.*)$", rules_file.read_text(encoding="utf-8"), re.M)
        if types_line:
            break
    if not types_line:
        print("error-log: nothing logged: no steering file has a '- Types:' line to validate types against. Tell the user.", file=sys.stderr)
        return 1
    valid_types = set(re.findall(r"`([a-z-]+)`", types_line.group(1)))
    problems = [] if len(raws) == starts else ["a KIRO_ERROR note is not a JSON object"]
    notes = []
    for raw, say in raws:
        try:
            note = json.loads(raw)
        except json.JSONDecodeError as error:
            problems.append(f"invalid JSON ({error})")
            continue
        types = note.get("types") or []
        if not isinstance(types, list):
            problems.append("'types' is not a list")
            continue
        problems += [f"unknown type '{name}'" for name in types if name not in valid_types]
        notes.append((note, say))
    if problems:
        print(f"error-log: nothing logged: {'; '.join(problems)}. Send a follow-up with every KIRO_ERROR note from that reply fixed, using the types from the steering rules.", file=sys.stderr)
        return 1
    lines = []
    for note, say in notes:
        current_model, previous_model = models_for(history, say)
        lines.append(json.dumps({
            "datetime": note.get("datetime") or say["timestamp"],
            "model": note.get("model") or previous_model,
            "effort": note.get("effort"),
            "severity": note.get("severity"),
            "types": note.get("types") or [],
            "summary": " ".join(str(note.get("summary") or "").split()),
            "fixed_by": note["fixed_by"] if "fixed_by" in note else current_model,
            "session": note.get("session") or session,
        }, ensure_ascii=False) + "\n")
    with open(LOG_PATH, "a", encoding="utf-8", newline="\n") as log:
        log.writelines(lines)
    return 0
