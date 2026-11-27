#!/usr/bin/env python3
"""Feed reader for named employers with an open job feed but no poller adapter.

Added 2026-11-26 (D64). These companies sat on the blind-spot rotation
(`_blind_spot_companies`), where a nightly WebSearch dork read three of them a
run and mostly came back with mirror boards or landing pages. A direct read of
every manual-check board that day found about ten live fit roles the rotation
had never reported. Seven of those boards answer a plain HTTP request with JSON,
so they need neither a browser nor a full poller adapter:

    kind       companies             what answers
    amazon     Amazon / AWS          amazon.jobs/en/search.json
    atlassian  Atlassian             atlassian.com/endpoint/careers/listings
    eightfold  Netflix               <host>/api/apply/v2/jobs (10 a page)
    jibe       Docusign, InComm      <host>/api/jobs
    oracle_ce  Honeywell             Oracle Recruiting Cloud recruitingCEJobRequisitions
    bamboohr   Alston Construction   <sub>.bamboohr.com/careers/list

The list lives in `watchlist_companies.json -> _feed_companies`, one `feed` object
per company. This is visibility, the same treatment as the blind-spot rotation it
replaces for these seven: no scoring, no dedupe against seen_jobs.json, no tailoring.
Step 1c-2 of daily_task_prompt.md reads the output and assesses the `new` hits on
the normal rubric.

Filtering reuses the poller's own rules so there's one source of truth: the same
TitleMatcher tiers and exclusions, and `location_relevant` for US-ness. On top of
that a hit must be in the Atlanta area or remote, because these are big employers
whose US boards are mostly on-site roles elsewhere.

A company whose feed fails gets an `error` line in the output and the run moves
on; nothing here raises into the nightly run.

Usage:
    .venv/bin/python pipeline/read_feeds.py [--date YYYY-MM-DD] [--only NAME] [--dry-run]

Output:
    pipeline/jobs/feed_hits_YYYY-MM-DD.json
    pipeline/jobs/feed_seen.json   (url -> first date seen; --dry-run leaves it alone)
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from urllib.parse import quote

import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import poll_ats  # noqa: E402

WATCHLIST_PATH = os.path.join(SCRIPT_DIR, "watchlist_companies.json")
JOBS_DIR = os.path.join(SCRIPT_DIR, "jobs")
SEEN_PATH = os.path.join(JOBS_DIR, "feed_seen.json")

TIMEOUT = 30
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
# Docusign's and InComm's Jibe boards answer a bare client, but Amazon and Atlassian
# have been seen to vary by User-Agent; one browser-like UA for all keeps it simple.
HEADERS = {"User-Agent": UA, "Accept": "application/json"}

# Atlanta-area places and Georgia. Word-bounded "GA" so "Gaithersburg" and "Las Vegas"
# don't count. Place names shared with other states (Decatur, Duluth, Marietta, Smyrna)
# are left out; "Decatur, GA" still matches on the GA. These count on their own,
# because poll_ats.location_relevant doesn't know "Norcross, GA" (no country, no
# Atlanta) and would drop it.
GEORGIA_RE = re.compile(
    r"atlanta|alpharetta|norcross|suwanee|conyers|kennesaw|sandy springs|peachtree|"
    r"georgia|\bga\b", re.I)
REMOTE_RE = re.compile(r"remote|virtual|anywhere", re.I)
# A segment that is the whole country and nothing else ("United States" on Docusign's
# "United States; Illinois, United States") is a US-wide posting. "Chicago, Illinois,
# United States" is not, which is why this is a whole-segment test and not a regex.
COUNTRY_ONLY = {"united states", "united states of america", "usa", "us"}


def is_local(location):
    """Georgia, or remote / US-wide (whose US-ness classify checks separately)."""
    if GEORGIA_RE.search(location) or REMOTE_RE.search(location):
        return True
    return any(seg.strip().lower() in COUNTRY_ONLY for seg in re.split(r"[;|]", location))

EIGHTFOLD_PAGE = 10        # the API ignores a larger num
EIGHTFOLD_MAX_START = 200  # 20 pages a query; Netflix's "operations" query is 172 deep
JIBE_LIMIT = 100
JIBE_MAX_PAGES = 5
ORACLE_LIMIT = 50          # newest 50 a keyword, sorted by posting date


PAUSE = 0.5         # seconds between paged requests to one host
RETRY_AFTER = 8     # one retry after a 429; Netflix's Eightfold API rate-limits paging


def _get(url, **kw):
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
    if resp.status_code == 429:
        time.sleep(RETRY_AFTER)
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
    resp.raise_for_status()
    return resp.json()


def _job(title, location, url, posted=""):
    return {"title": (title or "").strip(), "location": (location or "").strip(),
            "url": url or "", "posted": posted or ""}


# ── Parsers (pure, unit-tested against captured payloads) ─────────────────────

def parse_amazon(data):
    return [_job(j.get("title"), j.get("normalized_location") or j.get("location"),
                 "https://www.amazon.jobs" + (j.get("job_path") or ""), j.get("posted_date"))
            for j in (data or {}).get("jobs", [])]


def parse_atlassian(data):
    out = []
    for j in data if isinstance(data, list) else (data or {}).get("postings", []):
        portal = j.get("portalJobPost") or {}
        out.append(_job(j.get("title"), "; ".join(j.get("locations") or []),
                        portal.get("portalUrl", ""), (portal.get("updatedDate") or "")[:10]))
    return out


def parse_eightfold(data):
    out = []
    for p in (data or {}).get("positions", []):
        ts = p.get("t_update") or p.get("t_create")
        posted = datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else ""
        locs = p.get("locations") or [p.get("location") or ""]
        out.append(_job(p.get("name"), "; ".join(locs), p.get("canonicalPositionUrl"), posted))
    return out


def parse_jibe(data, host):
    out = []
    for j in (data or {}).get("jobs", []):
        x = j.get("data", j)
        loc = x.get("full_location") or x.get("location_name") or ""
        if (x.get("location_type") or "").upper() == "REMOTE" and "remote" not in loc.lower():
            loc = f"Remote {loc}".strip()
        slug = x.get("slug") or x.get("req_id") or ""
        out.append(_job(x.get("title"), loc, f"https://{host}/jobs/{slug}",
                        (x.get("posted_date") or "")[:10]))
    return out


def parse_oracle_ce(data, job_url):
    items = (data or {}).get("items") or []
    reqs = items[0].get("requisitionList", []) if items else []
    out = []
    for r in reqs:
        locs = [r.get("PrimaryLocation") or ""]
        locs += [s.get("Name", "") for s in r.get("secondaryLocations") or []]
        out.append(_job(r.get("Title"), "; ".join(l for l in locs if l),
                        job_url.format(id=r.get("Id", "")), r.get("PostedDate") or ""))
    return out


def parse_bamboohr(data, sub):
    out = []
    for j in (data or {}).get("result", []):
        loc = j.get("location") or {}
        text = ", ".join(x for x in (loc.get("city"), loc.get("state")) if x)
        if j.get("isRemote") or str(j.get("locationType")) == "1":
            text = f"Remote {text}".strip()
        out.append(_job(j.get("jobOpeningName"), text,
                        f"https://{sub}.bamboohr.com/careers/{j.get('id', '')}"))
    return out


# ── Fetchers ──────────────────────────────────────────────────────────────────

def fetch(feed):
    kind = feed["kind"]
    jobs = []
    if kind == "amazon":
        loc = quote(feed.get("location", "Atlanta, GA, United States"))
        for q in feed["queries"]:
            jobs += parse_amazon(_get(
                f"https://www.amazon.jobs/en/search.json?base_query={quote(q)}"
                f"&loc_query={loc}&radius=24km&result_limit=100&sort=recent"))
    elif kind == "atlassian":
        jobs = parse_atlassian(_get(feed["url"]))
    elif kind == "eightfold":
        for q in feed["queries"]:
            start = 0
            while start < EIGHTFOLD_MAX_START:
                data = _get(f"https://{feed['host']}/api/apply/v2/jobs?domain={feed['domain']}"
                            f"&query={quote(q)}&start={start}&num={EIGHTFOLD_PAGE}"
                            f"&sort_by=timestamp")
                page = parse_eightfold(data)
                jobs += page
                start += EIGHTFOLD_PAGE
                if not page or start >= (data.get("count") or 0):
                    break
                time.sleep(PAUSE)
    elif kind == "jibe":
        for q in feed.get("queries") or [""]:
            for page in range(1, JIBE_MAX_PAGES + 1):
                data = _get(f"https://{feed['host']}/api/jobs?keywords={quote(q)}"
                            f"&limit={JIBE_LIMIT}&page={page}")
                batch = parse_jibe(data, feed["host"])
                jobs += batch
                if len(batch) < JIBE_LIMIT:
                    break
                time.sleep(PAUSE)
    elif kind == "oracle_ce":
        for q in feed["queries"]:
            finder = (f"findReqs;siteNumber={feed['site']},keyword=%22{quote(q)}%22,"
                      f"limit={ORACLE_LIMIT},sortBy=POSTING_DATES_DESC")
            jobs += parse_oracle_ce(_get(
                f"https://{feed['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
                f"?onlyData=true&expand=requisitionList.secondaryLocations&finder={finder}"),
                feed["job_url"])
    elif kind == "bamboohr":
        jobs = parse_bamboohr(_get(f"https://{feed['subdomain']}.bamboohr.com/careers/list"),
                              feed["subdomain"])
    else:
        raise ValueError(f"unknown feed kind '{kind}'")
    # Several queries return the same posting; keep the first copy of each URL.
    seen, out = set(), []
    for j in jobs:
        key = j["url"] or (j["title"], j["location"])
        if key not in seen:
            seen.add(key)
            out.append(j)
    return out


# ── Filtering ─────────────────────────────────────────────────────────────────

def classify(job, headcount_band="2000+"):
    """The poller's tier for a fitting title in Atlanta or remote US, else None.

    Mirrors poll_all's title gate in order: hard exclusion, then seniority exclusion
    unless the title is an exact tier-1 match, then exact match, borderline fragments,
    or the AI wildcard. Location must pass the poller's US check and LOCAL_RE.
    """
    title, loc = job["title"], job["location"]
    if not title or poll_ats.title_hard_excluded(title):
        return None
    exact = poll_ats.MATCHER.match_exact(title)
    if (poll_ats.title_excluded_for_company(title, headcount_band)
            and not (exact and poll_ats.MATCHER.is_tier1(title))):
        return None
    if exact:
        tier = exact[0]
    elif poll_ats.MATCHER.matches_ai_wildcard(title):
        tier = "ai_wildcard"
    elif poll_ats.MATCHER.fragment_count(title) >= poll_ats.MATCHER.min_fragments:
        tier = "borderline"
    else:
        return None
    if poll_ats.countries.is_non_us(loc) or not is_local(loc):
        return None
    if not GEORGIA_RE.search(loc) and not poll_ats.location_relevant(loc, title):
        return None  # remote or US-wide must still pass the poller's US check
    return tier


def last_run_date(run_date):
    """Newest jobs/run_YYYY-MM-DD.json dated before run_date, or None.

    A hit stays `new` until a run after its first sighting has written its run record,
    so a night that dies between this script and the assessment doesn't lose the hit:
    the next night still sees it as new.
    """
    prior = []
    try:
        names = os.listdir(JOBS_DIR)
    except OSError:
        return None
    for name in names:
        m = re.fullmatch(r"run_(\d{4}-\d{2}-\d{2})\.json", name)
        if m:
            try:
                d = date.fromisoformat(m.group(1))
            except ValueError:
                continue
            if d < run_date:
                prior.append(d)
    return max(prior).isoformat() if prior else None


def load_seen():
    try:
        with open(SEEN_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run(run_date, only=None, dry_run=False):
    with open(WATCHLIST_PATH) as f:
        watchlist = json.load(f)
    poll_ats._init_config(watchlist)
    seen = load_seen()
    today = run_date.isoformat()
    last_run = last_run_date(run_date)
    report = {"date": today, "last_run": last_run, "companies": []}
    for c in (watchlist.get("_feed_companies") or {}).get("companies", []):
        if only and only.lower() not in c["name"].lower():
            continue
        row = {"name": c["name"], "kind": c["feed"]["kind"], "scanned": 0, "hits": []}
        try:
            jobs = fetch(c["feed"])
            row["scanned"] = len(jobs)
            for j in jobs:
                tier = classify(j, c.get("headcount_band") or "2000+")
                if not tier:
                    continue
                first = seen.get(j["url"]) or today
                seen.setdefault(j["url"], today)
                new = last_run is None or first > last_run
                row["hits"].append(dict(j, tier=tier, first_seen=first, new=new))
            row["status"] = "ok"
        except Exception as e:  # noqa: BLE001 - one feed's failure is a line, not a crash
            row["status"] = f"error: {type(e).__name__}: {str(e)[:160]}"
        report["companies"].append(row)
    os.makedirs(JOBS_DIR, exist_ok=True)
    out_path = os.path.join(JOBS_DIR, f"feed_hits_{today}.json")
    with open(out_path, "w") as f:
        json.dump(report, f, indent=1)
    if not dry_run:
        tmp = SEEN_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(seen, f, indent=0, sort_keys=True)
        os.replace(tmp, SEEN_PATH)
    return out_path, report


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--only", help="run one company whose name contains this text")
    ap.add_argument("--dry-run", action="store_true", help="leave feed_seen.json alone")
    a = ap.parse_args()
    path, report = run(date.fromisoformat(a.date), a.only, a.dry_run)
    for c in report["companies"]:
        new = sum(1 for h in c["hits"] if h["new"])
        print(f"{c['name']}: {c['status']}, scanned {c['scanned']}, "
              f"{len(c['hits'])} hits ({new} new)")
        for h in c["hits"]:
            print(f"   {'NEW ' if h['new'] else '    '}{h['title']} | {h['location'][:60]} | {h['url']}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
