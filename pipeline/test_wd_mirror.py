"""Checks for Workday boards read from the employer's own careers site (D72, 2026-12-07).

Covers the three page parsers on made-up payloads shaped like the real ones, paging and the
no-retry error path with a fake `get`, the walk leaving mirrored boards in the main pass, the
mirror date and location reaching the poller without a Workday detail read, and the JD read
from a role page's JSON-LD. No network; every host, title, and id here is invented.
"""
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ats_wd_mirror as m  # noqa: E402
import poll_ats  # noqa: E402

fails = checks = 0


def report(ok, what):
    global fails, checks
    checks += 1
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}")


class Resp:
    def __init__(self, text="", data=None, status_code=200, headers=None):
        self.text, self._data, self.status_code, self.headers = text, data, status_code, headers or {}

    def json(self):
        return self._data


# ── paradox ───────────────────────────────────────────────────────────────────

def paradox_page(jobs, total):
    state = {"jobSearch": {"totalJob": total, "jobs": jobs}}
    return f"<html><script>\n window.__PRELOAD_STATE__ = {json.dumps(state)};\n</script></html>"


PX_JOB = {
    "requisitionID": "R100", "title": "Support Operations Manager",
    "originalURL": "support-operations-manager/job/R100", "isRemote": False,
    "locations": [{"city": "Atlanta", "stateAbbr": "GA", "country": "United States"},
                  {"city": "Denver", "stateAbbr": "CO", "country": "United States", "isRemote": True}],
    "customFields": [{"cfKey": "cf_start_date", "value": "11/30/2026"}],
}
jobs, total = m.parse_paradox(paradox_page([PX_JOB], 1), "https://careers.example.com")
j = jobs[0]
report(total == 1 and j["title"] == "Support Operations Manager", "paradox: title and total")
report(j["_workday_location"] == "Atlanta, GA, United States; Remote Denver, CO, United States",
       "paradox: every location joined, remote marked")
report(j["_posted_date"] == "2026-11-30", "paradox: cf_start_date becomes the posted date")
report(j["_apply_url"] == "https://careers.example.com/support-operations-manager/job/R100"
       and j["_detail_url"] is None and j["id"] == "R100", "paradox: role page URL, no Workday detail")

# ── talentbrew ────────────────────────────────────────────────────────────────

TB = {"results": """<ul><li>
  <a href="/en/job/plano/manager-technical-support/111/9001" data-job-id="9001">
    <h2>Manager, Technical Support &amp; Escalations</h2>
    <span class="job-location">Plano, TX</span>
    <span class="job-date-posted">12/02/2026</span>
  </a></li></ul>"""}
tb = m.parse_talentbrew(TB, "https://jobs.example.com")
report(len(tb) == 1 and tb[0]["title"] == "Manager, Technical Support & Escalations",
       "talentbrew: title unescaped")
report(tb[0]["_workday_location"] == "Plano, TX" and tb[0]["_posted_date"] == "2026-12-02",
       "talentbrew: location and date")
report(tb[0]["_apply_url"] == "https://jobs.example.com/en/job/plano/manager-technical-support/111/9001",
       "talentbrew: role page URL")

# Two other TalentBrew templates seen 12-07: no language segment before /job/, a location span
# with more than one class, and a location in a <p> with extra classes.
TB_VARIANTS = {"results": """<ul><li>
  <a href="/job/springfield/support-operations-lead/222/9002" data-job-id="9002">
    <h2>Support Operations Lead</h2>
        <span class="job-info job-location"> Remote </span>
  </a></li><li>
  <a href="/en/job/shelbyville/customer-success-manager/333/9003" data-job-id="9003">
    <h2>Customer Success Manager</h2>
    <p class="job-location header__location header__location-list">SITE01: Main Office, 1 Example Way, Shelbyville, GA, 30000 USA</p>
  </a></li></ul>"""}
