# 🍋‍🟩 kiro-lima-hooks

Kiro IDE hooks that check what the agent does and writes, so the rules you care about are enforced by code instead of depending on the agent following steering. Built for Windows, with optional WSL workspaces. Each trigger has one hook entry that runs a Python dispatcher, and the dispatcher runs every check module in that trigger's folder in one process.

## Features

- Use Kiro IDE on Windows with a project inside WSL (`\\wsl.localhost\Ubuntu\...`): Linux paths such as `/etc/hosts`, `/home/<user>/...` or `/mnt/c/...` in file tools reach the real file instead of a new file inside the workspace.
- Enforce steering rules with code when the agent ignores or forgets them, using Stop, UserPromptSubmit and PreToolUse hooks.
- Get warned when the context window fills up (20%, 30%, 40%…) and start a new chat before answers degrade.
- Make the agent check its memories on every prompt and say which ones it used.
- Keep agent replies short: after a long answer, the hook asks for a separate TL;DR message.
- Log the agent's mistakes (LLM error tracking) to a JSONL file.
- Make the agent list the tool mistakes the next session would repeat, with the code or config fix for each.
- Catch links to local files that don't exist in the agent's replies.
- Stop a shell command from running before the file edit it depends on when the agent sends parallel tool calls.
- Stop bash from expanding `$variables` meant for `pwsh.exe -Command` when the agent runs PowerShell from WSL.
- Find out when hooks don't run because the workspace isn't trusted.
- Keep session descriptions out of the Sessions sidebar.
- Add your own checks by dropping a Python file into a folder, with one hook entry per trigger.

## Checks

| Trigger | Module | What it does |
| --- | --- | --- |
| UserPromptSubmit | `30-subagent-recovery` | When a sub-agent ended with an error in the previous turn (for example, the user cancelled the turn), appends its saved final answer or last notes from `sub-executions/<id>.jsonl`, since the agent itself only got "Sub-agent execution was cancelled". |
| UserPromptSubmit | `50-context-guard` | When the session's context fill crosses 20%, 30%, 40%…, holds the prompt once and tells the agent to recommend a new chat. Prompts asking for a handoff pass. |
| UserPromptSubmit | `90-memory-check` | Asks the agent to check its memory index every turn and name the memories it used, plus an error-tracking hint when the prompt looks like a correction. |
| Stop | `10-error-log` | Appends the reply's hidden `<!-- KIRO_ERROR {...} -->` notes to `~/.kiro/llm-errors.jsonl`, validating the types against the steering rules. |
| Stop | `20-stumble-gate` | If tool calls failed this turn, asks for a "Recurring problems for other agents" list: what another session would hit again, and the code or config change that fixes it. |
| Stop | `30-link-check` | Flags Markdown links to local files (`C:/…`, `file://wsl.localhost/…`) that don't exist. |
| Stop | `35-quote-breaks` | Flags `>` quotes whose single line breaks Markdown joins (e.g. a signature), and asks for the draft again in a fenced code block. |
| Stop | `90-tldr-gate` | Replies over 70 words get a request for a follow-up message with a numbered caveman-style TL;DR and a one-line conclusion, at most once per turn. A TL;DR the agent writes without being asked (a `🥜` block or a bold `TL;DR` in the reply) is logged to `llm-errors.jsonl` and answered with a one-line 🚩 notice, never a second TL;DR. A requested block with the wrong format is logged, not re-requested, so the user sees at most one TL;DR per turn. |
| PreToolUse | `10-session-info-scrub` | Drops session descriptions from `update_session_information` calls (optional). |
| PreToolUse | `15-subagent-memory-writes` | Blocks sub-agent tasks that ask for memory add, update or delete, since a sub-agent's memory tool is read-only. |
| PreToolUse | `20-pending-edits` | Blocks a shell command sent in the same parallel batch as a file edit it may depend on. |
| PreToolUse | `25-pwsh-quoting` | Blocks shell commands that pass `pwsh.exe`/`powershell.exe` a double-quoted `-Command` containing `$` or backticks, which bash expands before PowerShell sees them. |
| PreToolUse | `30-wsl-path-rewrite` | In a `\\wsl.localhost\<distro>` workspace, rewrites Linux absolute paths (`/etc/hosts`, `/mnt/c/...`) in file tools to the Windows path they really mean, and blocks anything it can't verify. Kiro otherwise resolves them inside the workspace. |
| PreToolUse | `40-hooks-lint` | Blocks edits that would add a second hook entry for a trigger. |

The Stop checks make the agent send one more message by exiting 1 with instructions on stderr.

The prompt dispatcher also prints `KIRO_HOOKS_RAN` on every prompt. When the marker is missing, the steering rule's trust check tells you the workspace is untrusted, since Kiro disables hooks there without saying so.

## Install

Requires Kiro IDE and Python 3.8+ on `PATH` as `python`.

```powershell
Copy-Item -Recurse -Force scripts\* $env:USERPROFILE\.kiro\scripts\
Copy-Item hooks\hooks.json $env:USERPROFILE\.kiro\hooks\hooks.json
Copy-Item steering\kiro-lima-hooks.md $env:USERPROFILE\.kiro\steering\
```

If you already have a `hooks.json`, merge the three entries into it instead of overwriting it. Changes to `hooks.json` apply to sessions started afterwards; changes to the scripts apply immediately.

On macOS or Linux, replace `python "%USERPROFILE%/...` in `hooks.json` with `python3 "$HOME/...`.

With WSL workspaces, Kiro runs hook commands through `cmd.exe` from the `\\wsl.localhost\...` folder, and cmd.exe adds a "UNC paths are not supported" warning to every hook message the agent sees. Turn it off with:

```powershell
reg add "HKCU\Software\Microsoft\Command Processor" /v DisableUNCCheck /t REG_DWORD /d 1 /f
```

## Adding a check

Drop a `.py` file into `scripts/checks/<trigger>/`. Files run in name order, so the number prefix sets the order. Modules can `import kiro_session` for the session log (`messages.jsonl`) and `KIRO_ROOT`.

| Folder | Function | Return |
| --- | --- | --- |
| `prompt/` | `check(payload)` | `(text, stop)`: text is appended to the prompt; `stop=True` skips later checks. |
| `stop/` | `main(payload)` | `1` with a message on stderr to make the agent continue, else `0`. |
| `pretool/` | `check(payload)` | `(updated_input, block_message)`: a block message blocks the tool call; an updated input replaces it for later checks and for Kiro. |

A crashing check is skipped, except in PreToolUse when the tool call has a rooted path, which is then blocked. The pretool dispatcher also blocks a rooted path when its checks take over 3 seconds, because Kiro runs a timed-out tool call with its original input.

## Settings

`~/.kiro/settings/kiro-lima-hooks.json` (optional):

```json
{ "standaloneHooks": ["stop notification"] }
```

`standaloneHooks` lists hook entries that hooks-lint lets stay separate, e.g. a notification whose shell fallback must run where Python doesn't exist. Create the file yourself: Kiro doesn't let agents write to `~/.kiro/settings/`.

## Kiro behavior these rely on

- Stop exit 1 keeps the agent working with stderr as the reason; PreToolUse exit 2 blocks with stderr; UserPromptSubmit stdout is appended to the prompt.
- PreToolUse exit 0 with `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {...}}}` on stdout replaces the tool input. This is undocumented.
- Hook commands run through `cmd.exe` on Windows, so `%USERPROFILE%` expands.
- Sessions are logged in `~/.kiro/sessions/<bucket>/<session id>/messages.jsonl`, and the agent writes `contextUsage` records there.
