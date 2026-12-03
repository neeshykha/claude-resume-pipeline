"""Regression checks for the Workday reader: pagination (2026-09-11) and the walk (D71).

Workday's CXS API reports a board's real `total` only on the offset=0 page;
later pages answer total=0. The poller used to re-read `total` every page, so
it stopped after page two and read 40 postings from every board (JLL 40 of
2000, Stord 40 of 98). The first cases fake the API and count what gets read.

The rest cover the walk that replaced D68's retry pass on 2026-12-03: every Workday
request spaced by the pacer, a 429 handing back where to resume, boards read longest-
unread first, the 1/3/10 minute wait ladder, the budget, and one poll_all() run on a
made-up watchlist. No network: requests.post and the clock are fakes.
"""
import sys, os, types, json, tempfile, shutil
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import poll_ats

COMPANY = {"wd_host": "x.wd1.myworkdayjobs.com", "wd_tenant": "x", "wd_site": "X_Careers"}
CAP = poll_ats.WORKDAY_MAX_POSTINGS
fails = checks = 0


def report(ok, what):
    global fails, checks
    checks += 1
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}")


class FakeResp:
    def __init__(self, data, status_code=200, headers=None):
        self._data = data
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise poll_ats.requests.HTTPError(f"{self.status_code} Client Error")

    def json(self):
        return self._data


class Clock:
    """A fake monotonic clock; sleep() advances it and records the wait."""
    def __init__(self, t=0.0):
        self.t, self.slept = t, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


def page(off, lim, size, ids=None):
    n = max(0, min(lim, size - off))
    ids = ids or (lambda p: p)
    return [{"title": f"Job {ids(off + i)}", "externalPath": f"/job/{ids(off + i)}",
             "locationsText": "Atlanta, GA", "postedOn": "Posted Today"} for i in range(n)]


def fake_board(size, later_total):
    """A board of `size` postings. `later_total` is what pages after the first
    report as total: 0 is real Workday behavior, "same" echoes the real count
    (what Palo Alto Networks' tenant happened to do)."""
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        off, lim = json["offset"], json["limit"]
        calls.append(off)
        total = size if (off == 0 or later_total == "same") else later_total
        return FakeResp({"total": total, "jobPostings": page(off, lim, size)})

    return post, calls


real_post, real_time, real_pacer = poll_ats.requests.post, poll_ats.time, poll_ats._WD_PACER


def fresh_pacer(clock=None):
    clock = clock or Clock()
    poll_ats._WD_PACER = poll_ats._WorkdayPacer(sleep=clock.sleep, clock=clock.now,
                                                rand=lambda a, b: 0.0)
    return clock