tbv = m.parse_talentbrew(TB_VARIANTS, "https://jobs.example.org")
report([p["id"] for p in tbv] == ["9002", "9003"]
       and tbv[0]["_apply_url"] == "https://jobs.example.org/job/springfield/support-operations-lead/222/9002",
       "talentbrew: a role link with no segment before /job/ is read")
report(tbv[0]["_workday_location"] == "Remote"
       and tbv[1]["_workday_location"] == "SITE01: Main Office, 1 Example Way, Shelbyville, GA, 30000 USA",
       "talentbrew: location from a multi-class span or a <p>")
report(m.parse_talentbrew({"results": '<a href="/jobs/saved" data-job-id="1"><h2>x</h2></a>'}, "https://x") == [],
       "talentbrew: a /jobs/ link that isn't a role page is skipped")

# ── phenom ────────────────────────────────────────────────────────────────────

def phenom_page(jobs, total):
    ddo = {"eagerLoadRefineSearch": {"totalHits": total, "data": {"jobs": jobs}}}
    return f"<script>phApp.ddo = {json.dumps(ddo)}; phApp.experimentData = {{}};</script>"


PH_JOB = {
    "reqId": "2026-0001", "jobSeqNo": "EXGLOBAL20260001", "title": "Customer Success Lead (Remote)",
    "isMultiLocation": True, "multi_location": ["Atlanta, Georgia, United States", "Remote, United States"],
    "postedDate": "2026-12-07T00:00:00.000+0000",
    "applyUrl": "https://ex.wd1.myworkdayjobs.com/Ex_Careers/job/Atlanta-GA/Customer-Success-Lead_2026-0001/apply?source=site",
}
ph, ph_total = m.parse_phenom(phenom_page([PH_JOB], 30), "https://careers.example.com/global/en")
p = ph[0]
report(ph_total == 30 and p["_posted_date"] == "2026-12-07", "phenom: total and date")
report(p["_workday_location"] == "Atlanta, Georgia, United States; Remote, United States",
       "phenom: multi-location joined")
report(p["_apply_url"] == "https://careers.example.com/global/en/job/EXGLOBAL20260001/Customer-Success-Lead-Remote",
       "phenom: role page URL from jobSeqNo and title")
report(p["_workday_url"] == "https://ex.wd1.myworkdayjobs.com/en-US/Ex_Careers/job/Atlanta-GA/Customer-Success-Lead_2026-0001",
       "phenom: Workday URL in the form fetch_workday stored")
# isRemote as a string (seen 12-11): "No" isn't remote, "Yes" is, a boolean works as before.
flags = [dict(PH_JOB, reqId=r, isMultiLocation=False, cityStateCountry="Tampa, Florida", isRemote=v)
         for r, v in (("s1", "No"), ("s2", "Yes"), ("s3", True), ("s4", False))]
locs = [x["_workday_location"] for x in m.parse_phenom(phenom_page(flags, 4), "https://c.example.com/us/en")[0]]
report(locs == ["Tampa, Florida", "Remote Tampa, Florida", "Remote Tampa, Florida", "Tampa, Florida"],
       "phenom: isRemote read as a string or a boolean")

# ── xmlfeed ───────────────────────────────────────────────────────────────────

