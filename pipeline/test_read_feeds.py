"""Offline checks for pipeline/read_feeds.py (D64).

Every parser is fed a payload in the shape its feed returned on 2026-11-26, trimmed
to the fields the parser reads. The filter runs against the real watchlist config,
so a tier change there shows up here. Nothing touches the network or the real
jobs/feed_seen.json.

Run: .venv/bin/python pipeline/test_read_feeds.py
"""
import json
import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import poll_ats    # noqa: E402
import read_feeds  # noqa: E402

fails = 0
total = 0


def check(ok, label, detail=""):
    global fails, total
    total += 1
    if not ok:
        fails += 1
    print(f"[{'ok ' if ok else 'FAIL'}] {label}" + (f"  -- {detail}" if detail else ""))


with open(read_feeds.WATCHLIST_PATH) as f:
    WATCH = json.load(f)
poll_ats._init_config(WATCH)

# ── parsers ──────────────────────────────────────────────────────────────────
amz = read_feeds.parse_amazon({"jobs": [{
    "title": "Technical Account Manager, AWS Enterprise Support",
    "normalized_location": "Atlanta, Georgia, USA", "posted_date": "November 25, 2026",
    "job_path": "/en/jobs/10613977/tam"}]})
check(amz[0]["url"] == "https://www.amazon.jobs/en/jobs/10613977/tam", "amazon: url from job_path")
check(amz[0]["location"] == "Atlanta, Georgia, USA", "amazon: normalized_location")

atl = read_feeds.parse_atlassian([{
    "title": "Manager, Strategic Customer Success",
    "locations": ["San Francisco - United States - San Francisco, California 94104", "Remote - Remote"],
    "portalJobPost": {"portalUrl": "https://careers-americas.icims.com/jobs/26313/x/job",
                      "updatedDate": "2026-11-20T10:00:00"}}])
check(atl[0]["location"].endswith("Remote - Remote"), "atlassian: locations joined")
check(atl[0]["posted"] == "2026-11-20", "atlassian: updatedDate trimmed to a date")

ef = read_feeds.parse_eightfold({"count": 1, "positions": [{
    "name": "Product Operations Lead: Core Discovery", "locations": ["Remote, United States"],
    "t_update": 1793145600, "canonicalPositionUrl": "https://explore.jobs.netflix.net/careers/job/1"}]})
check(ef[0]["posted"] == "2026-10-28", "eightfold: epoch to ISO date", ef[0]["posted"])

jb = read_feeds.parse_jibe({"jobs": [{"data": {
    "title": "Sr. Manager, Customer Success Account Management", "slug": "30648",
    "full_location": "United States; Illinois, United States", "location_type": "ANY",
    "posted_date": "2026-11-11T08:00:00+0000"}}]}, "careers.docusign.com")
check(jb[0]["url"] == "https://careers.docusign.com/jobs/30648", "jibe: job url from slug")
check(jb[0]["posted"] == "2026-11-11", "jibe: posted date trimmed")
jr = read_feeds.parse_jibe({"jobs": [{"data": {"title": "X", "slug": "1", "full_location": "Denver, CO",
                                              "location_type": "REMOTE"}}]}, "h")
check(jr[0]["location"].startswith("Remote"), "jibe: REMOTE location_type is stamped")

orc = read_feeds.parse_oracle_ce({"items": [{"requisitionList": [{
    "Title": "Commercial AI Excellence Manager, Building Automation", "Id": "162481",
    "PrimaryLocation": "Atlanta, GA, United States", "PostedDate": "2026-11-25",
    "secondaryLocations": [{"Name": "Remote, United States"}]}]}]},
    "https://careers.honeywell.com/en/sites/Honeywell/job/{id}")
check(orc[0]["url"].endswith("/job/162481"), "oracle_ce: job url from template")
check("Remote, United States" in orc[0]["location"], "oracle_ce: secondary locations kept")
check(read_feeds.parse_oracle_ce({"items": []}, "{id}") == [], "oracle_ce: empty items is no jobs")

bb = read_feeds.parse_bamboohr({"result": [{"id": "1275", "jobOpeningName": "Operations Manager",
                                            "location": {"city": "Atlanta", "state": "Georgia"},
                                            "isRemote": None, "locationType": "0"}]}, "alstonco")
check(bb[0]["url"] == "https://alstonco.bamboohr.com/careers/1275", "bamboohr: job url")
check(bb[0]["location"] == "Atlanta, Georgia", "bamboohr: city and state")

# ── filter ───────────────────────────────────────────────────────────────────
J = read_feeds._job
check(read_feeds.classify(J("Technical Support Manager", "Norcross, GA", "u")) is not None,
      "classify: tier-1 title in Norcross passes")
check(read_feeds.classify(J("Customer Support Manager", "Remote, United States", "u")) is not None,
      "classify: tier-1 title remote-US passes")
