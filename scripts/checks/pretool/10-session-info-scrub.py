"""Drops a non-empty `description` from update_session_information calls.

Optional: delete this file if you want agents to set session descriptions. A description
shows as an extra line under each session in Kiro IDE's Sessions sidebar. The tool is called
directly or, when deferred, through tool_call with tool_id "tool::update_session_information".
An empty description stays, so an existing one can still be cleared.
"""

TOOL = "update_session_information"
TOOL_ID = f"tool::{TOOL}"


def scrub(arguments):
    if isinstance(arguments, dict) and isinstance(arguments.get("description"), str) and arguments["description"] != "":
        return {key: value for key, value in arguments.items() if key != "description"}
    return None


def updated_input(tool_name, tool_input):
    if not isinstance(tool_input, dict):
        return None
    if tool_name == TOOL:
        return scrub(tool_input)
    if tool_name == "tool_call" and tool_input.get("tool_id") == TOOL_ID:
        arguments = scrub(tool_input.get("arguments"))
        return {**tool_input, "arguments": arguments} if arguments is not None else None
    return None


def check(payload):
    return updated_input(payload.get("tool_name"), payload.get("tool_input")), None
