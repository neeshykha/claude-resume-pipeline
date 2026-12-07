"""Workday boards read from the employer's own careers site (D72, 2026-12-07).

From 11-23 Workday's Cloudflare edge answered the poller with a bot challenge, and D71's
paced walk read 3, 5, then 1 of 59 boards a run. On 12-07 even a board's robots.txt drew the
challenge for the script while the same board opened in Aneesh's Chrome, so the check is about
the client, and nothing on that host is open to the poller. Some employers list the same
requisitions on a careers site of their own that answers a plain request. A Workday watchlist
entry with a `wd_mirror` object is read from that site in the poll's main pass, instead of
from Workday in the walk:

    kind        site platform         what answers
    paradox     Paradox careers site  <url>/page/N, a `window.__PRELOAD_STATE__` JSON, 10 a page
    talentbrew  Radancy TalentBrew    <url>/results?...&CurrentPage=N, JSON whose `results`
                                      field is HTML, 100 a page
    phenom      Phenom People         <url>/search-results?from=N&s=1, a `phApp.ddo` JSON with
                                      the page's jobs (keywords are ignored server-side)

Measured 12-07 with this module's User-Agent, no refusals: Trimble (paradox) 146 roles in 16
requests, Palo Alto Networks (talentbrew) 1,200 in 13, US Bank (phenom; also lists Elavon)
1,058 unique of 1,188 listed in 43 seconds, Philips (phenom) 561 unique of 749 listed in 75
requests and 205 seconds. Phenom's order shifts between requests, so a day's read repeats some
postings and misses others (US Bank 11%, Philips 25% on 12-07); the missed set changes each day,
so a role missed today is likely read on a later day. Trimble's site carried every role last
seen on its Workday board 11-23; Palo Alto's carried 9 of the 11 matched since October. The
postings keep `ats: "workday"` and the watchlist slug, so dedup keys, scoring, and tailoring
don't change.

What a mirror gives and doesn't:
  - Location comes from the site (all of a multi-location role's places, joined with "; "),
    so no Workday detail read is ever made for these boards. `_detail_url` is None.
  - Dates: paradox's `cf_start_date` (the posting's start), phenom's `postedDate`, and
    talentbrew's list date, which is the last refresh rather than the first posting: on 12-07
    Palo Alto showed 11/09 on roles the Workday board listed in October. It under-ages old
    roles; seen_jobs.json dedup still keeps a seen title from coming back.
  - The apply URL is the role's page on the employer's site. Those pages carry a JSON-LD
    JobPosting with the full description, which fetch_jd.fetch_wd_mirror reads. Phenom also
    gives the Workday URL; it rides along as `_workday_url` so a role seen under that URL
    still counts as the same posting.

A failed or refused read (a 403, a 429, a challenge page, a parse miss) is the board's
`_error` for the day. There is no retry and nothing that changes how the request looks.
"""
import html as htmlmod
import json
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

import requests

KINDS = ("paradox", "talentbrew", "phenom")
UA = "Mozilla/5.0 (resume-pipeline)"     # the same honest User-Agent as fetch_workday
PACE = 1.5           # seconds between requests to one site
MAX_PAGES = 100      # per board; Philips (749 at 10 a page on 12-07) needs 75
TIMEOUT = 30


def _date_mdy(s):
    """'11/30/2026' -> '2026-11-30' ('' when it doesn't parse)."""
    try:
        return datetime.strptime((s or "").strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return ""


def _posting(title, apply_url, location, posted_date, pid, workday_url=""):
    return {
        "title": (title or "").strip(),
        "id": pid or apply_url,
        "_apply_url": apply_url,
        "_detail_url": None,
        "_workday_location": (location or "").strip() or "Unknown",
        "_posted": "",
        "_posted_date": posted_date or "",
        "_workday_url": workday_url,
    }


def _preload_state(page):
    m = re.search(r"window\.__PRELOAD_STATE__\s*=\s*(\{.*?\});\s*\n", page, re.S)
    return json.loads(m.group(1)) if m else None


def parse_paradox(page, base):
    """A Paradox careers page -> (postings, total). `base` is the site root."""
    state = _preload_state(page)
    if state is None:
        raise ValueError("no __PRELOAD_STATE__ on the page")
    search = state.get("jobSearch") or {}
    out = []
    for j in search.get("jobs") or []:
        places = []
        for loc in j.get("locations") or []:
            parts = [loc.get("city"), loc.get("stateAbbr") or loc.get("state"), loc.get("country")]
            text = ", ".join(p for p in parts if p) or loc.get("locationName") or ""
            if loc.get("isRemote"):
                text = f"Remote {text}".strip()
            if text:
                places.append(text)
        if j.get("isRemote") and not any(p.startswith("Remote") for p in places):
            places.insert(0, "Remote")
        fields = {f.get("cfKey"): f.get("value") for f in j.get("customFields") or []}
        path = (j.get("originalURL") or "").lstrip("/")
        url = f"{base}/{path}" if path else ""
        out.append(_posting(j.get("title"), url, "; ".join(places),
                            _date_mdy(fields.get("cf_start_date")), j.get("requisitionID")))
    return out, search.get("totalJob") or 0


_TB_ITEM = re.compile(r'<a[^>]+href="(/[^"]*/job/[^"]+)"[^>]*data-job-id="(\d+)"[^>]*>(.*?)</a>', re.S)


def parse_talentbrew(data, origin):
    """A TalentBrew /results JSON -> postings. `origin` is scheme://host."""
    page = (data or {}).get("results") or ""
    out = []
    for href, jid, inner in _TB_ITEM.findall(page):
        title = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.S)
        loc = re.search(r'class="job-location"[^>]*>(.*?)</span>', inner, re.S)
        posted = re.search(r'class="job-date-posted"[^>]*>(.*?)</span>', inner, re.S)
        out.append(_posting(htmlmod.unescape(title.group(1).strip()) if title else "",
                            origin + href,
                            htmlmod.unescape(loc.group(1).strip()) if loc else "",
                            _date_mdy(posted.group(1)) if posted else "", jid))
    return out