check(read_feeds.classify(J("Customer Support Manager", "Chicago, Illinois, United States", "u")) is None,
      "classify: on-site outside Atlanta is dropped")
check(read_feeds.classify(J("Customer Support Manager", "Remote - UK", "u")) is None,
      "classify: non-US remote is dropped by location_relevant")
check(read_feeds.classify(J("Customer Support Manager", "United States; Illinois, United States", "u"))
      is not None, "classify: a bare 'United States' segment counts as US-wide")
check(read_feeds.classify(J("Software Engineer II - Backend", "Atlanta, GA", "u")) is None,
      "classify: non-fit title is dropped")
check(read_feeds.classify(J("Warehouse Associate I", "Newnan, Georgia", "u")) is None,
      "classify: hourly title in Georgia is dropped")
check(not read_feeds.is_local("Las Vegas, NV") and not read_feeds.is_local("Gaithersburg, MD"),
      "is_local: 'GA' is word-bounded")
check(read_feeds.classify(J("Customer Support Manager", "Decatur, IL", "u")) is None,
      "classify: Decatur outside Georgia is dropped")
check(read_feeds.classify(J("Customer Support Manager", "Atlanta, GA (non-US: Canada)", "u")) is None,
      "classify: a stamped non-US country wins over a Georgia place name")

# ── run(): seen file and error isolation ─────────────────────────────────────
tmp = tempfile.mkdtemp()
orig = (read_feeds.JOBS_DIR, read_feeds.SEEN_PATH, read_feeds.WATCHLIST_PATH, read_feeds.fetch)
try:
    wl = dict(WATCH, _feed_companies={"companies": [
        {"name": "Good Co", "feed": {"kind": "fake"}},
        {"name": "Broken Co", "feed": {"kind": "boom"}}]})
    wl_path = os.path.join(tmp, "watch.json")
    with open(wl_path, "w") as f:
        json.dump(wl, f)
    read_feeds.JOBS_DIR = tmp
    read_feeds.SEEN_PATH = os.path.join(tmp, "feed_seen.json")
    read_feeds.WATCHLIST_PATH = wl_path

    def fake_fetch(feed):
        if feed["kind"] == "boom":
            raise RuntimeError("feed down")
        return [J("Customer Support Manager", "Atlanta, GA", "https://x/1"),
                J("Software Engineer", "Atlanta, GA", "https://x/2")]
    read_feeds.fetch = fake_fetch

    _, r1 = read_feeds.run(date(2026, 11, 26))
    good, bad = r1["companies"]
    check(good["status"] == "ok" and len(good["hits"]) == 1 and good["hits"][0]["new"],
          "run: first sight of a hit is new")
    check(bad["status"].startswith("error: RuntimeError"), "run: one broken feed is a line, not a crash",
          bad["status"])
    _, r2 = read_feeds.run(date(2026, 11, 27))
    h = r2["companies"][0]["hits"][0]
    check(h["new"] and h["first_seen"] == "2026-11-26",
          "run: a night with no run record (the run died) leaves the hit new")
    open(os.path.join(tmp, "run_2026-11-27.json"), "w").write("{}")
    _, r2b = read_feeds.run(date(2026, 11, 28))
    h = r2b["companies"][0]["hits"][0]
    check(not h["new"] and r2b["last_run"] == "2026-11-27",
          "run: once a later run recorded itself, the same url is not new")
    _, r3 = read_feeds.run(date(2026, 11, 29), only="good")
    check(len(r3["companies"]) == 1, "run: --only narrows to one company")
    before = open(read_feeds.SEEN_PATH).read()
    read_feeds.fetch = lambda feed: [J("Customer Support Manager", "Atlanta, GA", "https://x/new")]
    read_feeds.run(date(2026, 11, 30), only="good", dry_run=True)
    check(open(read_feeds.SEEN_PATH).read() == before, "run: --dry-run leaves feed_seen.json alone")
finally:
    read_feeds.JOBS_DIR, read_feeds.SEEN_PATH, read_feeds.WATCHLIST_PATH, read_feeds.fetch = orig

# ── config ───────────────────────────────────────────────────────────────────
feeds = (WATCH.get("_feed_companies") or {}).get("companies", [])
kinds = {"amazon", "atlassian", "eightfold", "jibe", "oracle_ce", "bamboohr"}
check(len(feeds) >= 1 and all(c.get("feed", {}).get("kind") in kinds for c in feeds),
      "config: every _feed_companies entry names a known kind", str([c["name"] for c in feeds]))
manual = {c["name"] for k in ("_blind_spot_companies", "_unpollable_backlog_companies")
          for c in WATCH[k]["companies"]}
check(not manual & {c["name"] for c in feeds}, "config: no company is both a feed and a manual check")

print()
print("=" * 78)
print(f"{total - fails}/{total} passed")
sys.exit(1 if fails else 0)
