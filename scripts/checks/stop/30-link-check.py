"""Stop check: the reply links local files that don't exist (stale state or a wrong path).

Checks Markdown links to Windows paths (C:/...) and WSL files (file://wsl.localhost/<distro>/...)
outside code. Lines that say the file was deleted, removed or is gone are skipped.
"""

import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import kiro_session

STATE_DIR = kiro_session.KIRO_ROOT / "cache" / "link-check"
CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.DOTALL)
LINK = re.compile(r"\]\(<?((?:[A-Za-z]:[\\/]|file://)[^)\s>]+)>?\)")
GONE = re.compile(r"\b(?:deleted|removed|gone|no longer exists?|already deleted)\b", re.IGNORECASE)
INSTRUCTION = (
    "Your reply links local files that don't exist:\n{missing}\n"
    "Check each one now (deleted, moved, or a wrong path), then send one more message, with no reply header, "
    "that corrects the reply. Put it before any `🥜 TL;DR:`."
)


def local_path(target):
    target = unquote(target.split("#", 1)[0])
    if target.lower().startswith("file://"):
        target = "//" + target[len("file://"):].lstrip("/")
    return Path(target)


def missing_links(content):
    text = CODE.sub(" ", content)
    found = []
    for line in text.splitlines():
        if GONE.search(line):
            continue
        for target in LINK.findall(line):
            if not local_path(target).exists() and target not in found:
                found.append(target)
    return found


def main(payload):
    session = payload.get("session_id") or os.environ.get("KIRO_SESSION_ID") or ""
    path = kiro_session.messages_file(session)
    if not path:
        return 0
    reply = kiro_session.unchecked_says(kiro_session.says(path), STATE_DIR / f"{session}.txt")
    missing = []
    for say in reply:
        missing += [target for target in missing_links(say["content"]) if target not in missing]
    if not missing:
        return 0
    print(INSTRUCTION.format(missing="\n".join(f"- {target}" for target in missing[:8])), file=sys.stderr)
    return 1
