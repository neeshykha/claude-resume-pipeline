#!/usr/bin/env python3
"""Puts the daily run's asks in the ask store, so they reach /flash and the morning post.

    .venv/bin/python pipeline/feed_asks.py                    # report only, writes nothing
    .venv/bin/python pipeline/feed_asks.py --apply            # add, clear, and expire for real
    .venv/bin/python pipeline/feed_asks.py --date YYYY-MM-DD  # another day's brief

Added 2026-12-02 (D69, his card). Until then everything the run needed from him went into the
brief's `alerts`, which only the Shelf dashboard shows, plus an email on a D45 trigger. He works
what needs him from /flash, which never saw either, so a weekly manual-checks nudge or a blocked
push sat on a page he wasn't opening. The ask store (~/PhoneLog/bin/asks.py) is the one list
/flash and the morning post read, so the run's asks go there now, and the email is for a failed
run only.

WHAT GOES IN
1. The brief's `asks` list (daily_task_prompt.md Step 5a), each item
       {"kind": "confirm" | "outcome" | "promise" | "fleet", "slug": "<stable id>", "ask": "...",
        "options": ["..."], "detail": "...", "link": "https://...",
        "clear_when": {"row_sent": "<tracker url>"} | {"pushed": "<commit>"}}
   `confirm`, `outcome`, and `promise` go to #follow-ups and `fleet` to #fleet-manage.
2. Manual checks, worked out here and never written by the run: when the newest
   "(direct read of the board)" stamp on the manual-check companies is over MANUAL_DAYS old.

RULES
- The store key is jobs:<kind>:<slug>. A fleet key and the manual-checks key carry the ISO week,
  so a standing problem is asked about at most once a week.
- A key the store has ever held is never added again: he answered it, it expired, or it cleared.
- Every ask names its default, DEFAULT_DAYS out, in its detail. The default never sends, spends,
  or deletes. Once the date passes with the ask still open, this script applies it
  (`asks.py clear --status dropped`, note "expired: <default>").
- An ask clears when what it asked about is gone: `row_sent` when the tracker row for that URL
  has left plain `surfaced` (another stage, or a verdict); `pushed` when the commit is on
  origin/main; manual checks when a direct read newer than the ask lands, or when the next
  week's ask replaces it.
- Read-only against the store file itself: every write goes through asks.py, under its lock.
  This script's own memory is jobs/fed_asks.json (gitignored).
- Always exits 0 and prints one `feed_asks:` line, so a failure here never fails the run.

This file is committed to a public repo: no names, no paths outside the home directory's
default locations, no sample rows.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
JOBS_DIR = os.path.join(SCRIPT_DIR, "jobs")
WATCHLIST = os.path.join(SCRIPT_DIR, "watchlist_companies.json")
OUTCOMES = os.path.join(SCRIPT_DIR, "outcomes.csv")
LOCAL_CONFIG = os.path.join(SCRIPT_DIR, "local_config.json")
STATE_NAME = "fed_asks.json"
SOURCE = "daily-job-pipeline"

DEFAULT_DAYS = 14
MANUAL_DAYS = 7
MANUAL_LISTS = ("_blind_spot_companies", "_unpollable_backlog_companies")
DIRECT_READ = re.compile(r"^(\d{4}-\d{2}-\d{2}) \(direct read of the board\)")

CHANNEL = {"confirm": "follow-ups", "outcome": "follow-ups", "promise": "follow-ups",
           "fleet": "fleet", "manual": "follow-ups"}
DEFAULT_ACTION = {
    "manual": "this week's read is skipped, and next week's run asks again",
    "confirm": "the package stays unsent on the dashboard and retires on its own at 45 days",
    "outcome": "nothing is sent, and the outcome stays as recorded in the tracker",
    "promise": "nothing is sent, and the promise stays in the letter's notes",
    "fleet": "nothing changes, and the next run tries again",
}
DEFAULT_OPTIONS = {"manual": ["done", "skip"], "confirm": ["confirmed", "skip the role"],
                   "outcome": ["replied", "pass"], "promise": ["done", "later"], "fleet": ["fixed", "leave it"]}
SLUG_RE = re.compile(r"[^a-z0-9._:/-]+")


def asks_paths():
    """(asks.py, store.json). local_config.json's ASKS_BIN overrides the default; ASKS_ROOT, the
    variable asks.py itself reads, moves the store (tests point both at a scratch copy)."""
    cfg = {}
    try:
        with open(LOCAL_CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        pass
    bin_ = os.path.expanduser(cfg.get("ASKS_BIN") or "~/PhoneLog/bin/asks.py")
    root = os.environ.get("ASKS_ROOT") or os.path.expanduser("~/PhoneLog/asks")
    return bin_, os.path.join(root, "store.json")


def iso_week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def clean_asks(brief):
    """The brief's `asks`, checked field by field. Returns (good, problems)."""
    good, problems = [], []
    for i, a in enumerate((brief or {}).get("asks") or []):
        if not isinstance(a, dict):
            problems.append(f"asks[{i}] is not an object")
            continue
        kind, slug, ask = a.get("kind"), a.get("slug"), a.get("ask")
        if kind not in ("confirm", "outcome", "promise", "fleet"):
            problems.append(f"asks[{i}] has an unknown kind {kind!r}")
            continue
        if not isinstance(slug, str) or not SLUG_RE.sub("-", slug.lower()).strip("-"):
            problems.append(f"asks[{i}] has no slug")
            continue
        if not isinstance(ask, str) or not ask.strip():
            problems.append(f"asks[{i}] has no ask text")
            continue
        opts = [o.strip()[:24] for o in (a.get("options") or []) if isinstance(o, str) and o.strip()][:4]
        link = a.get("link") if isinstance(a.get("link"), str) and a["link"].startswith(("https://", "http://")) else ""
        cw = a.get("clear_when") if isinstance(a.get("clear_when"), dict) else {}
        cw = {k: v for k, v in cw.items() if k in ("row_sent", "pushed") and isinstance(v, str) and v.strip()}
        good.append({"kind": kind, "slug": SLUG_RE.sub("-", slug.lower()).strip("-")[:120],
                     "ask": " ".join(ask.split())[:300], "options": opts or DEFAULT_OPTIONS[kind],
                     "detail": " ".join(str(a.get("detail") or "").split())[:400], "link": link,
                     "clear_when": cw})
    return good, problems


