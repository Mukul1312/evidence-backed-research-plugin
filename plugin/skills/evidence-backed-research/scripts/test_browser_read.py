"""Tests for browser_read.py. They open no browser and reach no network."""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import browser_read
import link_audit

ARTICLE = {"title": "A page", "status": 200, "text": "Words. " * 600, "final_url": "https://example.org/a"}


class WhatCountsAsRead(unittest.TestCase):
    def test_an_article_is_read(self):
        self.assertEqual(browser_read.judge(ARTICLE), "")

    def test_a_long_article_that_mentions_a_captcha_is_still_read(self):
        self.assertEqual(browser_read.judge({**ARTICLE, "text": ARTICLE["text"] + " a CAPTCHA appeared"}), "")

    def test_walls_are_named(self):
        for text, name in (("Just a moment...", "CAPTCHA or bot check"),
                           ("Prove your humanity", "CAPTCHA or bot check"),
                           ("You've been blocked by network security.", "blocked by the site"),
                           ("Please log in to read this", "sign-in needed")):
            self.assertEqual(browser_read.judge({"title": "", "status": 200, "text": text}), name)

    def test_error_pages_and_empty_pages_are_not_read(self):
        self.assertEqual(browser_read.judge({**ARTICLE, "status": 404}), "HTTP 404")
        self.assertEqual(browser_read.judge({"title": "x", "status": 200, "text": " "}), "no text on the page")


class WhatItWillNotDo(unittest.TestCase):
    def test_private_and_odd_addresses_are_refused(self):
        for url in ("file:///C:/x.txt", "http://localhost:5056/", "http://127.0.0.1/", "http://192.168.1.1/",
                    "http://169.254.169.254/latest", "https://me:pw@example.org/", "javascript:alert(1)"):
            self.assertTrue(browser_read.refuse(url), url)
        self.assertEqual(browser_read.refuse("https://example.org/a?b=1"), "")

    def test_browser_use_gets_no_keys_and_only_our_own_chrome(self):
        env = browser_read.child_env({"PATH": "p", "OPENAI_API_KEY": "k", "BROWSER_USE_API_KEY": "k",
                                      "GITHUB_TOKEN": "t", "BU_NAME": "work", "GOOGLE_APPLICATION_CREDENTIALS": "c"},
                                     "http://127.0.0.1:9", "mine")
        self.assertEqual({k for k in env if "KEY" in k or "TOKEN" in k or "CREDENTIAL" in k}, set())
        self.assertEqual((env["PATH"], env["BU_CDP_URL"], env["BU_NAME"]), ("p", "http://127.0.0.1:9", "mine"))
        self.assertEqual(env["ANONYMIZED_TELEMETRY"], "false")

    def test_the_page_script_only_reads(self):
        for word in ("click", "type_text", "press_key", "upload", "solve_captcha", "start_remote_daemon",
                     "rotate_proxy", "use_my_chrome", "feedback"):
            self.assertNotIn(word, browser_read.IN_BROWSER)
        self.assertIn('behavior="deny"', browser_read.IN_BROWSER)


class ThePageScript(unittest.TestCase):
    def run_script(self, js):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), mock.patch("time.sleep"):
            exec(browser_read.IN_BROWSER, {"URL": "u", "WAIT": 0, "SCROLLS": 3, "MARK": browser_read.MARK, "js": js,
                                           "cdp": mock.Mock(), "new_tab": mock.Mock(), "wait_for_load": mock.Mock()})
        return json.loads(printed.getvalue()[len(browser_read.MARK):])

    def test_text_read_before_scrolling_is_kept_when_scrolling_fails(self):
        def js(code):
            if "scrollTo" in code:
                raise RuntimeError("Runtime.evaluate timed out")
            return "the text" if "innerText" in code else 100
        self.assertEqual(self.run_script(js)["text"], "the text")

    def test_text_that_loads_on_scrolling_is_added(self):
        seen = []

        def js(code):
            seen.append(code)
            if "innerText" in code:
                return "short" if not any("scrollTo" in c for c in seen) else "short and more"
            return 100
        self.assertEqual(self.run_script(js)["text"], "short and more")


