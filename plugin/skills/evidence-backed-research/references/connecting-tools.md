# Connecting Exa and Firecrawl

Read this when the Exa or Firecrawl tools are missing from the runtime, before falling back to another search tool.

Both are hosted MCP servers. The Claude Code plugins point at them too (Exa plugin 3.4.1: `https://mcp.exa.ai/mcp`; Firecrawl plugin 2.0.0: `https://mcp.firecrawl.dev/v2/mcp-search`). So a missing tool means the server is not connected in this environment. It does not mean MCP cannot work here. Connecting it takes one setup step, done by the person; the research method does not change.

## What to do when a tool is missing

1. Say which tool is missing, and give the person the lines below for their environment. Ask them to connect it and start a new session. A connection made during a session usually appears only in the next one.
2. If they would rather go on without it, use what is available (built-in web search and fetch, then [the browser reader](browser-reading.md)), and state in the report which tool was missing and what was used instead.

Never ask for an API key in the chat, and never write one into a file of the research or of this skill.

## Three ways to connect

| Way | Who holds the credential | Works where |
|---|---|---|
| **Sign in to the service.** The client opens a browser, the person signs in to Exa or Firecrawl and approves | The client; usage is billed to the Exa or Firecrawl team chosen at sign-in | Wherever a browser sign-in can be completed: Claude Code and Codex on a computer |
| **A connector or plugin** from Claude's or ChatGPT's directory | claude.ai or ChatGPT | claude.ai chat, Claude Desktop and Cowork; Claude Code cloud sessions (the connectors turned on in claude.ai); ChatGPT and Codex |
| **An API key** sent as a header to the same server | An environment variable or a secret of the environment | Sandboxes with no browser: Claude Code cloud, Codex cloud, CI |

Use sign-in or an API key rather than no credential. Both servers also answer without one, but with tight rate limits; Exa's then needs a direct IPv4 connection, which a sandbox behind a proxy may not have, and Firecrawl's then offers only search, scrape and parse, without the data catalogue used for Reddit.

| | Exa | Firecrawl |
|---|---|---|
| Sign-in address | `https://mcp.exa.ai/mcp?login` | `https://mcp.firecrawl.dev/v2/mcp-oauth` |
| API-key address | `https://mcp.exa.ai/mcp` | `https://mcp.firecrawl.dev/v2/mcp` |
| API-key header | `x-api-key: <key>`, or `Authorization: Bearer <key>` | `Authorization: Bearer fc-<key>` |

A token made by signing in works only on the MCP server, not on the service's REST API. That does not matter here: this skill uses only the MCP tools.

## By environment

**Claude Code on a computer.** Sign in:

```
claude mcp add --transport http exa "https://mcp.exa.ai/mcp?login"
claude mcp add --transport http firecrawl https://mcp.firecrawl.dev/v2/mcp-oauth
```

Then run `/mcp` in a session, pick each server and sign in in the browser (or `claude mcp login <name>` from the shell). Or install the plugins: `claude plugin install exa@claude-plugins-official` and the Firecrawl plugin from `/plugin`. Firecrawl's `/v2/mcp-search` address, which its plugin uses, is the Claude-connector form: one sign-in through claude.ai covers Claude chat and Claude Code. Use `/v2/mcp-oauth` to sign in to Firecrawl directly instead.

**Codex CLI and the Codex app.** Sign in:

```
codex mcp add exa --url "https://mcp.exa.ai/mcp?login"
codex mcp add firecrawl --url https://mcp.firecrawl.dev/v2/mcp-oauth
```

If the browser does not open, run `codex mcp login <name>`. Check with `/mcp` in a session. Or install both from the plugin directory (`chatgpt.com/plugins`), which ChatGPT and Codex share.

**Claude Code cloud sessions** (claude.ai/code). There is no browser in the session, so it cannot sign in. Two ways:

- Turn on the Exa and Firecrawl connectors in claude.ai. A cloud session in the person's own environment gets them, and their traffic goes through Anthropic's servers, so the environment's network allowlist does not apply.
- Or an API key: add the servers to the repository's `.mcp.json` with the key read from a variable, and set that variable in the cloud environment's settings. Anyone who uses the environment can read its variables.

```json
{
  "mcpServers": {
    "exa": {"type": "http", "url": "https://mcp.exa.ai/mcp",
            "headers": {"x-api-key": "${EXA_API_KEY}"}},
    "firecrawl": {"type": "http", "url": "https://mcp.firecrawl.dev/v2/mcp",
                  "headers": {"Authorization": "Bearer ${FIRECRAWL_API_KEY}"}}
  }
}
```

Not tried yet: whether an environment's network secrets (keys the proxy adds to requests, never visible in the session) reach MCP traffic as well as commands like `curl`, and whether `mcp.exa.ai` and `mcp.firecrawl.dev` must also be added to the environment's Allowed domains for this route.

**Codex cloud.** Install both plugins from the plugin directory, or add the servers with a key from the environment's variables:

```toml
[mcp_servers.exa]
url = "https://mcp.exa.ai/mcp"
env_http_headers = { "x-api-key" = "EXA_API_KEY" }

[mcp_servers.firecrawl]
url = "https://mcp.firecrawl.dev/v2/mcp"
bearer_token_env_var = "FIRECRAWL_API_KEY"
```

In Codex Cloud (Legacy), secrets are removed before the agent starts, so the key must be an environment variable, not a secret. Not tried yet in either Codex Cloud version.

**claude.ai chat, Claude Desktop and Cowork.** Add Exa and Firecrawl from the connector directory (the plus button in a chat, then Add connector). There is no safe place for an API key in a chat's sandbox, so use the connectors only.

**Any other agent that supports remote MCP.** Add the addresses above in its usual `mcpServers` form. A client that runs only local servers can reach them through `npx -y mcp-remote <address>`.

## What still differs between environments

- **Tool names.** The same tool has a different prefix in each: `mcp__plugin_exa_exa__web_search_exa` (Claude Code plugin), `mcp__claude_ai_Exa__web_search_exa` (a claude.ai connector in Claude Code), `mcp__exa__web_search_exa` (`claude mcp add`), `web_search_exa` (Codex). Find the tools by what they are, not by one exact name. `link_audit.py` matches any tool whose name contains `exa` or `firecrawl`.
- **The link audit.** It needs the session's records. They exist in Claude Code (also in a cloud session, inside its machine) and in Codex. In claude.ai chat, Desktop and Cowork there are none: keep the list of links by hand as each tool responds, as [the link audit reference](link-audit.md) says for other runtimes, and say so in the report.
- **This skill itself.** A cloud session loads only what its repository and plugins bring, not the skills on the person's computer. claude.ai loads a skill only once it is uploaded there.

## Sources

Read on 20 Dec 2026: Exa MCP (exa.ai/docs/get-started/exa-mcp), Firecrawl authentication and MCP setup (docs.firecrawl.dev/authentication, /mcp-server, /mcp-server/keyless, /quickstarts/codex-cli), Claude Code MCP and cloud environments (code.claude.com/docs/en/mcp, /cloud-environments), Codex configuration and cloud environments (learn.chatgpt.com/docs/config-file/config-reference, /environments/cloud-environments, /environments/cloud-environment), and claude.ai code execution's network settings (support.claude.com article 12111783). The plugin addresses come from the installed plugins' own settings.
