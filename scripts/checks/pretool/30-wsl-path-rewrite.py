"""PreToolUse check: route Linux absolute paths in file-tool calls in WSL UNC workspaces.

Kiro resolves a file-tool path like /tmp/x against the workspace root. In a WSL UNC
workspace, check() blocks rooted paths that start with whitespace or a single
backslash (Kiro sends those into the workspace too), and turns every path starting
with a single "/" into either a
verified Windows form of the same Linux path or a block. It never leaves such a
path to Kiro, and anything it can't verify is blocked.

A path is rewritten only when all of these hold:
- every segment matches SAFE_SEGMENT (ASCII letters, digits, "_", "-", ".", and spaces
  between them, never leading or trailing), is not "." or "..", doesn't end in ".", and
  isn't a Windows device name (NUL, COM1.txt, "NUL .txt"); so Win32 can't normalize it
  to a different name;
- the rewritten form is at most MAX_TARGET characters (well under MAX_PATH);
- its first segment exists in the Linux root and not in the workspace root;
- the distro mount table (/proc/1/mountinfo, read through the share), walked from
  the root mount through parent IDs the way the kernel looks a path up, ends at the
  mount Linux would use: a drvfs mount of a whole drive (root "/", path=C:\\) on a
  local fixed or removable drive (not subst or network) gives <DRIVE>:/rest, since
  drive mounts are not reachable through the share; any other mount gives
  //<host>/<distro><path>, with the workspace's own host (wsl.localhost or wsl$); drvfs bind or subfolder mounts, several roots and
  sibling mounts on the same point block;
- every existing part of the target can be checked (lstat errors other than "not
  found" block), none is a symlink, junction or app alias (name-surrogate reparse
  tags, AppExecLink), and each one opens (the share can't follow Linux symlinks).
check() returns (updated_tool_input, None), (None, block_message) or (None, None)
for paths it doesn't handle.
"""

import os
import re
from pathlib import Path

UNC_WORKSPACE = re.compile(r"^[\\/]{2}(?:\?[\\/]UNC[\\/])?(wsl\.localhost|wsl\$)[\\/]([^\\/]+)", re.IGNORECASE)
WSL_HINT = re.compile(r"^[\\/]{2}.*wsl", re.IGNORECASE | re.DOTALL)
SAFE_SEGMENT = re.compile(r"[A-Za-z0-9_.-]+(?: +[A-Za-z0-9_.-]+)*")
RESERVED_NAME = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])([ .].*)?", re.IGNORECASE | re.DOTALL)
DRIVE_MOUNT = re.compile(r"/mnt/([A-Za-z])(/.*)?$", re.DOTALL)
DRIVE_ROOT = re.compile(r"(?:^|;)path=([A-Za-z]):\\(?:;|$)")
NAME_SURROGATE = 0x20000000
APP_EXEC_LINK = 0x8000001B
MAX_TARGET = 200
PATH_KEYS = ("path",)
FORMS = "Use a relative path for the workspace, or //wsl.localhost/<distro>/... or <DRIVE>:/... for Linux."


class Unverified(Exception):
    pass


def share_of(cwd):
    match = UNC_WORKSPACE.match(cwd or "")
    return f"//{match.group(1)}/{match.group(2)}" if match else None


def rooted(path):
    stripped = path.lstrip() if isinstance(path, str) else ""
    return stripped[:1] in ("/", "\\") and stripped[1:2] not in ("/", "\\")


def safe_segments(path):
    parts = path[1:].split("/")
    return all(
        SAFE_SEGMENT.fullmatch(part)
        and part not in (".", "..")
        and not part.endswith(".")
        and not RESERVED_NAME.fullmatch(part)
        for part in parts
    )


def mounts(share):
    try:
        lines = Path(f"{share}/proc/1/mountinfo").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise Unverified("the distro mount table couldn't be read") from error
    table = []
    for line in lines:
        fields = line.split(" ")
        if "-" not in fields or fields.index("-") < 6 or len(fields) < fields.index("-") + 4:
            raise Unverified("the distro mount table has a line that couldn't be parsed")
        tail = fields[fields.index("-") + 1 :]
        table.append(
            {
                "id": fields[0],
                "parent": fields[1],
                "root": fields[3],
                "point": fields[4],
                "type": tail[0],
                "options": tail[2],
            }
        )
    return table


def covers(point, path):
    return point == "/" or path == point or path.startswith(point + "/")