def newest_direct_read(watchlist):
    """The newest direct-read date across the manual-check lists, or None."""
    best = None
    for name in MANUAL_LISTS:
        block = watchlist.get(name) or {}
        companies = block.get("companies") if isinstance(block, dict) else block   # {"companies": [...], ...}
        for c in companies or []:
            if not isinstance(c, dict):
                continue
            m = DIRECT_READ.match(str(c.get("last_hit") or ""))
            if m:
                d = date.fromisoformat(m.group(1))
                best = d if best is None or d > best else best
    return best


def manual_ask(watchlist, today):
    """The manual-checks ask when one is due, else None."""
    last = newest_direct_read(watchlist)
    if last is not None and (today - last).days <= MANUAL_DAYS:
        return None
    when = last.strftime("%a %b %-d") if last else "never"
    return {"kind": "manual", "slug": iso_week(today),
            "ask": f"Manual checks are due: the boards no poller reads were last read directly {when}. "
                   "Run /manual-checks at the Mac.",
            "options": DEFAULT_OPTIONS["manual"], "detail": "", "link": "",
            "clear_when": {"read_after": (last or date(1970, 1, 1)).isoformat()}}


def key_of(a, today):
    key = f"jobs:{a['kind']}:{a['slug']}"
    return f"{key}:{iso_week(today)}" if a["kind"] == "fleet" else key


