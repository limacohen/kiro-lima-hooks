"""UserPromptSubmit check. Each time this session's context fill
crosses 20%, 30%, 40%... of the model window, warning() returns an instruction to hold the prompt
and warn the user once; resending the prompt continues. Prompts asking for a handoff ("/handoff",
"ok handoff and ...", "hand off") never get the warning.

Kiro logs only percent of window, not tokens: 20% = 200K on 1M-window models.
"""

import re

import kiro_session

FIRST_PERCENT = 20
STEP_PERCENT = 10
STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "context-guard"
USAGE = re.compile(rb'"key":"contextUsage","value":\{"usagePercentage":([0-9.]+)')
MARKER = b'"key":"contextUsage"'
HANDOFF = re.compile(r"\bhand[\s-]?off", re.IGNORECASE)


def usage_percent(path):
    with open(path, "rb") as history:
        data = history.read()
    end = len(data)
    while (start := data.rfind(MARKER, 0, end)) >= 0:
        match = USAGE.match(data, start)
        if match:
            return float(match.group(1))
        end = start
    return None


def warning(session, prompt):
    path = kiro_session.messages_file(session)
    percent = usage_percent(path) if path else None
    if percent is None:
        return None
    bucket = -1 if percent < FIRST_PERCENT else int((percent - FIRST_PERCENT) // STEP_PERCENT)
    state = STATE_DIR / f"{session}.txt"
    try:
        stored = int(state.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        stored = -1
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state.write_text(str(bucket), encoding="utf-8")
    if bucket <= stored or HANDOFF.search(prompt):
        return None
    shown = round(percent)
    return (
        f"[context-guard] Context is at {shown}% of the model window; every turn resends all of it. "
        "Do not act on this prompt. After the required reply header, say only that context is at "
        f"{shown}%, recommend a new chat (offer a handoff first), and say resending the prompt continues here."
    )


def check(payload):
    text = warning(str(payload.get("session_id") or ""), str(payload.get("prompt") or ""))
    return text, bool(text)
