# The link audit

Read this when writing the report's link audit, or when `scripts/link_audit.py` fails.

## What a link audit is

Every link a search or page-reading tool returned or was asked for during the research, whether or not anyone opened it. For each: how it arrived, whether it was opened, and where it is recorded.

It is not the list of sources the report used. That list answers "what is this conclusion built on". The audit answers "what else came back, and what did nobody look at". A reader checking the research needs both, and will notice a search result that appears in neither.

## Build it from the records

Searches return many links nobody opens. An agent's own list of them is incomplete by nature, and is lost when the agent stops early. The session's saved tool calls hold every result. So the audit is built by a program from those records.

```
python <skill directory>/scripts/link_audit.py write --out <report folder>/link-audit.md \
    --pages <report folder> --notes <working notes folder or files>
python <skill directory>/scripts/link_audit.py check --against <report folder>
python <skill directory>/scripts/link_audit.py summary
```

- `write` produces the Markdown page and prints the counts. `--pages` and `--notes` let it say, for each link, whether the report names it, only the working notes do, or nothing else does. A paper counts as named when its arXiv number, ACL Anthology id or DOI appears, under any address.
- `check` exits non-zero and lists the missing links when the report folder does not name every link in the records. Run it last. An audit edited by hand, or written from memory, is what it catches.
- `summary` prints the counts as JSON.
- `--also-read <files or folders>` adds pages read where no tool record shows them, such as through a browser. [`browser_read.py`](browser-reading.md) writes this list itself. Each file is a JSON list of `{url, ok}` or `{url, status, error, logged_out, saved}`; a folder means every `index.json` under it. They are listed as their own group, which `--skip-agent` never leaves out. Give `check` the same option.

Then, in the report: link the audit page, and state the counts in a sentence. For example: "327 links were returned or asked for; 111 were opened; the rest were seen only as search excerpts."

## Which session, and which part of it

The session comes from `--transcript`, else `--session-id`, else the `CLAUDE_CODE_SESSION_ID` environment variable, which Claude Code sets for shell commands. The main session and every subagent it started are read.

- **One session, several pieces of work.** Use `--after <ISO time>` and `--before <ISO time>` (UTC) to keep only the tool calls made while this research ran, and `--skip-agent <regular expression>` to leave out subagents whose task description matches. Give `check` the same options as `write`.
- **Research spread over several sessions.** Run `write` once per session with `--session-id` and publish each page, or keep the earlier page and add the new one. Do not drop the earlier links.
- **Run from inside a subagent**, the script still sees the whole session. The parent should build the audit.

## What the labels mean, and do not mean

- *Search hit*: a search returned it. *Asked for*: a page fetch was sent, or a data provider was asked for that page (Reddit through Firecrawl's catalogue). *Downloaded*: a shell command fetched it.
- *Asked for, not returned (HTTP 404)*: the fetch came back, but with the site's own error page. Firecrawl answers a missing page that way, with no error flag; the script reads the status code.
- *Yes, page fetched* means the tool returned text for that address. It does not mean the text was the wanted page (an archive's own navigation counts) or that anyone read it. Read coverage belongs in the source ledger.
- *No, search excerpt only* means returned and not opened. That is not a rejection. If a link was looked at and rejected, the ledger says why.

## How the counts are made

- The total counts each link once. Two agents can meet the same link, so the per-agent rows may add up to more than the total; the page says by how much.
- A page that redirected is one link, under the address that was asked for.
- Browsing a data provider's catalogue and rating a search are not web calls and are not counted.
- Each tool result is read once. The records also keep copies of the requests sent to the model, and those copies repeat earlier results. The first version of this script read both and reported 35 searches where 31 were sent.

Both were found by testing the script on a real session, after it had already produced a published page. If a count looks surprising, suspect the script before the research.

## What it does not list

- Links that only appear inside the text of a fetched page: menus, reference lists, footers. List these separately, by hand, only when the user asks for every discovered link.
- Downloads whose address a script built from a variable, such as a loop over paper numbers. Name those sources in the report by hand.
- Results of tools it does not know. Only tools that reach the public web are read: Exa, Firecrawl, Tavily, Brave, Perplexity, built-in web search and fetch. A search of a private workspace (notes, mail, tickets) returns private links, and those must not be published. `--also-tool <regular expression>` adds a tool; use it only when that tool's results are public.

## When it fails

- **"no record of session"**: the session id is wrong, or the records are elsewhere. Pass `--transcript`.
- **"no web tool calls found"**: either none were made (`--allow-empty`), or the tools used are not in the known list (`--also-tool`), or the record format changed. Do not publish an empty audit to get past this.
- **A note that search results came back in an unrecognised shape**: every address in those results is listed, which can include addresses that were not results. Say so in the report.

The record formats it reads are internal to Claude Code and to Codex, and are not a promise. If an update breaks it, the sturdier capture is a hook that logs each result as it arrives; see [the hook note](enforcement-hook.md).

## Codex

Add `--runtime codex`. The script then reads Codex's rollout records under `~/.codex/sessions/` (or `CODEX_HOME`; `--codex-home` names another folder). With no `--session-id` or `--transcript`, it reads the newest session started in the current folder, and says on its error output which session and how many subagents it read: check that it is this one. One Codex session can span several record files with the same id, and each subagent writes its own file naming the session it belongs to; all of them are read, and a call written in two files is counted once. An approval reviewer's thread is not part of the work and is not read. Codex's own web search is listed as `web_search`. A `--transcript` that names a Codex record is recognised without `--runtime`.

Codex changed how it writes a finished call between late November and 14 December 2026. Earlier, each was an `item_completed` event; later, a tool call is a `mcp_tool_call_end` event, a shell command is the code of an `exec` cell, and its own search is also a `web_search_call`. Both shapes are read, and a call written in both is counted once. `v3` read only the first and reported no web calls on a 14 December session. An `exec` cell is a script, sometimes carrying the text of a file it writes, so only the commands it runs (`cmd: ...`) are read for downloads.

A subagent's file opens with a copy of its parent's conversation, stamped with the time the subagent started. A call is placed where it is first met, so the copy is not counted again, and a call the time window left out stays out.

## Other runtimes

The script reads Claude Code's and Codex's records only. Elsewhere, keep the list by hand as each tool responds, as the evidence contract says, and state in the audit that it was kept by hand and may be incomplete.

## Tests

`python -m unittest test_link_audit` in `scripts/`, on a made-up session. Run it after changing the script. `evals/` holds a check of the whole skill on a small real task.
