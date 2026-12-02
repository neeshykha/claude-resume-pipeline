"""Checks for feed_asks.py against a scratch copy of the ask store. No network, no real data.

    .venv/bin/python pipeline/test_feed_asks.py

Every run sets ASKS_ROOT to a temp folder, which both asks.py and feed_asks.py read, so the real
store is never touched. The brief, watchlist, and tracker are made-up files in another temp
folder. The test skips when asks.py isn't installed at the path feed_asks.py would use.

Pinned here (D69):
  - today's asks are added once, to the right channel, with a dated default in the detail, and a
    fleet ask's key carries the ISO week;
  - a second run the same day adds nothing;
  - a confirm ask clears when its tracker row leaves plain `surfaced`, a fleet ask when its
    commit is pushed, and a manual-checks ask when the boards are read again;
  - an ask still open after its default date is expired as dropped, never answered;
  - a key the store has held is never added again, even after it closed;
  - the report-only mode writes nothing.
"""
import csv
import json
import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_asks as F  # noqa: E402

CASES = []
HEADER = ["applied_date", "company", "title", "url", "fit_score", "jd_coverage_pct", "stage", "outcome",
          "notes", "source_channel", "surfaced_date", "unmet_hard_reqs", "vendor_tool_named_in_jd",
          "hard_req_cap_trigger", "furthest_stage", "ic_scope", "his_verdict"]
URL = "https://jobs.example.com/zzq/123"
DAY = date(2026, 12, 2)


def case(fn):
    CASES.append(fn)
    return fn


class World:
    def __init__(self, stale_reads=True):
        self.tmp = tempfile.mkdtemp()
        self.jobs = os.path.join(self.tmp, "jobs")
        os.makedirs(self.jobs)
        os.environ["ASKS_ROOT"] = os.path.join(self.tmp, "asks")
        self.watchlist = os.path.join(self.tmp, "watchlist.json")
        self.outcomes = os.path.join(self.tmp, "outcomes.csv")
        self.read_on("2026-11-20" if stale_reads else "2026-12-01")
        self.row(stage="surfaced", verdict="")
        self.is_pushed = False

    def read_on(self, day):
        with open(self.watchlist, "w") as f:
            # the real shape: each list is an object with its companies under "companies"
            json.dump({"_blind_spot_companies": {"rotation_per_run": 3, "companies": [
                           {"name": "Zzq Co", "last_hit": f"{day} (direct read of the board): none"},
                           {"name": "Zzq Two", "last_hit": "2026-10-01 (web search): one role"}]},
                       "_unpollable_backlog_companies": {"frequency": "monthly", "companies": []}}, f)

    def row(self, stage, verdict):
        with open(self.outcomes, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=HEADER)
            w.writeheader()
            w.writerow({**dict.fromkeys(HEADER, ""), "company": "Zzq Co", "url": URL, "stage": stage, "his_verdict": verdict})

    def brief(self, day, asks):
        with open(os.path.join(self.jobs, f"brief_{day.isoformat()}.json"), "w") as f:
            json.dump({"note": "", "alerts": [], "picks": [], "asks": asks}, f)

    def run(self, day, apply=True):
        return F.feed(day, apply, jobs_dir=self.jobs, watchlist_path=self.watchlist,
                      outcomes_path=self.outcomes, asks_bin=F.asks_paths()[0],
                      store_path=os.path.join(os.environ["ASKS_ROOT"], "store.json"),
                      pushed=lambda sha: self.is_pushed)

    def store(self):
        try:
            with open(os.path.join(os.environ["ASKS_ROOT"], "store.json")) as f:
                return json.load(f)["asks"]
        except OSError:
            return {}


CONFIRM = {"kind": "confirm", "slug": URL, "ask": "Zzq Co: confirm remote from Georgia is fine before you send.",
           "link": URL, "clear_when": {"row_sent": URL}}
