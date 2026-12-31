"""Shared helpers for the hook dispatchers and their checks.

Check modules live in checks/<trigger>/ and run in file-name order (10-x.py before 20-y.py).
The session reader parses a session's messages.jsonl once per hook process.

Kiro stores one reply as several Say records when it has text before tool calls, and a Stop
hook follow-up (TL;DR, ⚠️) adds more Say records to the same turn. unchecked_says() returns
the Say records of the current turn that a check hasn't seen yet, so each one is checked once.
"""

import functools
import glob
import importlib.util
import json
import os
import re
from pathlib import Path

KIRO_ROOT = Path(os.environ.get("KIRO_ROOT") or Path.home() / ".kiro")
CHECKS_DIR = Path(__file__).resolve().parent / "checks"
MID_TURN_REASONS = {"steering-injection", "max-tokens-recovery", "fallback-continuation"}


def check_files(trigger):
    return sorted((CHECKS_DIR / trigger).glob("*.py"))


def load(file):
    spec = importlib.util.spec_from_file_location(f"{file.parent.name}_{file.stem}".replace("-", "_"), file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def model_name(raw):
    if not raw:
        return None
    value = raw.rsplit("::", 1)[-1].replace("-", " ")
    return " ".join(part.upper() if part == "gpt" else part.capitalize() for part in value.split())


def session_file(session, name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", session or ""):
        return None
    files = glob.glob(str(KIRO_ROOT / "sessions" / "*" / session / name))
    return files[0] if files else None


def messages_file(session):
    return session_file(session, "messages.jsonl")


@functools.lru_cache(maxsize=1)
def records(path):
    """(id, timestamp, payload) for every record; cached so all checks share one read."""
    parsed = []
    with open(path, encoding="utf-8") as history:
        for line in history:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            parsed.append((record.get("id") or "", record.get("timestamp"), record.get("payload") or {}))
    return parsed


def starts_turn(body):
    """A prompt that starts a new reply, not a record Kiro injects into a running one."""
    if body.get("type") != "user" or body.get("source") == "steer":
        return False
    reason = ((body.get("_meta") or {}).get("kiro") or {}).get("syntheticUserMessageReason")
    return reason not in MID_TURN_REASONS


@functools.lru_cache(maxsize=1)
def says(path):
    """Every Say as a dict: id, timestamp, content, execution, model, turn (index of its turn)."""
    found, models, turn = [], {}, 0
    for record_id, timestamp, body in records(path):
        kind = body.get("type")
        if starts_turn(body):
            turn += 1
        elif kind == "assistant" and body.get("operationType") == "Reasoning":
            models[body.get("executionId")] = model_name(body.get("reasoningModelId"))
        elif kind == "assistant" and body.get("operationType") == "Say":
            execution = body.get("executionId")
            found.append({
                "id": record_id,
                "timestamp": timestamp,
                "content": body.get("content") or "",
                "execution": execution,
                "model": models.get(execution),
                "turn": turn,
            })
    return found


def unchecked_says(history, state_file, earlier_turns=False):
    """Say records of the last turn after the one stored in state_file; stores the newest id.

    With earlier_turns, also returns unchecked records of earlier turns. Kiro doesn't run Stop
    hooks again after a hook-forced follow-up, so that message is first seen on the next turn.
    """
    if not history:
        return []
    current = [say for say in history if say["turn"] == history[-1]["turn"]]
    seen = state_file.read_text(encoding="utf-8").strip() if state_file.exists() else ""
    if earlier_turns and any(say["id"] == seen for say in history):
        current = history
    ids = [say["id"] for say in current]
    if seen in ids:
        current = current[ids.index(seen) + 1:]
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(history[-1]["id"], encoding="utf-8")
    return current
