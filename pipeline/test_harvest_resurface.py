"""Unit-check the resurface path: a rejected company a strong LinkedIn card names again.

    .venv/bin/python pipeline/test_harvest_resurface.py

Added 2026-11-29. Every harvest rejection short of a verdict on the company carries
recheck_if_resurfaced=true, and nothing read it: harvest_linkedin.py queued only
companies it had never seen, and harvest_ats.py skipped any name it knew. The pieces:

  - rejections.py says what a record is and which boards it names.
  - harvest_linkedin.resurface_picks() chooses which rejected companies to queue
    again, and resurface_entry() writes the pending entry.
  - harvest_ats.py lets that entry past its already-known skip under
    --from-pending and probes the record's boards before walking the name.

No network: assess() runs against test_harvest_cheap_walk's fake `requests`, and
main() runs against temp copies of both data files with assess() replaced. Every
company name is invented.
"""
import contextlib
import copy
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import harvest_ats as H  # noqa: E402
import harvest_linkedin as HL  # noqa: E402
import rejections as R  # noqa: E402
import test_harvest_cheap_walk as W  # noqa: E402  (the fake requests and matcher)

FIT, NOFIT, LOC = W.FIT, W.NOFIT, "Remote - USA"

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


# --- rejections.py --------------------------------------------------------------

def rec(name="Brevik", **kw):
    r = {"name": name, "ats": None, "slug": None, "rejected_date": "2026-10-01",
         "recheck_if_resurfaced": True, "reason": ""}
    r.update(kw)
    return r


NO_FIT = rec(ats="ashby", slug="brevik",
             reason="Board resolves and is live (40 jobs) but ZERO qualifying fit-titles")
EMPTY = rec(ats="greenhouse", slug="brevik",
            reason="Board RESOLVED at greenhouse/brevik but returned ZERO jobs, so there")
HAND = rec(ats="greenhouse", slug="brevikinc",
           reason="Board live (65 jobs) but the open roles are all warehouse operations")
FROZEN = rec(ats="ashby", slug="brevik", frozen_board=True, newest_posting="2026-08-01",
             reason="BOARD LOOKS FROZEN, not enrolled.")
COLLISION = rec(collision_board="greenhouse/brevik", collision_suspected=True,
                unpollable=True, card_title="Implementation Manager",
                reason="PROBABLE NAME COLLISION.")
THROTTLED = rec(throttled=True, reason="UNRESOLVED ON RATE LIMIT, not on evidence.")
TIMED_OUT = rec(timed_out=True, reason="UNRESOLVED ON TIMEOUT, not on evidence.")
NO_BOARD = rec(unpollable=True, reason="No board resolved: no deterministic name-variant")
SUPERSEDED = rec(ats="ashby", slug="brevik", superseded_by_enrollment="2026-11-02",
                 recheck_if_resurfaced=False, reason="SUPERSEDED 2026-11-02: re-probed")


@case
def each_record_shape_reads_as_its_kind():
    got = {k: R.kind(r) for k, r in (("no_fit", NO_FIT), ("empty_board", EMPTY),
                                     ("hand", HAND), ("frozen", FROZEN),
                                     ("collision", COLLISION), ("throttled", THROTTLED),
                                     ("timed_out", TIMED_OUT), ("no_board", NO_BOARD),
                                     ("superseded", SUPERSEDED))}
    return all(k == v for k, v in got.items()), got


@case
def no_note_claims_no_board_unless_none_was_found():
    """The bug this fixes: every rejection read 'no ATS board'. Only no_board may."""
    notes = {R.kind(r): R.note(r) for r in (NO_FIT, EMPTY, HAND, FROZEN, COLLISION,
                                            THROTTLED, TIMED_OUT, NO_BOARD, SUPERSEDED)}
    leaks = [k for k, n in notes.items() if "no ATS board" in n and k != "no_board"]
    ok = (not leaks and "no fit titles" in notes["no_fit"] and "rate-limited" in notes["throttled"]
          and "looked frozen" in notes["frozen"] and "2026-08-01" in notes["frozen"]
          and "greenhouse/brevik" in notes["collision"] and "no jobs" in notes["empty_board"]
          and "by hand" in notes["hand"] and "enrolled 2026-11-02" in notes["superseded"])
    return ok, notes