FEED = """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<source>
  <publisher>Example Co</publisher>
  <job>
    <title><![CDATA[Support Operations Manager]]></title>
    <date><![CDATA[Tue, 01 Dec 2026 10:57:18 GMT]]></date>
    <requisitionid><![CDATA[R2026001]]></requisitionid>
    <url><![CDATA[https://jobs.example.com/en/jobs/r2026001/support-operations-manager/]]></url>
    <city><![CDATA[Atlanta]]></city><state><![CDATA[Georgia]]></state>
    <country><![CDATA[United States of America]]></country>
    <addLocations><location>Denver CO</location></addLocations>
    <remoteType><![CDATA[Fully remote]]></remoteType>
    <description><![CDATA[<p>Run the team.</p>]]></description>
  </job>
  <job>
    <title><![CDATA[Customer Success Lead]]></title>
    <date><![CDATA[2026-12-07T00:00:00.0000000Z]]></date>
    <requisitionid><![CDATA[J0002]]></requisitionid>
    <url><![CDATA[https://jobs.example.com/en/jobs/j0002/customer-success-lead/]]></url>
    <city><![CDATA[Toronto]]></city><state><![CDATA[Ontario]]></state>
    <country><![CDATA[Canada]]></country>
    <remotetype><![CDATA[Hybrid remote]]></remotetype>
  </job>
</source>"""
fx = m.parse_xmlfeed(FEED.encode())
report([p["id"] for p in fx] == ["R2026001", "J0002"] and fx[0]["title"] == "Support Operations Manager",
       "xmlfeed: every job, requisition id as the id")
report(fx[0]["_posted_date"] == "2026-12-01" and fx[1]["_posted_date"] == "2026-12-07",
       "xmlfeed: both date formats")
report(fx[0]["_workday_location"] == "Remote Atlanta, Georgia, United States of America; Denver CO"
       and fx[1]["_workday_location"] == "Toronto, Ontario, Canada",
       "xmlfeed: extra places joined, fully remote marked, hybrid not")
report(fx[0]["_apply_url"] == "https://jobs.example.com/en/jobs/r2026001/support-operations-manager/"
       and fx[0]["_detail_url"] is None, "xmlfeed: the role page is the apply URL")
TAGGED = """<source>
  <job><title>Account Lead</title><requisitionid>T1</requisitionid>
    <city>Springfield</city><state>Ohio</state><country>United States of America</country>
    <remotetype><![CDATA[]]></remotetype>
    <description><![CDATA[<p>Grow the book. #LI-remote #LI-AB1</p>]]></description></job>
  <job><title>Region Lead</title><requisitionid>T2</requisitionid>
    <city>Springfield</city><state>Ohio</state><country>United States of America</country>
    <remotetype><![CDATA[]]></remotetype>
    <description><![CDATA[<p>Experience managing remote teams. #LI-Hybrid</p>]]></description></job>
  <job><title>Desk Lead</title><requisitionid>T3</requisitionid>
    <city>Springfield</city><state>Ohio</state><country>United States of America</country>
    <remotetype><![CDATA[On-site]]></remotetype>
    <description><![CDATA[<p>#LI-REMOTE</p>]]></description></job>
</source>"""
tx = [p["_workday_location"] for p in m.parse_xmlfeed(TAGGED)]
report(tx == ["Remote Springfield, Ohio, United States of America",
              "Springfield, Ohio, United States of America",
              "Springfield, Ohio, United States of America"],
       "xmlfeed: an empty remote field falls back to #LI-remote; prose and a filled field don't")
try:
    m.parse_xmlfeed(b"<html><body>Just a moment</body></html>")
    report(False, "xmlfeed: a page that isn't a feed raises")
except Exception:      # noqa: BLE001
    report(True, "xmlfeed: a page that isn't a feed raises")

# ── wd_links ──────────────────────────────────────────────────────────────────

WD = "https://ex.wd1.myworkdayjobs.com"
LINKS_PAGE = f"""<div role="list">
  <a href="{WD}/Ex_Careers/job/Atlanta-Georgia/Support-Operations-Manager--Tier-2_R101" target="_blank"
     aria-label="Apply for Support Operations Manager, Tier 2 in Atlanta, GA"><h3>Support Ops</h3></a>
  <a class="row" href="{WD}/Ex_Careers/job/HQ---Atlanta-GA/Manager-in-Training_R102-1">
     <p class="dept">Ops</p><p class="careers_position__x">Manager in Training</p>
     <p class="careers_location__y">HQ - Atlanta, GA</p></a>
  <script>{{&quot;url&quot;:[0,&quot;{WD}/en-US/Ex_Careers/job/Remote--US/Head-of-Support---Americas_R103/apply&quot;]}}</script>
  <a href="{WD}/Ex_Careers/job/Atlanta-Georgia/Support-Operations-Manager--Tier-2_R101/apply">Apply</a>
  <a href="{WD}/Ex_Students/job/Atlanta-Georgia/Intern_R900">Intern</a>
  <a href="https://other.wd5.myworkdayjobs.com/Ex_Careers/job/Atlanta-Georgia/Other_R901">Other</a>
</div>"""
wl_posts = m.parse_wd_links(LINKS_PAGE, "ex.wd1.myworkdayjobs.com", "ex_careers")
report([p["id"] for p in wl_posts] == ["R101", "R102-1", "R103"],
       "wd_links: this board's links only, each posting once")
