"""Tests for link_audit.py, on a made-up session. Run: python -m unittest test_link_audit -v"""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import link_audit  # noqa: E402

SESSION = "11111111-2222-3333-4444-555555555555"
EXA_SEARCH = "mcp__plugin_exa_exa__web_search_exa"
EXA_FETCH = "mcp__plugin_exa_exa__web_fetch_exa"


def use(call_id, name, **given):
    return {"message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": call_id, "name": name, "input": given}]}}


def result(call_id, text, error=False):
    part = {"type": "tool_result", "tool_use_id": call_id, "content": [{"type": "text", "text": text}]}
    if error:
        part["is_error"] = True
    return {"message": {"role": "user", "content": [part]}}


def write_session(root, main_records, agents=None, side_files=None):
    project = root / "c--some-project"
    project.mkdir(parents=True)
    main = project / f"{SESSION}.jsonl"
    main.write_text("\n".join(json.dumps(r) for r in main_records) + "\nnot json\n", encoding="utf-8")
    side = project / SESSION
    (side / "subagents").mkdir(parents=True)
    (side / "tool-results").mkdir()
    for agent, records in (agents or {}).items():
        (side / "subagents" / f"agent-{agent}.jsonl").write_text(
            "\n".join(json.dumps(r) for r in records), encoding="utf-8")
    for name, text in (side_files or {}).items():
        (side / "tool-results" / name).write_text(text, encoding="utf-8")
    return main


MAIN = [
    use("t1", EXA_SEARCH, query="alpha beta"),
    result("t1", "Title: First\nURL: https://example.org/a\nPublished: N/A\nAuthor: N/A\nHighlights:\n"
                 "see https://embedded.example/not-a-result for more\n\n"
                 "Title: Second | piped\nURL: https://example.org/b.\nHighlights:\ntext"),
    use("t2", EXA_FETCH, urls=["https://example.org/a", "https://example.org/missing"]),
    result("t2", "# First\nURL: https://example.org/a\n\nbody with https://embedded.example/footer\n\n"
                 "https://example.org/missing: CRAWL_NOT_FOUND"),
    use("t3", "Bash", command="curl -s https://example.org/file.pdf -o x; curl https://example.org/$id"),
    result("t3", "ok"),
    use("t4", "mcp__claude_ai_Notion__notion-search", query="private things"),
    result("t4", "Title: Secret\nURL: https://notion.so/private-page"),
    use("t5", "Agent", description="Read the papers", prompt="..."),
    result("t5", "Async agent launched successfully.\nagentId: abc123def (internal)"),
    use("t6", EXA_SEARCH, query="big one"),
    result("t6", "<persisted-output>\nOutput too large (88KB). Full output saved to: "
                 "C:\\gone\\tool-results\\big.txt\n\nPreview (first 2KB):\nTitle: Bi"),
    use("t7", "WebSearch", query="built in"),
    result("t7", 'Web search results for query: "built in"\n\nLinks: [{"title":"W One","url":'
                 '"https://example.net/w1"},{"title":"W Two","url":"https://example.net/w2"}]'),
    use("t8", "Bash", command="echo https://example.org/only-mentioned"),
    result("t8", "https://example.org/only-mentioned"),
]
AGENT = [
    use("s1", "mcp__plugin_firecrawl_firecrawl__firecrawl_search", query="gamma"),
    result("s1", json.dumps({"data": {"web": [{"url": "https://example.com/fc", "title": "FC hit"}]}})),
    use("s2", "mcp__plugin_firecrawl_firecrawl__firecrawl_scrape", url="https://example.com/page"),
    result("s2", "# Page\n\ncontent"),
]
EXPECTED = {"https://example.org/a", "https://example.org/b", "https://example.org/missing",
            "https://example.org/file.pdf", "https://example.org/big", "https://example.net/w1",
            "https://example.net/w2", "https://example.com/fc", "https://example.com/page"}


class LinkAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.main = write_session(self.root / "projects", MAIN, {"abc123def": AGENT},
                                  {"big.txt": "Title: Big\nURL: https://example.org/big\n"})
        self.groups = link_audit.collect(link_audit.find_session(transcript=str(self.main)))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = link_audit.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_session_is_found_by_its_id(self):
        session = link_audit.find_session(SESSION, projects_root=self.root / "projects")
        self.assertEqual(session["main"], self.main)
        self.assertEqual([p.name for p in session["subagents"]], ["agent-abc123def.jsonl"])

    def test_unknown_session_is_an_error_not_an_empty_list(self):
        with self.assertRaises(link_audit.NoSession):
            link_audit.find_session("no-such-session", projects_root=self.root / "projects")
        code, _, err = self.run_cli("summary", "--transcript", str(self.root / "nope.jsonl"))
        self.assertEqual(code, 2)
        self.assertIn("no such transcript", err)

    def test_every_returned_or_requested_link_is_listed_and_nothing_else(self):
        self.assertEqual(link_audit.all_links(self.groups), EXPECTED)

    def test_links_inside_page_text_are_not_results(self):
        links = link_audit.all_links(self.groups)
        self.assertNotIn("https://embedded.example/not-a-result", links)
        self.assertNotIn("https://embedded.example/footer", links)

    def test_a_private_workspace_search_is_never_read(self):
        self.assertNotIn("https://notion.so/private-page", link_audit.all_links(self.groups))

    def test_private_tool_is_read_only_when_named(self):
        import re
        session = link_audit.find_session(transcript=str(self.main))
        groups = link_audit.collect(session, re.compile("notion-search"))
        self.assertIn("https://notion.so/private-page", link_audit.all_links(groups))

    def test_a_shell_command_counts_only_when_it_downloads(self):
        links = link_audit.all_links(self.groups)
        self.assertIn("https://example.org/file.pdf", links)
        self.assertNotIn("https://example.org/only-mentioned", links)
        self.assertFalse(any("$id" in u for u in links))

    def test_a_large_result_kept_in_a_side_file_is_followed(self):
        self.assertIn("https://example.org/big", link_audit.links_of(self.groups[0]))

    def test_a_failed_fetch_keeps_its_reason(self):
        entry = link_audit.links_of(self.groups[0])["https://example.org/missing"]
        self.assertIs(entry["fetch"], False)
        self.assertEqual(link_audit.opened(entry), "Asked for, not returned (CRAWL_NOT_FOUND)")

    def test_a_search_hit_that_was_fetched_is_both(self):
        entry = link_audit.links_of(self.groups[0])["https://example.org/a"]
        self.assertEqual(link_audit.how_reached(entry), "search hit; asked for")
        self.assertEqual(link_audit.opened(entry), "Yes, page fetched")
        other = link_audit.links_of(self.groups[0])["https://example.org/b"]
        self.assertEqual(link_audit.opened(other), "No, search excerpt only")

    def test_subagents_are_named_by_what_they_were_asked(self):
        self.assertEqual([g["label"] for g in self.groups], ["Main session", "Read the papers"])
        self.assertEqual(set(link_audit.links_of(self.groups[1])),
                         {"https://example.com/fc", "https://example.com/page"})

    def test_an_unrecognised_search_result_is_flagged(self):
        hits, recognised = link_audit.search_hits("some prose https://example.org/x and nothing else")
        self.assertEqual(hits, [("", "https://example.org/x")])
        self.assertFalse(recognised)

    def test_write_lists_every_link_with_counts(self):
        out = self.root / "audit.md"
        code, printed, _ = self.run_cli("write", "--transcript", str(self.main), "--out", str(out))
        self.assertEqual(code, 0)
        text = out.read_text(encoding="utf-8")
        for url in EXPECTED:
            self.assertIn(f"<{url}>", text)
        self.assertIn("**9 distinct links; 3 were opened.**", text)    # a, file.pdf and page
        self.assertIn("9 distinct links, 3 opened, 1 asked for and not returned, 4 searches", printed)
        self.assertIn("Second / piped", text)            # a pipe in a title cannot break the table
        self.assertNotIn("Recorded in", text)            # no report was named, so nothing is judged

    def test_write_says_where_each_link_is_recorded(self):
        report = self.root / "report"
        report.mkdir()
        (report / "index.md").write_text("We used https://example.org/a and arXiv 2412.07937.",
                                         encoding="utf-8")
        out = report / "audit.md"                         # the audit itself is not counted as the report
        code, printed, _ = self.run_cli("write", "--transcript", str(self.main), "--out", str(out),
                                        "--pages", str(report))
        self.assertEqual(code, 0)
        self.assertIn("named in the report 1, in working notes only 0, nowhere else 8", printed)
        self.assertRegex(out.read_text(encoding="utf-8"), r"<https://example\.org/a> \|.*\| Report \|")

    def test_a_longer_address_does_not_name_a_shorter_one(self):
        text = "we read https://example.org/big, and <https://Example.org/a/>."
        self.assertFalse(link_audit.named_in(text, "https://example.org/b"))
        self.assertTrue(link_audit.named_in(text, "https://example.org/big"))
        self.assertTrue(link_audit.named_in(text, "http://www.example.org/a"))   # scheme, www, slash

    def test_an_address_with_brackets_inside_it_can_be_named(self):
        # A government PDF named "rates (03 Oct 2025).pdf". The pattern once stopped at ")", so
        # no report could ever name such a link and `check` could never pass.
        url = "https://example.gov.in/List/Rates%20(03%20Oct%202025).pdf"
        self.assertTrue(link_audit.named_in(f"memo: {url} (read)", url))
        self.assertTrue(link_audit.named_in(f"[the memo]({url})", url))
        # A Markdown link still ends at its own closing bracket.
        self.assertEqual(link_audit.addresses_in("[a](https://example.org/x) b"), {"example.org/x"})

    def test_a_paper_is_named_by_its_number_under_any_address(self):
        text = "see arxiv 2412.07937 and acl l10-1587"
        self.assertTrue(link_audit.named_in(text, "https://arxiv.org/pdf/2412.07937v2"))
        self.assertTrue(link_audit.named_in(text, "https://aclanthology.org/L10-1587.pdf"))
        self.assertFalse(link_audit.named_in(text, "https://arxiv.org/abs/2412.07938"))

    def test_check_passes_only_when_every_link_is_named(self):
        page = self.root / "published.md"
        page.write_text("\n".join(sorted(EXPECTED)), encoding="utf-8")
        code, printed, _ = self.run_cli("check", "--transcript", str(self.main), "--against", str(page))
        self.assertEqual(code, 0)
        self.assertIn("9 links in the tool records, 9 named", printed)
        page.write_text("\n".join(sorted(EXPECTED - {"https://example.org/b"})), encoding="utf-8")
        code, printed, _ = self.run_cli("check", "--transcript", str(self.main), "--against", str(page))
        self.assertEqual(code, 1)
        self.assertIn("missing: https://example.org/b", printed)

    def test_a_subagent_doing_other_work_can_be_left_out_and_is_named(self):
        page = self.root / "published.md"
        page.write_text("\n".join(sorted(EXPECTED - {"https://example.com/fc",
                                                     "https://example.com/page"})), encoding="utf-8")
        code, printed, _ = self.run_cli("check", "--transcript", str(self.main), "--against", str(page),
                                        "--skip-agent", "Read the")
        self.assertEqual(code, 0)
        self.assertIn("left out 1 subagent(s): Read the papers", printed)
        self.assertIn("7 links in the tool records, 7 named", printed)

    def test_a_link_met_by_two_agents_counts_once_in_the_total(self):
        both = AGENT + [use("s3", EXA_FETCH, urls=["https://example.org/a"]),
                        result("s3", "# First\nURL: https://example.org/a\n\nbody")]
        main = write_session(self.root / "shared", MAIN, {"abc123def": both},
                             {"big.txt": "Title: Big\nURL: https://example.org/big\n"})
        out = self.root / "shared.md"
        code, printed, _ = self.run_cli("write", "--transcript", str(main), "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("9 distinct links, 3 opened", printed)          # not 10 and 4
        text = out.read_text(encoding="utf-8")
        self.assertIn("**9 distinct links; 3 were opened.**", text)
        self.assertIn("1 link(s) were met by more than one agent", text)

    def test_a_time_window_keeps_only_the_calls_inside_it(self):
        early, late = "2026-01-01T10:00:00.000Z", "2026-01-01T12:00:00.000Z"
        records = []
        for record, stamp in ((use("a1", EXA_FETCH, urls=["https://example.org/early"]), early),
                              (result("a1", "# E\nURL: https://example.org/early\n\nx"), early),
                              (use("a2", EXA_FETCH, urls=["https://example.org/late"]), late),
                              (result("a2", "# L\nURL: https://example.org/late\n\nx"), late)):
            records.append(dict(record, timestamp=stamp))
        main = write_session(self.root / "timed", records)
        session = link_audit.find_session(transcript=str(main))
        cut = "2026-01-01T11:00:00Z"
        self.assertEqual(link_audit.all_links(link_audit.collect(session, before=cut)),
                         {"https://example.org/early"})
        self.assertEqual(link_audit.all_links(link_audit.collect(session, after=cut)),
                         {"https://example.org/late"})
        self.assertEqual(len(link_audit.all_links(link_audit.collect(session))), 2)

    def test_a_stored_copy_of_a_request_does_not_repeat_a_search(self):
        search = [use("c1", EXA_SEARCH, query="once"),
                  result("c1", "Title: One\nURL: https://example.org/one\nHighlights:\nx")]
        copy = {"type": "api-request-blob", "message": {"role": "user", "content":
                search[0]["message"]["content"] + search[1]["message"]["content"]}}
        again = dict(search[1], type="user")              # the same result id met a second time
        main = write_session(self.root / "copies", [dict(search[0], type="assistant"),
                                                    dict(search[1], type="user"), copy, again])
        group = link_audit.collect(link_audit.find_session(transcript=str(main)))[0]
        searches = [o for o in group["observations"] if o["kind"] == "search"]
        self.assertEqual(len(searches), 1)
        self.assertEqual(link_audit.links_of(group)["https://example.org/one"]["hits"], 1)

    def test_a_copy_with_no_time_cannot_slip_through_a_time_window(self):
        fetch = [use("d1", EXA_FETCH, urls=["https://example.org/later-work"]),
                 result("d1", "# L\nURL: https://example.org/later-work\n\nx")]
        copy = {"type": "api-request-blob", "message": {"role": "user", "content":
                fetch[0]["message"]["content"] + fetch[1]["message"]["content"]}}
        late = "2026-01-01T12:00:00.000Z"
        main = write_session(self.root / "window", [copy, dict(fetch[0], timestamp=late),
                                                    dict(fetch[1], timestamp=late)])
        session = link_audit.find_session(transcript=str(main))
        self.assertEqual(link_audit.all_links(link_audit.collect(session, before="2026-01-01T11:00:00Z")),
                         set())
        self.assertEqual(link_audit.all_links(link_audit.collect(session)),
                         {"https://example.org/later-work"})

    def test_a_session_with_no_web_calls_fails_loudly(self):
        quiet = write_session(self.root / "quiet", [use("q1", "Read", file_path="x"), result("q1", "y")])
        code, _, err = self.run_cli("summary", "--transcript", str(quiet))
        self.assertEqual(code, 3)
        self.assertIn("no web tool calls found", err)
        code, _, _ = self.run_cli("summary", "--transcript", str(quiet), "--allow-empty")
        self.assertEqual(code, 0)


# ------------------------------------------------------------------- Codex's records, made up

ROOT_ID = "01aaaaaa-0000-7000-8000-000000000001"
WORK = r"C:\work\project"


def meta(thread_id, source="user", session_id=None, cwd=WORK, when="2026-12-14T10:00:00.000Z", **more):
    payload = {"id": thread_id, "session_id": session_id or thread_id, "thread_source": source,
               "cwd": cwd, "timestamp": when, **more}
    return {"timestamp": when, "type": "session_meta", "payload": payload}


def done(item, when="2026-12-14T10:05:00.000Z"):
    return {"timestamp": when, "type": "event_msg", "payload": {"type": "item_completed", "item": item}}


def mcp(item_id, tool, arguments, text, failed=False, when="2026-12-14T10:05:00.000Z"):
    return done({"type": "McpToolCall", "id": item_id, "server": "codex_apps", "tool": tool,
                 "arguments": arguments, "status": "failed" if failed else "completed",
                 "result": {"content": [{"type": "text", "text": text}], "isError": failed}}, when)


def write_rollout(folder, name, records):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"rollout-{name}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\nnot json\n", encoding="utf-8")
    return path