@case
def a_superseded_record_is_never_the_live_one():
    newer_but_superseded = dict(SUPERSEDED, rejected_date="2026-11-01")
    ok = (R.live([NO_FIT, newer_but_superseded]) is NO_FIT
          and R.live([SUPERSEDED]) is None and R.live([]) is None
          and R.live([NO_FIT, dict(THROTTLED, rejected_date="2026-11-20")])["rejected_date"]
          == "2026-11-20")
    return ok, None


@case
def recorded_boards_trust_the_record_and_suspect_a_collision():
    ok = (R.recorded_boards(NO_FIT) == [("ashby", "brevik", "own")]
          and R.recorded_boards(COLLISION) == [("greenhouse", "brevik", "suspect")]
          and R.recorded_boards(THROTTLED) == [] and R.recorded_boards(SUPERSEDED) == [])
    return ok, (R.recorded_boards(NO_FIT), R.recorded_boards(COLLISION))


# --- assess(): the record's boards before the walk --------------------------------

def run(name, boards, recorded=(), card_title=None):
    fake = W.FakeRequests(boards)
    real = H.requests
    H.requests = fake
    H._SERVICE_LAST_HIT.clear()
    try:
        res = H.assess(name, W.FakeMatcher(), W.never_excluded, set(),
                       skip_workday=True, skip_comeet=True, budget_seconds=0,
                       recorded=recorded, card_title=card_title)
        return res, fake
    finally:
        H.requests = real


@case
def a_board_the_walk_cannot_derive_is_reached_from_the_record():
    """The 2026-11-29 shape: the company's board sits under '<brand>medical', which no
    slug variant of the bare brand produces. Without the record the walk finds
    nothing; with it, the board answers first and the walk never re-probes it."""
    boards = {("greenhouse", "brevikmedical"): [(FIT, LOC)]}
    blind, _ = run("Brevik", boards)
    res, fake = run("Brevik", boards, recorded=[("greenhouse", "brevikmedical", "own")])
    hits = [e for e in fake.log if (e[0], e[1]) == ("greenhouse", "brevikmedical")]
    ok = (blind is None and (res["ats"], res["slug"]) == ("greenhouse", "brevikmedical")
          and res["recorded_board"] == "own" and len(hits) == 1)
    return ok, (blind, res, len(hits))


@case
def a_no_fit_board_on_record_is_held_while_the_walk_goes_on():
    """A no-fit board on record may itself have been another company's answer, so it
    can't end the walk; a fit board found under the name wins and says what it
    passed over."""
    res, _ = run("Brevik", {("smartrecruiters", "brevikinc"): [(NOFIT, LOC)],
                            ("ashby", "brevik"): [(FIT, LOC)]},
                 recorded=[("smartrecruiters", "brevikinc", "own")])
    ok = ((res["ats"], res["slug"]) == ("ashby", "brevik")
          and res.get("passed_over") == "smartrecruiters/brevikinc")
    return ok, res


@case
def a_no_fit_board_on_record_is_still_the_answer_when_nothing_beats_it():
    res, _ = run("Brevik", {("greenhouse", "brevikmedical"): [(NOFIT, LOC)]},
                 recorded=[("greenhouse", "brevikmedical", "own")])
    ok = res is not None and (res["ats"], res["slug"], res["strong"]) == (
        "greenhouse", "brevikmedical", [])
    return ok, res


@case
def a_collision_board_is_taken_only_when_the_cards_role_is_on_it():
    boards = {("greenhouse", "brevikusa"): [("Implementation Manager", LOC), (NOFIT, LOC)]}
    rec_ = [("greenhouse", "brevikusa", "suspect")]
    taken, _ = run("Brevik", boards, recorded=rec_, card_title="Implementation Manager")
    other, _ = run("Brevik", boards, recorded=rec_, card_title="Head of Support")
    untitled, _ = run("Brevik", boards, recorded=rec_)
    empty, _ = run("Brevik", {("greenhouse", "brevikusa"): []}, recorded=rec_,
                   card_title="Implementation Manager")
    ok = (taken is not None and (taken["ats"], taken["slug"]) == ("greenhouse", "brevikusa")
          and other is None and untitled is None and empty is None)
    return ok, (taken, other, untitled, empty)


