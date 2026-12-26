#!/usr/bin/env python3
"""Read public pages in a real browser when the ordinary page readers fail.

    python browser_read.py --out <research folder>/browser-reads URL [URL ...]

Each page is opened with Browser Use's command line tool, in a Chrome this script starts for the
purpose and closes afterwards. The visible text goes to a file in the --out folder, and the attempt,
read or not, goes to its index.json, which `link_audit.py --also-read <folder>` takes.

What it will not do, on purpose:
- use the person's own Chrome, its sign-ins or its history: the profile is empty and is deleted;
- use Browser Use's cloud, its stealth browsers, its proxies or its CAPTCHA solver;
- click, type, submit a form, accept terms, sign in or download a file;
- try again when a site answers with a block, a CAPTCHA or a sign-in page. It records that and stops.

The agent running the research is the model. No model key is needed, and none is passed on.
Needs `uv` and Chrome, Edge or Chromium. See references/browser-reading.md.
"""
from __future__ import annotations

import argparse
import datetime
import ipaddress
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

VERSION = "1.0.12"               # pinned: Browser Use asks for an exact version, and so does a record
MARK = "@@browser_read@@"
SECRET = re.compile(r"(?i)(key|token|secret|passw|credential|auth|cookie)")
OWN = re.compile(r"^(BROWSER_USE_|BU_|BH_)")
WALLS = (
    ("CAPTCHA or bot check", re.compile(
        r"(?i)captcha|verify (that )?you('| a)re (a )?human|are you a robot|not a robot|just a moment"
        r"|checking your browser|unusual traffic|prove your humanity")),
    ("sign-in needed", re.compile(
        r"(?i)(log|sign) ?in to (continue|view|see|read)|please (log|sign) ?in|you must (log|sign) ?in"
        r"|join (linkedin|now) to (view|see)")),
    ("blocked by the site", re.compile(
        r"(?i)you('ve| have) been blocked|blocked by network|access (is )?denied|request blocked"
        r"|403 forbidden")),
)
WALL_TEXT = 2500                 # a wall is a short page; an article may mention CAPTCHAs in passing

# Runs inside Browser Use, where new_tab, wait_for_load, js and cdp are already there.
IN_BROWSER = """
import json, time
TEXT = "document.body ? document.body.innerText : ''"
cdp("Browser.setDownloadBehavior", behavior="deny")
new_tab(URL)
wait_for_load()
time.sleep(WAIT)
text = js(TEXT)
try:
    last = -1
    for _ in range(SCROLLS):
        high = js("document.documentElement.scrollHeight")
        if high == last:
            break
        last = high
        # Instant, and "; 0" so there is no promise to wait for: a smooth scroll never ends in a hidden tab.
        js("window.scrollTo({top: document.documentElement.scrollHeight, behavior: 'instant'}); 0")
        time.sleep(1)
    text = max(text, js(TEXT), key=len)
except RuntimeError:
    pass                                     # keep what was read before scrolling
print(MARK + json.dumps({
    "final_url": js("location.href"),
    "title": js("document.title"),
    "status": js("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0"),
    "text": text,
}))
"""


def refuse(url: str) -> str:
    """Why this address is not one to open, or "" when it is a public web page."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return "not a web address"
    if parts.username or parts.password:
        return "the address holds a sign-in"
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return "a private address"
    try:
        if not ipaddress.ip_address(host).is_global:
            return "a private address"
    except ValueError:
        pass
    return ""


def judge(page: dict) -> str:
    """Why the page does not count as read, or "" when it does."""
    text, title = (page.get("text") or "").strip(), page.get("title") or ""
    status = page.get("status") or 0
    if len(text) < WALL_TEXT:
        for name, pattern in WALLS:
            if pattern.search(title) or pattern.search(text):
                return name
    if status >= 400:
        return f"HTTP {status}"
    if not text:
        return "no text on the page"
    return ""


def child_env(base: dict, cdp_url: str, name: str) -> dict:
    """The environment Browser Use gets: no keys, no cloud, no telemetry, only our own Chrome."""
    env = {k: v for k, v in base.items() if not SECRET.search(k) and not OWN.match(k)}
    env.update(BU_CDP_URL=cdp_url, BU_NAME=name, BH_IDLE_TIMEOUT="60", BH_OWNER_PID=str(os.getpid()),
               ANONYMIZED_TELEMETRY="false", BROWSER_USE_AUTO_LOGIN="false",
               BROWSER_USE_NO_UPDATE_CHECK="1", BH_TAB_MARKER="0", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return env


def find_chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    places = [pathlib.Path(r) / tail for r in roots if r
              for tail in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    places.append(pathlib.Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    return next((str(p) for p in places if p.exists()), "")


def start_chrome(chrome: str, profile: str, show: bool) -> tuple[subprocess.Popen, str]:
    args = [chrome, f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--disable-sync"]
    process = subprocess.Popen(args + ([] if show else ["--headless=new"]) + ["about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    port_file = pathlib.Path(profile) / "DevToolsActivePort"
    started = False
    try:
        for _ in range(150):
            try:
                lines = port_file.read_text().split()
            except OSError:                  # not there yet, or Chrome is still writing it
                lines = []
            if len(lines) > 1:               # the port, then the browser's own address
                started = True
                return process, f"http://127.0.0.1:{lines[0]}"
            if process.poll() is not None:
                break
            time.sleep(0.1)
        raise RuntimeError("Chrome did not start")
    finally:
        if not started:
            stop(process)


def stop(process: subprocess.Popen) -> None:
    """Close the Chrome this script started, and only that one."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        process.terminate()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()


