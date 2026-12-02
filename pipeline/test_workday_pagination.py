"""Regression check for fetch_workday pagination (2026-09-11).

Workday's CXS API reports a board's real `total` only on the offset=0 page;
later pages answer total=0. The poller used to re-read `total` every page, so
it stopped after page two and read 40 postings from every board (JLL 40 of
2000, Stord 40 of 98). These cases fake the API and count what gets read.
"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import poll_ats

COMPANY = {"wd_host": "x.wd1.myworkdayjobs.com", "wd_tenant": "x", "wd_site": "X_Careers"}
CAP = poll_ats.WORKDAY_MAX_POSTINGS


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


def fake_board(size, later_total):
    """A board of `size` postings. `later_total` is what pages after the first
    report as total: 0 is real Workday behavior, "same" echoes the real count
    (what Palo Alto Networks' tenant happened to do)."""
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        off, lim = json["offset"], json["limit"]
        calls.append(off)
        n = max(0, min(lim, size - off))
        posts = [{"title": f"Job {off + i}", "externalPath": f"/job/{off + i}",
                  "locationsText": "Atlanta, GA", "postedOn": "Posted Today"}
                 for i in range(n)]
        total = size if (off == 0 or later_total == "same") else later_total
        return FakeResp({"total": total, "jobPostings": posts})

    return post, calls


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

real_post, real_time = poll_ats.requests.post, poll_ats.time
poll_ats.time = types.SimpleNamespace(sleep=lambda s: None)
fails = 0
try:
    for size, later, want_read, want_calls, why in CASES:
        post, calls = fake_board(size, later)
        poll_ats.requests.post = post
        got = poll_ats.fetch_workday(COMPANY)
        errs = [j["_error"] for j in got if "_error" in j]
        ok = not errs and len(got) == want_read and len(calls) == want_calls
        if not ok:
            fails += 1
        print(f"{'PASS' if ok else 'FAIL'}  size={size:<5} later={str(later):<5} "
              f"read={len(got):<4} (want {want_read})  requests={len(calls)} "
              f"(want {want_calls})  {why}" + (f"  ERROR {errs[0]}" if errs else ""))
finally:
    poll_ats.requests.post, poll_ats.time = real_post, real_time


# --- 429 handling (2026-12-01, D68) ---------------------------------------------------
# A 429 waits Retry-After (default WORKDAY_429_WAIT, capped at WORKDAY_429_MAX_WAIT) and
# retries the same page once; a second 429 returns a _throttled error so poll_all sets the
# board aside for its retry pass. _poll_order runs that pass after the cooldown, within
# the budget, and stops early when the first few retries are all throttled again.

def throttled_board(size, script):
    """A board whose requests answer, in order, with the statuses in `script` (429 entries
    carry their Retry-After), then 200s."""
    calls, script = [], list(script)

    def post(url, json=None, headers=None, timeout=None):
        off, lim = json["offset"], json["limit"]
        calls.append(off)
        if script:
            status, after = script.pop(0)
            if status == 429:
                return FakeResp({}, 429, {"Retry-After": after} if after is not None else {})
        n = max(0, min(lim, size - off))
        posts = [{"title": f"Job {off + i}", "externalPath": f"/job/{off + i}",
                  "locationsText": "Atlanta, GA", "postedOn": "Posted Today"} for i in range(n)]
        return FakeResp({"total": size if off == 0 else 0, "jobPostings": posts})

    return post, calls


slept = []
poll_ats.time = types.SimpleNamespace(sleep=lambda s: slept.append(s))
T_CASES = [
    # (size, script, want_read, want_calls, want_throttled, want_sleep, why)
    (45, [(200, None), (429, "5")], 45, 4, False, 5.0, "one 429 mid-board: wait Retry-After, retry the page, read all"),
    (45, [(429, None)], 45, 4, False, poll_ats.WORKDAY_429_WAIT, "no Retry-After: the default wait"),
    (45, [(429, "300")], 45, 4, False, poll_ats.WORKDAY_429_MAX_WAIT, "a long Retry-After is capped"),
    (45, [(429, "Wed, 21 Oct 2026 07:28:00 GMT")], 45, 4, False, poll_ats.WORKDAY_429_WAIT,
     "a date Retry-After falls back to the default"),
    (45, [(429, "5"), (429, "5")], 0, 2, True, 5.0, "two 429s on one page: set aside, nothing read"),
    # streak 2 means the two boards before this one were throttled: no wait, one request
    (45, [(429, "5")], 0, 1, True, None, "after two throttled boards in a row: set aside at once"),
]
try:
    for size, script, want_read, want_calls, want_thr, want_sleep, why in T_CASES:
        slept.clear()
        poll_ats._WD_STREAK["n"] = poll_ats.WORKDAY_FAST_FAIL_AFTER if want_sleep is None else 0
        post, calls = throttled_board(size, script)
        poll_ats.requests.post = post
        got = poll_ats.fetch_workday(COMPANY)
        thr = bool(got and got[0].get("_throttled"))
        read = 0 if thr else len(got)
        ok = (thr == want_thr and read == want_read and len(calls) == want_calls
              and (slept == [] if want_sleep is None else want_sleep in slept))
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  429: read={read} requests={len(calls)} "
              f"throttled={thr} slept={slept}  {why}")