@case
def a_collision_board_the_walk_reaches_keeps_the_walks_rules():
    """The record's suspicion must not make the walk stricter. A collision board under
    the bare name that now carries fit titles (but not the card's role) is still
    found by the walk and returned, as it would have been with no record at all;
    the shape of a big board that cut the card's role off at its posting cap."""
    boards = {("greenhouse", "brevik"): [(FIT, LOC), (NOFIT, LOC)]}
    plain, _ = run("Brevik", boards)
    res, fake = run("Brevik", boards, recorded=[("greenhouse", "brevik", "suspect")],
                    card_title="Head of Support")
    ok = (res is not None and (res["ats"], res["slug"]) == ("greenhouse", "brevik")
          and res["strong"] and res.get("recorded_board") is None
          and (plain["ats"], plain["slug"]) == (res["ats"], res["slug"]))
    return ok, (plain, res)


@case
def a_board_read_by_hand_is_taken_outright():
    res, _ = run("Brevik", {("greenhouse", "brevikusa"): [(NOFIT, LOC)],
                            ("ashby", "brevik"): [(FIT, LOC)]},
                 recorded=[("greenhouse", "brevikusa", "given")])
    ok = (res["ats"], res["slug"], res["recorded_board"]) == ("greenhouse", "brevikusa", "given")
    return ok, res


@case
def a_recorded_board_on_an_unprobeable_ats_is_left_to_the_walk():
    """Workday and Comeet boards can't be re-read from ats/slug alone."""
    res, fake = run("Brevik", {}, recorded=[("workday", "brevik", "own"),
                                            ("comeet", "brevik", "own")])
    ok = res is None and not any(e[0] in ("workday", "comeet") for e in fake.log)
    return ok, res


# --- harvest_linkedin: which rejected companies get queued again ------------------

def _grader(rejected=(), pending=(), enrolled=()):
    """A Grader over the live title config and an invented queue, no companies."""
    with open(os.path.join(HERE, "watchlist_companies.json"), encoding="utf-8") as f:
        wl = copy.deepcopy(json.load(f))
    wl["companies"] = []
    for block in ("_blind_spot_companies", "_feed_companies", "_unpollable_backlog_companies"):
        if isinstance(wl.get(block), dict):
            wl[block]["companies"] = []
    queue = {"pending": list(pending), "enrolled": list(enrolled), "rejected": list(rejected)}
    return HL.Grader(wl, queue)


def _body(cards):
    blocks = [f"{t}\n{c}\n{loc}\nView job: https://www.linkedin.com/comm/jobs/view/{jid}/?trk=x"
              for t, c, loc, jid in cards]
    return ("Your job alert for support operations manager in Atlanta\n\n"
            "New jobs match your preferences.\n\n"
            + f"\n\n{'-' * 57}\n\n".join(blocks)
            + "\n\nSee all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/?x=y\n")


TODAY = dt.date(2026, 11, 29)


def _harvest(cards, grader):
    records = [{"id": "m1", "thread_id": "t1", "sender": HL.JOB_SENDERS[0], "subject": "alert",
                "date": "2026-11-29T06:00:00Z", "body": _body(cards), "source": "fixture"}]
    return HL.harvest(records, grader, TODAY,
                      {"query": "q", "window_used": "2d", "input_mode": "fixture"})


STRONG = "Support Operations Manager"


@case
def a_strong_card_at_a_rejected_company_queues_a_recheck():
    old = dict(NO_FIT, name="Brevik", source="BuiltIn", first_seen="2026-09-30")
    res = _harvest([(STRONG, "Brevik", "Atlanta, GA", "5552000001")], _grader([old]))
    pend = [e for e in res["pending_entries"] if e.get("resurfaced")]
    e = pend[0] if pend else {}
    ok = (len(pend) == 1 and e["name"] == "Brevik" and e["source"] == "BuiltIn"
          and e["first_seen"] == "2026-09-30" and e["card_title"] == STRONG
          and e["card_job_id"] == "5552000001" and e["needs_ats_resolution"]
          and e["resurfaced"] == {"date": "2026-11-29", "kind": "no_fit",
                                  "rejected_date": "2026-10-01", "card_company": "Brevik"}
          and res["counters"]["rechecks_queued"] == ["Brevik (no_fit, rejected 2026-10-01)"]
          and res["counters"]["newly_queued"] == 0)
    return ok, e


