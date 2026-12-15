"""PreToolUse check: shell commands that pass PowerShell a double-quoted -Command.

Bash expands $name, ${...}, $(...) and backticks inside double quotes before pwsh.exe or
powershell.exe sees the command, so `-Command "$env:USERPROFILE"` reaches PowerShell as
":USERPROFILE". check() blocks such commands; escaped (\\$) or single-quoted ones pass.
"""

import re

COMMAND_ARG = re.compile(r"""\b(?:pwsh|powershell)(?:\.exe)?\b[^|;&\n]*?\s-c(?:om(?:m(?:a(?:nd?)?)?)?)?\s+"(?P<body>)""", re.IGNORECASE)
EXPANDS = re.compile(r"[A-Za-z_{(0-9@*#?$!-]")
BASH_ESCAPES = '$`"\\\n'


def expansion(command, start):
    index = start
    while index < len(command):
        char = command[index]
        if char == "\\" and command[index + 1 : index + 2] in tuple(BASH_ESCAPES):
            index += 2
            continue
        if char == '"':
            return None
        if char == "`":
            return "`"
        if char == "$" and EXPANDS.match(command, index + 1):
            return re.match(r"\$(?:\w+|.)", command[index:]).group()
        index += 1
    return None


def block_message(command):
    for match in COMMAND_ARG.finditer(command):
        token = expansion(command, match.start("body"))
        if token:
            return (
                f"pwsh-quoting: blocked. Bash expands `{token}` inside the double-quoted -Command before "
                f"PowerShell sees it. Use single quotes (-Command '...'), escape it as \\{token[0]}, "
                "or write a .ps1 file and run it with -File."
            )
    return None


def check(payload):
    if payload.get("tool_name") != "execute_bash":
        return None, None
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return None, block_message(command) if isinstance(command, str) else None
