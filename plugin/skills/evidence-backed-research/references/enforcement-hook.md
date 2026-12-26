# Enforcing the link audit with a hook (design note, not built)

**Status, 29 November 2026: not built.** Decided with the owner: adopt only if the script step proves unreliable. This note records the design and the facts it rests on, so the decision can be made quickly when a trigger fires.

## Why a hook at all

On 29 November 2026 a research report was published with a list of the sources used and no list of what else the searches returned. The contract already asked for the full list. A rule existed and was skipped, so more wording was the weakest fix. The fix adopted was mechanical: `scripts/link_audit.py`, run as the skill's last step, with a `check` that fails. That still depends on the step being run. A hook does not.

## Why it is not built yet

- The audit is now one command with a failing check, and `evals/` tests that it gets run. That may be enough.
- `SKILL.md` is shared between agent runtimes. A `hooks:` key in its frontmatter is a Claude Code feature, and its effect on the other runtimes that read this file is untested.
- The documentation is unclear on two points the design depends on (see "Unsettled").
- A hook in user settings runs in every session, research or not, and needs a way to know this skill was used.

## Build it when

1. A research run again ships a report whose `link_audit.py check` fails, or with no audit. The instruction was skipped despite the script.
2. A Claude Code update changes the session record format and `link_audit.py` reports "no web tool calls found" for sessions that used web tools.

The first calls for hook A. The second calls for hook B.

## Two hooks, two jobs

### A. A Stop hook that refuses to finish (enforcement)

When Claude is about to finish, run the check. If the report folder does not name every link in the records, block, and hand back the missing links as the reason.

Sketch, untested:

```yaml
# SKILL.md frontmatter, Claude Code only
hooks:
  Stop:
    - hooks:
        - type: command
          command: 'python "$HOME/.agents/skills/evidence-backed-research/scripts/link_audit_gate.py"'
```

The gate script does not exist. It would:

1. Read the hook's JSON from standard input. If `stop_hook_active` is true, exit 0. This is the documented guard against blocking forever.
2. Find the report folder from a marker the skill writes when the destination is chosen, for example a one-line file in the project. No marker means no research report is in progress: exit 0.
3. Run `link_audit.py check --transcript <transcript_path> --against <report folder>`.
4. On failure, print the missing links to standard error and exit 2. Exit code 2 from a Stop hook blocks, and standard error is given to Claude as the reason. The alternative is to print `{"decision": "block", "reason": "..."}`.

`link_audit.py check` exits 1 when links are missing, not 2, so the gate must translate.

### B. A PostToolUse hook that logs each result (capture)

Log every web tool result as it arrives, through the documented hook interface. The audit then reads the log instead of the session records, and no longer depends on an internal format.

Sketch, untested:

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "mcp__plugin_exa_exa__.*|mcp__plugin_firecrawl_firecrawl__.*|WebSearch|WebFetch",
        "hooks": [{ "type": "command", "command": "python <path>/log_web_result.py", "timeout": 20 }]
      }
    ]
  }
}
```

The logging script does not exist. It would append one line per call to a log in the project: `session_id`, `agent_id`, `tool_name`, `tool_input`, `tool_response`. `link_audit.py` would need a `--log` input.

Costs: one process per web tool call; the log holds whole page texts unless trimmed; the matcher must name only tools that reach the public web, for the privacy reason given in [the link audit reference](link-audit.md).

## Facts the design rests on

Read from the official documentation on 29 November 2026 by a documentation check. Nothing here was tested on this machine.

| Fact | Source |
|---|---|
| A PostToolUse hook receives on standard input: `session_id`, `transcript_path`, `cwd`, `hook_event_name`, `tool_name`, `tool_input`, `tool_response`, `tool_use_id`; MCP tools also carry `mcp_server` | <https://code.claude.com/docs/en/hooks> |
| `transcript_path` is described only as the path to the conversation file. The file is written asynchronously and may lag the conversation | same |
| MCP tools are named `mcp__<server>__<tool>`; a plugin's are `mcp__plugin_<plugin>_<server>__<tool>` | same |
| A matcher made only of letters, digits, `_`, `-`, spaces, commas and `|` is an exact name or list. Any other character makes it an unanchored regular expression. A bare `mcp__memory` matches nothing; `mcp__memory__.*` is needed | same |
| PreToolUse and PostToolUse fire inside subagents; the input then carries `agent_id` and `agent_type` | same; <https://code.claude.com/docs/en/sub-agents> |
| SubagentStop receives `stop_hook_active`, `agent_id`, `agent_type`, `agent_transcript_path` and `last_assistant_message` | same |
| A Stop hook blocks by exit code 2 (standard error becomes the reason) or by JSON `decision: block` with a required `reason` | <https://code.claude.com/docs/en/hooks> |
| `stop_hook_active` is true when Claude is already continuing because a stop hook fired. After eight consecutive continuations with no tool call the block is overridden | same |
| `SKILL.md` frontmatter accepts a `hooks:` key in the same format as settings hooks | <https://code.claude.com/docs/en/skills> |
| `CLAUDE_CODE_SESSION_ID` is set for shell commands and hook processes and matches the hook's `session_id`. `CLAUDE_PROJECT_DIR` is exported to hook processes | <https://code.claude.com/docs/en/env-vars> |
| On Windows a hook command runs in Git Bash by default, PowerShell if Git Bash is absent. Default timeout for command hooks is 600 seconds | <https://code.claude.com/docs/en/hooks> |

One of these was confirmed on this machine: `CLAUDE_CODE_SESSION_ID` was set in a shell command and named the running session.

## Unsettled, to test before relying on either hook

- **Which events a skill's frontmatter accepts.** The documentation gives an example with PreToolUse and no list. Whether Stop works there is not stated.
- **How long a skill's hooks last.** One page says they are removed when the conversation is left; another says they are registered when the skill is invoked and run for the rest of the session.
- **Transcript lag at Stop.** If the newest tool calls are not yet written when the gate runs, the check passes on stale records. A second stop attempt would catch them, but only if there is one.
- **Other runtimes.** What an agent that is not Claude Code does with a `hooks:` key in `SKILL.md`.

## What to do instead, today

Run the script and its check as the skill says, and run the eval in `evals/` when the skill changes.