@case
def the_pending_entry_carries_the_rejections_name_not_the_cards():
    """with_provenance() supersedes on the exact name, so the re-check has to run under
    the name the old record is filed as, or the two would stand side by side."""
    old = dict(NO_FIT, name="Brevik Inc.")
    res = _harvest([(STRONG, "Brevik", "Atlanta, GA", "5552000002")], _grader([old]))
    pend = [e for e in res["pending_entries"] if e.get("resurfaced")]
    ok = (len(pend) == 1 and pend[0]["name"] == "Brevik Inc."
          and pend[0]["resurfaced"]["card_company"] == "Brevik")
    return ok, pend


@case
def what_is_not_rechecked():
    """A weak card, a rejection that asked for no re-check, a recent one, a superseded
    one, and a company already queued or enrolled: none of these queue a re-check."""
    cards = [("Account Executive", "Ostravik", "Atlanta, GA", "5552000010"),
             (STRONG, "Quillon", "Atlanta, GA", "5552000011"),
             (STRONG, "Marrowby", "Atlanta, GA", "5552000012"),
             (STRONG, "Corvane", "Atlanta, GA", "5552000013"),
             (STRONG, "Velquist", "Atlanta, GA", "5552000014"),
             (STRONG, "Halvern", "Atlanta, GA", "5552000015")]
    grader = _grader(
        rejected=[dict(NO_FIT, name="Ostravik"),
                  dict(NO_FIT, name="Quillon", recheck_if_resurfaced=False),
                  dict(NO_FIT, name="Marrowby", rejected_date="2026-11-20"),
                  dict(SUPERSEDED, name="Corvane"),
                  dict(NO_FIT, name="Velquist"), dict(NO_FIT, name="Halvern")],
        pending=[{"name": "Velquist", "needs_ats_resolution": True}],
        enrolled=[{"name": "Halvern", "ats": "ashby", "slug": "halvern"}])
    res = _harvest(cards, grader)
    pend = [e["name"] for e in res["pending_entries"] if e.get("resurfaced")]
    c = res["counters"]
    ok = (pend == [] and c["rechecks_too_recent"] == ["Marrowby (no_fit, rejected 2026-11-20)"]
          and not any(e["name"] == "Velquist" for e in res["pending_entries"]))
    return ok, (pend, c["rechecks_too_recent"])


@case
def rechecks_are_capped_and_ordered_board_on_record_first():
    names = ["Brevik", "Ostravik", "Quillon", "Marrowby", "Corvane", "Velquist", "Halvern"]
    kinds = [THROTTLED, NO_BOARD, TIMED_OUT, NO_FIT, FROZEN, COLLISION, HAND]
    cards = [(STRONG, n, "Atlanta, GA", f"555200002{i}") for i, n in enumerate(names)]
    res = _harvest(cards, _grader([dict(k, name=n) for n, k in zip(names, kinds)]))
    pend = [e["name"] for e in res["pending_entries"] if e.get("resurfaced")]
    c = res["counters"]
    want = ["Marrowby", "Halvern", "Corvane", "Velquist", "Quillon"]
    ok = (pend == want and len(pend) == HL.MAX_RESURFACED_PER_RUN
          and [x.split(" (")[0] for x in c["rechecks_cap_deferred"]] == ["Ostravik", "Brevik"])
    return ok, (pend, c["rechecks_cap_deferred"])


@case
def a_card_name_matching_two_rejected_companies_is_not_guessed():
    grader = _grader([dict(NO_FIT, name="Brevik Analytics"), dict(NO_FIT, name="Brevik Health")])
    res = _harvest([(STRONG, "Brevik", "Atlanta, GA", "5552000030")], grader)
    pend = [e for e in res["pending_entries"] if e.get("resurfaced")]
    ok = pend == [] and res["counters"]["rechecks_ambiguous_name"] == ["Brevik"]
    return ok, res["counters"]["rechecks_ambiguous_name"]


