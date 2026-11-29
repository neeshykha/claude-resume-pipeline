#!/usr/bin/env python3
"""LinkedIn job-alert extractor with GRADED cards (daily_task_prompt.md Step 1d-2).

Usage:
    .venv/bin/python pipeline/harvest_linkedin.py --from-transcripts            # daily run, dry
    .venv/bin/python pipeline/harvest_linkedin.py --from-transcripts --apply    # daily run, queue
    .venv/bin/python pipeline/harvest_linkedin.py --input-dir <dir> [--apply]   # saved bodies
    .venv/bin/python pipeline/harvest_linkedin.py --gmail [--newer-than 3d]     # needs a credential
    .venv/bin/python pipeline/test_harvest_linkedin.py          # parser + grading self-check

Read-only by default: it prints the check-by-hand block and the UNKNOWN company list and
writes nothing but the run artifacts under pipeline/jobs/ (gitignored). `--apply` is the
only flag that touches enrollment_candidates.json, and it runs validate_config.py after.

WHY THIS EXISTS (2026-09-02 retro, Aneesh's call)
--------------------------------------------------
Step 1d-2 had the model open every LinkedIn job-alert body through the Gmail MCP. Each
body is ~8k tokens and ~80% tracking URLs; the 2026-09-02 run read 13 of 29 threads for
roughly 100k tokens and one real find (Cloudbeds). Worse, the step harvested only COMPANY
names by design and threw the role away, so a tier1 title in Atlanta looked the same in
the run record as a sales job in Lisbon; `manual_review` recovered a slice of that signal
and nothing else did. Aneesh's observation was that the roles inside these emails read
better than what the pipeline exported from them. This script keeps the company-discovery
output the step already needed and adds the missing half: every card is parsed, graded
with the SAME TitleMatcher the poller uses, given a location verdict under the Step 2c
rules, and rendered one line per card for the digest.

HOW GMAIL IS REACHED, HONESTLY
------------------------------
The pipeline's Gmail access is the claude.ai Gmail connector (an MCP server the model
calls). A script cannot use that connector: there is no local token, no Google API client
in .venv, and no OAuth client on this machine (checked 2026-09-02: nothing under
~/.config, no googleapiclient in .venv, no Gmail credential referenced anywhere in the
repo). So this script has three input paths, none of which is the connector:

  --input-dir DIR   Reads saved message records from a directory.
                    Accepted per file (auto-detected):
                      * a Gmail-MCP `get_message` JSON record (dict with `plaintextBody`,
                        `sender`, `subject`, `id`, `threadId`, `date`)
                      * a Gmail-MCP `search_messages` listing (dict with `threads`): counts
                        threads/senders, contributes no bodies
                      * a JSON list of either of the above
                      * an RFC-822 .eml export (text/plain part is used)
                      * a bare plaintext body (must contain "View job:")
                    A pipeline session can save each MCP result verbatim to a file; that
                    is the fallback the spec names. The CARD GRADING is the part that saves
                    tokens regardless of who fetched the body, because the model no longer
                    has to read 8k tokens to find three lines.

  --from-transcripts
                    The daily-run path today. Every Gmail-MCP `get_message` result the
                    session receives is written verbatim into the session transcript
                    (~/.claude/projects/<project slug>/<session>.jsonl) before the model
                    sees it. So the run calls `get_message` on each job-alert thread and
                    then runs this flag, which scans the transcripts modified inside the
                    window for LinkedIn job-sender records dated inside the window. The
                    body still transits the model's context once (that input cost is the
                    part only a Gmail API credential can remove), but nothing is read,
                    extracted, or re-typed by the model: zero reasoning, zero output
                    tokens. Verified 2026-09-02 against the transcript of that day's run
                    (14 records recovered, 64 cards). `--transcript-dir` overrides the
                    derived location; `--input-dir` is the same loader over a directory
                    you assembled yourself.

  --gmail           Gmail API path, UNVERIFIED. Needs `google-api-python-client` and
                    `google-auth` installed in .venv plus an authorized-user token at
                    pipeline/gmail_token.json (gitignored) carrying gmail.readonly scope.
                    Neither exists yet; creating them is an OAuth setup Aneesh has to do
                    or approve, so the script does not attempt it. Until then this flag
                    prints exactly what is missing and exits 3. The request shape is the
                    standard users().messages().list / .get(format="full"); it is written
                    from the API reference, not from a live run, and should be treated as
                    a starting point when the credential exists.

The Gmail query is the Step 1d-2 one from job_mail.py, restricted after fetch to the two
job senders: `deliveredto:{{CONFIRM_ALIAS}} from:linkedin.com newer_than:Nd` on the
forwarded copy, or `from:linkedin.com -in:sent newer_than:Nd` on the job account.
{{CONFIRM_ALIAS}} is read from pipeline/local_config.json at runtime and is never
written into any output; the run artifacts carry the placeholder. The window defaults to
what linkedin_window.py computes (gap since the last run_*.json plus one day, capped at 7).

Only records from the inbox the run acts on are graded (`JOB_MAIL_SOURCE` in
local_config.json, added 2026-11-07). Each record names its inbox in its viewUrl; in the
shadow week the run also lists the job account, and without this filter those listings
would count as job-alert messages with no body and print a SHORTFALL. Records with no
viewUrl (saved .eml files, bare bodies) are always kept.

BODY SHAPE (verified against 14 real bodies from 2026-09-02, both senders)
--------------------------------------------------------------------------
    Your job alert for <saved search> in <place>        (jobalerts-noreply@ only)
    New jobs match your preferences.

    <title>
    <company>
    <location>
    [blank]
    [<connection / alum / actively hiring line>]      (optional)
    View job: https://www.linkedin.com/comm/jobs/view/<job id>/?trackingId=...
    ---------------------------------------------------------
    ... repeated ...
    See all jobs on LinkedIn: ...                     (or "View all jobs:" on jobs-noreply@)

`jobs-noreply@` ("Expand your search" / "Jobs you may be interested in") uses the same
card block with a different header. Both senders are multi-company digests; the subject
names one role and the body carries ~6.

GRADING
-------
  title_tier      TitleMatcher.match_exact() over the live config tiers (tier1/2/2b/2c/3/4,
                  supplemental), then the poller's own overrides in the poller's own order:
                  hard-exclude terms kill outright, function_mismatch_titles demote (the
                  GTM-Systems / Salesforce-Administrator half of tier2c), the AI wildcard
                  catches novel AI-prefixed titles no exact tier names.
  seniority       TITLE_EXCLUDE terms the title trips (director, vp, ...). Reported, not
                  applied: the poller relaxes director/head-of at small companies and the
                  card cannot say how big the company is, so the human decides.
  location        Step 2c: Atlanta in-office (+20) / Atlanta hybrid (+18) / remote US (+16)
                  / everything else 0. A bare "United States" card is reported as
                  `us-national` and scored like remote-US, because that is how LinkedIn
                  labels remote-eligible national postings and how the 2026-09-01 run read
                  Vultr's card; it is a distinct label so it can be judged separately.
  manual_review   Step 1d-2 item 2: title matches tier1/tier2/tier2c, either by the strict
                  matcher or by the LOOSE substring-either-direction rule ("Operations
                  Manager" flags off "Support Operations Manager"), AND the location verdict
                  is Atlanta or remote-US. Carried onto the pending entry as
                  manual_review / manual_review_why.
  blind_spot      The company resolves to `_blind_spot_companies`. Counted for Step 1d-2
                  item 3b so the run can decide whether to spend a verification search.

COMPANY DEDUPE AND THE QUEUE
----------------------------
Aggregators (Swooped, RemoteHunter, Jobot, ...) are dropped at extraction; the list lives
in watchlist_companies.json -> _poller_config.linkedin_aggregator_blocklist. Everything
else is checked against the watchlist, the blind-spot and unpollable blocks, and all three
enrollment buckets through check_company.lookup(), so the same name never queues twice.
Only UNKNOWN companies are queued, in the standard pending schema, at most 30 per run;
cards carrying manual_review go first, then order of appearance.

WHAT THE DIGEST GETS (changed 2026-10-10, Aneesh's call)
--------------------------------------------------------
The digest used to carry every graded card, 130 to 290 lines a day, and he asked for it
cut to the ones worth opening by hand. The `.html` block is now that short list: cards
carrying manual_review, minus aggregator reposts, minus watchlist companies (the poller
reads those boards every day), minus roles an earlier day's block already listed. It opens
with one sentence that counts what was left out. The full graded list is unchanged in the
`.txt` and the `.json`, which is what the follow-up, the weekly report, and grep read.
"""
import argparse
import datetime as dt
import email
import email.policy
import glob
import html
import json
import os
import re
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import countries  # noqa: E402  (needs SCRIPT_DIR on the path first)
import job_mail  # noqa: E402
import rejections  # noqa: E402