CODEX_MAIN = [
    meta(ROOT_ID),
    mcp("exec-1", "exa.web_search_exa", {"query": "alpha"},
        "Title: First\nURL: https://example.org/a\nHighlights:\nsee https://embedded.example/x"),
    mcp("exec-2", "firecrawl.firecrawl_scrape", {"url": "https://example.org/a"}, '{"markdown": "body"}'),
    mcp("exec-3", "exa.web_fetch_exa", {"urls": ["https://example.org/gone"]}, "", failed=True),
    done({"type": "WebSearch", "id": "exec-4", "query": "built in",
          "action": {"type": "search", "queries": ["built in", "built in two"]},
          "results": [{"type": "text_result", "title": "B", "url": "https://example.net/b"}]}),
    done({"type": "CommandExecution", "id": "exec-5",
          "command": ["powershell.exe", "-Command", "curl https://example.org/file.pdf -o x"]}),
    mcp("exec-6", "chatgpt_space.find_pages", {"query": "private"}, "URL: https://private.example/p"),
]
CODEX_MORE = [meta(ROOT_ID, when="2026-12-14T12:00:00.000Z"),     # the same session, a later file
              mcp("exec-2", "firecrawl.firecrawl_scrape", {"url": "https://example.org/a"}, "again"),
              mcp("exec-7", "firecrawl.firecrawl_scrape", {"url": "https://example.org/late"}, "{}",
                  when="2026-12-14T12:30:00.000Z")]