def row_left_surfaced(outcomes_path, url):
    """True when a tracker row with this URL is past plain `surfaced`: another stage or a verdict."""
    want = url.strip().rstrip("/")
    try:
        with open(outcomes_path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if (r.get("url") or "").strip().rstrip("/") == want:
                    if (r.get("stage") or "") != "surfaced" or (r.get("his_verdict") or "").strip():
                        return True
    except OSError:
        return False
    return False


def commit_pushed(sha):
    r = subprocess.run(["git", "-C", REPO, "merge-base", "--is-ancestor", sha, "origin/main"],
                       capture_output=True, text=True)
    return r.returncode == 0


class Asks:
    """The two asks.py commands this script uses. Every call is a subprocess with an argument
    list (no shell), and the add payload travels in a file."""

    def __init__(self, bin_, apply, jobs_dir):
        self.bin, self.apply, self.jobs_dir = bin_, apply, jobs_dir

    def _run(self, args):
        r = subprocess.run([sys.executable, self.bin] + args, capture_output=True, text=True, timeout=60)
        return (r.stdout or r.stderr or "").strip().splitlines()[-1:] or [""]

    def add(self, key, a, channel, detail):
        if not self.apply:
            return "would add"
        payload = {"source": SOURCE, "channel": channel, "key": key, "ask": a["ask"],
                   "options": a["options"], "detail": detail, "link": a["link"]}
        fd, path = tempfile.mkstemp(prefix=".ask-", suffix=".json", dir=self.jobs_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            return self._run(["add", "--from-file", path])[0]
        finally:
            os.remove(path)

    def clear(self, key, status, note):
        if not self.apply:
            return f"would {'expire' if status == 'dropped' else 'clear'}"
        return self._run(["clear", key, "--where", SOURCE, "--status", status, "--note", note])[0]


def feed(day, apply, jobs_dir=JOBS_DIR, watchlist_path=WATCHLIST, outcomes_path=OUTCOMES,
         asks_bin=None, store_path=None, pushed=commit_pushed):
    """Returns (summary, lines). A missing or unreadable brief, watchlist, store, or state file
    reads as empty; main() turns anything unexpected into one FAILED line."""
    bin_, store_default = asks_paths()
    asks_bin, store_path = asks_bin or bin_, store_path or store_default
    if not os.path.exists(asks_bin):
        return f"SKIPPED, no ask store at {asks_bin}", []
    store = (load_json(store_path, {}) or {}).get("asks") or {}
    state_path = os.path.join(jobs_dir, STATE_NAME)
    state = load_json(state_path, {"asks": {}})
    fed = state.setdefault("asks", {})
    tool = Asks(asks_bin, apply, jobs_dir)
    counts = dict.fromkeys(("added", "cleared", "expired", "skipped", "bad"), 0)
    lines = []

    brief = load_json(os.path.join(jobs_dir, f"brief_{day.isoformat()}.json"), None)
    wanted, problems = clean_asks(brief)
    counts["bad"] = len(problems)
    lines += [f"bad ask in the brief: {p}" for p in problems]
    manual = manual_ask(load_json(watchlist_path, {}), day)
    if manual:
        wanted.append(manual)
    newest_read = newest_direct_read(load_json(watchlist_path, {}))

    # 1. What the store still has open from earlier runs: clear it, or apply its default.
    for key, rec in list(fed.items()):
        live = store.get(key)
        if not live or live.get("status") not in ("open", "parked", "dated"):
            continue
        cw, why = rec.get("clear_when") or {}, ""
        if cw.get("row_sent") and row_left_surfaced(outcomes_path, cw["row_sent"]):
            why = "the role was marked sent or skipped"
        elif cw.get("pushed") and pushed(cw["pushed"]):
            why = "the commit is on origin/main"
        elif cw.get("read_after") and newest_read and newest_read.isoformat() > cw["read_after"]:
            why = f"the boards were read directly on {newest_read.isoformat()}"
        elif rec["kind"] == "manual" and manual and key != key_of(manual, day):
            why = "this week's ask replaces it"
        if why:
            counts["cleared"] += 1
            lines.append(f"clear {key}: {why} -> {tool.clear(key, 'cleared', why)}")
        elif rec.get("default_by") and rec["default_by"] < day.isoformat():
            note = f"expired: {DEFAULT_ACTION[rec['kind']]}; undo: ask the job pipeline session to re-add it"
            counts["expired"] += 1
            lines.append(f"expire {key}: {tool.clear(key, 'dropped', note)}")

    # 2. Today's asks: add each the store has never held.
    for a in wanted:
        key = key_of(a, day)
        if key in store or key in fed:
            counts["skipped"] += 1
            continue
        by = day + timedelta(days=DEFAULT_DAYS)
        detail = " ".join(x for x in (a["detail"], f"Default if unanswered by {by.strftime('%a %b %-d')}: "
                                      f"{DEFAULT_ACTION[a['kind']]}.") if x)
        result = tool.add(key, a, CHANNEL[a["kind"]], detail)
        counts["added"] += 1
        lines.append(f"add {key} ({CHANNEL[a['kind']]}): {result}")
        if apply and "added" in result:
            fed[key] = {"kind": a["kind"], "added": day.isoformat(), "default_by": by.isoformat(),
                        "clear_when": a["clear_when"]}

    if apply:
        os.makedirs(jobs_dir, exist_ok=True)
        tmp = state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, state_path)
    verb = "" if apply else "would have "
    summary = (f"{verb}added {counts['added']}, cleared {counts['cleared']}, expired {counts['expired']}; "
               f"{counts['skipped']} already in the store" + (f"; {counts['bad']} bad asks in the brief" if counts["bad"] else ""))
    return summary, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    try:
        summary, lines = feed(date.fromisoformat(args.date), args.apply)
    except Exception as e:  # noqa: BLE001 - this step must never fail the run
        print(f"feed_asks: FAILED {type(e).__name__}: {e}")
        return 0
    for ln in lines:
        print(f"  {ln}")
    print(f"feed_asks: {summary}" + ("" if args.apply else " (report only; --apply writes)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
