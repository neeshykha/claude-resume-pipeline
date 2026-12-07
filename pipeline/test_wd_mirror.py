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

print(f"\n{checks - fails}/{checks} passed")
sys.exit(1 if fails else 0)