CODEX_AGENT = [meta("01aaaaaa-0000-7000-8000-000000000002", "subagent", ROOT_ID,
                    agent_path="/root/india_reach", agent_nickname="Ohm"),
               mcp("exec-8", "firecrawl.firecrawl_search", {"query": "gamma"},
                   json.dumps({"data": {"web": [{"url": "https://example.com/fc", "title": "FC"}]}}))]
CODEX_REVIEWER = [meta("01aaaaaa-0000-7000-8000-000000000003", "guardian_review", ROOT_ID),
                  mcp("exec-9", "exa.web_search_exa", {"query": "review"},
                      "Title: R\nURL: https://example.org/reviewer")]
OTHER_ID = "01aaaaaa-0000-7000-8000-000000000009"
CODEX_OTHER = [meta(OTHER_ID, cwd=r"C:\elsewhere", when="2026-12-14T11:00:00.000Z"),
               mcp("exec-10", "exa.web_search_exa", {"query": "other"},
                   "Title: O\nURL: https://example.org/other-session")]
CODEX_EXPECTED = {"https://example.org/a", "https://example.org/gone", "https://example.net/b",
                  "https://example.org/file.pdf", "https://example.org/late", "https://example.com/fc"}


class CodexRecords(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.tmp.name) / ".codex"
        days = self.home / "sessions" / "2026" / "12" / "14"
        self.main = write_rollout(days, f"2026-12-14T15-30-00-{ROOT_ID}", CODEX_MAIN)
        write_rollout(days, f"2026-12-14T17-30-00-{ROOT_ID}_01aaaaaa-0000-7000-8000-00000000000a",
                      CODEX_MORE)
        self.agent = write_rollout(days, "2026-12-14T15-31-00-01aaaaaa-0000-7000-8000-000000000002",
                                   CODEX_AGENT)
        write_rollout(days, "2026-12-14T15-31-01-01aaaaaa-0000-7000-8000-000000000003", CODEX_REVIEWER)
        self.other = write_rollout(days, f"2026-12-14T16-30-00-{OTHER_ID}", CODEX_OTHER)

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, **given):
        return link_audit.find_codex_session(home=str(self.home), **given)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = link_audit.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_a_session_is_all_its_files_and_its_subagents_and_not_its_reviewer(self):
        session = self.session(session_id=ROOT_ID)
        self.assertEqual(len(session["main"]), 2)
        self.assertEqual([(a, label) for a, label, _ in session["subagents"]],
                         [("01aaaaaa-0000-7000-8000-000000000002", "india reach (Ohm)")])

    def test_every_web_link_is_listed_and_nothing_else(self):
        groups = link_audit.collect_codex(self.session(session_id=ROOT_ID))
        self.assertEqual(link_audit.all_links(groups), CODEX_EXPECTED)

    def test_a_call_written_in_two_files_is_counted_once(self):
        groups = link_audit.collect_codex(self.session(session_id=ROOT_ID))
        fetches = [o for g in groups for o in g["observations"]
                   if o["kind"] == "fetch" and o["url"] == "https://example.org/a"]
        self.assertEqual(len(fetches), 1)

    def test_a_failed_fetch_and_codex_own_search_are_kept(self):
        links = link_audit.merged_links(link_audit.collect_codex(self.session(session_id=ROOT_ID)))
        self.assertTrue(link_audit.opened(links["https://example.org/gone"]).startswith("Asked for"))
        self.assertEqual(links["https://example.net/b"]["hits"], 1)
        self.assertTrue(links["https://example.org/file.pdf"]["download"])

    def test_with_no_session_named_the_newest_started_in_this_folder_is_read(self):
        self.assertEqual(self.session(cwd=WORK)["id"], ROOT_ID)
        self.assertEqual(self.session(cwd=r"C:\elsewhere")["id"], OTHER_ID)
        with self.assertRaises(link_audit.NoSession):
            self.session(cwd=r"C:\nowhere")

    def test_a_codex_record_named_as_transcript_is_recognised_without_runtime(self):
        code, out, err = self.run_cli("summary", "--transcript", str(self.main),
                                      "--codex-home", str(self.home))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["session"], ROOT_ID)
        self.assertEqual(json.loads(out)["links"], len(CODEX_EXPECTED))
        self.assertIn("1 subagent(s)", err)

    def test_a_subagent_record_named_alone_is_read_alone(self):
        session = self.session(transcript=str(self.agent))
        self.assertEqual(link_audit.all_links(link_audit.collect_codex(session)),
                         {"https://example.com/fc"})

    def test_a_time_window_keeps_only_the_calls_inside_it(self):
        groups = link_audit.collect_codex(self.session(session_id=ROOT_ID),
                                          after="2026-12-14T12:00:00Z")
        self.assertEqual(link_audit.all_links(groups), {"https://example.org/late"})

    def test_write_names_the_codex_session(self):
        out = pathlib.Path(self.tmp.name) / "audit.md"
        code, _, err = self.run_cli("write", "--runtime", "codex", "--session-id", ROOT_ID,
                                    "--codex-home", str(self.home), "--out", str(out))
        self.assertEqual(code, 0, err)
        text = out.read_text(encoding="utf-8")
        self.assertIn(f"Codex session `{ROOT_ID}`", text)
        self.assertIn("## india reach (Ohm)", text)


