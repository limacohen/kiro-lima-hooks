"""UserPromptSubmit dispatcher: one hook entry, one process, every prompt check.

Prints the trust marker KIRO_HOOKS_RAN first (hooks don't run in untrusted workspaces, so a
steering rule can tell the agent to stop when the marker is missing), then runs
checks/prompt/*.py in file-name order. Each module has check(payload) returning
(text, stop): text is appended to the prompt, and stop=True skips the later checks.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kiro_session  # noqa: E402


def write(text):
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.flush()


def main():
    raw = sys.stdin.buffer.read()
    write("KIRO_HOOKS_RAN\n")
    try:
        payload = json.loads(raw.decode("utf-8-sig") or "{}")
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    for file in kiro_session.check_files("prompt"):
        try:
            text, stop = kiro_session.load(file).check(payload)
        except Exception as error:
            print(f"prompt-hook: {file.stem}: {error}", file=sys.stderr)
            continue
        if text:
            write(text.rstrip("\n") + "\n")
        if stop:
            break
    return 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
