"""PreToolUse check: block edits that give a hook file two entries for one trigger.

New behavior for a trigger belongs in a module under that trigger's checks folder, not in
another hooks.json entry: every entry shows up in Kiro's agent console on every run.
Entries named in "standaloneHooks" of ~/.kiro/settings/kiro-lima-hooks.json don't count,
e.g. a notification whose shell fallback has to run without Python.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

import kiro_session

SETTINGS = kiro_session.KIRO_ROOT / "settings" / "kiro-lima-hooks.json"
HOOK_FILE = re.compile(r"\.kiro[\\/]hooks[\\/][^\\/]+\.json$", re.IGNORECASE)
EDIT_TOOLS = ("fs_write", "str_replace")
CHECK_FOLDERS = {"UserPromptSubmit": "prompt", "Stop": "stop", "PreToolUse": "pretool"}


def standalone():
    try:
        return set(json.loads(SETTINGS.read_text(encoding="utf-8")).get("standaloneHooks") or [])
    except (OSError, ValueError, AttributeError):
        return set()


def problems(hooks):
    allowed = standalone()
    by_trigger = defaultdict(list)
    for hook in hooks:
        if hook.get("enabled", True) and hook.get("name") not in allowed:
            by_trigger[hook.get("trigger")].append(hook.get("name"))
    return {trigger: names for trigger, names in by_trigger.items() if len(names) > 1}


def new_content(tool, tool_input, target):
    if tool == "fs_write":
        return tool_input.get("text") or ""
    current = target.read_text(encoding="utf-8")
    old, new = tool_input.get("oldStr") or "", tool_input.get("newStr") or ""
    return current.replace(old, new) if tool_input.get("replace_all") else current.replace(old, new, 1)


def block_message(payload):
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if tool not in EDIT_TOOLS or not isinstance(tool_input, dict):
        return None
    path = str(tool_input.get("path") or "")
    if not HOOK_FILE.search(path):
        return None
    target = Path(path).expanduser()
    if not target.is_absolute():
        target = Path(payload.get("cwd") or ".") / target
    try:
        hooks = json.loads(new_content(tool, tool_input, target)).get("hooks") or []
        found = problems(hook for hook in hooks if isinstance(hook, dict))
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    if not found:
        return None
    details = "; ".join(f"{trigger}: {', '.join(map(str, names))}" for trigger, names in found.items())
    folders = ", ".join(f"checks/{CHECK_FOLDERS[t]}/" for t in found if t in CHECK_FOLDERS) or "the trigger's checks folder"
    return (
        f"hooks-lint: blocked. This edit gives {path} more than one hook entry for a trigger ({details}). "
        f"Keep one entry per trigger: add the new behavior as a module in {folders} next to the dispatcher scripts instead."
    )


def check(payload):
    return None, block_message(payload)