# ------------------------------------------- Codex's records as written from December 2026 on

NEW_ID = "01bbbbbb-0000-7000-8000-000000000001"
NEW_WORK = r"C:\work\newer"
WINDOW = "2026-12-14T10:00:00Z"


def tool_end(call_id, tool, arguments, text=None, err=None, when="2026-12-14T10:05:00.000Z"):
    result = {"Err": err} if err else {"Ok": {"content": [{"type": "text", "text": text}],
                                              "isError": False}}
    return {"timestamp": when, "type": "event_msg",
            "payload": {"type": "mcp_tool_call_end", "call_id": call_id,
                        "invocation": {"server": "codex_apps", "tool": tool, "arguments": arguments},
                        "result": result}}


def conversation(payload, when="2026-12-14T10:05:00.000Z"):
    return {"timestamp": when, "type": "response_item", "payload": payload}


PROBE = tool_end("exec-a", "exa.web_search_exa", {"query": "probe"},
                 "Title: Probe\nURL: https://example.org/n-probe", when="2026-12-14T09:00:00.000Z")
REDDIT = {"data": {"alexandria": [
    {"provider": "scrapecreators", "capability": "reddit/search-posts",
     "data": {"posts": [{"title": "T", "url": "https://www.reddit.com/r/x/comments/2/u/"}]}},
    {"provider": "scrapecreators", "capability": "reddit/post-comments",
     "data": {"success": True, "comments": [{"url": "https://www.reddit.com/r/x/comments/1/t/c1"}]}}]}}
