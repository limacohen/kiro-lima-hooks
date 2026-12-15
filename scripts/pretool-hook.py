"""PreToolUse dispatcher: one hook entry, one process, every PreToolUse check.

Runs checks/pretool/*.py in file-name order. Each module has check(payload) returning
(updated_input, block_message). A block message blocks the call (exit 2, message on
stderr); an updated input replaces the tool input for the later checks and for Kiro
(stdout JSON hookSpecificOutput.updatedInput, exit 0).

Fail closed for rooted file paths: Kiro treats a timed-out PreToolUse hook as no decision
and runs the tool with the original input, so a rooted path is blocked by a watchdog after
DEADLINE seconds, well before the hook's timeout in hooks.json, and a check that crashes on
a rooted path blocks it. The watchdog is armed before stdin is read and stands down once
every "path" value in the raw payload plainly starts with a character that can't begin a
rooted path, or the parsed path isn't rooted.
"""

import json
import os
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kiro_session  # noqa: E402

DEADLINE = 3.0
ANY_PATH_KEY = re.compile(rb'"path"\s*:')
SAFE_PATH_START = re.compile(rb'"path"\s*:\s*"[^\s/\\"]')


def rooted_path(payload):
    tool_input = payload.get("tool_input")
    path = tool_input.get("path") if isinstance(tool_input, dict) else None
    stripped = path.lstrip() if isinstance(path, str) else ""
    return path if stripped[:1] in ("/", "\\") and stripped[1:2] not in ("/", "\\") else None


def plainly_unrooted(raw):
    keys = len(ANY_PATH_KEY.findall(raw))
    return keys > 0 and len(SAFE_PATH_START.findall(raw)) == keys


def start_watchdog(state):
    def expire():
        if not state.get("guard", True):
            return
        try:
            sys.stderr.write(f"pretool-hook: blocked. Checking '{state.get('path', 'the payload')}' took over {DEADLINE:g} s. Use a relative or explicit Windows path.\n")
            sys.stderr.flush()
        finally:
            os._exit(2)

    timer = threading.Timer(DEADLINE, expire)
    timer.daemon = True
    timer.start()


def main(state):
    raw = sys.stdin.buffer.read()
    if plainly_unrooted(raw):
        state["guard"] = False
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = None
    if not isinstance(payload, dict):
        print("pretool-hook: blocked. The hook payload isn't a JSON object, so the path can't be checked.", file=sys.stderr)
        return 2
    path = rooted_path(payload)
    state["path"], state["guard"] = path, path is not None
    original = tool_input = payload.get("tool_input")
    for file in kiro_session.check_files("pretool"):
        try:
            updated, block = kiro_session.load(file).check({**payload, "tool_input": tool_input})
        except Exception as error:
            print(f"pretool-hook: {file.stem}: {error}", file=sys.stderr)
            if path is None:
                continue
            updated, block = None, f"pretool-hook: {file.stem} failed ({error!r}), so '{path}' is blocked. Use a relative or explicit Windows path."
        if block:
            print(block, file=sys.stderr)
            return 2
        if updated is not None:
            tool_input = updated
    if tool_input is not original:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": tool_input}}))
    return 0


if __name__ == "__main__":
    state = {}
    start_watchdog(state)
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
        code = main(state)
        sys.stdout.flush()
        sys.stderr.flush()
    except BaseException as error:
        try:
            sys.stderr.write(f"pretool-hook: blocked after an internal error ({error!r}).\n")
            sys.stderr.flush()
        finally:
            os._exit(2)
    os._exit(code)