def visible_mount(path, table):
    ids = {mount["id"] for mount in table}
    roots = [mount for mount in table if mount["point"] == "/" and mount["parent"] not in ids]
    if len(roots) != 1:
        raise Unverified("has an unclear root mount in the distro mount table")
    current = roots[0]
    while True:
        children = [m for m in table if m["parent"] == current["id"] and covers(m["point"], path) and m is not current]
        if not children:
            return current
        nearest = min(len(m["point"]) for m in children)
        on_top = [m for m in children if len(m["point"]) == nearest]
        if len(on_top) != 1 or len(on_top[0]["point"]) < len(current["point"]):
            raise Unverified("is under stacked mounts whose order is unclear")
        current = on_top[0]


def local_drive(letter):
    import ctypes

    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_unicode_buffer(1024)
    if not kernel32.QueryDosDeviceW(f"{letter}:", buffer, len(buffer)):
        return False
    return buffer.value.startswith("\\Device\\") and kernel32.GetDriveTypeW(f"{letter}:\\") in (2, 3)


def windows_form(path, share):
    mount = visible_mount(path, mounts(share))
    if mount["type"] != "drvfs" and "aname=drvfs" not in mount["options"]:
        return f"{share}{path}"
    drive = DRIVE_ROOT.search(mount["options"].replace(",", ";"))
    if mount["root"] != "/" or not drive:
        raise Unverified(f"is inside '{mount['point']}', a drive mount that isn't a whole drive")
    letter = drive.group(1).upper()
    if not local_drive(letter):
        raise Unverified(f"maps to {letter}:, which isn't a local fixed or removable drive (subst or network drives can differ per session)")
    return f"{letter}:/{path[len(mount['point']):].lstrip('/')}"


def link_tag(tag):
    return tag & NAME_SURROGATE or tag == APP_EXEC_LINK


def exists(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise Unverified(f"goes through '{path}', which couldn't be checked") from error
    if link_tag(getattr(info, "st_reparse_tag", 0)):
        raise Unverified(f"goes through '{path}', a symlink, junction or app alias")
    try:
        os.stat(path)
    except OSError as error:
        raise Unverified(f"goes through '{path}', a Linux symlink the Windows share can't follow") from error
    return True


def verify_target(target):
    path = Path(target)
    for part in [path, *path.parents]:
        if exists(part):
            for parent in part.parents:
                exists(parent)
            return
    raise Unverified("has no existing part on the Windows side")


def route(value, cwd, share):
    if not safe_segments(value):
        reason = "has characters or segments outside the safe set [A-Za-z0-9_.-] (plus spaces inside names)"
        drive = DRIVE_MOUNT.match(value)
        if drive:
            letter = drive.group(1).upper()
            reason += f"; for drive {letter}: use '{letter}:{drive.group(2) or '/'}'"
        raise Unverified(reason)
    if not exists(Path(cwd)):
        raise Unverified("can't be checked against the workspace root, which wasn't found")
    segment = value[1:].split("/", 1)[0]
    if exists(Path(cwd, segment)):
        raise Unverified(f"is ambiguous: '{segment}' exists in the workspace root")
    if not exists(f"{share}/{segment}"):
        raise Unverified(f"starts with '/{segment}', which exists in neither the Linux root nor the workspace root")
    target = windows_form(value, share)
    if len(target) > MAX_TARGET:
        raise Unverified(f"is longer than {MAX_TARGET} characters in Windows form")
    verify_target(target)
    return target


def check(payload):
    tool_input = payload.get("tool_input")
    cwd = payload.get("cwd") or os.getcwd()
    share = share_of(cwd)
    unsure = share is None and (WSL_HINT.search(cwd) or share_of(os.getcwd()))
    if not (share or unsure) or not isinstance(tool_input, dict):
        return None, None
    rewritten = dict(tool_input)
    for key in PATH_KEYS:
        value = rewritten.get(key)
        if not rooted(value):
            continue
        if unsure:
            return None, f"wsl-path-rewrite: blocked. '{value}' is rooted and the workspace '{cwd}' isn't a recognized WSL share form. {FORMS}"
        if value[0] != "/":
            return None, f"wsl-path-rewrite: blocked. '{value}' starts with whitespace or a backslash. {FORMS}"
        try:
            rewritten[key] = route(value, cwd, share)
        except Unverified as reason:
            return None, f"wsl-path-rewrite: blocked. '{value}' {reason}. {FORMS}"
        except Exception as error:
            return None, f"wsl-path-rewrite: blocked. '{value}' couldn't be verified ({error!r}). {FORMS}"
    return (rewritten if rewritten != tool_input else None), None