WATCHLIST = os.path.join(SCRIPT_DIR, "watchlist_companies.json")
QUEUE = os.path.join(SCRIPT_DIR, "enrollment_candidates.json")
LOCAL_CONFIG = os.path.join(SCRIPT_DIR, "local_config.json")
JOBS_DIR = os.path.join(SCRIPT_DIR, "jobs")
GMAIL_TOKEN = os.path.join(SCRIPT_DIR, "gmail_token.json")
VALIDATE = os.path.join(SCRIPT_DIR, "validate_config.py")

JOB_SENDERS = ("jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com")
MAX_NEW_PER_RUN = 30          # Step 1d-2 item 4; raised 15 -> 30 on 2026-09-17 (Aneesh's call)
SOURCE_LABEL = "LinkedIn alert"
# Re-checks of REJECTED companies a strong card names again (2026-11-29; see
# resurface_picks). Their own cap, outside MAX_NEW_PER_RUN: each one is a full
# harvest_ats.py walk with its record's board probed first, up to the 60s
# per-company clock, so five add at most five minutes to the next run's Step 1d.
MAX_RESURFACED_PER_RUN = 5
# A rejection newer than this is not re-checked yet. Every re-check rewrites the
# record with the day's date, so this is also what stops a role that alerts every
# day from re-probing its company every day.
RESURFACE_MIN_DAYS = 14

TIER_LABELS = {
    "tier1_true_match": "tier1",
    "tier2_strong_overlap": "tier2",
    "tier2b_ai_wildcard": "tier2b",
    "tier2c_tooling_systems": "tier2c",
    "tier3_reasonable_stretch": "tier3",
    "tier4_weak_stretch": "tier4",
    "supplemental": "supp",
}
# Sort order for the digest block: strongest first. Anything not listed sorts last.
TIER_ORDER = ["tier1", "tier2", "tier2c", "tier2b", "tier3", "supp", "tier4",
              "demoted", "none", "excluded"]
LOCATION_ORDER = ["atlanta", "atlanta-hybrid", "remote", "us-national", "other",
                  "non-us", "unknown"]
LOCATION_POINTS = {"atlanta": 20, "atlanta-hybrid": 18, "remote": 16, "us-national": 16}
LOCATION_DISPLAY = {"atlanta": "Atlanta", "atlanta-hybrid": "Atlanta hybrid",
                    "remote": "Remote US", "us-national": "US (unspecified)",
                    "non-us": "non-US", "unknown": "?"}
STRONG_TIERS = ("tier1_true_match", "tier2_strong_overlap", "tier2c_tooling_systems")
# How many days back an earlier cards file counts a role as already listed in the
# digest's check-by-hand block. A role that leaves the alerts for longer than this and
# comes back is listed again. Set to 0 to list every qualifying card every day.
CHECK_LOOKBACK_DAYS = 30

# Metro-Atlanta suburbs that appear on LinkedIn cards as the city instead of Atlanta.
METRO_ATLANTA = ("alpharetta", "marietta", "sandy springs", "roswell", "duluth, ga",
                 "norcross", "peachtree", "kennesaw", "decatur, ga", "smyrna, ga",
                 "dunwoody", "johns creek", "lawrenceville, ga", "cumming, ga",
                 "buckhead", "midtown atlanta")

# The optional fourth line of a card. Usually separated from the block by a blank line
# ("3 connections", "This company is actively hiring"), but NOT always: "Apply with
# resume & profile" sits directly under the location with no blank, which on the real
# 2026-09-02 corpus shifted five cards so the location became the company and the
# apply-hint became the location. So the block is delimited by the blank line when
# there is one, and by this regex when there is not (see parse_cards).
EXTRA_LINE_RE = re.compile(
    r"(connection|alum\b|alumni|actively hiring|actively recruiting|early applicant|"
    r"applicants?\b|promoted|easy apply|apply with|apply on|skills? match|profile match|"
    r"top applicant|\bviewed\b|is hiring|be an early)", re.I)
JOB_URL_RE = re.compile(r"/jobs/view/(\d+)")
ALERT_HEADER_RE = re.compile(r"^Your job alert for (.+?)(?: in (.+?))?\s*$", re.M)
RULE_RE = re.compile(r"^\s*-{5,}\s*$", re.M)


# ── Input loading ────────────────────────────────────────────────────────────

def _norm_record(d: dict, source: str) -> dict | None:
    """Gmail-MCP get_message record -> normalized message, or None if not one."""
    if not isinstance(d, dict):
        return None
    body = d.get("plaintextBody") or d.get("body") or ""
    if "plaintextBody" not in d and not body:
        return None
    return {
        "id": d.get("id") or "",
        "thread_id": d.get("threadId") or d.get("id") or source,
        "sender": (d.get("sender") or d.get("from") or "").lower(),
        "subject": d.get("subject") or "",
        "date": d.get("date") or "",
        "body": body,
        "source": source,
        "account": job_mail.account_of(d),
    }


def _from_listing(d: dict, source: str) -> list[dict]:
    """Gmail-MCP search_messages listing -> body-less records (sender/subject only)."""
    out = []
    for th in d.get("threads", []):
        for m in th.get("messages", []) or []:
            out.append({
                "id": m.get("id") or "",
                "thread_id": th.get("id") or m.get("threadId") or "",
                "sender": (m.get("sender") or "").lower(),
                "subject": m.get("subject") or "",
                "date": m.get("date") or "",
                "body": "",
                "source": source,
                "account": job_mail.account_of(m, th),
            })
    return out


def _from_eml(text: str, source: str) -> dict:
    msg = email.message_from_string(text, policy=email.policy.default)
    body = ""
    part = msg.get_body(preferencelist=("plain",))
    if part is not None:
        body = part.get_content()
    else:
        part = msg.get_body(preferencelist=("html",))
        if part is not None:
            body = html.unescape(re.sub(r"<[^>]+>", "\n", part.get_content()))
    sender = email.utils.parseaddr(str(msg.get("From", "")))[1].lower()
    return {
        "id": str(msg.get("Message-ID", "")).strip("<>"),
        "thread_id": str(msg.get("Message-ID", "")).strip("<>") or source,
        "sender": sender,
        "subject": str(msg.get("Subject", "")),
        "date": str(msg.get("Date", "")),
        "body": body,
        "source": source,
    }


def load_input_dir(path: str) -> list[dict]:
    """Every message record found under `path` (see module docstring for formats)."""
    records: list[dict] = []
    files = sorted(p for p in glob.glob(os.path.join(path, "*")) if os.path.isfile(p))
    for p in files:
        with open(p, encoding="utf-8", errors="replace") as f:
            text = f.read()
        src = os.path.basename(p)
        stripped = text.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError:
                data = None
            if isinstance(data, list):
                for item in data:
                    rec = _norm_record(item, src)
                    if rec:
                        records.append(rec)
                    elif isinstance(item, dict) and "threads" in item:
                        records += _from_listing(item, src)
                continue
            if isinstance(data, dict):
                if "threads" in data:
                    records += _from_listing(data, src)
                    continue
                if "messages" in data and isinstance(data["messages"], list):
                    for item in data["messages"]:
                        rec = _norm_record(item, src)
                        if rec:
                            records.append(rec)
                    continue
                rec = _norm_record(data, src)
                if rec:
                    records.append(rec)
                    continue
        if re.search(r"^(From|Subject|Received|Return-Path):", text, re.M):
            records.append(_from_eml(text, src))
            continue
        if "View job:" in text or "Your job alert for" in text:
            sender = ("jobalerts-noreply@linkedin.com" if "Your job alert for" in text
                      else "jobs-noreply@linkedin.com")
            records.append({"id": "", "thread_id": src, "sender": sender, "subject": "",
                            "date": "", "body": text, "source": src})
    return records


