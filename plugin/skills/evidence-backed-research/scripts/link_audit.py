"""Every link a research session's web tools returned or were asked for.

    python link_audit.py write --out LINK-AUDIT.md --pages REPORT_DIR [--notes NOTES_DIR]
    python link_audit.py check --against REPORT_DIR
    python link_audit.py summary

Why this exists: a list of the sources a report USED is not a link audit. Searches return many
links nobody opens, and an agent's own list of them is lost if the agent stops early or forgets.
The session's saved tool calls hold every result, so this reads them back instead of trusting
anyone's memory.

What it reads, in Claude Code: the session records, `~/.claude/projects/<project>/<session>.jsonl`,
the subagent records beside them, and large results kept in `tool-results/`. The session is taken
from `--transcript`, else `--session-id`, else the CLAUDE_CODE_SESSION_ID environment variable.

In Codex (`--runtime codex`): the rollout records under `~/.codex/sessions/` (or CODEX_HOME). One
session can span several files with the same id, and each subagent writes its own file whose
`session_meta` names the session it belongs to; all of them are read, and an approval reviewer's
thread is not. The session is taken from `--transcript`, else `--session-id`, else the newest
session started in the current folder. A `--transcript` that is a Codex record is recognised
without `--runtime`. Codex changed how it writes a finished call between November and December
2026; both shapes are read (see `codex_call`).

A data provider run through Firecrawl's catalogue (`alexandria_library_read`, used for Reddit)
counts too: a call that names a page is a fetch of it, a search is a search. Pages read where no
tool record shows them, such as through a browser, are added with `--also-read`.

Both record formats are internal to their tools and may change, so this fails loudly when it finds
no session or no web tool calls. Other agent runtimes are not supported: there, keep the list by
hand as each tool responds, as the evidence contract says.

What it lists: links a search returned, links a page fetch was asked for (with the outcome), and
links fetched by a shell command. What it does not list: links that only appear inside the text of
a fetched page, and downloads whose address a script built from a variable.

Only tools that reach the public web are read (see WEB_TOOLS). A search of a private workspace
returns private links, which must not be published; add a tool with `--also-tool REGEX` only when
its results are public.

Python 3.9 or newer, standard library only.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import pathlib
import re
import sys

# Tools whose results are public web addresses. Matched against the tool's full name.
WEB_TOOLS = re.compile(r"(?i)(exa|firecrawl|tavily|brave|perplexity|serp|duckduckgo)"
                       r"|^(WebSearch|WebFetch|web_search|web_fetch)$")
SEARCH = re.compile(r"(?i)search")
FETCH = re.compile(r"(?i)(fetch|scrape|crawl|extract|read_paper|inspect_paper|map)")
SHELLS = {"Bash", "PowerShell", "CommandExecution"}
# Tools of a web provider that do not reach the web: browsing its catalogue, rating a result.
NOT_WEB = re.compile(r"(?i)(alexandria_library_search|find_tools|_feedback)$")
# A data provider's catalogue run: each call names a provider, a capability and its options.
PROVIDER_CALLS = re.compile(r"(?i)alexandria_library_read$")
LINK_KEYS = {"url", "u", "link", "permalink", "href", "url_overridden_by_dest"}
CODEX_BUILT_IN_SEARCH = "web_search"   # what Codex's own web search is called in these records
CODEX_SKIP_THREADS = {"guardian_review"}   # an approval reviewer's thread, not part of the work
CODEX_SHELL_CALLS = {"exec", "exec_command", "shell", "shell_command", "local_shell"}
CODEX_LINES = ('"item_completed"', '"mcp_tool_call_end"', '"web_search_call"', '"custom_tool_call"',
               '"function_call"')
# The command string in a Codex `exec` cell's call: cmd: "...", cmd: '...' or cmd: `...`.
JS_COMMAND = re.compile(r"""\bcmd\s*:\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|`((?:[^`\\]|\\.)*)`)""",
                        re.S)
ALSO_READ = "also-read"
DOWNLOAD = re.compile(r"(?i)\b(curl|wget|Invoke-WebRequest|iwr|git\s+(ls-remote|clone))\b"
                      r"|fetch[\w-]*\.(sh|py|ps1)")
# A bracket pair inside an address is kept ("rates (2025).pdf"); an unpaired ")" ends it, as in
# a Markdown link "[t](https://x)".
URL = re.compile(r"https?://(?:[^\s\"'<>`\\()\]}|]|\([^\s\"'<>`\\()\]}|]*\))+")
SAVED = re.compile(r"Full output saved to:\s*(\S+)")
PAPER_IDS = (r"ar(?:xiv|5iv)(?:\.labs\.arxiv)?\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})",
             r"aclanthology\.org/([a-z0-9.\-]+?)(?:\.pdf|/|$)",
             r"doi\.org/(10\.[^\s]+)")
MAIN = "main"


class NoSession(Exception):
    """The session's records could not be found."""


def clean(url: str) -> str:
    return url.rstrip(".,;:'\"")


# ---------------------------------------------------------------------------- finding the session

def find_session(session_id: str | None = None, transcript: str | None = None,
                 projects_root: pathlib.Path | None = None) -> dict:
    """The main record, the subagent records and the folder of large results for one session."""
    if transcript:
        main = pathlib.Path(transcript)
        if not main.exists():
            raise NoSession(f"no such transcript: {main}")
    else:
        session_id = session_id or os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not session_id:
            raise NoSession("no session named: pass --session-id or --transcript "
                            "(CLAUDE_CODE_SESSION_ID is not set)")
        root = projects_root or pathlib.Path.home() / ".claude" / "projects"
        found = sorted(root.glob(f"*/{session_id}.jsonl"))
        if not found:
            raise NoSession(f"no record of session {session_id} under {root}")
        main = found[0]
    side = main.with_suffix("")
    if main.parent.name == "subagents":            # one agent's own record was named
        return {"main": main, "subagents": [], "tool_results": main.parent.parent / "tool-results",
                "id": main.stem}
    return {"main": main, "subagents": sorted((side / "subagents").glob("agent-*.jsonl")),
            "tool_results": side / "tool-results", "id": main.stem}


# ------------------------------------------------------------------------- reading tool results

def result_text(content, tool_results: pathlib.Path) -> str:
    """A tool result as text, following the pointer when a large result was kept in a side file."""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
    else:
        text = ""
    saved = SAVED.search(text)
    if saved:
        named = pathlib.Path(saved.group(1))
        for candidate in (named, tool_results / named.name):
            if candidate.exists():
                raw = candidate.read_text(encoding="utf-8", errors="replace")
                try:
                    data = json.loads(raw)
                    return result_text(data, tool_results) if isinstance(data, list) else raw
                except ValueError:
                    return raw
    return text


def search_hits(text: str) -> tuple[list[tuple[str, str]], bool]:
    """(title, link) for each result a search returned, and whether the shape was recognised."""
    hits = [(t.strip(), clean(u)) for t, u in
            re.findall(r"(?m)^Title: (.*)\n(?:(?!Title: ).*\n){0,3}?URL: (\S+)", text)]
    if hits:
        return hits, True
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None:
        def walk(node):
            if isinstance(node, dict):
                url = node.get("url") or node.get("link")
                if isinstance(url, str) and url.startswith("http"):
                    hits.append((str(node.get("title") or ""), clean(url)))
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(data)
        if hits:
            return hits, True
    pairs = re.findall(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"url"\s*:\s*"(https?://[^"]+)"', text)
    pairs += [(t, u) for u, t in
              re.findall(r'"url"\s*:\s*"(https?://[^"]+)"\s*,\s*"title"\s*:\s*"((?:[^"\\]|\\.)*)"', text)]
    if pairs:
        return [(t, clean(u)) for t, u in pairs], True
    return [("", clean(u)) for u in URL.findall(text)], False