report(wl_posts[0]["title"] == "Support Operations Manager, Tier 2"
       and wl_posts[0]["_workday_location"] == "Atlanta, GA",
       "wd_links: title and place from the aria-label")
report(wl_posts[1]["title"] == "Manager in Training"
       and wl_posts[1]["_workday_location"] == "HQ - Atlanta, GA",
       "wd_links: title and place from position/location elements")
report(wl_posts[2]["title"] == "Head of Support - Americas" and wl_posts[2]["_workday_location"] == "Remote, US",
       "wd_links: title and place from the link's path when the page gives none")
report(wl_posts[0]["_apply_url"] == f"{WD}/en-US/Ex_Careers/job/Atlanta-Georgia/Support-Operations-Manager--Tier-2_R101"
       and wl_posts[2]["_apply_url"] == f"{WD}/en-US/Ex_Careers/job/Remote--US/Head-of-Support---Americas_R103"
       and wl_posts[0]["_workday_url"] == wl_posts[0]["_apply_url"] and wl_posts[0]["_posted_date"] == "",
       "wd_links: the Workday link in the /en-US/ form fetch_workday stored, no date")

# ── fetch(): paging, stop rules, errors ───────────────────────────────────────

def fake_get(pages):
    calls = []

    def get(url, headers=None, timeout=None):
        calls.append(url)
        report_ua = headers and headers.get("User-Agent") == m.UA
        if not report_ua:
            raise AssertionError("request without the poller's User-Agent")
        return pages(url, len(calls))
    return get, calls


def px_pages(url, n):
    if n == 1:
        return Resp(paradox_page([dict(PX_JOB, requisitionID="R1")], 2))
    return Resp(paradox_page([dict(PX_JOB, requisitionID="R2")], 2))


get, calls = fake_get(px_pages)
out = m.fetch({"wd_mirror": {"kind": "paradox", "url": "https://careers.example.com/jobs"}},
              get=get, sleep=lambda s: None)
report([o["id"] for o in out] == ["R1", "R2"] and len(calls) == 2
       and calls[1] == "https://careers.example.com/jobs/page/2",
       "fetch paradox: pages until the total, /page/N URLs")


def ph_pages(url, n):
    start = int(url.split("from=")[1].split("&")[0])
    jobs = [dict(PH_JOB, reqId=f"r{start + i}") for i in range(2)] if start < 4 else []
    return Resp(phenom_page(jobs, 5))


get, calls = fake_get(ph_pages)
out = m.fetch({"wd_mirror": {"kind": "phenom", "url": "https://careers.example.com/global/en/"}},
              get=get, sleep=lambda s: None)
report(len(out) == 4 and "from=2&s=1" in calls[1] and len(calls) == 3,
       "fetch phenom: offset advances by what was read, stops on an empty page")


def ph_shuffled(url, n):
    # Page two repeats page one (Phenom's order isn't stable); page three is new.
    start = int(url.split("from=")[1].split("&")[0])
    ids = {0: ["a", "b"], 2: ["a", "b"], 4: ["c"]}.get(start, [])
    return Resp(phenom_page([dict(PH_JOB, reqId=i) for i in ids], 5))