# --- harvest_ats.main(): the queued re-check runs, and supersedes ------------------

NAME = "Zzq Resurface Fixture Co"


def _run_main(argv, assess_result, pending=(), rejected=(), enrolled=()):
    """main() against TEMP copies of both data files, pending cleared and seeded.

    assess() is replaced by a recorder returning `assess_result`. Returns what
    main() printed, the assess calls (name, kwargs), its exit code, and the
    fixture name's records read back.
    """
    tmp = tempfile.mkdtemp(prefix="harvest_resurface_test_")
    saved = (H.WATCHLIST, H.QUEUE, H.assess, sys.argv)
    calls = []
    try:
        wl_path = os.path.join(tmp, "watchlist_companies.json")
        q_path = os.path.join(tmp, "enrollment_candidates.json")
        shutil.copyfile(saved[0], wl_path)
        shutil.copyfile(saved[1], q_path)
        with open(q_path, encoding="utf-8") as f:
            q = json.load(f)
        q["pending"] = list(pending)
        q.setdefault("rejected", []).extend(rejected)
        q.setdefault("enrolled", []).extend(enrolled)
        with open(q_path, "w", encoding="utf-8") as f:
            json.dump(q, f, indent=2)
            f.write("\n")
        H.WATCHLIST, H.QUEUE = wl_path, q_path

        def fake_assess(name, *_a, **kw):
            calls.append((name, kw))
            return assess_result
        H.assess = fake_assess
        sys.argv = ["harvest_ats.py", *argv]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = H.main()
        with open(wl_path, encoding="utf-8") as f:
            wl = json.load(f)
        with open(q_path, encoding="utf-8") as f:
            q = json.load(f)

        def mine(rows):
            return [r for r in rows if str(r.get("name", "")).lower() == NAME.lower()]
        return {"out": out.getvalue(), "calls": calls, "rc": rc,
                "watchlist": mine(wl["companies"]), "enrolled": mine(q.get("enrolled", [])),
                "rejected": mine(q.get("rejected", [])), "pending": mine(q.get("pending", []))}
    finally:
        H.WATCHLIST, H.QUEUE, H.assess, sys.argv = saved
        shutil.rmtree(tmp, ignore_errors=True)


OLD = dict(NO_FIT, name=NAME, ats="ashby", slug="zzq-fixture", source="LinkedIn alert",
           first_seen="2026-10-01")


def _resurfaced_pending(**kw):
    e = {"name": NAME, "ats": None, "slug": None, "source": "LinkedIn alert",
         "first_seen": "2026-10-01", "needs_ats_resolution": True,
         "why": "LinkedIn alert 2026-11-29: Support Operations Manager [Atlanta, GA]",
         "resurfaced": {"date": "2026-11-29", "kind": "no_fit", "rejected_date": "2026-10-01",
                        "card_company": NAME},
         "card_title": STRONG, "card_job_id": "5552000040",
         "card_url": "https://www.linkedin.com/jobs/view/5552000040/",
         "manual_review": True, "manual_review_why": "Support Operations Manager -- tier1"}
    e.update(kw)
    return e


def _fit_result(**kw):
    r = {"ats": "ashby", "slug": "zzq-fixture", "total": 12,
         "strong": [(STRONG, "Atlanta, GA", "tier1_true_match")], "titles": [STRONG],
         "recorded_board": "own"}
    r.update(kw)
    return r


@case
def a_queued_recheck_is_probed_with_the_records_board_first():
    got = _run_main(["--from-pending", "--apply"], _fit_result(),
                    pending=[_resurfaced_pending()], rejected=[OLD])
    name, kw = got["calls"][0] if got["calls"] else (None, {})
    enrolled = got["enrolled"][0] if got["enrolled"] else {}
    old = got["rejected"][0] if got["rejected"] else {}
    wl = got["watchlist"][0] if got["watchlist"] else {}
    ok = (name == NAME and kw.get("recorded") == [("ashby", "zzq-fixture", "own")]
          and kw.get("card_title") == STRONG
          and enrolled.get("resurfaced_recheck") == "2026-11-29"
          and enrolled.get("first_seen") == "2026-10-01"
          and "re-check of the board on its rejection record" in wl.get("enrolled_via", "")
          and old.get("superseded_by_enrollment") and old.get("recheck_if_resurfaced") is False
          and got["pending"] == [])
    return ok, (kw, enrolled, wl.get("enrolled_via"), got["pending"])