def asked_urls(given: dict) -> list[str]:
    urls = []
    for key in ("url", "urls"):
        value = given.get(key)
        if isinstance(value, str):
            urls.append(value)
        elif isinstance(value, list):
            urls += [v for v in value if isinstance(v, str)]
    return [clean(u) for u in urls if u]


def is_conversation(record: dict) -> bool:
    """A turn of the conversation, as opposed to a stored copy of a request to the model."""
    return not str(record.get("type") or "").startswith("api-request")


def observations(path: pathlib.Path, tool_results: pathlib.Path, also: re.Pattern | None = None,
                 after: str = "", before: str = "") -> list[dict]:
    """One record for every tool call in one transcript that touched the public web.

    `after` and `before` are ISO times, compared with each result's own time: a long session can
    hold more than one piece of work, and only the calls inside the window belong to this one.

    Each result is read once. The records also keep copies of the requests sent to the model, and
    those copies repeat earlier tool results: on the first real session, 10 to 75 results per
    transcript were stored twice. Reading both counted searches that were never sent again."""
    calls, out, read = {}, [], set()
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not is_conversation(record):
                continue
            content = (record.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            stamp = str(record.get("timestamp") or "")
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use":
                    calls.setdefault(part.get("id"), part)
                    continue
                call_id = part.get("tool_use_id")
                if part.get("type") != "tool_result" or call_id not in calls or call_id in read:
                    continue
                read.add(call_id)
                if (after or before) and not stamp:
                    continue                      # no time on it: cannot be shown to be inside
                if (after and stamp < after) or (before and stamp >= before):
                    continue
                call = calls[call_id]
                name, given = call.get("name", ""), call.get("input") or {}
                out += classify(name, given, lambda: result_text(part.get("content"), tool_results),
                                bool(part.get("is_error")), also)
    return out


def classify(name: str, given: dict, text, failed: bool, also: re.Pattern | None = None) -> list[dict]:
    """What one finished tool call says about the public web, in either runtime's records.

    `text` is a function returning the result as text, so a result is only read for web tools."""
    if name in SHELLS:
        command = given.get("command", "")
        if isinstance(command, list):                # Codex keeps the program and its arguments
            command = " ".join(str(c) for c in command)
        if DOWNLOAD.search(command):
            return [{"kind": "download", "tool": name, "url": clean(u)}
                    for u in URL.findall(command) if "$" not in u and "{" not in u]
        return []
    if not (WEB_TOOLS.search(name) or (also and also.search(name))) or NOT_WEB.search(name):
        return []
    text = text()
    calls = given.get("calls") if PROVIDER_CALLS.search(name) else given.get("alexandria")
    if calls:
        return provider_calls(name, calls if isinstance(calls, list) else [calls], text, failed)
    asked = asked_urls(given)
    if asked and FETCH.search(name) or (asked and not SEARCH.search(name)):
        out = []
        status = page_problem(text)
        for url in asked:
            code = re.search(re.escape(url) + r"\s*:\s*([A-Z][A-Z_]{5,})", text)
            problem = code.group(1) if code else status or ("error" if failed else "")
            out.append({"kind": "fetch", "tool": name, "url": url, "ok": not failed and not problem,
                        "problem": problem})
        return out
    if SEARCH.search(name):
        hits, recognised = ([], True) if failed else search_hits(text)
        return [{"kind": "search", "tool": name, "hits": hits, "recognised": recognised,
                 "query": str(given.get("query") or given.get("q") or "")}]
    return []


def page_problem(text: str) -> str:
    """Why a fetch returned no page, when its result is JSON that says so: Firecrawl answers a
    missing page with the site's own status code and no error flag."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    meta = data.get("metadata")
    status = meta.get("statusCode") if isinstance(meta, dict) else None
    if isinstance(status, int) and status >= 400:
        return f"HTTP {status}"
    return "error" if data.get("success") is False else ""


def provider_hits(node, hits: list | None = None) -> list[tuple[str, str]]:
    """(title, link) for every link a data provider's records hold, such as Reddit posts."""
    hits = [] if hits is None else hits
    if isinstance(node, dict):
        title = str(node.get("title") or node.get("t") or "")
        for key, value in node.items():
            if key in LINK_KEYS and isinstance(value, str):
                if value.startswith("/r/"):                  # a Reddit permalink
                    value = "https://www.reddit.com" + value
                if value.startswith(("http://", "https://")):
                    hits.append((title, clean(value)))
            elif isinstance(value, (dict, list)):
                provider_hits(value, hits)
    elif isinstance(node, list):
        for value in node:
            provider_hits(value, hits)
    return hits


def provider_calls(name: str, calls: list, text: str, failed: bool) -> list[dict]:
    """A data provider run (Firecrawl's catalogue, for Reddit and the like): each call that names a
    page is a fetch of it, and each search is a search with the links its records hold.

    A result too large to return is kept by the provider and read back with its `bash` capability;
    a read-back that returns links counts as a search, its command standing in for the query."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        data = None
    rows = []
    if isinstance(data, dict):
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        rows = inner.get("alexandria") if isinstance(inner.get("alexandria"), list) else []
    out, loose = [], not rows
    for index, call in enumerate(calls):
        if not isinstance(call, dict):
            continue
        row = rows[index] if index < len(rows) and isinstance(rows[index], dict) else {}
        body = row.get("data") if isinstance(row.get("data"), dict) else {}
        options = call.get("options") if isinstance(call.get("options"), dict) else {}
        capability = str(call.get("capability") or "")
        tool = f"{name} {call.get('provider')}/{capability}"
        bad = failed or bool(row.get("error")) or body.get("success") is False
        asked = asked_urls(options)
        if asked:
            out += [{"kind": "fetch", "tool": tool, "url": url, "ok": not bad,
                     "problem": "error" if bad else ""} for url in asked]
            continue
        if capability == "bash":
            stdout = body.get("stdout")
            try:
                hits = provider_hits(json.loads(stdout)) if not bad else []
            except (TypeError, ValueError):
                hits = []
            if hits:
                out.append({"kind": "search", "tool": tool, "hits": hits, "recognised": True,
                            "query": f"kept result read back: {options.get('command') or ''}".strip()})
            continue
        if not SEARCH.search(capability):
            continue
        if bad:
            hits, recognised = [], True
        elif loose:                    # the result was not the provider's JSON: take every address
            hits, recognised = search_hits(text)
            loose = False
        else:
            hits, recognised = provider_hits(row), True
        out.append({"kind": "search", "tool": tool, "hits": hits, "recognised": recognised,
                    "query": str(options.get("query") or options.get("q") or "")})
    return out


def agent_labels(main: pathlib.Path) -> dict[str, str]:
    """What each subagent was for, read from the call that started it."""
    calls, labels = {}, {}
    with main.open(encoding="utf-8") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            content = (record.get("message") or {}).get("content")
            if not isinstance(content, list) or not is_conversation(record):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use" and part.get("name") in ("Agent", "Task"):
                    calls[part.get("id")] = (part.get("input") or {}).get("description", "")
                elif part.get("type") == "tool_result" and part.get("tool_use_id") in calls:
                    found = re.search(r"agentId:\s*([0-9a-f]{6,})", result_text(part.get("content"),
                                                                               pathlib.Path(".")))
                    if found:
                        labels[found.group(1)] = calls[part["tool_use_id"]]
    return labels


def collect(session: dict, also: re.Pattern | None = None, after: str = "", before: str = "") -> list[dict]:
    """Every agent's observations: [{'agent', 'label', 'observations'}], the main session first."""
    labels = agent_labels(session["main"])
    results = session["tool_results"]
    groups = [{"agent": MAIN, "label": "Main session",
               "observations": observations(session["main"], results, also, after, before)}]
    for path in session["subagents"]:
        agent = path.stem.removeprefix("agent-")
        groups.append({"agent": agent, "label": labels.get(agent) or f"Agent {agent[:8]}",
                       "observations": observations(path, results, also, after, before)})
    return groups


# ------------------------------------------------------------------------ Codex's session records

def codex_home(given: str | None = None) -> pathlib.Path:
    return pathlib.Path(given or os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")


def codex_meta(path: pathlib.Path) -> dict:
    """The `session_meta` that opens a Codex record, or {} when the file is not one."""
    try:
        with path.open(encoding="utf-8") as lines:
            first = json.loads(lines.readline())
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    if not isinstance(first, dict) or first.get("type") != "session_meta":
        return {}
    return first.get("payload") or {}


def find_codex_session(session_id: str | None = None, transcript: str | None = None,
                       home: str | None = None, cwd: str | None = None) -> dict:
    """Every record file of one Codex session: the session's own files, then each subagent's."""
    root = codex_home(home) / "sessions"
    if transcript:
        named = pathlib.Path(transcript)
        meta = codex_meta(named)
        if not meta:
            raise NoSession(f"not a Codex session record: {named}")
        if meta.get("thread_source") == "subagent":   # one agent's own record was named
            return {"main": [named], "subagents": [], "id": str(meta.get("id"))}
        session_id = str(meta.get("id"))
    records = [(p, codex_meta(p)) for p in sorted(root.rglob("rollout-*.jsonl"))] if root.exists() else []
    records = [(p, m) for p, m in records if m]
    if not session_id:
        here = os.path.normcase(os.path.abspath(cwd or os.getcwd()))
        started_here = [(p.stat().st_mtime, str(m.get("id"))) for p, m in records
                        if m.get("thread_source") not in CODEX_SKIP_THREADS | {"subagent"}
                        and os.path.normcase(os.path.abspath(str(m.get("cwd") or ""))) == here]
        if not started_here:
            raise NoSession(f"no Codex session started in {here}: pass --session-id or --transcript")
        session_id = max(started_here)[1]
    main = sorted((p for p, m in records if str(m.get("id")) == session_id
                   and m.get("thread_source") not in CODEX_SKIP_THREADS | {"subagent"}),
                  key=lambda p: str(codex_meta(p).get("timestamp") or ""))
    if not main:
        raise NoSession(f"no record of Codex session {session_id} under {root}")
    agents: dict[str, dict] = {}
    for path, meta in sorted(records, key=lambda r: str(r[1].get("timestamp") or "")):
        if meta.get("thread_source") != "subagent" or str(meta.get("session_id")) != session_id:
            continue
        agent = agents.setdefault(str(meta.get("id")), {"paths": [], "label": codex_label(meta)})
        agent["paths"].append(path)
    return {"main": main, "id": session_id,
            "subagents": [(agent, a["label"], a["paths"]) for agent, a in agents.items()]}


def codex_label(meta: dict) -> str:
    """A subagent's name, from the path its parent gave it, and the nickname Codex gave it."""
    path = str(meta.get("agent_path") or "").rstrip("/").rsplit("/", 1)[-1].replace("_", " ")
    nick = str(meta.get("agent_nickname") or "")
    label = path or f"Agent {str(meta.get('id'))[:8]}"
    return f"{label} ({nick})" if nick else label


def codex_web_search(item: dict) -> list[dict]:
    """Codex's own web search: a search with its results, or a page it opened."""
    action = item.get("action") or {}
    kind = action.get("type") or "search"
    if kind == "open_page" and action.get("url"):
        return [{"kind": "fetch", "tool": CODEX_BUILT_IN_SEARCH, "url": clean(str(action["url"])),
                 "ok": True, "problem": ""}]
    if kind != "search":
        return []
    queries = action.get("queries") or [action.get("query") or item.get("query") or ""]
    hits = [(str(r.get("title") or ""), clean(str(r["url"]))) for r in item.get("results") or []
            if isinstance(r, dict) and str(r.get("url") or "").startswith("http")]
    return [{"kind": "search", "tool": CODEX_BUILT_IN_SEARCH, "hits": hits, "recognised": True,
             "query": "; ".join(str(q) for q in queries if q)}]


def codex_call(record, also: re.Pattern | None = None):
    """One Codex record as (call id, how complete, time, a function giving its observations), or
    None when it is not a call that can touch the web.

    Codex has written a finished call in two shapes. Up to late November 2026 each was an
    `item_completed` event holding the call and its result together. By 14 December a tool's call
    was a `mcp_tool_call_end` event (the result under `Ok` or `Err`), a shell command was a
    `custom_tool_call` or `function_call` in the conversation, and Codex's own search was also a
    `web_search_call` there. Both shapes give a call the same id ("exec-...", "ws_..."), so a call
    written in both is read once, from the shape that holds more of it."""
    payload = record.get("payload") if isinstance(record, dict) else None
    if not isinstance(payload, dict):
        return None
    shape, stamp = payload.get("type"), str(record.get("timestamp") or "")
    if shape == "item_completed":
        item = payload.get("item")
        if not isinstance(item, dict):
            return None
        kind = item.get("type")
        if kind == "McpToolCall":
            result = item.get("result")
            failed = (item.get("status") == "failed" or bool(item.get("error"))
                      or (isinstance(result, dict) and bool(result.get("isError"))))
            content = result.get("content") if isinstance(result, dict) else result
            return item.get("id"), 2, stamp, lambda: classify(
                str(item.get("tool") or ""), item.get("arguments") or {},
                lambda: result_text(content, pathlib.Path(".")), failed, also)
        if kind == "WebSearch" or (kind == "Extension" and item.get("kind") == "web.search"):
            return item.get("id"), 2, stamp, lambda: codex_web_search(item)
        if kind == "CommandExecution":
            return item.get("id"), 2, stamp, lambda: classify(
                "CommandExecution", {"command": item.get("command") or ""}, lambda: "", False)
        return None
    if shape == "mcp_tool_call_end":
        called = payload.get("invocation") if isinstance(payload.get("invocation"), dict) else {}
        result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        answer = result.get("Ok") if isinstance(result.get("Ok"), dict) else {}
        failed = "Err" in result or bool(answer.get("isError"))
        content = answer.get("content")
        return payload.get("call_id"), 2, stamp, lambda: classify(
            str(called.get("tool") or ""), called.get("arguments") or {},
            lambda: result_text(content, pathlib.Path(".")), failed, also)
    if record.get("type") != "response_item":
        return None
    if shape == "web_search_call":               # the query only: the results are in the event
        return payload.get("id"), 1, stamp, lambda: codex_web_search(payload)
    if shape in ("custom_tool_call", "function_call") and payload.get("name") in CODEX_SHELL_CALLS:
        if shape == "custom_tool_call" and payload.get("name") == "exec":
            commands = exec_commands(str(payload.get("input") or ""))
        else:
            command = payload.get("input")
            if command is None:
                try:
                    given = json.loads(payload.get("arguments") or "{}")
                except (TypeError, ValueError):
                    given = {}
                command = (given.get("cmd") or given.get("command") or "") if isinstance(given, dict) else ""
            commands = [command]
        return payload.get("call_id") or payload.get("id"), 1, stamp, lambda: [
            o for command in commands
            for o in classify("CommandExecution", {"command": command}, lambda: "", False)]
    return None


def exec_commands(code: str) -> list[str]:
    """The shell commands a Codex `exec` cell runs: the `cmd` it hands to each exec_command.

    A cell is a script, and can carry whole files it writes, so a download word anywhere in it says
    nothing about the addresses elsewhere in it. A command held in a variable is not seen, as with
    an address a script builds."""
    return [next(g for g in m.groups() if g is not None) for m in JS_COMMAND.finditer(code)]


def codex_observations(paths: list[pathlib.Path], also: re.Pattern | None = None, after: str = "",
                       before: str = "", seen: set | None = None) -> list[dict]:
    """One record for every finished tool call in these Codex files that touched the public web.

    A call already met, in another file of the same session or in another shape, is not read
    again (see `codex_call`). That holds for a call left out by the time window too: a subagent's
    file opens with a copy of its parent's conversation, stamped with the time the subagent
    started, so a call made before the window would come back inside it."""
    seen = set() if seen is None else seen
    found: dict = {}
    outside: set = set()
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if not any(mark in line for mark in CODEX_LINES):
                    continue
                try:
                    call = codex_call(json.loads(line), also)
                except ValueError:
                    continue
                if call is None:
                    continue
                key, rank, stamp, observe = call
                key = object() if key is None else key
                if key in seen or key in outside or (key in found and found[key][0] >= rank):
                    continue
                if key not in found and ((after or before) and not stamp
                                         or (after and stamp < after) or (before and stamp >= before)):
                    outside.add(key)                  # decided where the call is first met
                    continue
                found[key] = (rank, observe())
    seen.update(found)
    seen.update(outside)
    return [o for _, observed in found.values() for o in observed]


def also_read(paths: list[str]) -> list[dict]:
    """Pages read outside the tool records, such as through a browser: each file is a JSON list of
    {"url", and "ok", or "status" with "error", "logged_out", "saved"}; a folder means every
    index.json under it. The page counts as opened when it says so."""
    files: list[pathlib.Path] = []
    for given in paths:
        path = pathlib.Path(given)
        files += sorted(path.rglob("index.json")) if path.is_dir() else [path]
    out = []
    for path in files:
        entries = json.loads(path.read_text(encoding="utf-8"))
        for entry in entries if isinstance(entries, list) else []:
            url = entry.get("url") if isinstance(entry, dict) else None
            if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                continue
            status = entry.get("status")
            if "ok" in entry:
                ok = bool(entry["ok"])
            else:
                ok = (not entry.get("error") and not entry.get("logged_out")
                      and bool(entry.get("saved", True))
                      and (not isinstance(status, int) or 200 <= status < 300))
            problem = "" if ok else (str(entry.get("error") or "")[:60]
                                     or ("logged out" if entry.get("logged_out") else "")
                                     or (f"HTTP {status}" if isinstance(status, int) else "not saved"))
            out.append({"kind": "fetch", "tool": "browser", "url": clean(url), "ok": ok,
                        "problem": problem})
    return out


def collect_codex(session: dict, also: re.Pattern | None = None, after: str = "",
                  before: str = "") -> list[dict]:
    """Every agent's observations, as `collect` gives them, from a Codex session."""
    seen: set = set()
    groups = [{"agent": MAIN, "label": "Main session",
               "observations": codex_observations(session["main"], also, after, before, seen)}]
    for agent, label, paths in session["subagents"]:
        groups.append({"agent": agent, "label": label,
                       "observations": codex_observations(paths, also, after, before, seen)})
    return groups


# ----------------------------------------------------------------------------------- the links

def links_of(group: dict) -> "collections.OrderedDict[str, dict]":
    """Each distinct link one agent met, with how it arrived and whether it was opened."""
    links: collections.OrderedDict[str, dict] = collections.OrderedDict()

    def link(url):
        return links.setdefault(url, {"title": "", "hits": 0, "fetch": None, "problem": "",
                                      "download": False})
    for o in group["observations"]:
        if o["kind"] == "search":
            for title, url in o["hits"]:
                entry = link(url)
                entry["hits"] += 1
                entry["title"] = entry["title"] or title
        elif o["kind"] == "fetch":
            entry = link(o["url"])
            entry["fetch"] = bool(entry["fetch"]) or o["ok"]
            if not o["ok"]:
                entry["problem"] = o["problem"] or "no content"
        elif o["kind"] == "download":
            link(o["url"])["download"] = True
    return links


def all_links(groups: list[dict]) -> set[str]:
    return {url for group in groups for url in links_of(group)}


def merged_links(groups: list[dict]) -> "collections.OrderedDict[str, dict]":
    """Each distinct link in the whole session, once, however many agents met it."""
    return links_of({"observations": [o for group in groups for o in group["observations"]]})


def how_reached(entry: dict) -> str:
    parts = []
    if entry["hits"]:
        parts.append("search hit" + (f", {entry['hits']} times" if entry["hits"] > 1 else ""))
    if entry["fetch"] is not None:
        parts.append("asked for")
    if entry["download"]:
        parts.append("downloaded")
    return "; ".join(parts)


def opened(entry: dict) -> str:
    if entry["fetch"]:
        return "Yes, page fetched"
    if entry["download"]:
        return "Yes, downloaded"
    if entry["fetch"] is False:
        return f"Asked for, not returned ({entry['problem']})"
    return "No, search excerpt only"


def bare(url: str) -> str:
    """A link without its scheme, `www.` or closing slash, lower-cased, for comparing."""
    return re.sub(r"^https?://(www\.)?", "", url.lower()).rstrip("/")


def addresses_in(text: str) -> set[str]:
    """Every whole address written in a text. Whole, because `example.org/b` is not named by a
    text that only holds `example.org/big`: a plain substring test passed that, and was wrong."""
    return {bare(clean(u)) for u in URL.findall(text)}


def paper_numbers(url: str) -> list[str]:
    low = url.lower()
    return [m.group(1).rstrip("/") for m in (re.search(p, low) for p in PAPER_IDS) if m]


def named_in(text: str, url: str, addresses: set[str] | None = None) -> bool:
    """Is this link named in the text: as a whole address, or by its paper number?"""
    if bare(url) in (addresses if addresses is not None else addresses_in(text)):
        return True
    return any(re.search(r"(?<![0-9a-z.])" + re.escape(number) + r"(?![0-9])", text)
               for number in paper_numbers(url))


def read_texts(paths: list[str], skip: pathlib.Path | None = None) -> str:
    """The text of every file named, or inside every folder named, lower-cased."""
    texts = []
    for name in paths or []:
        path = pathlib.Path(name)
        files = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
        for file in files:
            if skip and file.resolve() == skip.resolve():
                continue
            if file.suffix.lower() in (".md", ".txt", ".json", ".html", ".rst", ".yaml", ".yml", ""):
                texts.append(file.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(texts).lower()


def tidy(title: str) -> str:
    title = re.sub(r"\s+", " ", title).replace("|", "/").replace("<", "&lt;").replace(">", "&gt;")
    title = title.replace("�", "-").replace("*", "").replace("_", " ")
    title = title.replace("[", "(").replace("]", ")")
    return title[:90] + ("..." if len(title) > 90 else "")


# ---------------------------------------------------------------------------------- the report

ORDER = {"Report": 0, "Working notes": 1, "Nowhere else": 2, "": 3}


def render(groups: list[dict], pages: str | None, notes: str | None, session_id: str,
           runtime: str = "claude") -> tuple[str, dict]:
    """The audit as Markdown, and its counts."""
    sections, rows_out, totals = [], [], collections.Counter()
    judged = pages is not None
    in_pages = addresses_in(pages) if judged else set()
    in_notes = addresses_in(notes) if notes else set()
    for group in groups:
        links = links_of(group)
        searches = [o for o in group["observations"] if o["kind"] == "search"]
        if not links and not searches:
            continue
        rows = []
        for url, entry in links.items():
            where = ""
            if judged:
                where = ("Report" if named_in(pages, url, in_pages) else
                         "Working notes" if notes and named_in(notes, url, in_notes)
                         else "Nowhere else")
            rows.append((where, url, entry["title"], how_reached(entry), opened(entry)))
        rows.sort(key=lambda r: (ORDER[r[0]], r[1].lower()))
        queries = list(collections.OrderedDict.fromkeys(s["query"] for s in searches if s["query"]))
        count = collections.Counter(r[0] for r in rows)
        line = {"label": group["label"], "searches": len(searches), "distinct": len(queries),
                "returned": sum(len(s["hits"]) for s in searches), "links": len(rows),
                "opened": sum(1 for r in rows if r[4].startswith("Yes")),
                "failed": sum(1 for r in rows if r[4].startswith("Asked")),
                "report": count["Report"], "notes": count["Working notes"],
                "nowhere": count["Nowhere else"],
                "unrecognised": sum(1 for s in searches if not s["recognised"])}
        rows_out.append(line)
        for key in ("searches", "distinct", "returned", "unrecognised"):
            totals[key] += line[key]
        sections += [f"## {group['label']}", ""]
        if queries:
            sections += ["Searches sent, in order:", ""]
            sections += [f"{i}. {q}" for i, q in enumerate(queries, 1)] + [""]
        head = "| Link | Title as returned | How it reached us | Opened |"
        rule = "|---|---|---|---|"
        if judged:
            head, rule = head + " Recorded in |", rule + "---|"
        sections += [head, rule]
        for where, url, title, reached, was_opened in rows:
            row = f"| <{url}> | {tidy(title)} | {reached} | {was_opened} |"
            sections.append(row + (f" {where} |" if judged else ""))
        sections.append("")

    # The total counts each link once. Two agents can meet the same link, so the rows above
    # may add up to more than this.
    for url, entry in merged_links(groups).items():
        totals["links"] += 1
        totals["opened"] += opened(entry).startswith("Yes")
        totals["failed"] += opened(entry).startswith("Asked")
        if judged:
            totals["report" if named_in(pages, url, in_pages) else
                   "notes" if notes and named_in(notes, url, in_notes) else "nowhere"] += 1
    for key in ("links", "opened", "failed", "report", "notes", "nowhere"):
        totals.setdefault(key, 0)
    shared = sum(line["links"] for line in rows_out) - totals["links"]

    cols = ["Agent", "Searches (distinct)", "Links returned by searches", "Distinct links",
            "Opened", "Asked for, not returned"]
    if judged:
        cols += ["Named in the report", "In working notes only", "Nowhere else"]

    def cells(line, label):
        out = [label, f"{line['searches']} ({line['distinct']})", line["returned"], line["links"],
               line["opened"], line["failed"]]
        if judged:
            out += [line["report"], line["notes"], line["nowhere"]]
        return "| " + " | ".join(str(c) for c in out) + " |"
    table = ["| " + " | ".join(cols) + " |", "|---|" + "---:|" * (len(cols) - 1)]
    table += [cells(line, line["label"]) for line in rows_out]
    table.append(cells(totals, "**All**"))

    lead = [
        "# Every link the research tools returned", "",
        "This lists **everything** the search and page-reading tools returned or were asked for in "
        "this research, including links nobody opened. A list of the sources a report used is a "
        "different thing.", "",
        f"Built by `link_audit.py` from the saved tool calls of "
        f"{'Codex session' if runtime == 'codex' else 'session'} `{session_id}`. Those records "
        "are on the machine that ran the research, so this page cannot be rebuilt without them.", "",
        f"**{totals['links']} distinct links; {totals['opened']} were opened.** A link returned but "
        "not opened was not judged worthless. Nobody looked.", "",
        "## What the columns mean", "",
        "- **How it reached us.** *Search hit*: a search returned it. *Asked for*: a page fetch was "
        "sent for it. *Downloaded*: fetched by a shell command.",
        "- **Opened.** A search hit that was never fetched was seen only as the excerpt the search "
        "returned. *Page fetched* means the tool returned text for that address. It does not mean "
        "the text was the page that was wanted, or that it was read: the source list says that."]
    if judged:
        lead.append("- **Recorded in.** *Report*: the link, or its paper number, is named in the "
                    "report. *Working notes*: named only in working notes. *Nowhere else*: written "
                    "down nowhere but here.")
    lead += ["", "## Counts", ""] + table
    if shared:
        lead += ["", f"{shared} link(s) were met by more than one agent, so the rows add up to more "
                     "than the total. The total counts each link once."]
    lead += [
        "", "## What is not listed", "",
        "- **Links that only appear inside the text of a page that was read**, such as menus, "
        "reference lists and footers.",
        "- **Downloads whose address a script built from a variable.** Name those sources in the "
        "report by hand.",
        "- **Two addresses for one paper are two rows**, unless both carry the paper's number.", ""]
    if totals["unrecognised"]:
        lead += [f"**{totals['unrecognised']} search result(s) came back in a shape this tool did not "
                 "recognise.** For those, every address in the result text is listed, which can "
                 "include addresses that were not results.", ""]
    return "\n".join(lead + sections), dict(totals)


# -------------------------------------------------------------------------------- command line

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("write", "check", "summary"))
    parser.add_argument("--session-id", help="default: the CLAUDE_CODE_SESSION_ID environment variable")
    parser.add_argument("--transcript", help="a session's .jsonl record, instead of --session-id")
    parser.add_argument("--out", help="write: the Markdown file to write")
    parser.add_argument("--json", help="write: also write the raw observations here")
    parser.add_argument("--pages", nargs="*", help="write: the report's files or folders, to say "
                        "which links it names")
    parser.add_argument("--notes", nargs="*", help="write: working notes, files or folders")
    parser.add_argument("--against", nargs="*", help="check: files or folders that must name every link")
    parser.add_argument("--also-tool", help="regular expression for further tools whose results are "
                        "public web addresses")
    parser.add_argument("--allow-empty", action="store_true", help="do not fail when no web tool was used")
    parser.add_argument("--skip-agent", help="regular expression: leave out subagents whose task "
                        "description matches, when one session held more than one piece of work")
    parser.add_argument("--after", default="", help="only tool calls at or after this ISO time (UTC)")
    parser.add_argument("--before", default="", help="only tool calls before this ISO time (UTC)")
    parser.add_argument("--runtime", choices=("claude", "codex"),
                        help="whose session records to read. Default: claude, or codex when "
                        "--transcript names a Codex record. In Codex with no session named, the "
                        "newest session started in the current folder is read")
    parser.add_argument("--codex-home", help="Codex's folder. Default: CODEX_HOME, else ~/.codex")
    parser.add_argument("--also-read", nargs="*", help="pages read outside the tool records, such as "
                        "through a browser: JSON lists of {url, ok | status, error}, or folders "
                        "holding index.json files. Listed as their own group")
    args = parser.parse_args(argv)

    runtime = args.runtime or ("codex" if args.transcript and codex_meta(pathlib.Path(args.transcript))
                               else "claude")
    try:
        if runtime == "codex":
            session = find_codex_session(args.session_id, args.transcript, args.codex_home)
        else:
            session = find_session(args.session_id, args.transcript)
    except NoSession as problem:
        print(f"link_audit: {problem}", file=sys.stderr)
        return 2
    also = re.compile(args.also_tool) if args.also_tool else None
    if runtime == "codex":
        groups = collect_codex(session, also, args.after, args.before)
        print(f"link_audit: Codex session {session['id']}: {len(session['main'])} record file(s), "
              f"{len(session['subagents'])} subagent(s)", file=sys.stderr)
    else:
        groups = collect(session, also, args.after, args.before)
    if args.also_read:
        try:
            read = also_read(args.also_read)
        except (OSError, ValueError) as problem:
            print(f"link_audit: --also-read: {problem}", file=sys.stderr)
            return 2
        groups.append({"agent": ALSO_READ, "label": "Pages read outside the tool records",
                       "observations": read})
        print(f"link_audit: {len(read)} page(s) read outside the tool records", file=sys.stderr)
    if args.skip_agent:
        skip = re.compile(args.skip_agent)
        left_out = [g["label"] for g in groups
                    if g["agent"] not in (MAIN, ALSO_READ) and skip.search(g["label"])]
        groups = [g for g in groups if g["label"] not in left_out or g["agent"] in (MAIN, ALSO_READ)]
        print(f"link_audit: left out {len(left_out)} subagent(s): {'; '.join(left_out) or 'none'}")
    links = all_links(groups)
    web_calls = sum(len(g["observations"]) for g in groups)
    if not web_calls and not args.allow_empty:
        print(f"link_audit: no web tool calls found in session {session['id']}. If web tools were "
              "used, their names are not in WEB_TOOLS: pass --also-tool. If none were, pass "
              "--allow-empty.", file=sys.stderr)
        return 3

    if args.command == "summary":
        _, totals = render(groups, None, None, session["id"], runtime)
        print(json.dumps({"session": session["id"], "agents": len(groups), **totals}))
        return 0

    if args.command == "check":
        if not args.against:
            parser.error("check needs --against")
        named = addresses_in(read_texts(args.against))
        missing = sorted(u for u in links if bare(u) not in named)
        print(f"link_audit check: {len(links)} links in the tool records, "
              f"{len(links) - len(missing)} named in {', '.join(args.against)}, {len(missing)} missing")
        for url in missing[:40]:
            print("  missing:", url)
        if len(missing) > 40:
            print(f"  ... and {len(missing) - 40} more")
        return 1 if missing else 0

    if not args.out:
        parser.error("write needs --out")
    out = pathlib.Path(args.out)
    pages = read_texts(args.pages, skip=out) if args.pages is not None else None
    notes = read_texts(args.notes, skip=out) if args.notes else None
    text, totals = render(groups, pages, notes, session["id"], runtime)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    if args.json:
        pathlib.Path(args.json).write_text(json.dumps(groups, indent=1, ensure_ascii=False),
                                           encoding="utf-8", newline="\n")
    print(f"link_audit: wrote {out} - {totals['links']} distinct links, {totals['opened']} opened, "
          f"{totals['failed']} asked for and not returned, {totals['searches']} searches")
    if pages is not None:
        print(f"  named in the report {totals['report']}, in working notes only {totals['notes']}, "
              f"nowhere else {totals['nowhere']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
