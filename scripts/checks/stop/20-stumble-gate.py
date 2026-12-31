"""Stop check: tool calls failed this turn and the reply has no "Recurring problems" list.

Asks once per turn, after the reply, for a list of the causes that can happen again in any project
or session, each marked as permanently solved (by a code or config change) or still recurring (with
the proposed fix).
User cancellations, rejections, exit 1 with empty output (grep with no match), exit 1 from a
command ending in diff, cmp or git diff (files differ), and exit 1 from a final grep or rg after
`;`, a newline or a pipe (no match) don't count. A grep joined to another command with `&&`
still counts, since the exit code may be the other command's.
"""

import json
import os
import re
import sys

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "stumble-gate"
MARKER = "⚠️ Recurring problems for other agents:"
MAX_LISTED = 8
REPORTED = re.compile("^\\s*\u26a0\ufe0f?\\s*(Recurring problems for other agents)?:", re.MULTILINE)
CANCELLED = re.compile(r"cancelled before it was approved|rejected by the user", re.IGNORECASE)
EXIT_CODE = re.compile(r"\n\s*Exit Code: (-?\d+)\s*$")
COMPARE = re.compile(r"(diff|cmp|git\s+diff)\b")
SEARCH = re.compile(r"(grep|rg|git\s+grep)\b")
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")
INSTRUCTION = (
    "Tool calls failed this turn:\n{failures}\n"
    f"Send one more message, with no reply header: a line with only `{MARKER}`, then a numbered list, "
    "one plain line each, of only the causes that can happen again in any project or session (tools, "
    "shell, hooks, environment), including wrong guesses that failed no tool call: "
    "`✔️ Permanently solved: <what went wrong> → <what you changed, in which file>` when already fixed "
    "by code or config that makes it impossible (permissions.yaml, hook, script, wrapper, shell profile), or "
    "`❗ Still recurring: <what went wrong> → proposed: <exact code or config change>` when it needs the user's approval. "
    "A memory, AGENTS.md or steering rule is never a fix; don't name one on either line. "
    "Leave out anything specific to one project or task (its bugs and their fixes), one-offs (typos, "
    "transient failures) and whatever the conversation is already about; if nothing "
    f"qualifies, send only `{MARKER} none recurring`. Group failures with the same cause."
)


def benign(content, command=""):
    if CANCELLED.search(content):
        return True
    match = EXIT_CODE.search(content)
    if not match or match.group(1) != "1":
        return False
    unquoted = QUOTED.sub("q", command)
    if COMPARE.match(re.split(r"&&|\|\|?|;|\n", unquoted)[-1].strip()):
        return True
    tail = re.split(r"\|\|?|;|\n", unquoted)[-1]
    if "&&" not in tail and SEARCH.match(tail.strip()):
        return True
    body = content[: match.start()].strip()
    return body in ("", "Output:")


def summary(body):
    content = body.get("content") or ""
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False)
    lines = [line.strip() for line in content.splitlines() if line.strip() and line.strip() != "Output:"]
    detail = " | ".join(lines[-3:])[:220]
    return f"- {body.get('title') or body.get('actionType') or 'tool'}: {detail}"


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    turn_id, failures, reported, commands = "", [], False, {}
    for record_id, _, body in kiro_session.records(path):
        kind = body.get("type")
        if kiro_session.starts_turn(body):
            turn_id, failures, reported, commands = record_id, [], False, {}
        elif kind == "tool_call":
            args = body.get("args")
            command = args.get("command") if isinstance(args, dict) else None
            if isinstance(command, str):
                commands[body.get("toolCallId")] = command
        elif kind == "tool_result" and body.get("success") is False:
            content = body.get("content") or ""
            command = commands.get(body.get("toolCallId"), "")
            if not (isinstance(content, str) and benign(content, command)):
                failures.append(summary(body))
        elif kind == "assistant" and body.get("operationType") == "Say":
            reported = reported or bool(REPORTED.search(body.get("content") or ""))
    if not failures or reported or not turn_id:
        return 0
    state = STATE_DIR / f"{session}.txt"
    if state.exists() and state.read_text(encoding="utf-8").strip() == turn_id:
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state.write_text(turn_id, encoding="utf-8")
    listed = failures[:MAX_LISTED]
    if len(failures) > MAX_LISTED:
        listed.append(f"- ...and {len(failures) - MAX_LISTED} more")
    print(INSTRUCTION.format(failures="\n".join(listed)), file=sys.stderr)
    return 1