# --- pagination (2026-09-11) -----------------------------------------------------------
CASES = [
    # (board size, later-page total, expected postings read, expected requests, why)
    (98, 0, 98, 5, "Stord: later pages say total=0; must still read all 98"),
    (50, 0, 50, 3, "RaceTrac SSC: third page is short"),
    (2000, 0, CAP, CAP // 20, "JLL: a large board stops at the cap"),
    (2000, "same", CAP, CAP // 20, "Palo Alto style: total echoed every page, still capped"),
    (12, 0, 12, 1, "CSI: one short page, no second request"),
    (40, 0, 40, 2, "exactly two full pages: must not request a third"),
    (0, 0, 0, 1, "empty board"),
]
try:
    for size, later, want_read, want_calls, why in CASES:
        fresh_pacer()
        post, calls = fake_board(size, later)
        poll_ats.requests.post = post
        got = poll_ats.fetch_workday(COMPANY)
        errs = [j["_error"] for j in got if "_error" in j]
        ok = not errs and len(got) == want_read and len(calls) == want_calls
        report(ok, f"size={size:<5} later={str(later):<5} read={len(got):<4} (want {want_read})  "
                   f"requests={len(calls)} (want {want_calls})  {why}"
                   + (f"  ERROR {errs[0]}" if errs else ""))
finally:
    poll_ats.requests.post, poll_ats._WD_PACER = real_post, real_pacer


# --- the pacer (D71) -------------------------------------------------------------------
clock = Clock()
jit = [0.0]
pacer = poll_ats._WorkdayPacer(sleep=clock.sleep, clock=clock.now, rand=lambda a, b: jit[0])
pacer.wait()
report(clock.slept == [], f"pacer: the first request goes at once: {clock.slept}")
pacer.wait()
report(clock.slept == [poll_ats.WORKDAY_PACE], f"pacer: the next one waits the pace: {clock.slept}")
clock.t += 10
pacer.wait()
report(clock.slept == [poll_ats.WORKDAY_PACE], "pacer: no wait when the pace has already passed")
jit[0] = poll_ats.WORKDAY_PACE_JITTER
pacer.wait()
jit[0] = -poll_ats.WORKDAY_PACE_JITTER
pacer.wait()
lo, hi = (round(poll_ats.WORKDAY_PACE * (1 + s * poll_ats.WORKDAY_PACE_JITTER), 3) for s in (-1, 1))
report(clock.slept[-2:] == [hi, lo] and pacer.requests == 5,
       f"pacer: jitter moves the gap within {lo}-{hi} s; 5 requests counted: {clock.slept}, {pacer.requests}")

try:
    clock = fresh_pacer()
    post, calls = fake_board(98, 0)
    poll_ats.requests.post = post
    got = poll_ats.fetch_workday(COMPANY)
    report(len(got) == 98 and clock.slept == [poll_ats.WORKDAY_PACE] * 4,
           f"pages of one board are spaced by the pace, not 0.2 s: {clock.slept}")
    # Detail reads share the pacer, so a posting needing one waits its turn too.
    poll_ats._WORKDAY_POSTING_INFO_CACHE.clear()
    real_get = poll_ats.requests.get
    poll_ats.requests.get = lambda url, headers=None, timeout=None: FakeResp(
        {"jobPostingInfo": {"startDate": "2026-01-01"}})
    try:
        info = poll_ats._workday_posting_info("https://x.wd1.myworkdayjobs.com/wday/cxs/x/X/job/1")
    finally:
        poll_ats.requests.get = real_get
        poll_ats._WORKDAY_POSTING_INFO_CACHE.clear()
    report(info == {"startDate": "2026-01-01"} and clock.slept == [poll_ats.WORKDAY_PACE] * 5,
           f"a detail read waits the pace after the last page: {clock.slept}")
finally:
    poll_ats.requests.post, poll_ats._WD_PACER = real_post, real_pacer


# --- a 429 returns at once with where to resume (D71) ----------------------------------
def scripted_board(size, refuse_at=(), headers=None, ids=None):
    """A board whose requests at the offsets in `refuse_at` (consumed in order) answer 429."""
    calls, refuse = [], list(refuse_at)

    def post(url, json=None, headers_=None, timeout=None, **kw):
        off, lim = json["offset"], json["limit"]
        calls.append(off)
        if refuse and refuse[0] == off:
            refuse.pop(0)
            return FakeResp({}, 429, headers or {})
        return FakeResp({"total": size if off == 0 else 0, "jobPostings": page(off, lim, size, ids)})

    return post, calls


try:
    fresh_pacer()
    post, calls = scripted_board(98, refuse_at=[0], headers={"Cf-Mitigated": "challenge"})
    poll_ats.requests.post = post
    got = poll_ats.fetch_workday(COMPANY)
    thr = got[0] if got and got[0].get("_throttled") else {}
    report(len(calls) == 1 and thr.get("_resume", {}).get("offset") == 0
           and "Cloudflare challenge" in thr.get("_error", ""),
           f"a 429 on the first page: one request, no wait, named as a challenge: {thr.get('_error')}")

    fresh_pacer()
    post, calls = scripted_board(98, refuse_at=[40])
    poll_ats.requests.post = post
    first = poll_ats.fetch_workday(COMPANY)
    res = first[0].get("_resume", {})
    report(first[0].get("_throttled") and res.get("offset") == 40 and len(res.get("out", [])) == 40
           and "Retry-After: none" in first[0]["_error"],
           f"a 429 mid-board hands back the 40 read so far and offset 40: {first[0].get('_error')}")
    del calls[:]
    second = poll_ats.fetch_workday(COMPANY, resume=res)
    ids = [j["id"] for j in second]
    report(calls == [40, 60, 80] and len(second) == 98 and len(set(ids)) == 98,
           f"the retry starts at the refused page and finishes the board: requests {calls}, read {len(second)}")

    # A posting added during the wait shifts later pages by one: the retry sees the 40th
    # posting again. The copy is dropped.
    fresh_pacer()
    post, calls = scripted_board(98, refuse_at=[40])
    poll_ats.requests.post = post
    res = poll_ats.fetch_workday(COMPANY)[0]["_resume"]
    shifted, _ = scripted_board(99, ids=lambda p: "new" if p == 0 else p - 1)
    poll_ats.requests.post = shifted
    second = poll_ats.fetch_workday(COMPANY, resume=res)
    ids = [j["id"] for j in second]
    report(len(second) == 98 and len(set(ids)) == 98,
           f"a shifted page after the wait doesn't double a posting: {len(second)} read, {len(set(ids))} distinct")
finally:
    poll_ats.requests.post, poll_ats._WD_PACER = real_post, real_pacer


# --- walk order (D71) ------------------------------------------------------------------
def wd(name, **kw):
    return dict({"name": name, "ats": "workday", "slug": name.lower(), "wd_host": f"{name.lower()}.wd1.x",
                 "wd_tenant": name.lower(), "wd_site": "S", "priority": "medium"}, **kw)


def reads_for(**last):
    return {poll_ats._workday_key(wd(n)): {"last_read": d} for n, d in last.items()}


boards = [wd("A"), wd("B", priority="low"), wd("C"), wd("D", priority="high"), wd("E", priority="low")]
order = [c["name"] for c in poll_ats._workday_walk_order(
    boards, reads_for(B="2026-12-01", C="2026-11-30", D="2026-12-01"))]
report(order == ["A", "E", "C", "D", "B"],
       f"walk order: never read first, then oldest; ties by priority, then watchlist order: {order}")


# --- the walk in _poll_order (D71) -----------------------------------------------------
def drive(companies, script, reads=None, per_board=1.0, start=0.0):
    """Walk _poll_order the way poll_all does. `script` maps a board name to the results
    of its successive reads ("read", "throttled", "error"); anything unscripted reads."""
    clock = Clock(start)
    state, seq = {}, []
    script = {k: list(v) for k, v in script.items()}
    for c, in_walk in poll_ats._poll_order(companies, state, reads, sleep=clock.sleep, clock=clock.now):
        seq.append((c["name"], in_walk))
        clock.t += per_board
        if in_walk:
            todo = script.get(c["name"]) or []
            state["result"] = todo.pop(0) if todo else "read"
    names = lambda key: [c["name"] for c in state.get(key, [])]
    return seq, state, clock.slept, names("not_reached")


gh = lambda n: {"name": n, "ats": "greenhouse", "slug": n.lower()}
mixed = [gh("G1"), wd("W1"), gh("G2"), wd("W2", lane="industrial"), wd("W3")]
seq, state, slept, nr = drive(mixed, {}, reads_for(W1="2026-12-02", W3="2026-11-30"))
report(seq == [("G1", False), ("G2", False), ("W2", False), ("W3", True), ("W1", True)]
       and slept == [] and nr == [] and "stopped" not in state,
       f"other boards first in watchlist order, a lane board stays there, then the walk oldest-first: {seq}")

five = [wd(f"W{i}") for i in range(5)]
seq, state, slept, nr = drive(five, {"W0": ["throttled", "read"]})
report([n for n, _ in seq] == ["W0", "W0", "W1", "W2", "W3", "W4"] and slept == [60],
       f"one 429: wait a minute, the same board again, then carry on: {[n for n, _ in seq]}, waits {slept}")

seq, state, slept, nr = drive(five, {"W0": ["throttled"] * 4})
report(slept == list(poll_ats.WORKDAY_BLOCK_WAITS) and state.get("stopped") == "4 429s in a row"
       and state.get("blocked", {}).get("name") == "W0" and nr == ["W1", "W2", "W3", "W4"],
       f"a dead day: waits {slept}, then stops ({state.get('stopped')}); the rest go first next run: {nr}")

seq, state, slept, nr = drive(five, {"W0": ["throttled", "read"], "W1": ["throttled", "read"]})
report(slept == [60, 60], f"a read resets the ladder: waits {slept}")

seq, state, slept, nr = drive(five, {"W0": ["throttled", "error"], "W1": ["throttled", "read"]})
report([n for n, _ in seq][:3] == ["W0", "W0", "W1"] and slept == [60, 180],
       f"a non-429 error moves on without a wait and without resetting the ladder: waits {slept}")

seq, state, slept, nr = drive(five, {}, per_board=poll_ats.WORKDAY_WALK_BUDGET / 2 + 1)
report([n for n, _ in seq] == ["W0", "W1"] and nr == ["W2", "W3", "W4"]
       and "budget ran out" in state.get("stopped", ""),
       f"the budget runs out: no board starts past it; not reached {nr}")

seq, state, slept, nr = drive(five, {"W1": ["throttled"]}, per_board=poll_ats.WORKDAY_WALK_BUDGET / 2 - 10)
report(slept == [] and state.get("blocked", {}).get("name") == "W1" and nr == ["W2", "W3", "W4"]
       and "would pass" in state.get("stopped", ""),
       f"a wait that would cross the budget ends the walk instead: {state.get('stopped')}")


# --- poll_all() on a made-up watchlist (D71) -------------------------------------------
# One Greenhouse board and five Workday boards. Alpha has never been read; Beta, Gamma, and
# Epsilon were read on earlier days, Gamma refuses every request, and a lane board is
# skipped. The walk should read Alpha, wait out Beta's 429 and finish Beta from the refused
# page, take four 429s from Gamma and stop, and leave Epsilon for the next run.
RUN = date(2026, 1, 15)
work = tempfile.mkdtemp(prefix="workday_walk_test_")
with open(poll_ats.WATCHLIST_PATH, encoding="utf-8") as f:
    wl = json.load(f)
wl["companies"] = [gh("Quokka Green"), wd("Alpha"), wd("Beta"), wd("Gamma"),
                   wd("Delta", lane="testlane"), wd("Epsilon")]
wl_path, seen_path = os.path.join(work, "watchlist.json"), os.path.join(work, "seen_jobs.json")
reads_path = os.path.join(work, "workday_reads.json")
with open(wl_path, "w", encoding="utf-8") as f:
    json.dump(wl, f, ensure_ascii=False)
with open(seen_path, "w") as f:
    json.dump({"jobs": {}}, f)
poll_ats.save_workday_reads(reads_for(Beta="2026-01-10", Gamma="2026-01-12", Epsilon="2026-01-13"),
                            reads_path)

posted = []
beta_refusals = [20]


def board_post(url, json=None, headers=None, timeout=None):
    tenant, off = url.split("/wday/cxs/")[1].split("/")[0], json["offset"]
    posted.append((tenant, off))
    if tenant == "gamma":
        return FakeResp({}, 429, {"Cf-Mitigated": "challenge"})
    if tenant == "beta" and beta_refusals and beta_refusals[0] == off:
        beta_refusals.pop(0)
        return FakeResp({}, 429, {"Cf-Mitigated": "challenge"})
    size = 30 if tenant == "beta" else 1
    posts = [{"title": "Plant Electrician", "externalPath": f"/job/{tenant}{off + i}",
              "locationsText": "Atlanta, GA", "postedOn": "Posted Today"}
             for i in range(max(0, min(json["limit"], size - off)))]
    return FakeResp({"total": size if off == 0 else 0, "jobPostings": posts})


fake_clock = Clock()
real_saved = (poll_ats.WATCHLIST_PATH, poll_ats.SEEN_JOBS_PATH, poll_ats.WORKDAY_READS_PATH,
              poll_ats.fetch_greenhouse)
gh_fetched = []
poll_ats.time = types.SimpleNamespace(sleep=fake_clock.sleep, monotonic=fake_clock.now)
poll_ats.requests.post = board_post
poll_ats.fetch_greenhouse = lambda slug, eu=False: gh_fetched.append(slug) or []
poll_ats.WATCHLIST_PATH, poll_ats.SEEN_JOBS_PATH, poll_ats.WORKDAY_READS_PATH = wl_path, seen_path, reads_path
poll_ats._WD_PACER = poll_ats._WorkdayPacer()      # real class, reads the fake clock above
try:
    res = poll_ats.poll_all(RUN)
finally:
    poll_ats.time, poll_ats.requests.post, poll_ats._WD_PACER = real_time, real_post, real_pacer
    (poll_ats.WATCHLIST_PATH, poll_ats.SEEN_JOBS_PATH, poll_ats.WORKDAY_READS_PATH,
     poll_ats.fetch_greenhouse) = real_saved
    shutil.rmtree(work, ignore_errors=True)

s = res["stats"]
reads = res.get("_workday_reads") or {}
key = lambda n: poll_ats._workday_key(wd(n))
block_waits = [w for w in fake_clock.slept if w >= 60]
report(gh_fetched == ["quokka green"] and posted[0][0] == "alpha",
       f"the Greenhouse board is read before any Workday request: {gh_fetched}, first post {posted[:1]}")
report([p for p in posted if p[0] == "beta"] == [("beta", 0), ("beta", 20), ("beta", 20)]
       and posted.count(("gamma", 0)) == 4 and not any(p[0] in ("delta", "epsilon") for p in posted),
       f"Alpha, then Beta resumed at the refused page, then Gamma four times; no Delta or Epsilon: {posted}")
report(block_waits == [60, 60, 180, 600], f"block waits {block_waits}")
report(len(res["errors"]) == 1 and res["errors"][0]["company"] == "Gamma"
       and "Cloudflare challenge" in res["errors"][0]["error"]
       and "walk stopped: 4 429s in a row" in res["errors"][0]["error"],
       f"only the refused board is an error: {[(e['company'], e['error']) for e in res['errors']]}")
report(s["workday_read"] == 2 and s["workday_429"] == 5 and s["workday_not_reached"] == 1
       and s["companies_polled"] == 4 and s["total_jobs_scanned"] == 31 and s["lane_skipped"] == 1,
       f"counts: read {s['workday_read']}, 429 {s['workday_429']}, not reached {s['workday_not_reached']}, "
       f"polled {s['companies_polled']}, scanned {s['total_jobs_scanned']}, lane {s['lane_skipped']}")
report(s.get("workday_walk", "").startswith("read 2 of 4 boards")
       and "1 refused, 1 not reached (first next run)" in s["workday_walk"]
       and "oldest unread last read 2026-01-13" in s["workday_walk"]
       and s["workday_walk"].endswith("stopped: 4 429s in a row")
       and s.get("workday_unread") == ["Epsilon (last read 2026-01-13)"],
       f"walk line: {s.get('workday_walk')}")
report(reads.get(key("Alpha"), {}).get("last_read") == "2026-01-15"
       and reads.get(key("Beta"), {}).get("last_read") == "2026-01-15"
       and reads.get(key("Gamma"), {}).get("last_read") == "2026-01-12"
       and reads.get(key("Gamma"), {}).get("last_429") == "2026-01-15"
       and reads.get(key("Epsilon"), {}).get("last_read") == "2026-01-13"
       and key("Delta") not in reads,
       f"read dates: Alpha and Beta today, Gamma keeps 01-12 with today's 429, Epsilon untouched")

# Saved and loaded back as written; a missing or broken file reads as empty.
work = tempfile.mkdtemp(prefix="workday_reads_test_")
try:
    p = os.path.join(work, "jobs", "workday_reads.json")
    poll_ats.save_workday_reads(reads, p)
    back = poll_ats.load_workday_reads(p)
    with open(p, "w") as f:
        f.write("{not json")
    broken = poll_ats.load_workday_reads(p)
    missing = poll_ats.load_workday_reads(os.path.join(work, "nope.json"))
finally:
    shutil.rmtree(work, ignore_errors=True)
report(back == reads and broken == {} and missing == {},
       "read dates round-trip; a missing or broken file reads as empty")

print(f"\n{checks - fails}/{checks} passed")
sys.exit(1 if fails else 0)