NEW_MAIN = [
    meta(NEW_ID, cwd=NEW_WORK),
    PROBE,
    tool_end("exec-b", "firecrawl.firecrawl_scrape", {"url": "https://example.org/n-missing"},
             json.dumps({"markdown": "# 404 Not Found", "metadata": {"statusCode": 404}})),
    tool_end("exec-c", "firecrawl.firecrawl_scrape", {"url": "https://example.org/n-err"}, err="timed out"),
    tool_end("exec-d", "firecrawl.alexandria_library_read", {"calls": [
        {"provider": "scrapecreators", "capability": "reddit/search-posts", "options": {"query": "q"}},
        {"provider": "scrapecreators", "capability": "reddit/post-comments",
         "options": {"url": "https://www.reddit.com/r/x/comments/1/t/"}}]}, json.dumps(REDDIT)),
    tool_end("exec-e", "firecrawl.alexandria_library_search", {"command": "ls /library"},
             "README.md\nsee https://dashboard.example/catalogue"),
    conversation({"type": "web_search_call", "id": "ws_1", "status": "completed",
                  "action": {"type": "search", "query": "own", "queries": ["own"]}}),
    done({"type": "WebSearch", "id": "ws_1", "action": {"type": "search", "queries": ["own"]},
          "results": [{"title": "W", "url": "https://example.net/n-ws"}]}),
    conversation({"type": "custom_tool_call", "name": "exec", "call_id": "call_x",
                  "input": 'await tools.exec_command({cmd:"curl -o a.pdf https://example.org/n-file.pdf"});'
                           ' const note = "a curl example: https://example.org/not-downloaded";'}),
]
NEW_AGENT = [meta("01bbbbbb-0000-7000-8000-000000000002", "subagent", NEW_ID, cwd=NEW_WORK,
                  agent_path="/root/r_two"),
             dict(PROBE, timestamp="2026-12-14T10:30:00.000Z"),   # the parent's call, copied in
             tool_end("exec-f", "exa.web_fetch_exa", {"urls": ["https://example.org/n-sub"]}, "# Page")]