finally:
    poll_ats.requests.post, poll_ats.time = real_post, real_time
    poll_ats._WD_STREAK["n"] = 0


class Clock:
    def __init__(self, t=0.0):
        self.t, self.slept = t, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s))
        self.t += s


def drive(n_first, throttled, retry_results, last_429_at, now_at_end, per_board=1.0):
    """Walk _poll_order the way poll_all does: first-pass boards named in `throttled` are
    set aside; on the retry pass each board's result comes from `retry_results` (True read,
    False throttled again). Returns (retry boards yielded, abandoned, clock)."""
    clock = Clock()
    companies = [{"name": f"B{i}"} for i in range(n_first)]
    deferred, state, retried = [], {}, []
    results = list(retry_results)
    for c, is_retry in poll_ats._poll_order(companies, deferred, state, sleep=clock.sleep, clock=clock.now):
        clock.t += per_board
        if not is_retry:
            if c["name"] in throttled:
                deferred.append(c)
                state["last_429"] = last_429_at
            if c is companies[-1]:
                clock.t = now_at_end
            continue
        retried.append(c["name"])
        if results.pop(0):
            state["retry_ok"] = state.get("retry_ok", 0) + 1
    return retried, [c["name"] for c in state.get("abandoned", [])], clock


O_CASES = []
r, a, c = drive(4, set(), [], 0, 10)
O_CASES.append((r == [] and a == [] and c.slept == [], "nothing throttled: no retry pass, no wait", (r, a, c.slept)))
r, a, c = drive(5, {"B1", "B3"}, [True, True], last_429_at=100, now_at_end=150)
O_CASES.append((r == ["B1", "B3"] and a == [] and c.slept == [70], "waits out the cooldown, then retries each set-aside board", (r, a, c.slept)))
r, a, c = drive(6, {"B0", "B1", "B2", "B3", "B4"}, [False, False, False, True, True], 0, 500)
O_CASES.append((r == ["B0", "B1", "B2"] and a == ["B3", "B4"] and c.slept == [],
                "first three retries all throttled: stop, the rest are abandoned", (r, a, c.slept)))
r, a, c = drive(6, {"B0", "B1", "B2", "B3"}, [True, False, False, False], 0, 500,
                per_board=poll_ats.WORKDAY_RETRY_BUDGET / 2 + 1)
# each retried board takes just over half the budget, so the third is never started
O_CASES.append((r == ["B0", "B1"] and a == ["B2", "B3"], "the retry budget runs out partway", (r, a, c.slept)))
for ok, why, detail in O_CASES:
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  order: {why}" + ("" if ok else f"  got {detail}"))

total = len(CASES) + len(T_CASES) + len(O_CASES)
print(f"\n{total - fails}/{total} passed")
sys.exit(1 if fails else 0)