get, calls = fake_get(ph_shuffled)
out = m.fetch({"wd_mirror": {"kind": "phenom", "url": "https://careers.example.com/global/en"}},
              get=get, sleep=lambda s: None)
report([o["id"] for o in out] == ["a", "b", "c"] and len(calls) == 3,
       "fetch phenom: a page of repeats isn't the end; reads on to the total")


def ph_categories(url, n):
    # Two category pages (D74): "c/ops-jobs" holds 3 roles, "c/tech-jobs" holds 2, one of which
    # is also in ops (a role filed under both comes back once).
    start = int(url.split("from=")[1].split("&")[0])
    if "/c/ops-jobs?" in url:
        ids = {0: ["o1", "o2"], 2: ["o3"]}.get(start, [])
        return Resp(phenom_page([dict(PH_JOB, reqId=i) for i in ids], 3))
    if "/c/tech-jobs?" in url:
        ids = {0: ["t1", "o2"]}.get(start, [])
        return Resp(phenom_page([dict(PH_JOB, reqId=i) for i in ids], 2))
    return Resp(phenom_page([], 0))


get, calls = fake_get(ph_categories)
out = m.fetch({"wd_mirror": {"kind": "phenom", "url": "https://careers.example.com/us/en",
                             "paths": ["c/ops-jobs", "/c/tech-jobs"]}},
              get=get, sleep=lambda s: None)
report([o["id"] for o in out] == ["o1", "o2", "o3", "t1"]
       and calls == ["https://careers.example.com/us/en/c/ops-jobs?from=0&s=1",
                     "https://careers.example.com/us/en/c/ops-jobs?from=2&s=1",
                     "https://careers.example.com/us/en/c/tech-jobs?from=0&s=1"],
       "fetch phenom paths: each category paged to its own total, a role in two read once")
report(out[0]["_apply_url"].startswith("https://careers.example.com/us/en/job/"),
       "fetch phenom paths: the role page URL is built from the site base, not the category")

get, calls = fake_get(ph_categories)
out = m.fetch({"wd_mirror": {"kind": "phenom", "url": "https://careers.example.com/us/en",
                             "paths": ["c/ops-jobs", "c/renamed-jobs"]}},
              get=get, sleep=lambda s: None)
report("_error" in out[0] and "c/renamed-jobs" in out[0]["_error"],
       "fetch phenom paths: a category whose first page is empty is the day's error")


def tb_pages(url, n):
    return Resp(data=TB if n == 1 else {"results": ""})


get, calls = fake_get(tb_pages)
out = m.fetch({"wd_mirror": {"kind": "talentbrew", "url": "https://jobs.example.com/en/search-jobs"}},
              get=get, sleep=lambda s: None)
report(len(out) == 1 and "CurrentPage=2" in calls[1], "fetch talentbrew: stops on an empty page")

get, calls = fake_get(lambda url, n: Resp(status_code=403, headers={"cf-mitigated": "challenge"}))
out = m.fetch({"wd_mirror": {"kind": "phenom", "url": "https://careers.example.com/global/en"}},
              get=get, sleep=lambda s: None)
report(len(calls) == 1 and "_error" in out[0] and "Cloudflare challenge" in out[0]["_error"],
       "fetch: a refusal is the day's error, one request, no retry")

out = m.fetch({"wd_mirror": {"kind": "gopher", "url": "https://x"}})
report("_error" in out[0], "fetch: an unknown kind is an error, not a crash")

get, calls = fake_get(lambda url, n: Resp(FEED))
out = m.fetch({"wd_mirror": {"kind": "xmlfeed", "url": "https://jobs.example.com/en/jobs/xml/?rss=true"}},
              get=get, sleep=lambda s: None)
report(len(out) == 2 and calls == ["https://jobs.example.com/en/jobs/xml/?rss=true"],
       "fetch xmlfeed: one request reads the whole feed")