# ── Session-transcript path ──────────────────────────────────────────────────

def default_transcript_dir() -> str:
    """~/.claude/projects/<slug>, where <slug> is the repo root with every
    non-alphanumeric character replaced by '-' (that is how Claude Code names it:
    /Users/aneesh/Documents/resume_project -> -Users-aneesh-Documents-resume-project)."""
    root = os.path.dirname(SCRIPT_DIR)
    slug = re.sub(r"[^A-Za-z0-9]", "-", root)
    return os.path.join(os.path.expanduser("~"), ".claude", "projects", slug)


def _records_from_json_text(text: str, source: str) -> list[dict]:
    """Every Gmail-MCP record inside one JSON payload (record, list, or listing)."""
    stripped = text.lstrip()
    if not (stripped.startswith("{") or stripped.startswith("[")):
        return []
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        return []
    items = data if isinstance(data, list) else [data]
    out = []
    for item in items:
        rec = _norm_record(item, source)
        if rec:
            out.append(rec)
        elif isinstance(item, dict) and "threads" in item:
            out += _from_listing(item, source)
    return out


def load_transcripts(tdir: str, since: dt.date, stale: list | None = None) -> list[dict]:
    """LinkedIn job-sender records from session transcripts modified on/after `since`.

    Reads the .jsonl session logs, the helper-agent logs under <session>/subagents/,
    plus any oversized tool results the harness spilled to <session>/tool-results/.
    Only lines that mention a LinkedIn job sender are parsed, so a long transcript
    costs a grep, not a JSON parse per line.

    The subagents glob (2026-09-28) is what lets Step 1d-2b hand the get_message calls
    to a Haiku helper: the bodies land in the helper's log instead of the main run's
    context, where each one was re-read on every later turn (42 bodies on 2026-09-28).

    `stale`, when passed, collects the records of messages dated before the window
    that an undated record inside it also named (see the window filter below).
    """
    if not os.path.isdir(tdir):
        return []
    cutoff = dt.datetime.combine(since, dt.time.min).timestamp()
    # Bare addresses, NOT '"sender":"<addr>"' (fixed 2026-09-29). Inside a .jsonl
    # transcript line every tool result is a JSON *string*, so its quotes arrive
    # escaped ('sender\":\"...') and the quoted needle never matched. It only ever
    # matched the spilled tool-result files below, which is why inline fetches
    # worked and the 09-28 Haiku-helper handoff silently read nothing: the helper's
    # bodies stay in its log instead of spilling. The line is json-decoded before
    # parsing, so the escaping is irrelevant past this pre-filter, and a line that
    # merely mentions an address (a prompt, a spec read) parses to no records.
    needles = JOB_SENDERS
    records: list[dict] = []
    paths = (glob.glob(os.path.join(tdir, "*.jsonl"))
             + glob.glob(os.path.join(tdir, "*", "subagents", "*.jsonl")))
    for path in sorted(paths):
        if os.path.getmtime(path) < cutoff:
            continue
        sid = os.path.basename(path)[:8]
        if os.path.basename(os.path.dirname(path)) == "subagents":
            # <session>/subagents/agent-<id>.jsonl: name the helper and its session,
            # so the per-source counts show which log the records came from.
            session = os.path.basename(os.path.dirname(os.path.dirname(path)))[:8]
            sid = f"{session}/{os.path.basename(path)[:14]}"
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not any(n in line for n in needles):
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                content = (rec.get("message") or {}).get("content", [])
                if isinstance(content, str):
                    continue
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_result":
                        continue
                    inner = block.get("content", "")
                    if isinstance(inner, list):
                        inner = "\n".join(b.get("text", "") for b in inner if isinstance(b, dict))
                    records += _records_from_json_text(inner, f"transcript:{sid}")
    for path in glob.glob(os.path.join(tdir, "*", "tool-results", "*")):
        if not os.path.isfile(path) or os.path.getmtime(path) < cutoff:
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        if any(n in text for n in needles):
            records += _records_from_json_text(text, f"tool-result:{os.path.basename(path)}")
    # Keep records dated inside the window. An undated record is kept too, unless
    # another record dates the same message id before the window (added 2026-11-03).
    # A search_threads listing carries no date, and an older session's listing is
    # still read when its log was modified inside the window: on 2026-11-02 an
    # Oct 29 session's listing named 24 alerts from Oct 27-28, they counted as seen
    # with no body, the run fetched them twice, this filter dropped both copies as
    # old, and the run reported a SHORTFALL for cards earlier runs had graded.
    old: dict[str, list[dict]] = {}
    in_window = []
    for r in records:
        d = r.get("date", "")[:10]
        try:
            if d and dt.date.fromisoformat(d) < since:
                if r.get("id"):
                    old.setdefault(r["id"], []).append(r)
                continue
        except ValueError:
            pass
        in_window.append(r)
    kept = [r for r in in_window if r.get("date") or r.get("id") not in old]
    if stale is not None:
        named = {r["id"] for r in in_window if not r.get("date") and r.get("id") in old}
        stale += [r for i in sorted(named) for r in old[i]]
    return kept


# ── Gmail API path (UNVERIFIED; see module docstring) ────────────────────────

class GmailUnavailable(RuntimeError):
    pass