NEW_EXPECTED = {"https://example.org/n-missing", "https://example.org/n-err",
                "https://www.reddit.com/r/x/comments/2/u/", "https://www.reddit.com/r/x/comments/1/t/",
                "https://example.net/n-ws", "https://example.org/n-file.pdf", "https://example.org/n-sub"}


class CodexNewerRecords(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.tmp.name) / ".codex"
        days = self.home / "sessions" / "2026" / "12" / "14"
        write_rollout(days, f"2026-12-14T15-30-00-{NEW_ID}", NEW_MAIN)
        write_rollout(days, "2026-12-14T15-31-00-01bbbbbb-0000-7000-8000-000000000002", NEW_AGENT)

    def tearDown(self):
        self.tmp.cleanup()

    def groups(self, **window):
        return link_audit.collect_codex(link_audit.find_codex_session(NEW_ID, home=str(self.home)),
                                        **window)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = link_audit.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_every_web_link_is_listed_and_nothing_else(self):
        self.assertEqual(link_audit.all_links(self.groups(after=WINDOW)), NEW_EXPECTED)

    def test_a_call_left_out_by_the_window_stays_out_when_a_subagent_copies_it(self):
        agent = self.groups(after=WINDOW)[1]
        self.assertEqual(set(link_audit.links_of(agent)), {"https://example.org/n-sub"})
        self.assertIn("https://example.org/n-probe", link_audit.all_links(self.groups()))

    def test_a_missing_page_and_a_failed_call_are_not_opened(self):
        links = link_audit.merged_links(self.groups(after=WINDOW))
        self.assertEqual(link_audit.opened(links["https://example.org/n-missing"]),
                         "Asked for, not returned (HTTP 404)")
        self.assertTrue(link_audit.opened(links["https://example.org/n-err"]).startswith("Asked for"))

    def test_a_provider_run_gives_its_searches_and_its_pages(self):
        links = link_audit.merged_links(self.groups(after=WINDOW))
        self.assertEqual(links["https://www.reddit.com/r/x/comments/2/u/"]["hits"], 1)
        self.assertTrue(links["https://www.reddit.com/r/x/comments/1/t/"]["fetch"])

    def test_codex_own_search_written_twice_is_one_search_with_its_results(self):
        searches = [o for g in self.groups(after=WINDOW) for o in g["observations"]
                    if o["kind"] == "search" and o["tool"] == link_audit.CODEX_BUILT_IN_SEARCH]
        self.assertEqual(len(searches), 1)
        self.assertEqual(searches[0]["hits"], [("W", "https://example.net/n-ws")])

    def test_pages_read_outside_the_records_are_their_own_group(self):
        reads = pathlib.Path(self.tmp.name) / "reads" / "batch-01"
        reads.mkdir(parents=True)
        (reads / "index.json").write_text(json.dumps([
            {"url": "https://example.org/n-browser", "status": 200, "saved": "a.txt"},
            {"url": "https://example.org/n-login", "status": 200, "logged_out": True}]), encoding="utf-8")
        out = pathlib.Path(self.tmp.name) / "audit.md"
        code, _, err = self.run_cli("write", "--runtime", "codex", "--session-id", NEW_ID,
                                    "--codex-home", str(self.home), "--after", WINDOW, "--skip-agent",
                                    ".", "--also-read", str(reads.parent), "--out", str(out))
        self.assertEqual(code, 0, err)
        text = out.read_text(encoding="utf-8")
        self.assertIn("## Pages read outside the tool records", text)
        self.assertIn("| <https://example.org/n-browser> |  | asked for | Yes, page fetched |", text)
        self.assertIn("Asked for, not returned (logged out)", text)
        self.assertNotIn("n-sub", text)                     # the subagent was left out; the reads stay