get, calls = fake_get(lambda url, n: Resp(LINKS_PAGE))
out = m.fetch({"wd_host": "ex.wd1.myworkdayjobs.com", "wd_site": "Ex_Careers",
               "wd_mirror": {"kind": "wd_links", "url": "https://www.example.com/careers"}},
              get=get, sleep=lambda s: None)
report(len(out) == 3 and calls == ["https://www.example.com/careers"],
       "fetch wd_links: one request to the employer's page, never one to a Workday link")

get, calls = fake_get(lambda url, n: Resp("<html>no roles today</html>"))
out = m.fetch({"wd_host": "ex.wd1.myworkdayjobs.com", "wd_site": "Ex_Careers",
               "wd_mirror": {"kind": "wd_links", "url": "https://www.example.com/careers"}},
              get=get, sleep=lambda s: None)
report("_error" in out[0] and "no postings parsed" in out[0]["_error"],
       "fetch wd_links: a page with no links to the board is the day's error")

validator = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "validate_config.py")).read()
report(all(f'"{k}"' in validator for k in m.KINDS), "validate_config accepts every kind the reader reads")
report('"paths"' in validator, "validate_config checks a phenom mirror's paths")

# ── the poller's side ─────────────────────────────────────────────────────────

wl = [{"name": "A", "ats": "greenhouse"},
      {"name": "W", "ats": "workday", "wd_host": "w.wd1.myworkdayjobs.com"},
      {"name": "M", "ats": "workday", "wd_mirror": {"kind": "phenom", "url": "https://x"}}]
state = {}
order = []
for c, in_walk in poll_ats._poll_order(wl, state, {}, sleep=lambda s: None):
    order.append((c["name"], in_walk))
    state["result"] = "read"
report(order == [("A", False), ("M", False), ("W", True)],
       "walk: a mirrored board reads in the main pass, the rest in the walk")

report(poll_ats.extract_posted_date(p, "workday") == date(2026, 12, 7),
       "poller: the mirror's date is the posting date")
poll_ats._workday_posting_info = lambda url: (_ for _ in ()).throw(AssertionError("detail read"))
report(poll_ats.parse_location(p, "workday").startswith("Atlanta, Georgia"),
       "poller: the mirror's location is used with no Workday detail read")
report(poll_ats.build_apply_url(p, "workday", "ex") == p["_apply_url"],
       "poller: the apply URL is the employer's role page")

# ── JD from the role page ─────────────────────────────────────────────────────

LD = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Customer Success Lead",
      "datePosted": "2026-12-07", "description": "<p>Run the team.</p>",
      "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Atlanta",
                                                     "addressRegion": "GA", "addressCountry": "US"}}]}
page = f'<script type="application/ld+json">{json.dumps({"@type": "Organization"})}</script>' \
       f'<script type="application/ld+json">{json.dumps(LD)}</script>'
rec = m.fetch_jd("https://careers.example.com/job/1", get=lambda url, **kw: Resp(page))
report(rec and rec["title"] == "Customer Success Lead" and rec["location"] == "Atlanta, GA, US"
       and "Run the team" in rec["body"], "JD: read from the JSON-LD JobPosting")
report(m.fetch_jd("https://careers.example.com/job/2", get=lambda url, **kw: Resp("<html></html>")) is None,
       "JD: a page with no JobPosting gives None")
DETAIL = ('<title>Support Operations Manager, Atlanta, Georgia, United States | Example Careers</title>'
          '<div class="container" id="js-job-detail" data-id="r1" data-jobtitle="Support Operations Manager">'
          '<article class="cms-content"><p>Run the team.</p></article></div>')
rec = m.fetch_jd("https://jobs.example.com/en/jobs/r1/x/", get=lambda url, **kw: Resp(DETAIL))
report(rec and rec["title"] == "Support Operations Manager" and rec["location"] == "Atlanta, Georgia, United States"
       and "Run the team" in rec["body"], "JD: a feed-site role page with no JSON-LD reads its description block")

print(f"\n{checks - fails}/{checks} passed")
sys.exit(1 if fails else 0)
