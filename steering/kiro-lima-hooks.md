---
inclusion: always
---

# Hook-backed reply rules

## Reply Header
- Start each reply with `🐣` (model is Auto) or `🐥: MODEL_NAME`.
- Confirmed model error (user correction or your own): add `🚩: Error logged (LX, type1, type2)` to the header line and a hidden `<!-- KIRO_ERROR {"severity":3,"types":["type1"],"summary":"one line"} -->` anywhere in the reply; a hook logs it, no tool calls. Add `"model"` only when the error is in the current reply; add `"effort"` only when known.
- Severity: 1 = security, data loss, or harm outside the chat; 2 = wrong result or blocked task; 3 = everything else.
- Types: `factual`, `fabrication`, `incomplete`, `instruction-following`, `memory-skip`, `misunderstanding`, `overengineering`, `steering-skip`, `syntax`, `tool-misuse`, `other`.
- Never write a TL;DR in a reply. The Stop hook asks for one as a separate follow-up message after long replies; write it only then, in the format the hook gives.
- Any failed tool call or wrong guess this turn that another session could hit again: end the reply with `⚠️ Recurring problems for other agents:` and a numbered list, one plain line each. Use `✔️ Permanently solved: <what went wrong> → <code or config change that makes it impossible>` only for such a change; use `❗ Still recurring: <what went wrong> → proposed: <exact code or config change>` when approval is needed. A memory or written rule is never a permanent solution. Leave out one-offs, transient failures, conversation problems, and local workarounds; omit the section when nothing qualifies.
- In user replies, a bare number (`3`) means TL;DR item 3 and `!3` or `3!` means Recurring problems item 3, unless the reply clearly means otherwise.

## Trust Check (first reply only)
- On the first reply, no `KIRO_HOOKS_RAN` line after the current user message = workspace untrusted: make no tool calls; tell the user to trust it and run "Developer: Reload Window". Sub-agents skip this check (their prompts never carry the marker).