def _phenom_slug(title):
    return re.sub(r"[^A-Za-z0-9]+", "-", title or "").strip("-") or "job"


def _workday_url_from_apply(apply_url):
    """Phenom's Workday apply link -> the URL fetch_workday would have stored for the role."""
    m = re.match(r"(https://[^/]+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)(/job/.+?)"
                 r"(?:/apply)?/?(?:\?.*)?$", apply_url or "")
    return f"{m.group(1)}/en-US/{m.group(2)}{m.group(3)}" if m else ""


def parse_phenom(page, base):
    """A Phenom search-results page -> (postings, total). `base` is e.g. .../global/en."""
    m = re.search(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp", page, re.S)
    if not m:
        raise ValueError("no phApp.ddo on the page")
    search = json.loads(m.group(1)).get("eagerLoadRefineSearch") or {}
    out = []
    for j in (search.get("data") or {}).get("jobs") or []:
        places = j.get("multi_location") if j.get("isMultiLocation") else None
        if not isinstance(places, list) or not places:
            places = [j.get("cityStateCountry") or j.get("location") or ""]
        loc = "; ".join(p for p in places if isinstance(p, str) and p)
        if j.get("isRemote") and "remote" not in loc.lower():
            loc = f"Remote {loc}".strip()
        seq = j.get("jobSeqNo") or ""
        url = f"{base}/job/{seq}/{_phenom_slug(j.get('title'))}" if seq else ""
        out.append(_posting(j.get("title"), url, loc, (j.get("postedDate") or "")[:10],
                            j.get("reqId") or j.get("jobId"),
                            _workday_url_from_apply(j.get("applyUrl"))))
    return out, search.get("totalHits") or 0


def _get(url, get, accept="text/html"):
    resp = get(url, headers={"User-Agent": UA, "Accept": accept}, timeout=TIMEOUT)
    status = getattr(resp, "status_code", 200)
    if status != 200:
        headers = getattr(resp, "headers", None) or {}
        note = headers.get("cf-mitigated") or headers.get("Cf-Mitigated")
        raise RuntimeError(f"HTTP {status}" + (f" (Cloudflare {note})" if note else ""))
    return resp


def fetch(company, get=None, sleep=None):
    """Every posting on a mirrored Workday board, or [{"_error": ...}] for the day."""
    get = get or requests.get
    sleep = sleep or time.sleep
    mirror = company.get("wd_mirror") or {}
    kind, url = mirror.get("kind"), (mirror.get("url") or "").rstrip("/")
    if kind not in KINDS or not url:
        return [{"_error": f"wd_mirror needs a kind in {KINDS} and a url"}]
    out, seen, offset = [], set(), 0
    try:
        for n in range(MAX_PAGES):
            if n:
                sleep(PACE)
            if kind == "paradox":
                parts = urlsplit(url)
                page, total = parse_paradox(_get(f"{url}/page/{n + 1}", get).text,
                                            f"{parts.scheme}://{parts.netloc}")
            elif kind == "talentbrew":
                parts = urlsplit(url)
                q = (f"{url}/results?ActiveFacetID=0&CurrentPage={n + 1}&RecordsPerPage=100"
                     "&Distance=50&RadiusUnitType=0&Keywords=&Location=&ShowRadius=False"
                     "&IsPagination=False&FacetType=0&SearchResultsModuleName=Search+Results"
                     "&SearchFiltersModuleName=Search+Filters&SortCriteria=0&SortDirection=0"
                     "&SearchType=5")
                page = parse_talentbrew(_get(q, get, "application/json").json(),
                                        f"{parts.scheme}://{parts.netloc}")
                total = 0
            else:
                page, total = parse_phenom(
                    _get(f"{url}/search-results?from={offset}&s=1", get).text, url)
            if not page:
                break
            offset += len(page)
            new = [p for p in page if p["id"] not in seen]
            # Phenom's order isn't stable between requests (on 12-07 about one posting in
            # eight came back twice across Philips' pages), so a page of repeats isn't the end
            # there; it is on the page-numbered sites, where it means the page number was ignored.
            if not new and kind != "phenom":
                break
            seen.update(p["id"] for p in new)
            out.extend(new)
            if total and offset >= total:
                break
    except Exception as e:      # noqa: BLE001  one board's failure never stops the poll
        return [{"_error": f"{kind} mirror {url}: {type(e).__name__}: {e}"}]
    if not out:
        return [{"_error": f"{kind} mirror {url}: no postings parsed"}]
    return out


def fetch_jd(url, get=None):
    """A mirror role page's JSON-LD JobPosting -> fetch_jd's record (None if there isn't one)."""
    get = get or requests.get
    page = _get(url, get).text
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for x in items:
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                places = x.get("jobLocation") or []
                places = places if isinstance(places, list) else [places]
                where = "; ".join(
                    ", ".join(v for v in ((p.get("address") or {}).get("addressLocality"),
                                          (p.get("address") or {}).get("addressRegion"),
                                          (p.get("address") or {}).get("addressCountry"))
                              if isinstance(v, str) and v)
                    for p in places if isinstance(p, dict))
                return {"title": x.get("title"), "location": where,
                        "remote": x.get("jobLocationType"),
                        "posted": x.get("datePosted"), "body": x.get("description") or ""}
    return None