FLEET = {"kind": "fleet", "slug": "push-abc1234", "ask": "Run git push in resume_project.",
         "clear_when": {"pushed": "abc1234"}}
OUTCOME = {"kind": "outcome", "slug": "zzq-interview", "ask": "Zzq Co asked for interview times."}


@case
def adds_once_with_channels_defaults_and_week_keys():
    w = World()
    w.brief(DAY, [CONFIRM, FLEET])
    summary, _ = w.run(DAY)
    st = w.store()
    keys = sorted(st)
    want = sorted([f"jobs:confirm:{F.SLUG_RE.sub('-', URL.lower()).strip('-')}", "jobs:fleet:push-abc1234:2026-W49",
                   "jobs:manual:2026-W49"])
    chans = {k: st[k]["channel"] for k in st}
    ok = (keys == want and chans[want[1]] == "fleet" and chans[want[0]] == "follow-ups"
          and all("Default if unanswered by Wed Dec 16" in st[k]["detail"] for k in st)
          and summary.startswith("added 3"))
    again, _ = w.run(DAY)
    return ok and again.startswith("added 0") and "3 already" in again, (keys, chans, summary, again)


@case
def clears_on_sent_row_pushed_commit_and_new_read():
    w = World()
    w.brief(DAY, [CONFIRM, FLEET])
    w.run(DAY)
    w.row(stage="applied", verdict="sent_as_is")
    w.is_pushed = True
    w.read_on("2026-12-03")
    nxt = date(2026, 12, 3)
    summary, lines = w.run(nxt)
    statuses = sorted(r["status"] for r in w.store().values())
    return summary.startswith("added 0, cleared 3") and statuses == ["cleared"] * 3, (summary, lines, statuses)


@case
def expires_as_dropped_after_the_default_date_and_never_comes_back():
    w = World(stale_reads=False)
    w.brief(DAY, [OUTCOME])
    w.run(DAY)
    later = date(2026, 12, 17)                      # one day past the 14-day default
    w.brief(later, [OUTCOME])                       # the run keeps reporting it
    summary, _ = w.run(later)
    rec = w.store()["jobs:outcome:zzq-interview"]
    ok = rec["status"] == "dropped" and rec["closed"]["note"].startswith("expired: nothing is sent")
    again, _ = w.run(date(2026, 12, 18))
    return ok and "expired 1" in summary and again.startswith("added 0"), (summary, rec["status"], again)


@case
def manual_ask_only_when_reads_are_stale():
    fresh = World(stale_reads=False)
    fresh.brief(DAY, [])
    s1, _ = fresh.run(DAY)
    stale = World(stale_reads=True)
    stale.brief(DAY, [])
    s2, _ = stale.run(DAY)
    ask = stale.store().get("jobs:manual:2026-W49", {}).get("ask", "")
    return s1.startswith("added 0") and s2.startswith("added 1") and "Fri Nov 20" in ask, (s1, s2, ask)


@case
def bad_asks_are_counted_not_added():
    w = World(stale_reads=False)
    w.brief(DAY, [{"kind": "nope", "slug": "x", "ask": "y"}, {"kind": "confirm", "slug": "", "ask": "y"},
                  "not an object"])
    summary, lines = w.run(DAY)
    return "3 bad asks" in summary and not w.store(), (summary, lines)


@case
def report_only_writes_nothing():
    w = World()
    w.brief(DAY, [CONFIRM])
    summary, _ = w.run(DAY, apply=False)
    return (summary.startswith("would have added 2") and not w.store()
            and not os.path.exists(os.path.join(w.jobs, F.STATE_NAME))), summary


def main():
    if not os.path.exists(F.asks_paths()[0]):
        print("  [skip] asks.py is not installed here")
        return 0
    passed = 0
    for fn in CASES:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}"
        print(f"  [{'ok ' if ok else 'FAIL'}] {fn.__name__}" + (f"   {detail}" if not ok else ""))
        passed += bool(ok)
    print(f"  {passed}/{len(CASES)} passed")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