def read(url: str, env: dict, wait: float, scrolls: int, timeout: int) -> dict:
    script = f"URL, WAIT, SCROLLS, MARK = {url!r}, {wait!r}, {scrolls!r}, {MARK!r}\n{IN_BROWSER}"
    try:
        done = subprocess.run([shutil.which("uvx") or "uvx", "--from", f"browser-use=={VERSION}", "browser-use"],
                              input=script, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": f"no answer in {timeout} seconds"}
    for line in done.stdout.splitlines():
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    tail = (done.stderr or done.stdout).strip().splitlines()
    return {"error": "Browser Use failed: " + (tail[-1][:200] if tail else f"exit {done.returncode}")}


def record(out: pathlib.Path, url: str, page: dict) -> dict:
    """Save the text of a page that was read, and add the attempt to index.json."""
    out.mkdir(parents=True, exist_ok=True)
    index = out / "index.json"
    entries = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
    problem = page.get("error") or judge(page)
    entry = {"url": url, "ok": not problem, "reader": f"browser-use {VERSION}, own empty Chrome",
             "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if page.get("status"):
        entry["status"] = page["status"]
    if page.get("final_url") and page["final_url"] != url:
        entry["final_url"] = page["final_url"]
    if problem:
        entry["error"] = problem
    else:
        parts = urllib.parse.urlsplit(url)
        slug = re.sub(r"[^a-z0-9]+", "-", (parts.netloc + parts.path).lower()).strip("-")[:70]
        name = f"{len(entries) + 1:02d}-{slug}.txt"
        (out / name).write_text(f"{page.get('title') or ''}\n{url}\nRead {entry['at']}\n\n{page['text'].strip()}\n",
                                encoding="utf-8", newline="\n")
        entry.update(saved=name, title=page.get("title") or "", chars=len(page["text"].strip()))
    entries.append(entry)
    index.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--out", required=True, help="folder for the text files and index.json")
    parser.add_argument("--show", action="store_true", help="show the Chrome window instead of hiding it")
    parser.add_argument("--wait", type=float, default=3, help="seconds to wait after the page loads")
    parser.add_argument("--scrolls", type=int, default=3, help="times to scroll down for late content")
    parser.add_argument("--timeout", type=int, default=180, help="seconds allowed for one page")
    args = parser.parse_args(argv)
    out = pathlib.Path(args.out)

    chrome = find_chrome()
    missing = [n for n, there in (("uv (the uvx command)", shutil.which("uvx")), ("Chrome", chrome)) if not there]
    if missing:
        print("browser_read: not available here: " + ", ".join(missing), file=sys.stderr)
        return 2

    results, walled, process = [], set(), None
    profile = tempfile.mkdtemp(prefix="browser-read-")
    try:
        for url in args.urls:
            host = urllib.parse.urlsplit(url).hostname
            why = refuse(url)
            if not why and host in walled:
                why = "not tried: this site already refused a page in this run"
            if why:
                page = {"error": why}
            else:
                if process is None:
                    process, cdp_url = start_chrome(chrome, profile, args.show)
                    env = child_env(dict(os.environ), cdp_url, f"browser-read-{os.getpid()}")
                page = read(url, env, args.wait, args.scrolls, args.timeout)
            entry = record(out, url, page)
            if entry.get("error") in [name for name, _ in WALLS]:
                walled.add(host)
            results.append(entry)
            print(f"{'read' if entry['ok'] else 'NOT READ'}  {url}  "
                  f"{str(entry.get('chars')) + ' characters -> ' + entry['saved'] if entry['ok'] else entry['error']}")
    except RuntimeError as problem:
        print(f"browser_read: {problem}", file=sys.stderr)
        return 2
    finally:
        if process:
            stop(process)
        for _ in range(10):                  # Windows frees the profile's files a moment later
            shutil.rmtree(profile, ignore_errors=True)
            if not os.path.exists(profile):
                break
            time.sleep(0.5)
    return 0 if all(e["ok"] for e in results) else 1


if __name__ == "__main__":
    sys.exit(main())