def fetch_gmail(query: str, max_messages: int = 200) -> list[dict]:
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise GmailUnavailable(
            "google-api-python-client / google-auth are not installed in .venv. The "
            "pipeline's Gmail access is the claude.ai connector, which a script cannot "
            "use. Either set up an API credential (an OAuth step Aneesh must approve) or "
            "run with --input-dir on saved bodies.") from e
    if not os.path.exists(GMAIL_TOKEN):
        raise GmailUnavailable(
            f"no authorized-user token at {GMAIL_TOKEN}. This path needs a gmail.readonly "
            f"token created by an OAuth flow that has not been built or approved. Use "
            f"--input-dir on saved bodies instead.")
    creds = Credentials.from_authorized_user_file(
        GMAIL_TOKEN, ["https://www.googleapis.com/auth/gmail.readonly"])
    svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
    ids, token = [], None
    while len(ids) < max_messages:
        resp = svc.users().messages().list(userId="me", q=query, maxResults=100,
                                           pageToken=token).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            break

    def _walk(part):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            import base64
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", "replace")
        for sub in part.get("parts", []) or []:
            got = _walk(sub)
            if got:
                return got
        return ""

    records = []
    for mid in ids[:max_messages]:
        m = svc.users().messages().get(userId="me", id=mid, format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
        records.append({
            "id": m["id"], "thread_id": m.get("threadId", m["id"]),
            "sender": email.utils.parseaddr(headers.get("from", ""))[1].lower(),
            "subject": headers.get("subject", ""), "date": headers.get("date", ""),
            "body": _walk(m.get("payload", {})), "source": "gmail-api",
        })
    return records


# ── Card parsing ─────────────────────────────────────────────────────────────

def parse_cards(body: str) -> list[dict]:
    """Every (title, company, location, job_id) card in one alert body."""
    body = body.replace("\r\n", "\n")
    cards = []
    for chunk in RULE_RE.split(body):
        m = JOB_URL_RE.search(chunk)
        if not m or "View job" not in chunk:
            continue
        head = chunk[:chunk.index("View job")]
        lines = [ln.rstrip() for ln in head.split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            continue
        extra = ""
        # "title / company / location [blank] extra" -- the blank line marks the extra.
        if len(lines) >= 2 and not lines[-2].strip():
            extra = lines[-1].strip()
            lines = lines[:-2]
            while lines and not lines[-1].strip():
                lines.pop()
        # Contiguous block ending at the last non-empty line.
        block = []
        for ln in reversed(lines):
            if not ln.strip():
                break
            block.append(ln.strip())
        block.reverse()
        # Defensive: an unrecognised layout may glue the extra line onto the block.
        if len(block) > 3 and EXTRA_LINE_RE.search(block[-1]):
            extra = extra or block[-1]
            block = block[:-1]
        if len(block) < 3:
            continue
        title, company, location = block[-3], block[-2], block[-1]
        if not title or not company or title.startswith("http"):
            continue
        cards.append({
            "title": html.unescape(title), "company": html.unescape(company),
            "location": html.unescape(location), "job_id": m.group(1),
            "url": f"https://www.linkedin.com/jobs/view/{m.group(1)}/",
            "extra": extra,
        })
    return cards


def alert_search(body: str) -> str:
    m = ALERT_HEADER_RE.search(body or "")
    if not m:
        return ""
    return m.group(1).strip() + (f" in {m.group(2).strip()}" if m.group(2) else "")


# ── Grading ──────────────────────────────────────────────────────────────────

class Grader:
    def __init__(self, wl: dict, enrollment: dict):
        import poll_ats as P
        from check_company import lookup, norm
        import harvest_ats as H
        self.P, self.H = P, H
        self.lookup, self.norm = lookup, norm
        P._init_config(wl)
        self.matcher = P.TitleMatcher(wl)
        self.wl, self.enrollment = wl, enrollment
        tiers = wl["_title_scoring_tiers"]
        self.loose_titles = []
        for tier in STRONG_TIERS:
            for t in tiers.get(tier, {}).get("titles", []):
                self.loose_titles.append((t.lower(), tier))
        pc = wl.get("_poller_config", {})
        self.aggregators = [a for a in pc.get("linkedin_aggregator_blocklist", {}).get("names", [])]
        self.matched_ai_wildcard_score = tiers["tier2b_ai_wildcard"]["title_match_score"]

    # -- title ---------------------------------------------------------------
    def title_grade(self, title: str) -> dict:
        P, m = self.P, self.matcher
        out = {"tier": "none", "tier_name": None, "prescore": 0, "demoted_from": None,
               "hard_excluded": False, "seniority": P.title_exclusion_reasons(title),
               "loose_tier": None}
        for cfg, tier in self.loose_titles:
            t = P.normalize_ai(title).lower()
            if cfg in t or t in cfg:
                out["loose_tier"] = TIER_LABELS[tier]
                break
        if P.title_hard_excluded(title):
            out.update(tier="excluded", hard_excluded=True)
            return out
        ex = m.match_exact(title)
        if ex:
            tier_name, score = ex
            out.update(tier_name=tier_name, prescore=score, tier=TIER_LABELS.get(tier_name, tier_name))
            if m.is_function_mismatch(title, tier_name):
                out.update(demoted_from=out["tier"], tier="demoted")
        elif m.matches_ai_wildcard(title):
            out.update(tier="tier2b", tier_name="tier2b_ai_wildcard",
                       prescore=self.matched_ai_wildcard_score)
        return out

    # -- location -------------------------------------------------------------
    def location_grade(self, location: str, title: str) -> str:
        H = self.H
        loc = (location or "").strip().lower()
        text = f"{loc} {title.lower()}"
        if not loc:
            return "unknown"
        # A stamped country, if one ever reaches here, is authoritative and skips
        # the has_us rescue below. Nothing on this path carries one today: a
        # LinkedIn card is scraped text ("Montreal, Quebec, Canada") with no
        # structured country field to recover, so the marker scan stays the only
        # signal this grader has. The check is here so that a location assembled
        # by poll_ats/harvest_ats cannot be graded by the weaker rule if the two
        # paths ever meet. See countries.py.
        if countries.is_non_us(loc):
            return "non-us"
        has_us = "united states" in loc or re.search(r"\b(usa|u\.s\.|us)\b", loc)
        # Word-boundary match on the long markers, not substring: harvest_ats matches
        # them as substrings, and on the live 2026-09-02 run "india" fired inside
        # "Indianapolis, IN" and graded a Salesforce card non-US.
        non_us = (any(re.search(r"\b" + re.escape(mk) + r"\b", loc) for mk in H.NON_US_MARKERS)
                  or bool(H.NON_US_CODES & set(re.split(r"[^a-z0-9-]+", loc))))
        if non_us and not has_us:
            return "non-us"
        atlanta = any(h in loc for h in H.ATLANTA_HINTS) or any(c in loc for c in METRO_ATLANTA)
        remote = bool(re.search(r"\bremote\b", text)) or "work from home" in text
        hybrid = "hybrid" in text
        if atlanta:
            return "remote" if (remote and not hybrid) else ("atlanta-hybrid" if hybrid else "atlanta")
        if remote:
            return "remote"
        if re.fullmatch(r"(united states|usa|u\.s\.|us|united states of america)", loc):
            return "us-national"
        return "other"

    # -- company --------------------------------------------------------------
    def is_aggregator(self, company: str) -> bool:
        from check_company import hit
        return any(hit(company, a) for a in self.aggregators)

    def company_status(self, company: str) -> list[str]:
        hits = self.lookup(company, self.wl, self.enrollment)
        seen, out = set(), []
        for where, _ in hits:
            if where not in seen:
                seen.add(where)
                out.append(where)
        return out

    def grade(self, card: dict) -> dict:
        tg = self.title_grade(card["title"])
        verdict = self.location_grade(card["location"], card["title"])
        strong = tg["tier_name"] in STRONG_TIERS
        # A demoted or hard-excluded title never earns the review flag, even when the
        # loose rule would fire on it: "GTM Systems Manager" is a substring of a tier2c
        # title by construction, and demotion exists precisely to keep it off the queue.
        review = (tg["tier"] not in ("demoted", "excluded")
                  and (strong or tg["loose_tier"] is not None)
                  and verdict in LOCATION_POINTS)
        status = self.company_status(card["company"])
        g = dict(card)
        g.update({
            "title_tier": tg["tier"], "tier_name": tg["tier_name"],
            "title_prescore": tg["prescore"], "demoted_from": tg["demoted_from"],
            "hard_excluded": tg["hard_excluded"], "seniority_flags": tg["seniority"],
            "loose_tier": tg["loose_tier"],
            "location_verdict": verdict, "location_points": LOCATION_POINTS.get(verdict, 0),
            "manual_review": review,
            "company_status": status,
            "company_known": bool(status),
            "blind_spot": "blind_spot_companies" in status,
        })
        return g


def sort_key(card: dict):
    t = card["title_tier"]
    ti = TIER_ORDER.index(t) if t in TIER_ORDER else len(TIER_ORDER)
    lv = card["location_verdict"]
    li = LOCATION_ORDER.index(lv) if lv in LOCATION_ORDER else len(LOCATION_ORDER)
    return (ti, li, -card.get("title_prescore", 0), card["company"].lower())


def digest_line(card: dict, review_tag: bool = True) -> str:
    verdict = card["location_verdict"]
    loc = LOCATION_DISPLAY.get(verdict, card["location"] or "?")
    if verdict == "other":
        loc = card["location"]
    tier = card["title_tier"]
    if tier == "demoted" and card.get("demoted_from"):
        tier = f"demoted:{card['demoted_from']}"
    status = "new" if not card["company_known"] else "/".join(
        s.replace("_companies", "") for s in card["company_status"])
    line = f"[{tier} | {loc}] {card['company']}: {card['title']} | {card['job_id']} | {status}"
    tags = []
    if card["manual_review"] and review_tag:
        tags.append("review")
    if card["seniority_flags"]:
        tags.append(",".join(card["seniority_flags"]))
    if card.get("loose_tier") and tier == "none":
        tags.append(f"loose:{card['loose_tier']}")
    return line + (f"  ({'; '.join(tags)})" if tags else "")


def digest_html_line(card: dict, review_tag: bool = True) -> str:
    """digest_line() with the LinkedIn job id as a tappable link (added 2026-09-10).

    The plain-text block went into the digest inside <pre>, so every card named a
    job id nobody could tap; acting on one meant searching LinkedIn by hand.
    """
    text = html.escape(digest_line(card, review_tag))
    jid = html.escape(str(card["job_id"]))
    url = card.get("url") or f"https://www.linkedin.com/jobs/view/{card['job_id']}/"
    return text.replace(f"| {jid} |", f'| <a href="{html.escape(url)}">{jid}</a> |', 1)


# ── The digest's short list ──────────────────────────────────────────────────

def needs_hand_check(card: dict) -> bool:
    """True for a card nothing else will act on unless he opens it himself.

    Review-flagged, not an aggregator repost (the employer is unknown, so there is
    nothing to open; a strong one still gets its JD read at Step 1d-3), and not at
    a watchlist company, whose board the poller reads every day.
    """
    return (bool(card.get("manual_review")) and not card.get("aggregator")
            and "watchlist" not in (card.get("company_status") or []))


def load_listed_before(out_dir: str, today: dt.date, norm,
                       days: int = CHECK_LOOKBACK_DAYS) -> tuple[set, set]:
    """Job ids and (company, title) keys an earlier day's block already listed.

    Read from the earlier `linkedin_cards_<date>.json` files, never today's, so the
    dry run and the --apply run of one day produce the same block. Measured on the
    2026-10-02..10-09 files: 26 to 59 cards a day qualified and 4 to 29 of them were
    new that day; the rest were the same roles LinkedIn re-sends for weeks. A cards
    file marks its roles listed whether or not that day's digest went out, so a run
    that dies between this step and the email hides those roles from the next one;
    they stay in that day's `.txt`.
    """
    ids, roles = set(), set()
    for path in glob.glob(os.path.join(out_dir, "linkedin_cards_*.json")):
        stamp = os.path.basename(path)[len("linkedin_cards_"):-len(".json")]
        try:
            day = dt.date.fromisoformat(stamp)
        except ValueError:
            continue
        if not today - dt.timedelta(days=days) <= day < today:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        for c in doc.get("cards") or []:
            if needs_hand_check(c):
                ids.add(c["job_id"])
                roles.add((norm(c["company"]), norm(c["title"])))
    return ids, roles


def check_block(cards: list[dict], aggregator_cards_seen: int,
                listed_before: tuple[set, set], norm) -> dict:
    """Split the graded cards into the ones to list today and counts of the rest.

    `cards` is the sorted, non-aggregator list. Every card lands in exactly one
    bucket, so shown plus the left-out counts equals the cards parsed.
    """
    listed_ids, listed_roles = listed_before
    shown, today_roles = [], set()
    left = {"aggregator": aggregator_cards_seen, "no_match": 0, "watchlist": 0,
            "listed_before": 0, "same_role_again": 0}
    for c in cards:
        role = (norm(c["company"]), norm(c["title"]))
        if not c["manual_review"]:
            left["no_match"] += 1
        elif not needs_hand_check(c):
            left["watchlist"] += 1
        elif c["job_id"] in listed_ids or role in listed_roles:
            left["listed_before"] += 1
        elif role in today_roles:      # one role under a second job id or city
            left["same_role_again"] += 1
        else:
            today_roles.add(role)
            shown.append(c)
    total = len(cards) + aggregator_cards_seen
    wording = [("no_match", "without a target title in Atlanta or remote"),
               ("watchlist", "at companies the poller already reads"),
               ("listed_before", "listed on an earlier day"),
               ("same_role_again", "posted twice (listed once)"),
               ("aggregator", "from aggregators")]
    parts = [f"{left[k]} {text}" for k, text in wording if left[k]]
    head = (f"{len(shown)} new to check by hand" if shown
            else "Nothing new to check by hand") + f", of {total} cards in the alerts."
    summary = head + (f" Not listed: {', '.join(parts)}." if parts else "")
    return {"shown": shown, "summary": summary,
            "counts": dict(left, shown=len(shown), cards=total)}


# ── Orchestration ────────────────────────────────────────────────────────────

def resolve_alias() -> str | None:
    if not os.path.exists(LOCAL_CONFIG):
        return None
    with open(LOCAL_CONFIG, encoding="utf-8") as f:
        return json.load(f).get("CONFIRM_ALIAS")


def drop_other_inbox(records: list[dict], acct: str | None) -> tuple[list[dict], int]:
    """Keep the records from the inbox the run acts on (2026-11-07; module docstring).
    A record with no inbox (an .eml, a bare body) is kept; so is everything when the
    config names no inbox."""
    kept = [r for r in records if not acct or not r.get("account") or r["account"] == acct]
    return kept, len(records) - len(kept)


def default_window(today: dt.date) -> tuple[str, str]:
    import linkedin_window as LW
    w = LW.compute_window(today)
    return f"{w['window']}d", w["note"]


def harvest(records: list[dict], grader: Grader, today: dt.date, run_meta: dict,
            listed_before: tuple[set, set] = (frozenset(), frozenset())) -> dict:
    job_records = [r for r in records if r["sender"] in JOB_SENDERS]
    # Threads are counted per thread id (that is what the search returns), but
    # bodies are kept per MESSAGE: LinkedIn re-sends a saved search into the same
    # thread hours later with a different card set (live 2026-09-02: thread
    # 1a060c5c... carried "support operations manager in Atlanta" and then "head of
    # support in Atlanta"), so keeping one body per thread drops real cards.
    threads = {}
    for r in job_records:
        key = r["thread_id"] or r["source"]
        cur = threads.get(key)
        if cur is None or (r["body"] and not cur["body"]):
            threads[key] = r
    by_msg: dict[str, dict] = {}
    for r in job_records:
        if not r["body"].strip():
            continue
        key = r["id"] or (r["thread_id"] + ":" + r["source"])
        by_msg.setdefault(key, r)
    bodies = list(by_msg.values())
    threads_with_body = {(r["thread_id"] or r["source"]) for r in bodies}

    # Message-level coverage (added 2026-09-17, replacing thread-level SHORTFALL).
    # A THREAD can hold several stacked alert messages -- LinkedIn sends several
    # alerts at the same timestamp and Gmail threads them, and on 2026-09-16 one
    # real thread held 4 separate alert messages, each a different saved search
    # with different job cards. Thread-level coverage (`bodies_read` vs
    # `job_alert_threads_seen` below) only asks "did this thread get ANY body,"
    # so fetching just the first stacked message satisfied it while the other 3
    # alerts' cards silently never got graded: that run logged 38/38 threads read
    # while 6 alert messages had no body, and it was caught only by a hand check
    # of message ids. `seen_msgs` dedupes by the SAME key as `by_msg` (real
    # message id when the source carries one, else thread+source), but keeps
    # every job-alert message the input mentioned, body or not -- a
    # `search_messages`/`search_threads` LISTING record (sender+subject only,
    # body "") counts as "seen" here even though it can never satisfy `by_msg`.
    seen_msgs: dict[str, dict] = {}
    for r in job_records:
        key = r["id"] or (r["thread_id"] + ":" + r["source"])
        cur = seen_msgs.get(key)
        if cur is None or (r["body"] and not cur["body"]):
            seen_msgs[key] = r
    missing_body_message_ids = sorted(
        (r["id"] or key) for key, r in seen_msgs.items() if not r["body"].strip())
    job_alert_messages_seen = len(seen_msgs)
    job_alert_messages_with_body = job_alert_messages_seen - len(missing_body_message_ids)
    # Per-source counts (added 2026-09-29): which transcript, helper log, or file each
    # graded body came from. The 2026-09-29 failure graded 25 bodies carried over from
    # the previous day's session and zero from the helper that fetched today's 35, and
    # the totals alone looked plausible. A source missing here is visible; an absence
    # inside a total is not.
    bodies_by_source: dict[str, int] = {}
    for r in bodies:
        bodies_by_source[r["source"]] = bodies_by_source.get(r["source"], 0) + 1
    # Counted BEFORE the cross-source dedupe above: a message the previous day's
    # session also fetched is credited to that session in `bodies_by_source`, so the
    # helper's share there undercounts what it actually delivered. The
    # --expect-messages check compares against this, never the grand total, which the
    # previous day's overlap alone can satisfy. Kept PER HELPER LOG: other sessions'
    # helpers can fetch LinkedIn mail inside the same window (verified 2026-09-29,
    # two helpers in another session added 18), so a sum across logs overcounts.
    helper_ids_by_log: dict[str, set] = {}
    for r in job_records:
        if "/agent-" in r["source"] and r["body"].strip():
            helper_ids_by_log.setdefault(r["source"], set()).add(r["id"] or r["thread_id"])
    helper_messages_by_log = {k: len(v) for k, v in sorted(helper_ids_by_log.items())}

    cards_by_id: dict[str, dict] = {}
    order: list[str] = []
    for r in sorted(bodies, key=lambda x: x["date"], reverse=True):
        search = alert_search(r["body"])
        for c in parse_cards(r["body"]):
            if c["job_id"] in cards_by_id:
                continue                   # LinkedIn re-sends the same card hours apart
            c["alert_subject"] = r["subject"]
            c["alert_date"] = r["date"][:10]
            c["alert_search"] = search
            cards_by_id[c["job_id"]] = c
            order.append(c["job_id"])

    graded, dropped_aggregators, aggregator_flagged = [], [], []
    aggregator_cards_seen = 0
    for jid in order:
        c = cards_by_id[jid]
        if grader.is_aggregator(c["company"]):
            aggregator_cards_seen += 1
            if c["company"] not in dropped_aggregators:
                dropped_aggregators.append(c["company"])
            # The aggregator is dropped as a COMPANY (never queued, never enrolled),
            # but a strong title in a qualifying location is still a real role at
            # some employer (added 2026-10-05). TalentHop's "AI Operations Manager
            # (Remote)" alerted six times in four days and appeared nowhere, because
            # dropping the reposter's name discarded the role with it. These cards
            # stay out of `cards` and the company roll-up; they go in
            # `aggregator_cards`, which linkedin_followup.py reads so the JD is
            # fetched and the employer found. They are in the `.txt` record but not
            # the digest's check-by-hand block (2026-10-10): with the employer
            # unknown there is nothing for him to open.
            g = grader.grade(c)
            if g["manual_review"]:
                g.update(aggregator=True, company_status=["aggregator repost, employer unknown"],
                         company_known=True, blind_spot=False)
                aggregator_flagged.append(g)
            continue
        graded.append(grader.grade(c))
    # One line per distinct title: aggregators re-send the same role under new job ids.
    seen_titles: set[tuple[str, str]] = set()
    aggregator_cards = []
    for g in sorted(aggregator_flagged, key=sort_key):
        k = (grader.norm(g["company"]), grader.norm(g["title"]))
        if k not in seen_titles:
            seen_titles.add(k)
            aggregator_cards.append(g)

    # Company roll-up: one entry per normalized name, best card first.
    companies: dict[str, dict] = {}
    for g in graded:
        key = grader.norm(g["company"])
        entry = companies.setdefault(key, {"name": g["company"], "cards": [],
                                           "status": g["company_status"]})
        entry["cards"].append(g)
    for entry in companies.values():
        entry["cards"].sort(key=sort_key)

    unknown = [e for e in companies.values() if not e["status"]]
    flagged = [e for e in unknown if any(c["manual_review"] for c in e["cards"])]
    rest = [e for e in unknown if e not in flagged]
    ordered_unknown = flagged + rest
    queued, deferred = ordered_unknown[:MAX_NEW_PER_RUN], ordered_unknown[MAX_NEW_PER_RUN:]

    resurf, resurf_recent, resurf_ambiguous = resurface_picks(companies, grader, today)
    resurf_queued, resurf_deferred = (resurf[:MAX_RESURFACED_PER_RUN],
                                      resurf[MAX_RESURFACED_PER_RUN:])

    pending_entries = []
    for e in queued:
        best = e["cards"][0]
        entry = {
            "name": e["name"], "ats": None, "slug": None,
            "source": SOURCE_LABEL, "first_seen": today.isoformat(),
            "why": (f"LinkedIn alert {best['alert_date'] or today.isoformat()}: "
                    f"{best['title']} [{best['location']}] "
                    f"(graded {best['title_tier']} / {best['location_verdict']}; "
                    f"linkedin job {best['job_id']})"),
            "needs_ats_resolution": True,
            # Structured card fields (added 2026-09-10) so harvest_ats.py can check
            # that the board it resolves actually carries this role; see
            # harvest_ats.board_has_title for the name-collision case this catches.
            "card_title": best["title"],
            "card_job_id": best["job_id"],
            "card_url": best.get("url"),
        }
        if best["manual_review"]:
            entry["manual_review"] = True
            entry["manual_review_why"] = review_why(best)
        pending_entries.append(entry)
    for e, best, rec in resurf_queued:
        pending_entries.append(resurface_entry(e, best, rec, today))

    graded_sorted = sorted(graded, key=sort_key)
    blind_spot = [g for g in graded_sorted if g["blind_spot"] and
                  (g["tier_name"] in STRONG_TIERS or g["loose_tier"])]
    check = check_block(graded_sorted, aggregator_cards_seen, listed_before, grader.norm)

    jobalerts_seen = sum(1 for r in threads.values() if r["sender"] == JOB_SENDERS[0])
    jobs_noreply_seen = sum(1 for r in threads.values() if r["sender"] == JOB_SENDERS[1])
    counters = {
        "query": run_meta.get("query"),
        "window_used": run_meta.get("window_used"),
        "input_mode": run_meta.get("input_mode"),
        "threads_returned": len({(r["thread_id"] or r["source"]) for r in records}),
        "job_alert_threads_seen": len(threads),
        "jobalerts_threads_seen": jobalerts_seen,
        "jobs_noreply_threads_seen": jobs_noreply_seen,
        "bodies_read": len(threads_with_body),
        "messages_read": len(bodies),
        # Message-level coverage (2026-09-17): the thread-level pair above reads
        # "read" the moment ONE message in a thread has a body, which is exactly
        # the gap a stacked thread exploits. These are the audit going forward;
        # see the `seen_msgs` comment above for the 2026-09-16 incident.
        "job_alert_messages_seen": job_alert_messages_seen,
        "job_alert_messages_with_body": job_alert_messages_with_body,
        "missing_body_message_ids": missing_body_message_ids,
        "bodies_by_source": dict(sorted(bodies_by_source.items())),
        "helper_messages_by_log": helper_messages_by_log,
        "digest_bodies_opened": sum(1 for r in bodies if r["sender"] == JOB_SENDERS[1]),
        "non_job_threads_skipped": len({(r["thread_id"] or r["source"]) for r in records
                                        if r["sender"] not in JOB_SENDERS}),
        "cards_parsed": len(order),
        "aggregators_dropped": dropped_aggregators,
        "aggregator_roles_flagged": [f"{c['company']} - {c['title']} [{c['location']}]"
                                     for c in aggregator_cards],
        "companies_extracted": len(companies),
        "unknown_after_dedupe": len(unknown),
        "newly_queued": len(queued),
        "cap_deferred": len(deferred),
        "cap_deferred_names": [e["name"] for e in deferred],
        # Rejected companies a strong card named again (2026-11-29).
        "rechecks_queued": [_resurf_label(rec) for _, _, rec in resurf_queued],
        "rechecks_cap_deferred": [_resurf_label(rec) for _, _, rec in resurf_deferred],
        "rechecks_too_recent": resurf_recent,
        "rechecks_ambiguous_name": resurf_ambiguous,
        "manual_review_flagged": [f"{c['company']} - {c['title']} [{c['location']}]"
                                  for c in graded_sorted if c["manual_review"]],
        "blind_spot_qualifying": [f"{c['company']} - {c['title']} [{c['location']}]"
                                  for c in blind_spot],
        "check_by_hand": check["counts"],
    }
    return {
        "run_date": today.isoformat(),
        "counters": counters,
        "cards": graded_sorted,
        "aggregator_cards": aggregator_cards,
        "unknown_companies": [e["name"] for e in ordered_unknown],
        "pending_entries": pending_entries,
        # The full graded list: the `.txt` record, not the digest.
        "digest_lines": [digest_line(c) for c in graded_sorted + aggregator_cards],
        # The digest block. Every line here is review-flagged, so the tag is left off.
        "check_summary": check["summary"],
        "check_lines": [digest_line(c, review_tag=False) for c in check["shown"]],
        "check_html_lines": [digest_html_line(c, review_tag=False) for c in check["shown"]],
    }


def review_why(card: dict) -> str:
    """The manual_review_why line for a card, in the shape Step 1d's digest reads."""
    tier = (card["title_tier"] if card["title_tier"] != "none"
            else "loose:" + str(card["loose_tier"]))
    return (f"{card['title']} [{card['location']}] -- {tier} title, "
            f"{LOCATION_DISPLAY.get(card['location_verdict'], card['location_verdict'])}; "
            f"LinkedIn job {card['job_id']}")


def _days_since(iso, today: dt.date):
    try:
        return (today - dt.date.fromisoformat(str(iso)[:10])).days
    except ValueError:
        return None


def _resurf_label(rec: dict) -> str:
    return f"{rec.get('name')} ({rejections.kind(rec)}, rejected {rec.get('rejected_date')})"


def resurface_picks(companies: dict, grader, today: dt.date):
    """Rejected companies a strong card names again, best re-check first.

    Added 2026-11-29. Every rejection harvest_ats.py writes short of a verdict on
    the company carries recheck_if_resurfaced=true, and nothing acted on it: this
    script queued only companies with no status at all, so a rejected company
    that came back on an alert with a strong role was never looked at again, and
    the weekly page filed the role as "no ATS board". A dry run of one week's 30
    such roles found four live boards with fit titles among them.

    A company qualifies when its only status is "rejected" (a watchlist,
    manual-block, pending, or enrolled hit means something else already covers
    it), one of its cards carries manual_review, and its live rejection (the
    newest one not superseded by an enrollment) asks for a re-check and is at
    least RESURFACE_MIN_DAYS old. When the card's name matches rejections under
    more than one name, the one whose name normalizes to the card's wins; with
    none, the company is skipped and listed rather than guessed at.

    Returns (picks, too_recent, ambiguous): picks as (company entry, best card,
    rejection) ordered by rejections.RECHECK_ORDER, then card strength, then the
    oldest rejection first. The caller applies MAX_RESURFACED_PER_RUN.
    """
    picks, too_recent, ambiguous = [], [], []
    for e in companies.values():
        if set(e["status"]) != {"rejected"}:
            continue
        best = next((c for c in e["cards"] if c.get("manual_review")), None)
        if best is None:
            continue
        recs = [x for where, x in grader.lookup(e["name"], grader.wl, grader.enrollment)
                if where == "rejected"]
        if len({str(r.get("name", "")).lower() for r in recs}) > 1:
            recs = [r for r in recs if grader.norm(r.get("name")) == grader.norm(e["name"])]
            if not recs:
                ambiguous.append(e["name"])
                continue
        rec = rejections.live(recs)
        if not rec or not rec.get("recheck_if_resurfaced"):
            continue
        age = _days_since(rec.get("rejected_date"), today)
        if age is not None and age < RESURFACE_MIN_DAYS:
            too_recent.append(_resurf_label(rec))
            continue
        picks.append((e, best, rec))
    picks.sort(key=lambda t: (rejections.recheck_rank(t[2]), sort_key(t[1]),
                              str(t[2].get("rejected_date") or "")))
    return picks, too_recent, ambiguous


def resurface_entry(company: dict, card: dict, rec: dict, today: dt.date) -> dict:
    """The pending entry that asks harvest_ats.py --from-pending for a re-check.

    It carries the REJECTION's name, not the card's, so the re-probe's record
    replaces the old one (with_provenance() supersedes on the exact name), and
    the rejection's own source and first_seen, so the company's discovery stays
    credited to the channel that found it. `resurfaced` is what lets the entry
    past harvest_ats.py's already-known skip.
    """
    k = rejections.kind(rec)
    return {
        "name": rec["name"], "ats": None, "slug": None,
        "source": rec.get("source") or SOURCE_LABEL,
        "first_seen": rec.get("first_seen") or today.isoformat(),
        "why": (f"LinkedIn alert {card.get('alert_date') or today.isoformat()}: "
                f"{card['title']} [{card['location']}] "
                f"(graded {card['title_tier']} / {card['location_verdict']}; "
                f"linkedin job {card['job_id']}); re-check of the "
                f"{rec.get('rejected_date')} {k} rejection"),
        "needs_ats_resolution": True,
        "resurfaced": {"date": today.isoformat(), "kind": k,
                       "rejected_date": rec.get("rejected_date"),
                       "card_company": company["name"]},
        "card_title": card["title"],
        "card_job_id": card["job_id"],
        "card_url": card.get("url"),
        "manual_review": True,
        "manual_review_why": review_why(card),
    }


def write_pending(entries: list[dict]) -> int:
    with open(QUEUE, encoding="utf-8") as f:
        q = json.load(f)
    have = {str(e.get("name", "")).lower() for e in q.get("pending", [])}
    added = 0
    for e in entries:
        if e["name"].lower() in have:
            continue
        q.setdefault("pending", []).append(e)
        have.add(e["name"].lower())
        added += 1
    tmp = QUEUE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(q, f, indent=2)
        f.write("\n")
    os.replace(tmp, QUEUE)
    return added


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--input-dir", help="directory of saved message records / .eml / bodies")
    src.add_argument("--from-transcripts", action="store_true",
                     help="read get_message records the session already fetched from the "
                          "project's Claude Code transcripts (the daily-run path)")
    src.add_argument("--gmail", action="store_true", help="fetch via Gmail API (unverified)")
    ap.add_argument("--transcript-dir", help="override the derived ~/.claude/projects/<slug>")
    ap.add_argument("--newer-than", help="Gmail window like 3d; default from linkedin_window.py")
    ap.add_argument("--apply", action="store_true", help="append UNKNOWN companies to pending")
    ap.add_argument("--date", help="run date (YYYY-MM-DD) for output names; default today")
    ap.add_argument("--out-dir", default=JOBS_DIR)
    ap.add_argument("--quiet", action="store_true", help="skip the card block on stdout")
    ap.add_argument("--expect-messages", type=int,
                    help="job-alert messages the fetch helper reported fetching; fewer "
                         "graded bodies than this prints a SHORTFALL")
    args = ap.parse_args()

    today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    window, window_note = (args.newer_than, "from --newer-than") if args.newer_than \
        else default_window(today)
    window = window if window.endswith("d") else window + "d"
    mail_cfg = job_mail.load_config()
    mail_source = job_mail.source(mail_cfg)
    query_placeholder = job_mail.queries(job_mail.load_terms(), int(window[:-1]))[
        "linkedin_alerts"][mail_source]

    with open(WATCHLIST, encoding="utf-8") as f:
        wl = json.load(f)
    with open(QUEUE, encoding="utf-8") as f:
        enrollment = json.load(f)
    grader = Grader(wl, enrollment)
    if not grader.aggregators:
        print("WARNING: _poller_config.linkedin_aggregator_blocklist is empty; nothing "
              "will be dropped as an aggregator", file=sys.stderr)

    stale: list[dict] = []
    if args.gmail:
        alias = resolve_alias()
        if not alias:
            print("CONFIRM_ALIAS missing from pipeline/local_config.json", file=sys.stderr)
            return 2
        try:
            records = fetch_gmail(query_placeholder.replace("{{CONFIRM_ALIAS}}", alias))
        except GmailUnavailable as e:
            print(f"GMAIL PATH UNAVAILABLE: {e}", file=sys.stderr)
            return 3
        input_mode = "gmail-api"
    elif args.from_transcripts:
        tdir = args.transcript_dir or default_transcript_dir()
        since = today - dt.timedelta(days=int(window[:-1]))
        records = load_transcripts(tdir, since, stale)
        input_mode = f"transcripts:{os.path.basename(tdir)} since {since.isoformat()}"
        if not records:
            print(f"no LinkedIn job-sender records dated >= {since} found under {tdir}. "
                  f"Either get_message was not called this run, or the transcript dir "
                  f"is elsewhere (--transcript-dir). Fall back to the manual rule and "
                  f"say so in the run record.", file=sys.stderr)
    else:
        if not os.path.isdir(args.input_dir):
            print(f"not a directory: {args.input_dir}", file=sys.stderr)
            return 2
        records = load_input_dir(args.input_dir)
        input_mode = f"input-dir:{os.path.basename(os.path.normpath(args.input_dir))}"

    acct = job_mail.source_account(mail_cfg)
    records, other_inbox = drop_other_inbox(records, acct)
    stale[:] = drop_other_inbox(stale, acct)[0]

    result = harvest(records, grader, today,
                     {"query": query_placeholder, "window_used": f"{window} ({window_note})",
                      "input_mode": input_mode},
                     load_listed_before(args.out_dir, today, grader.norm))
    c = result["counters"]
    c["mail_source"] = mail_source
    c["other_inbox_records_dropped"] = other_inbox
    # Old messages an undated listing named (2026-11-03): never graded or counted as
    # missing, but a helper that fetched one still delivered it, so the
    # --expect-messages check below credits its log.
    c["stale_ids_skipped"] = sorted({r["id"] for r in stale})
    stale_by_log: dict[str, set] = {}
    for r in stale:
        if "/agent-" in r["source"] and r["body"].strip():
            stale_by_log.setdefault(r["source"], set()).add(r["id"])
    c["helper_stale_by_log"] = {k: len(v) for k, v in sorted(stale_by_log.items())}

    os.makedirs(args.out_dir, exist_ok=True)
    json_path = os.path.join(args.out_dir, f"linkedin_cards_{today.isoformat()}.json")
    txt_path = os.path.join(args.out_dir, f"linkedin_cards_{today.isoformat()}.txt")
    block = "\n".join(result["digest_lines"]) or "(no cards parsed)"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("LinkedIn alert cards, graded\n" + block + "\n")
    # The digest block (2026-10-10): the short check-by-hand list, job ids as tappable
    # LinkedIn links, under one sentence counting what was left out. The .txt above
    # stays the full graded list, for grep and for the weekly report.
    html_path = os.path.join(args.out_dir, f"linkedin_cards_{today.isoformat()}.html")
    check_text = result["check_summary"] if c["cards_parsed"] else "(no cards parsed)"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(f'<p style="font-size:13px">{html.escape(check_text)}</p>\n')
        if result["check_html_lines"]:
            f.write('<pre style="white-space:pre-wrap;font-size:12px">\n'
                    + "\n".join(result["check_html_lines"]) + "\n</pre>\n")

    print(f"window {c['window_used']} | input {c['input_mode']}")
    print(f"threads_returned={c['threads_returned']} job_alert_threads_seen="
          f"{c['job_alert_threads_seen']} (jobalerts {c['jobalerts_threads_seen']}, "
          f"jobs-noreply {c['jobs_noreply_threads_seen']}) bodies_read={c['bodies_read']} "
          f"non_job_skipped={c['non_job_threads_skipped']}")
    print(f"cards_parsed={c['cards_parsed']} companies_extracted={c['companies_extracted']} "
          f"unknown_after_dedupe={c['unknown_after_dedupe']} newly_queued={c['newly_queued']} "
          f"cap_deferred={c['cap_deferred']} aggregators_dropped={len(c['aggregators_dropped'])}")
    # Message-level, not thread-level (2026-09-17): a thread with several stacked
    # alert messages reads "bodies_read == job_alert_threads_seen" the moment ONE
    # of its messages has a body, which is exactly how 6 missing alert messages
    # went unreported on 2026-09-16 (38/38 threads read, by the thread-level count
    # this check used to gate on). Report the missing message ids so a re-run can
    # fetch exactly those.
    missing_n = c["job_alert_messages_seen"] - c["job_alert_messages_with_body"]
    if missing_n:
        ids = ", ".join(c["missing_body_message_ids"]) or "(no message id available)"
        print(f"SHORTFALL: {missing_n} job-alert message(s) had no body in the input "
              f"(across {c['job_alert_threads_seen']} thread(s) seen, {c['bodies_read']} "
              f"thread(s) with at least one body); missing message ids: {ids}. Fetch these "
              f"specifically and re-run.")
    src_counts = c["bodies_by_source"]
    print("bodies by source: " + (", ".join(f"{k} {v}" for k, v in src_counts.items())
                                  or "none"))
    if c["stale_ids_skipped"]:
        print(f"skipped as old: {len(c['stale_ids_skipped'])} message(s) an undated listing "
              f"named are dated before the window; not graded, not missing "
              f"(helper logs credited: {c['helper_stale_by_log'] or 'none'})")
    # The check above can only see messages the INPUT mentions. When the helper's
    # records never reach the script at all, nothing is "missing" from its point of
    # view (2026-09-29). Comparing against the helper's own count closes that.
    if args.expect_messages is not None:
        by_log = c["helper_messages_by_log"]
        # Summed per SESSION, not per log (changed 2026-10-05): the fetch is now
        # split across several helpers in one session (one helper ran out of
        # context three runs in a row), so the expectation is the batches' total.
        # Still never summed ACROSS sessions, for the overlap reason given above.
        by_session: dict[str, int] = {}
        for src, n in list(by_log.items()) + list(c["helper_stale_by_log"].items()):
            sess = src.split("/agent-")[0]
            by_session[sess] = by_session.get(sess, 0) + n
        got = max(by_session.values(), default=0)
        if got < args.expect_messages:
            print(f"SHORTFALL: the fetch helpers reported {args.expect_messages} message(s) "
                  f"but no session's helper logs yielded that many bodies (best: {got}; "
                  f"per log: {by_log or 'none'}). Their records are not reaching this script.")
        else:
            print(f"helper check: one session's helper logs yielded {got} message(s), "
                  f"{args.expect_messages} expected (per log: {by_log})")
    if not args.quiet:
        print("\nLinkedIn cards to check by hand")
        print(check_text)
        for line in result["check_lines"]:
            print(line)
        print(f"(every card as graded: {txt_path})")
    print("\nUNKNOWN companies (queue order):",
          ", ".join(result["unknown_companies"]) or "none")
    print("RE-CHECKS (rejected companies a strong card named again):",
          "; ".join(c["rechecks_queued"]) or "none")
    if c["rechecks_cap_deferred"]:
        print(f"  over the {MAX_RESURFACED_PER_RUN}-a-run cap, left for a later alert:",
              "; ".join(c["rechecks_cap_deferred"]))
    if c["rechecks_too_recent"]:
        print(f"  rejected under {RESURFACE_MIN_DAYS} days ago, not re-checked yet:",
              "; ".join(c["rechecks_too_recent"]))
    if c["rechecks_ambiguous_name"]:
        print("  card name matches more than one rejected company, not re-checked:",
              "; ".join(c["rechecks_ambiguous_name"]))
    if c["aggregators_dropped"]:
        print("aggregators dropped:", ", ".join(c["aggregators_dropped"]))
    if c["aggregator_roles_flagged"]:
        print("aggregator roles worth a look (employer unknown):",
              "; ".join(c["aggregator_roles_flagged"]))
    if c["manual_review_flagged"]:
        print("manual_review:", "; ".join(c["manual_review_flagged"]))
    if c["blind_spot_qualifying"]:
        print("blind-spot qualifying (Step 1d-2 3b):", "; ".join(c["blind_spot_qualifying"]))
    print(f"\nwrote {json_path}\nwrote {txt_path}\nwrote {html_path}")

    if not args.apply:
        print("dry run; re-run with --apply to append the UNKNOWN companies and the "
              "re-checks to pending")
        return 0
    added = write_pending(result["pending_entries"])
    print(f"appended {added} to enrollment_candidates.json -> pending")
    rc = subprocess.run([sys.executable, VALIDATE, "--quiet"]).returncode
    if rc != 0:
        print(f"validate_config.py exited {rc}; inspect enrollment_candidates.json",
              file=sys.stderr)
        return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