class SharedRules(unittest.TestCase):
    def test_claude_code_names_for_the_provider_and_catalogue_read_the_same_way(self):
        read = link_audit.classify("mcp__plugin_firecrawl_firecrawl__alexandria_library_read",
                                   NEW_MAIN[4]["payload"]["invocation"]["arguments"],
                                   lambda: json.dumps(REDDIT), False)
        self.assertEqual([(o["kind"], o.get("url")) for o in read],
                         [("search", None), ("fetch", "https://www.reddit.com/r/x/comments/1/t/")])
        self.assertEqual(link_audit.classify("mcp__plugin_firecrawl_firecrawl__alexandria_library_search",
                                             {"command": "ls"}, lambda: "https://x.example/", False), [])
        self.assertEqual(link_audit.classify("mcp__plugin_firecrawl_firecrawl__firecrawl_search_feedback",
                                             {"searchId": "1"}, lambda: "", False), [])

    def test_the_same_hosted_tool_reads_the_same_under_every_name_it_is_given(self):
        # A plugin, a claude.ai connector, `claude mcp add` and Codex name one server's tools differently.
        exa_hits = "Title: A\nURL: https://example.org/a\nHighlights:\nx\n\nTitle: B\nURL: https://example.org/b\nHighlights:\ny"
        firecrawl_hits = json.dumps({"data": {"web": [{"url": "https://example.com/c", "title": "C"}]}})
        page = json.dumps({"success": True, "data": {"markdown": "body",
                                                     "metadata": {"statusCode": 200}}})
        for prefix in ("mcp__plugin_exa_exa__", "mcp__claude_ai_Exa__", "mcp__exa__", ""):
            with self.subTest(prefix=prefix):
                found = link_audit.classify(prefix + "web_search_exa", {"query": "q"}, lambda: exa_hits, False)
                self.assertEqual([(o["kind"], [url for _, url in o["hits"]]) for o in found],
                                 [("search", ["https://example.org/a", "https://example.org/b"])])
                fetched = link_audit.classify(prefix + "web_fetch_exa", {"urls": ["https://example.org/a"]},
                                              lambda: "# A\nURL: https://example.org/a\n\nbody", False)
                self.assertEqual([(o["kind"], o["url"], o["ok"]) for o in fetched],
                                 [("fetch", "https://example.org/a", True)])
        for prefix in ("mcp__plugin_firecrawl_firecrawl__", "mcp__claude_ai_Firecrawl__", "mcp__firecrawl__", ""):
            with self.subTest(prefix=prefix):
                found = link_audit.classify(prefix + "firecrawl_search", {"query": "q"},
                                            lambda: firecrawl_hits, False)
                self.assertEqual([(o["kind"], [url for _, url in o["hits"]]) for o in found],
                                 [("search", ["https://example.com/c"])])
                scraped = link_audit.classify(prefix + "firecrawl_scrape", {"url": "https://example.com/c"},
                                              lambda: page, False)
                self.assertEqual([(o["kind"], o["url"], o["ok"]) for o in scraped],
                                 [("fetch", "https://example.com/c", True)])


if __name__ == "__main__":
    unittest.main()