@case
def a_recheck_that_still_finds_no_fit_replaces_the_old_rejection():
    """And the collision rule still holds: the same no-fit board without the card's
    role on it is written as a probable collision, as for any LinkedIn-sourced name."""
    nofit = _fit_result(strong=[], titles=[STRONG + " (contract, Lisbon)"])
    got = _run_main(["--from-pending", "--apply"], nofit,
                    pending=[_resurfaced_pending()], rejected=[OLD])
    recs = got["rejected"]
    r = recs[0] if recs else {}
    other = _run_main(["--from-pending", "--apply"], nofit,
                      pending=[_resurfaced_pending(card_title="Head of Support")], rejected=[OLD])
    c = other["rejected"][0] if other["rejected"] else {}
    ok = (len(recs) == 1 and R.kind(r) == "no_fit"
          and r.get("rejected_date") == dt.date.today().isoformat()
          and r.get("resurfaced_recheck") == "2026-11-29" and "superseded_note" in r
          and got["pending"] == []
          and len(other["rejected"]) == 1 and R.kind(c) == "collision"
          and c.get("collision_board") == "ashby/zzq-fixture")
    return ok, (recs, other["rejected"])


@case
def an_ordinary_pending_entry_for_a_rejected_company_is_still_skipped():
    """Only an entry harvest_linkedin.py marked `resurfaced` gets past the skip."""
    plain = {k: v for k, v in _resurfaced_pending().items() if k != "resurfaced"}
    got = _run_main(["--from-pending", "--apply"], _fit_result(), pending=[plain], rejected=[OLD])
    ok = got["calls"] == [] and "already known, skipped" in got["out"] and got["enrolled"] == []
    return ok, got["calls"]


@case
def a_recheck_for_a_company_enrolled_since_is_dropped_not_probed():
    got = _run_main(["--from-pending", "--apply"], _fit_result(),
                    pending=[_resurfaced_pending()], rejected=[OLD],
                    enrolled=[{"name": NAME, "ats": "ashby", "slug": "zzq-fixture",
                               "enrolled_date": "2026-11-28"}])
    ok = got["calls"] == [] and got["pending"] == [] and "dropped from pending" in got["out"]
    return ok, got["out"][-300:]


@case
def a_names_run_also_tries_the_board_on_record():
    """--names re-runs (Step 6.7's recheck, a hand re-run) get the same first probe."""
    got = _run_main(["--names", NAME], _fit_result(), rejected=[OLD])
    kw = got["calls"][0][1] if got["calls"] else {}
    ok = kw.get("recorded") == [("ashby", "zzq-fixture", "own")] and "probing first: ashby/zzq-fixture" in got["out"]
    return ok, kw


@case
def board_goes_first_and_only_with_one_name():
    one = _run_main(["--names", NAME, "--board", "greenhouse/zzqusa"],
                    _fit_result(ats="greenhouse", slug="zzqusa", recorded_board="given"),
                    rejected=[OLD])
    kw = one["calls"][0][1] if one["calls"] else {}
    two = _run_main(["--names", NAME, "Other Co", "--board", "greenhouse/zzqusa"], None)
    bad = _run_main(["--names", NAME, "--board", "workday/zzq"], None)
    ok = (kw.get("recorded") == [("greenhouse", "zzqusa", "given"), ("ashby", "zzq-fixture", "own")]
          and two["rc"] == 2 and two["calls"] == [] and bad["rc"] == 2 and bad["calls"] == [])
    return ok, (kw.get("recorded"), two["rc"], bad["rc"])


def main():
    passed = 0
    for fn in CASES:
        ok, detail = fn()
        print(f"  [{'ok ' if ok else 'FAIL'}] {fn.__name__}"
              + (f"   {detail}" if not ok else ""))
        passed += bool(ok)
    print(f"  {passed}/{len(CASES)} passed")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
