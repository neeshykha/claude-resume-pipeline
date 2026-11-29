"""What a harvest rejection in enrollment_candidates.json says, in one place.

Added 2026-11-29. harvest_ats.py writes `recheck_if_resurfaced: true` on every
rejection that is not a verdict on the company itself -- no fit titles at harvest
time, an empty board, a frozen board, a probable name collision, a rate limit, a
timeout, no board found -- and until this module nothing acted on the flag.
harvest_linkedin.py queued only companies it had never seen, so a rejected
company that came back on a LinkedIn alert with a strong role was never probed
again, and weekly_channel_report.py described every one of them as "the company
has no ATS board the poller can read". A dry run of one week's 30 such leads found
four with live boards carrying fit titles (two rejected months earlier for no fit,
a frozen board that had started posting again, a hand rejection), two whose own
boards carried the card's exact role under a slug the name walk never produces,
and 18 whose lookup had been rate-limited, so nothing was known either way.

Three readers share these rules so they can't drift:
  - harvest_linkedin.py: which rejected companies a resurfacing card re-checks,
    and in what order (`kind`, `live`, `recheck_rank`).
  - harvest_ats.py: which board a re-check probes before it walks the name
    (`recorded_boards`).
  - weekly_channel_report.py: what the leads page says about each one (`note`).

Reads records only; nothing here writes the queue.
"""
import re

# The writers' own reason openings (harvest_ats.py main()). Hand-written and older
# records don't use them, which is why `kind` reads the flags first.
_AUTO_NO_FIT = "Board resolves and is live"
_EMPTY = re.compile(r"^Board RESOLVED at \S+ but returned ZERO jobs")

# Re-check order when more rejected companies resurface than one run re-probes.
# A board already on record costs one request to re-read and is where every
# overturned rejection in the 2026-11-29 sample came from, so those go first. A
# walk that never finished (timeout) comes next, then a walk that finished and
# found nothing. Rate-limited records go last: the morning harvest has usually
# spent Workable's allowance by the time a re-check runs, and Step 6.7 already
# re-probes that backlog every Friday.
RECHECK_ORDER = ("no_fit", "hand", "frozen", "empty_board", "collision",
                 "timed_out", "no_board", "throttled")

# Short words for a count line on the leads page ("18 rate-limited, 6 no fit titles").
KIND_WORDS = {"no_fit": "no fit titles", "hand": "turned down by hand",
              "frozen": "frozen board", "empty_board": "empty board",
              "collision": "name collision", "timed_out": "timed out",
              "throttled": "rate-limited", "no_board": "no board found",
              "aggregator": "reposter", "superseded": "enrolled since"}


def kind(rec):
    """One word for what a rejection record says. None for no record.

    "superseded"   an enrollment overtook it; not a live rejection
    "aggregator"   a job-board reposter, blocked by name and never probed
    "collision"    the name resolved to a board that looked like another company's
    "frozen"       a board with fit titles whose newest posting was too old
    "timed_out"    the walk hit the per-company clock; nothing was learned
    "empty_board"  a board resolved and returned zero jobs
    "no_fit"       a board resolved and had no fit titles (the harvester's verdict)
    "hand"         a person read the company or its board and turned it down
    "throttled"    the walk was refused with HTTP 429; nothing was learned
    "no_board"     every probe answered and none was a board (unpollable=true)
    """
    if not rec:
        return None
    if rec.get("superseded_by_enrollment"):
        return "superseded"
    if rec.get("aggregator_blocked"):
        return "aggregator"
    if rec.get("collision_suspected") or rec.get("collision_board"):
        return "collision"
    if rec.get("frozen_board"):
        return "frozen"
    if rec.get("timed_out"):
        return "timed_out"
    reason = " ".join(str(rec.get("reason") or "").split())
    if rec.get("ats") and rec.get("slug"):
        if _EMPTY.match(reason):
            return "empty_board"
        if reason.startswith(_AUTO_NO_FIT):
            return "no_fit"
        return "hand"
    if rec.get("throttled"):
        return "throttled"
    if rec.get("unpollable"):
        return "no_board"
    return "hand"


def live(records):
    """The newest rejection that still stands, or None.

    An enrollment neutralizes a company's rejections in place rather than
    deleting them (CLAUDE.md, "A duplicate record ... NEUTRALIZES"), so a
    superseded record is history and never the company's current verdict.
    """
    standing = [r for r in records or () if r and not r.get("superseded_by_enrollment")]
    if not standing:
        return None
    return max(standing, key=lambda r: str(r.get("rejected_date") or ""))


def recheck_rank(rec) -> int:
    k = kind(rec)
    return RECHECK_ORDER.index(k) if k in RECHECK_ORDER else len(RECHECK_ORDER)


def recorded_boards(rec):
    """[(ats, slug, trust)] a re-check should probe before walking the name.

    trust is "own" for the board the record says the company has (no-fit, empty,
    frozen, and hand rejections), which harvest_ats.assess() takes at once when it
    carries fit titles and otherwise holds while the walk goes on: a no-fit board
    on record may itself have been a reduced-form answer for another company,
    which is how the 2026-11-29 legal-suffix bug wrote one. It is "suspect" for a
    collision board, which by the record's own account looked like a different
    company's, so assess() takes it only when the LinkedIn card's role is on it
    and otherwise leaves it to the name walk's usual rules.
    """
    out = []
    if not rec or rec.get("superseded_by_enrollment"):
        return out
    if rec.get("ats") and rec.get("slug"):
        out.append((str(rec["ats"]), str(rec["slug"]), "own"))
    board = str(rec.get("collision_board") or "")
    if "/" in board:
        ats, slug = board.split("/", 1)
        if ats and slug and (ats, slug) not in {(a, s) for a, s, _ in out}:
            out.append((ats, slug, "suspect"))
    return out


def note(rec) -> str:
    """What the rejection says, in the leads page's words (lowercase, no period)."""
    k = kind(rec)
    if k is None:
        return "no harvest record found for this company"
    when = rec.get("rejected_date") or "an earlier run"
    board = (f"{rec['ats']}/{rec['slug']}" if rec.get("ats") and rec.get("slug") else "")
    if k == "superseded":
        return (f"enrolled {rec['superseded_by_enrollment']} after a re-check; "
                f"the poller reads its board now")
    if k == "aggregator":
        return "a job-board reposter, which the poller never reads"
    if k == "collision":
        return (f"its name matched another company's board ({rec.get('collision_board')}) "
                f"on {when}; its own board is unfound")
    if k == "frozen":
        newest = rec.get("newest_posting")
        return (f"its board ({board}) looked frozen on {when}"
                + (f", newest posting {newest}" if newest else ""))
    if k == "timed_out":
        return f"the board lookup ran out of time on {when}, so it's unknown whether one exists"
    if k == "empty_board":
        return f"its board ({board}) had no jobs when read on {when}"
    if k == "no_fit":
        return f"its board ({board}) had no fit titles when read on {when}"
    if k == "hand":
        return f"turned down by hand on {when}" + (f" after a read of {board}" if board else "")
    if k == "throttled":
        return f"the board lookup was rate-limited on {when}, so it's unknown whether one exists"
    return f"no ATS board found under its name on {when}"
