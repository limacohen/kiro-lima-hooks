"""Stop dispatcher: one hook entry, one process, every Stop check.

Runs checks/stop/*.py in file-name order. Each module has main(payload) that prints its
message to stderr and returns 1 to keep the agent working. Messages from all failing
checks are joined. The dispatcher never exits 1 from a crash: for Stop, exit 1 means
"keep working", so an uncaught traceback would loop the agent.
"""

import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kiro_session  # noqa: E402


def run_check(file, payload):
    messages = io.StringIO()
    with contextlib.redirect_stderr(messages):
        try:
            code = kiro_session.load(file).main(payload) or 0
        except SystemExit as stop:
            code = stop.code or 0
        except Exception as error:
            print(f"{file.stem}: {error}", file=sys.stderr)
            code = 0
    return code, messages.getvalue().strip()


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    failed = []
    for file in kiro_session.check_files("stop"):
        code, message = run_check(file, payload)
        if code and message:
            failed.append(message)
        elif message:
            print(message, file=sys.stderr)
    if failed:
        print("\n\n".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        code = main()
    except Exception as error:
        print(f"stop-hook: {error}", file=sys.stderr)
        code = 0
    sys.exit(code)