class StartingChrome(unittest.TestCase):
    """Chrome writes its port to a file, and Windows refuses a read while it is being written."""

    def start(self, reads, poll=None):
        process = mock.Mock()
        process.poll.return_value = poll
        with mock.patch.object(browser_read.subprocess, "Popen", return_value=process), \
                mock.patch.object(browser_read.pathlib.Path, "read_text", side_effect=reads), \
                mock.patch.object(browser_read.time, "sleep"), \
                mock.patch.object(browser_read, "stop") as stop:
            try:
                return browser_read.start_chrome("chrome", "profile", False)[1], stop.called
            except BaseException as problem:
                return problem, stop.called

    def test_a_port_file_still_being_written_is_waited_for(self):
        reads = [FileNotFoundError(), PermissionError(13, "Permission denied"), "", "9222", "9222\n/devtools/browser/x"]
        self.assertEqual(self.start(reads), ("http://127.0.0.1:9222", False))

    def test_a_chrome_that_fails_to_start_is_closed(self):
        for reads, poll in (([FileNotFoundError()], 1), ([KeyboardInterrupt()], None)):
            problem, stopped = self.start(reads, poll)
            self.assertIsInstance(problem, (RuntimeError, KeyboardInterrupt))
            self.assertTrue(stopped)


class TheRecord(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = pathlib.Path(tmp.name) / "browser-reads"

    def run_main(self, urls, pages):
        opened = []

        def fake(url, *_):
            opened.append(url)
            return pages[url]
        with mock.patch.object(browser_read, "read", fake), \
                mock.patch.object(browser_read, "start_chrome", return_value=(mock.Mock(), "http://127.0.0.1:9")), \
                mock.patch.object(browser_read, "stop"), \
                mock.patch.object(browser_read, "find_chrome", return_value="chrome"), \
                mock.patch.object(browser_read.shutil, "which", return_value="uvx"), \
                contextlib.redirect_stdout(io.StringIO()):
            code = browser_read.main(["--out", str(self.out), *urls])
        return code, opened, json.loads((self.out / "index.json").read_text(encoding="utf-8"))

    def test_text_is_saved_and_the_link_audit_takes_the_record(self):
        wall = {"title": "", "status": 403, "text": "You've been blocked by network security."}
        code, _, entries = self.run_main(["https://example.org/a", "https://wall.example/b"],
                                         {"https://example.org/a": ARTICLE, "https://wall.example/b": wall})
        self.assertEqual(code, 1)
        self.assertIn("Words.", (self.out / entries[0]["saved"]).read_text(encoding="utf-8"))
        self.assertEqual([(o["url"], o["ok"], o["problem"]) for o in link_audit.also_read([str(self.out)])],
                         [("https://example.org/a", True, ""), ("https://wall.example/b", False, "blocked by the site")])

    def test_a_site_that_refused_is_not_asked_again(self):
        wall = {"title": "Just a moment...", "status": 403, "text": ""}
        _, opened, entries = self.run_main(["https://w.example/1", "https://w.example/2"], {"https://w.example/1": wall})
        self.assertEqual(opened, ["https://w.example/1"])
        self.assertIn("not tried", entries[1]["error"])

    def test_earlier_entries_are_kept(self):
        self.out.mkdir(parents=True)
        (self.out / "index.json").write_text('[{"url": "https://old.example/", "ok": false, "error": "x"}]', encoding="utf-8")
        _, _, entries = self.run_main(["https://example.org/a"], {"https://example.org/a": ARTICLE})
        self.assertEqual([e["url"] for e in entries], ["https://old.example/", "https://example.org/a"])


if __name__ == "__main__":
    unittest.main()
