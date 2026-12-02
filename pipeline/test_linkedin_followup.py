"""Unit-check linkedin_followup.select() ordering. No network, no real data files.

Added 2026-11-14 (D57). The sort key put company status first, so every card at
a never-resolved company ranked above every card at a rejected one. On that
day's run the 24-card cap deferred the strongest cards of the day: tier-1
support-operations roles at rejected companies, the only cards no other step
reads. Title tier and location now lead and status only breaks ties.

What is pinned here:
  - a tier-1 Atlanta card at a rejected company (status 2) outranks a tier-2c
    unknown-location card at a never-resolved company (status 0) under a cap of 1;
  - with tier and location equal, status still orders never-resolved, then
    aggregator, then rejected;
  - the one-per-(company, title) dedupe runs after the sort, so the copy that
    survives is the better-ranked one;
  - cards cut by the cap come back as deferred, and watchlist cards are skipped.

Every company and title below is made up. select() reads the enrollment queue
and outcomes.csv for its skip sets; both readers are replaced with empty sets.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linkedin_followup as L

L.unresolved_names = lambda: set()
L.tracked_roles = lambda: set()

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def _card(jid, company, title, tier, loc, status=None, aggregator=False):
    return {"job_id": jid, "company": company, "title": title, "tier_name": tier,
            "location_verdict": loc, "company_status": status or [],
            "aggregator": aggregator}


def _ids(cards):
    return [c["job_id"] for c in cards]


@case
def tier1_at_rejected_company_beats_tier2c_at_new_company():
    doc = {"cards": [
        _card("1", "Zzq Newco", "Systems Manager", "tier2c_tooling_systems", "unknown"),
        _card("2", "Zzq Oldco", "Support Operations Manager", "tier1_true_match",
              "atlanta", status=["rejected"]),
    ]}
    picked, deferred, _ = L.select(doc, set(), 1)
    ok = _ids(picked) == ["2"] and _ids(deferred) == ["1"] and picked[0]["_class"] == 2
    return ok, (_ids(picked), _ids(deferred))


@case
def status_breaks_ties_within_tier_and_location():
    doc = {"cards": [
        _card("r", "Zzq Rejected", "Technical Support Manager", "tier1_true_match",
              "remote", status=["rejected"]),
        _card("n", "Zzq Unknown", "Technical Support Manager", "tier1_true_match", "remote"),
    ], "aggregator_cards": [
        _card("a", "Zzq Reposter", "Technical Support Manager", "tier1_true_match",
              "remote", aggregator=True),
    ]}
    picked, _, _ = L.select(doc, set(), 10)
    return _ids(picked) == ["n", "a", "r"], _ids(picked)


@case
def dedupe_keeps_the_better_ranked_copy():
    doc = {"cards": [
        _card("far", "Zzq Dupe", "Support Engineering Manager", "tier1_true_match", "other"),
        _card("near", "Zzq Dupe", "Support Engineering Manager", "tier1_true_match", "atlanta"),
    ]}
    picked, deferred, _ = L.select(doc, set(), 10)
    return _ids(picked) == ["near"] and not deferred, (_ids(picked), _ids(deferred))


@case
def watchlist_skipped_and_overflow_deferred():
    doc = {"cards": [
        _card("w", "Zzq Watched", "Head of Support", "tier1_true_match", "atlanta",
              status=["watchlist"]),
        _card("1", "Zzq One", "Implementation Manager", "tier2_strong_overlap", "remote"),
        _card("2", "Zzq Two", "Implementation Manager", "tier2_strong_overlap", "us-national"),
        _card("3", "Zzq Three", "AI Deployment Lead", "tier2b_ai_wildcard", "remote"),
    ]}
    picked, deferred, skipped = L.select(doc, set(), 2)
    ok = (_ids(picked) == ["1", "2"] and _ids(deferred) == ["3"]
          and skipped["watchlist"] == 1)
    return ok, (_ids(picked), _ids(deferred), skipped)


# Pacer (D68 2026-12-01, D70 2026-12-02): reads spaced DELAY apart with jitter; a 429 waits
# COOLDOWN and retries the same id; a read resets the count of 429s in a row; the pacer stops after RETRIES 429s in a row or when the
# budget runs out, and once stopped it sends nothing. A fake clock, a fixed rand, and a
# scripted fetch stand in for the network, so nothing here sleeps.
class _Clock:
    def __init__(self):
        self.t = 0.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 1))
        self.t += s


def _pacer(script, rand=None, **kw):
    clock = _Clock()
    calls = []

    def fake_fetch(_session, jid):
        calls.append((jid, clock.t))
        clock.t += 1          # a read takes a second
        return dict(script.pop(0))

    kw.setdefault("delay", 20)
    kw.setdefault("jitter", 0.3)
    kw.setdefault("cooldown", 600)
    kw.setdefault("retries", 4)
    kw.setdefault("budget", 100000)
    p = L.Pacer(fetch_fn=fake_fetch, sleep=clock.sleep, clock=clock.now,
                rand=rand or (lambda: 0.5), **kw)
    return p, clock, calls


OK = {"body": "x" * 500}
RL = {"error": "429", "throttled": True}


@case
def pacer_spaces_reads_delay_apart():
    p, clock, calls = _pacer([OK, OK, OK])
    recs = [p.read(None, j) for j in ("a", "b", "c")]
    starts = [t for _, t in calls]
    ok = all("body" in r for r in recs) and starts == [0.0, 21.0, 42.0]
    return ok, starts


@case
def pacer_jitter_stays_within_its_bounds():
    # rand 0 gives the shortest gap (14 s of 20), rand 1 the longest (26 s)
    seq = iter([0.0, 1.0])
    p, clock, calls = _pacer([OK, OK, OK], rand=lambda: next(seq))
    [p.read(None, j) for j in ("a", "b", "c")]
    starts = [t for _, t in calls]
    return starts == [0.0, 15.0, 42.0], starts


@case
def pacer_waits_the_cooldown_after_each_429_and_retries_the_same_id():
    p, clock, calls = _pacer([RL, RL, RL, OK])
    rec = p.read(None, "a")
    ids = [j for j, _ in calls]
    ok = ("body" in rec and ids == ["a"] * 4 and clock.slept == [600, 600, 600]
          and p.throttles == 3 and p.streak == 0)
    return ok, (ids, clock.slept)


@case
def pacer_retries_right_after_a_cooldown():
    # the retry goes out when the cooldown ends, not a further gap later
    p, clock, calls = _pacer([RL, OK])
    p.read(None, "a")
    starts = [t for _, t in calls]
    return starts == [0.0, 601.0], starts


@case
def pacer_a_read_resets_the_count_of_429s_in_a_row():
    # three 429s, a read, three more: never four in a row, so the walk goes on
    p, clock, calls = _pacer([RL, RL, RL, OK, RL, RL, RL, OK])
    first, second = p.read(None, "a"), p.read(None, "b")
    ok = "body" in first and "body" in second and not p.stopped and p.throttles == 6
    return ok, (first, second, p.stopped)


@case
def pacer_stops_after_retries_429s_in_a_row():
    p, clock, calls = _pacer([RL, RL, RL, RL, OK])
    rec = p.read(None, "a")
    ok = (rec.get("throttled") and "4 429s" in rec.get("why", "") and len(calls) == 4
          and clock.slept == [600, 600, 600])
    return ok, (rec, len(calls), clock.slept)


@case
def pacer_stops_when_the_budget_would_run_out():
    # reads start at 0 s and 21 s; the third would start at 42 s, past a 30 s budget
    p, clock, calls = _pacer([OK, OK, OK, OK], budget=30)
    recs = [p.read(None, j) for j in ("a", "b", "c")]
    ok = ("body" in recs[0] and "body" in recs[1] and recs[2].get("throttled")
          and "budget" in recs[2]["why"] and len(calls) == 2)
    return ok, ([sorted(r) for r in recs], len(calls))


@case
def pacer_does_not_start_a_cooldown_it_cannot_finish():
    p, clock, calls = _pacer([RL, OK], budget=500)
    rec = p.read(None, "a")
    ok = rec.get("throttled") and "budget" in rec["why"] and len(calls) == 1 and not clock.slept
    return ok, (rec, clock.slept)


@case
def pacer_once_stopped_sends_nothing():
    p, clock, calls = _pacer([RL, RL, RL, RL, OK, OK])
    p.read(None, "a")
    rec = p.read(None, "b")
    ok = rec.get("throttled") and p.stopped and len(calls) == 4
    return ok, (rec, len(calls))


# One process, one pacer (D70): the walk reads his dashboard requests first, then the day's
# cards, and a pacer that stops on the cards leaves every card it didn't read unseen.
class _Marks:
    PATH, RETRY_LIMIT = "fake lead_marks.json", 3

    def __init__(self, chosen):
        self.chosen, self.stamped = chosen, {}

    def pending_requests(self, limit):
        return self.chosen[:limit], len(self.chosen)

    def stamp(self, stamps, today):
        self.stamped.update(stamps)
        return len(stamps)

    def note_retry(self, retry, today):
        return []


@case
def walk_reads_his_requests_first_under_one_pacer():
    import contextlib
    import io
    import json
    import tempfile
    date = "2026-01-05"
    marks = _Marks([{"job_id": "901", "company": "Zzq Asked", "title": "Support Operations Manager",
                     "loc": "remote", "tier": "tier1", "marked": "2026-01-04", "list": "weekly lead"}])
    saved = (L.JOBS, L.SEEN, sys.modules.get("lead_marks"))
    with tempfile.TemporaryDirectory() as tmp:
        L.JOBS, L.SEEN = tmp, os.path.join(tmp, "seen.json")
        sys.modules["lead_marks"] = marks
        try:
            with open(os.path.join(tmp, f"linkedin_cards_{date}.json"), "w", encoding="utf-8") as f:
                json.dump({"cards": [_card("902", "Zzq Card", "Technical Support Manager",
                                           "tier1_true_match", "remote")]}, f)
            p, clock, calls = _pacer([OK, RL, RL, RL, RL], retries=4)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = L.main(["--date", date], pacer=p)
            with open(L.SEEN, encoding="utf-8") as f:
                seen = json.load(f)
            with open(os.path.join(tmp, "jd_cache", f"{date}_requested", "manifest.json"), encoding="utf-8") as f:
                req = json.load(f)
            with open(os.path.join(tmp, "jd_cache", f"{date}_linkedin", "manifest.json"), encoding="utf-8") as f:
                walked = json.load(f)
        finally:
            L.JOBS, L.SEEN = saved[0], saved[1]
            if saved[2] is None:
                sys.modules.pop("lead_marks", None)
            else:
                sys.modules["lead_marks"] = saved[2]
    ids = [j for j, _ in calls]
    ok = (rc == 0 and ids == ["901", "902", "902", "902", "902"]
          and req["counts"]["fetched"] == 1 and marks.stamped == {"901": "ok"}
          and walked["counts"]["fetched"] == 0 and "901" in seen and "902" not in seen
          and walked["pacing"]["stopped"] == "4 429s in a row")
    return ok, (rc, ids, marks.stamped, sorted(seen), walked["pacing"])


def main():
    passed = 0
    for fn in CASES:
        ok, detail = fn()
        print(f"  [{'ok ' if ok else 'FAIL'}] {fn.__name__}" + (f"   {detail}" if not ok else ""))
        passed += bool(ok)
    print(f"  {passed}/{len(CASES)} passed")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
