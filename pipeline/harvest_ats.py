#!/usr/bin/env python3
"""ATS directory-harvest layer: company name -> slug -> live board -> fit-space -> enroll.

Usage:
    .venv/bin/python pipeline/harvest_ats.py --from-pending
    .venv/bin/python pipeline/harvest_ats.py --names "Outreach" "Rippling" "Deel"
    .venv/bin/python pipeline/harvest_ats.py --from-pending --apply
    .venv/bin/python pipeline/harvest_ats.py --prune            # dead-board audit

WHY THIS EXISTS
---------------
CLAUDE.md carried a standing decision from 2026-07-02: a third WitnessAI-class
miss (real company, pollable board, invisible to discovery) triggers building an
ATS directory-harvest layer. That trigger has since fired many times over --
Nexus Cognitive, Docusign, Netflix, and a 2026-07-31 audit that found 35 of 47
well-known scaleups untracked.

The gap was NOT a shortage of company names: Step 1d-2 (LinkedIn), HN hiring,
80,000 Hours, and the board dorks all feed names into `enrollment_candidates.json
-> pending`. The bottleneck was that turning a NAME into a verified slug required
Claude to run a WebSearch per company, which is why Step 1d is capped at 4 per
run and why the queue silently stalled for 26 days.

This script does that resolution deterministically and in bulk: it generates
slug candidates from the company name, probes each supported ATS directly, and
scores the resulting board against the SAME TitleMatcher the poller uses -- so a
company is judged by real tier1/tier2 fit-titles, not by keyword guessing. A full
pass over a dozen names costs seconds and zero WebSearches.

DELIBERATELY NOT A CRAWLER. It never enumerates or brute-forces slug space; it
only tries a handful of deterministic variants of a name someone already
surfaced, with a polite delay between requests.

TWO RESOLUTION MODELS, NOT ONE (Comeet, added 2026-09-03). Everything above
assumes a board is addressed by a name-derived slug, which held for every ATS
here until Comeet. Comeet boards are keyed by a `comeet_uid` + `comeet_token`
pair that exists only in the company's own careers page, so no slug guess can
ever reach one. That gave this script a blind spot it could not report
accurately: it rejected Upwind Security on 2026-09-02 for "no board resolved
from deterministic name-variant slugs" while Upwind ran a live 58-position
Comeet board -- an ATS poll_ats.py has supported since 2026-08-20. probe_comeet
inverts the walk for that one case (name -> own domain -> careers page ->
scraped credentials -> board) and is documented in full at the Comeet section
below.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urlsplit

import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Sibling import. poll_ats is still imported lazily inside the probes that need
# it (it is the heavier module); countries.py is a leaf with no imports of its
# own beyond `re`, and the gates below need it at module scope.
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import countries  # noqa: E402  (needs SCRIPT_DIR on the path first)
import ats_icims  # noqa: E402  (leaf module: parser + URL builder shared with poll_ats.py)
import ats_gem  # noqa: E402  (leaf module, same reasoning as countries.py)
import ats_successfactors  # noqa: E402  (shared parser; see its module docstring)
import rejections  # noqa: E402  (leaf module: what a rejection record says)

WATCHLIST = os.path.join(SCRIPT_DIR, "watchlist_companies.json")
QUEUE = os.path.join(SCRIPT_DIR, "enrollment_candidates.json")

TIMEOUT = 20
DELAY = 0.35          # politeness pause between HTTP calls
UA = {"User-Agent": "Mozilla/5.0 (resume-pipeline-harvest)"}

# Wall-clock ceiling for ONE company, across every probe including Workday.
# Nothing in this script is individually unbounded -- TIMEOUT caps each request
# and probe_workday's 422 short-circuit caps each tenant -- but the PRODUCT of
# those bounds is not small: 4 tenant slugs x 5 hosts x 15 site names x 20s is
# roughly 100 minutes for a single name in the worst case. That case is not
# hypothetical. It is exactly what a large enterprise whose Workday tenant
# RESOLVES but matches none of our site names does, and on 2026-09-02 a 16-name
# batch holding four of them (Palo Alto Networks, RSA Security, Forescout,
# Worldwide Clinical Trials) was SIGKILLed at ~10 minutes, re-run, and was still
# silent past 40, leaving 21 queue entries unresolved and forcing a hand
# enrollment. --skip-workday was added the same day to route around it, at the
# cost of giving up Workday resolution for the whole batch.
#
# 60s is chosen so the daily ~15-name harvest has a hard 15-minute ceiling
# instead of an open-ended one. It is a CEILING, not a target: the common case
# is 5-20s per name (a board resolves early and returns), and only names that
# resolve nothing anywhere approach it.
PER_COMPANY_BUDGET = 60.0

# WORKABLE GETS THE FIRST FEW SLUG VARIANTS ONLY (added 2026-09-25).
# Workable's widget API gives this IP a fixed allowance per window, not a rate:
# measured 2026-09-24 from a rested state, the first 429 arrived at request 27
# with 0.35s spacing and at request 46 with 2.0s spacing, and everything after
# was refused either way, so slowing down buys almost nothing. With 16-21
# variants per name, two or three names spent the whole allowance and every
# later name in the run came back THROTTLED (21 of 44 on 2026-09-24, 94 parked
# across four runs). slug_variants() yields most-likely first (base, nospace,
# hyphen, stripped), so capping Workable there lets the allowance cover ~4x the
# names. The cost is a Workable board that only answers on a 5th-or-later
# variant; that company is reported no-board rather than throttled, and the
# other seven ATSes still walk every variant. A truncated probe that answers
# beats a full one that is refused.
WORKABLE_MAX_VARIANTS = 4

# A BOARD WHOSE NEWEST POSTING IS OLDER THAN THIS IS NOT AUTO-ENROLLED (added
# 2026-10-11). A company that moves to another ATS often leaves the old board
# answering, postings and all, and "verified live" used to mean only that the
# board answered with fit-titles on it. lever/aircall was enrolled 2026-09-29
# on 77 postings and 4 fit-titles when its newest posting was 81 days old (the
# company had moved to Greenhouse), and four days earlier a SmartRecruiters
# sandbox whose newest posting was from 2022 went in the same way. The poller
# never gets an error from a board like that, so nothing downstream notices.
#
# 45 days is the cutoff the 2026-10-10 frozen-board sweep used, and it sits
# just past poll_ats.MAX_POSTING_AGE_DAYS (40): a board over this line has no
# posting the poller would shortlist today, so holding it back costs no role
# now. Measured on that sweep's 569 dated boards, 23 had no posting newer than
# 45 days and only 3 of those had moved or died; the other 20 were small
# companies posting slowly. That is why the outcome is a manual look and never
# a silent drop (see the frozen-board writer in main()), and why
# --skip-freshness exists.
#
# ATSes whose list response carries no posting date cannot be judged, and
# their enrollment behaviour is UNCHANGED: Pinpoint, Rippling, JazzHR, and Gem
# (poll_ats.extract_posted_date answers None for all four), SuccessFactors
# (never auto-enrolled by name anyway), and iCIMS, where the date is a
# tenant-configured field only some boards show. Their probes leave
# Postings.newest at None, and None is never read as frozen.
FROZEN_BOARD_DAYS = 45

# How many "Posted 30+ Days Ago" postings _workday_newest resolves through the
# Workday detail endpoint when a board's first page shows nothing fresher.
WORKDAY_FLOOR_LOOKUPS = 3


class Budget:
    """Per-company wall-clock cap, consulted between and during probes.

    Threaded explicitly rather than kept in a module global so prune() and any
    future caller can keep the old unbounded behaviour by simply not passing one
    -- `budget=None` everywhere means "no cap", which is what every existing call
    site outside assess() wants.

    Two mechanisms, and both are needed:

      expired()  gates the loops, so a tripped budget stops the walk instead of
                 letting it run to its natural end.
      timeout()  shrinks the per-request HTTP timeout to whatever is left, so a
                 single hung socket cannot overshoot the cap by a full TIMEOUT.
                 Without it the cap would be honoured only to +/-20s, which is a
                 third of the budget.

    Neither is a hard bound, and 2026-09-17 showed how far that can go. requests
    applies its timeout per socket operation, not per request, and urllib3 tries
    every address a host resolves to, so ONE request to remohealth.com/careers
    took 40.1s against TIMEOUT=20 while expired() sat between requests waiting
    for a turn it never got. See CONNECT_TIMEOUT, which fixes the multi-address
    half; DNS is still outside every bound here.
    """

    def __init__(self, seconds=PER_COMPANY_BUDGET):
        self.seconds = seconds
        self.start = time.monotonic()
        self.deadline = self.start + seconds
        self.tripped = False
        # Services whose one 429 retry has already failed during this company's
        # walk; _send stops retrying them (still sends, never waits). Kept here
        # because a Budget is exactly one company's walk. Added 2026-09-17.
        self.retry_exhausted = set()

    def elapsed(self):
        return time.monotonic() - self.start

    def remaining(self):
        return self.deadline - time.monotonic()

    def expired(self):
        if self.remaining() <= 0:
            self.tripped = True
            return True
        return False

    def timeout(self):
        """HTTP timeout for the next request: never longer than what is left.

        Floored at 1s rather than at 0 so the last request before the cap is a
        real attempt and not a guaranteed failure.
        """
        return max(1.0, min(TIMEOUT, self.remaining()))

    def sleep(self, seconds):
        """Politeness pause, clipped to the remaining budget.

        A 2s _confirm_empty pause with 0.4s left on the clock is 1.6s of pure
        overshoot for no information, and those pauses are the largest
        non-network cost in a full slug walk.
        """
        time.sleep(max(0.0, min(seconds, self.remaining())))


# Location strings that count as US-reachable. Mirrors the intent of the
# poller's location handling: we only want fit-titles Aneesh could actually take.
# The generic hints also turn up in non-US strings ("Remote Bangkok, , Thailand"),
# so us_reachable() trusts them only when no NON_US_MARKERS entry is present.
# "usa"/"us" live in US_TOKEN rather than here because as a substring "usa"
# fires inside "Jerusalem".
US_GENERIC_HINTS = ("remote", "anywhere", "north america")
US_PLACE_HINTS = (
    "united states", "u.s.",
    "california", "new york", "texas", "washington", "massachusetts", "illinois",
    "colorado", "georgia", "florida", "utah", "oregon", "arizona", "virginia",
    "boston", "chicago", "atlanta", "denver", "austin", "seattle", "nyc",
    "san francisco", "los angeles", "san diego", "miami", "philadelphia",
)
US_TOKEN = re.compile(r"\b(?:usa|us)\b")

# Tiers that count as real fit-space for auto-enrollment ANYWHERE US-reachable.
# tier4/supplemental stay excluded outright: a company whose only match is a weak
# stretch title is not worth a permanent daily poll slot.
STRONG_TIERS = ("tier1_true_match", "tier2_strong_overlap", "tier2c_tooling_systems")

# tier3 counts too, but ONLY in Atlanta or remote-US (see tier3_location_ok).
#
# Added 2026-08-21, Aneesh's call. tier3 used to be lumped in with tier4 and
# supplemental, which conflated two different things: the rubric gives
# tier3_reasonable_stretch +15 title match and CLAUDE.md says "full tailoring if
# score >= 88", whereas tier4 is the genuinely weak one. The cost was concrete --
# five companies were rejected for "ZERO US-reachable tier1/tier2/tier2c titles"
# in three weeks while each had a live tier3 role: Evident ID (Atlanta CSM),
# Britive, Sonatype, Nylas, Placemakr. Evident ID had to be hand-enrolled.
#
# The proof that tier3 is not weak: the Vanta "Sr. Manager, Commercial Customer
# Success" role surfaced 2026-08-21 is a tier3 title and scored 96, one of the two
# best picks of that day. Discovered by this layer with only that role live, it
# would have been thrown away.
#
# Gated on location rather than admitted outright because tier3 is a broad family
# (CSM, Technical CSM, Customer Success Engineer, Solutions Engineer) and an
# ungated rule would widen auto-enrollment sharply against an already 291-company
# watchlist where every entry costs poll time. Location is the right gate because
# it is exactly what makes a stretch title worth taking: Atlanta carries +20
# in-office / +18 hybrid and a further +20 Atlanta-startup, and remote-US carries
# +16, which is the difference between a tier3 role scoring ~80 and scoring ~105.
TIER3_TIER = "tier3_reasonable_stretch"

ATLANTA_HINTS = ("atlanta", "georgia", ", ga", " ga)", "(ga)")
REMOTE_HINTS = ("remote", "anywhere", "distributed", "work from home")

# Country markers that disqualify a "Remote" string from meaning remote-US.
# "Remote CAN" and "Remote - EMEA" both contain "remote"; neither is US-reachable.
# Long names are matched as substrings; short codes MUST be matched as whole
# tokens, because a bare "can" substring also fires on "Duncan" and "Vatican",
# and "de"/"es"/"se" fire on half the dictionary. Caught by the unit cases.
NON_US_MARKERS = (
    "canada", "united kingdom", "great britain", "emea", "apac", "latam",
    "latin america", "australia", "new zealand", "india", "ireland", "germany",
    "france", "poland", "netherlands", "singapore", "japan", "brazil", "mexico",
    "spain", "sweden", "israel", "philippines", "colombia", "argentina",
    "portugal", "romania", "indonesia", "thailand", "vietnam", "south africa",
    "london", "dublin", "berlin", "paris", "amsterdam", "sydney", "toronto",
    "vancouver", "bangalore", "tel aviv",
    # Workable's Huzzle board, 2026-11-17: "Remote Venezuela, Boliva" passed as
    # remote-US and made the company enrollable on three non-US CSM roles.
    # "peru" left out on purpose: Peru, Indiana and Peru, Illinois.
    "venezuela", "bolivia", "boliva", "chile", "ecuador", "uruguay",
    "costa rica",
    # vCluster Labs' "Remote United Arab Emirates" reached the shortlist the same day.
    "united arab emirates", "dubai", "abu dhabi", "saudi arabia", "qatar",
    # Canadian cities, for strings that name the city and never the country.
    # Comeet locations are built from city + state, so Dot Compliance's Canada
    # role reads "Montreal, Remote" (found 2026-09-11).
    "montreal", "montréal", "quebec", "québec", "ottawa", "calgary",
)
NON_US_CODES = frozenset((
    "can", "uk", "gb", "eu", "ca-on", "ca-bc", "mex", "bra", "deu", "fra",
    "nld", "esp", "swe", "isr", "ind", "aus", "nzl", "sgp", "jpn", "irl", "pol",
))
# US places whose names contain a marker: "india" fires inside "Indiana" and
# "Indianapolis", "mexico" inside "New Mexico". Blanked out before the marker
# scan. harvest_linkedin.py hit the Indianapolis case on 2026-09-02.
US_LOOKALIKES = ("indiana", "new mexico")


_LEADING_STOPWORDS = {"the", "a", "an"}

# Trailing words that name the legal entity rather than the brand. assess()
# drops them before deciding which slugs are the company's own full name; see
# the name-collision guard there.
LEGAL_FORM_WORDS = frozenset({"inc", "incorporated", "llc", "ltd", "limited", "corp",
                              "corporation", "plc", "gmbh", "pbc", "llp", "lp"})


def _first_word(text: str) -> str:
    """First meaningful word, skipping a leading article.

    "The Scion Group" must not reduce to "the": that is not a plausible tenant
    and probing it costs a full site-name walk against whatever tenant happens
    to answer to it.
    """
    words = re.sub(r"[^a-z0-9 ]+", " ", text).split()
    while words and words[0] in _LEADING_STOPWORDS:
        words = words[1:]
    return words[0] if words else ""


def workday_slug_candidates(name: str):
    """The few tenant-plausible slugs worth spending a Workday probe on.

    Added 2026-08-31. Kept separate from slug_variants() because the two answer
    different questions: that one asks "what might this company's board be called
    on any ATS", which is worth being generous about since a wrong guess costs one
    cheap 404. This one asks "what might the Workday TENANT be", where a wrong
    guess costs up to ~12s because probe_workday walks 15 site names per tenant.

    Workday tenants are plain company names or short abbreviations. They are never
    the Rippling `-careers` suffixes, never dotted, never brand-suffixed
    (`gongio`, `ironcladhq`), and case is irrelevant to the CXS endpoint.
    """
    n = re.sub(r"[''`]", "", name.strip().lower())
    detld = re.sub(r"\.(io|com|ai|co|dev|so|app|net|org|xyz)$", "", n)
    forms = [
        re.sub(r"[^a-z0-9]+", "", n),                                  # thesciongroup
        re.sub(r"[^a-z0-9]+", "", detld),                              # honeycomb
        re.sub(r"(inc|llc|ltd|corp|co|company|labs|technologies|technology)$",
               "", re.sub(r"[^a-z0-9]+", "", detld)),                  # legal form dropped
        _first_word(detld),                                            # motorola, brown
    ]
    out, seen = [], set()
    for f in forms:
        if f and len(f) > 1 and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def slug_variants(name: str):
    """Deterministic slug candidates from a company name, most-likely first.

    Handles the real-world cases hit by hand on 2026-07-29..31: Gong's board is
    'gongio', Navan's is still the legacy 'tripactions', Anduril's is
    'andurilindustries', Ironclad's is 'ironcladhq'. Suffix/legal-form stripping
    covers the first class; the rest need a manual slug and are reported as
    unresolved rather than guessed at further.
    """
    n = name.strip().lower()
    n = re.sub(r"[''`]", "", n)
    base = re.sub(r"[^a-z0-9]+", "", n)
    words = re.sub(r"[^a-z0-9 ]+", " ", n).split()
    nospace = "".join(words)
    hyphen = "-".join(words)
    stripped = re.sub(r"(inc|llc|ltd|corp|co|company|labs|technologies|technology)$", "", base)

    # TLD STRIPPING (added 2026-08-31). A company whose NAME is a domain slugs to
    # the bare name far more often than to name-plus-TLD: Honeycomb.io is
    # `honeycomb`, Owner.com is `owner`. This function already knew the inverse
    # (it appends "io" to catch Gong's `gongio`) but never removed one, so both
    # of those were reported unresolved on 2026-08-04 and sat in the unpollable
    # backlog for four weeks with live boards the whole time.
    detld_name = re.sub(r"\.(io|com|ai|co|dev|so|app|net|org|xyz)$", "", n)
    detld = re.sub(r"[^a-z0-9]+", "", detld_name)
    detld_hyphen = "-".join(re.sub(r"[^a-z0-9 ]+", " ", detld_name).split())

    # PUNCTUATION-PRESERVING (added 2026-08-31). Ashby board names may keep a dot:
    # Ambient.ai's board really is `ambient.ai`, not `ambientai`. Every other
    # candidate here is punctuation-stripped by construction, so that board was
    # unreachable no matter how many suffixes were tried.
    dotted = re.sub(r"[^a-z0-9.]+", "", n)

    cands = [base, nospace, hyphen, stripped, detld, detld_hyphen, dotted,
             base + "io", base + "hq",
             # Legal-form suffixes are STRIPPED above but were never ADDED, which
             # is a different miss: The Scion Group's board is `thesciongroupllc`
             # and Advisor360's is `advisor360-llc`. Advisor360's own rejection
             # note has said "the auto-guesser missed the '-llc' slug suffix"
             # since 2026-08-15; it was diagnosed and never fixed until now.
             base + "inc", base + "llc", hyphen + "-llc", hyphen + "-inc",
             base + "industries", base + "ai",
             # Dotted-TLD APPENDING, the inverse of the stripping above (added
             # 2026-08-31). A queue lead named plainly "Ambient" has to reach a
             # board named `ambient.ai`; `base + "ai"` yields `ambientai` and
             # misses it. Common for AI-native companies whose brand IS the
             # domain, and the queue often carries the bare name.
             base + ".ai", base + ".io", base + ".com",
             # Rippling-hosted boards commonly append one of these to the bare
             # name rather than using it plain (seen live 2026-08-12:
             # routeware-careers, gaiias-open-positions, nerdio-careers,
             # alongside bare rippling/supper/tixr/kion) -- harmless no-ops
             # against every other ATS, which just 404 on them.
             hyphen + "-careers", hyphen + "-open-positions", hyphen + "-jobs"]

    # Capitalised variants -- REQUIRED for Ashby and SmartRecruiters, whose board
    # names are CASE-SENSITIVE. Everything above is lowercased by construction
    # (`n = name.strip().lower()`), so before 2026-08-27 a company whose board is
    # named "Lime" or "TrimbleCareers" could never be resolved no matter how many
    # suffixes were tried: every candidate 404'd on a case mismatch alone.
    # Found via a user-surfaced Lime posting whose own embed script pointed at
    # `jobs.ashbyhq.com/Lime` while this function had only ever probed `lime`.
    # Same harmless-no-op property as the Rippling suffixes above: a wrong-case
    # candidate just 404s on the case-insensitive ATSes.
    cased = []
    for c in (base, nospace, hyphen, stripped, detld, dotted):
        if c:
            cased.append(c[:1].upper() + c[1:])          # Lime, Tripactions
    if words:
        cased.append("".join(w.capitalize() for w in words))  # TrimbleCareers-style
    cands += cased

    out, seen = [], set()
    for c in cands:
        if c and len(c) > 1 and c not in seen:
            seen.add(c)
            out.append(c)
    return out


# Last request time per SERVICE, for the politeness pause below.
_SERVICE_LAST_HIT = {}

# One lock per service, so _pace stays correct once the cheap walk fans out
# across ATSes (see probe_cheap, 2026-09-17). A SINGLE global lock would have
# been wrong rather than merely coarse: _pace sleeps while holding it, so a
# thread waiting out Rippling's DELAY would also stall the Greenhouse and Ashby
# threads, which is the serialization the fan-out exists to remove. Per-service
# locks give exactly the documented guarantee -- each ATS sees at most one
# request per DELAY -- and nothing stronger.
_SERVICE_LOCKS = {}
_SERVICE_LOCKS_GUARD = threading.Lock()


def _service_lock(svc):
    with _SERVICE_LOCKS_GUARD:
        lock = _SERVICE_LOCKS.get(svc)
        if lock is None:
            lock = _SERVICE_LOCKS[svc] = threading.Lock()
        return lock


def _service(url: str) -> str:
    """Registrable domain of a URL: 'greenhouse.io', 'myworkdayjobs.com'.

    Deliberately not the full hostname. Pinpoint and Workday put the tenant in
    the hostname ({slug}.pinpointhq.com, {slug}.wd5.myworkdayjobs.com), so
    keying on the hostname would give every slug its own fresh quota and
    throttle nothing at all -- which is the opposite of the intent.
    """
    host = urlsplit(url).hostname or ""
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _pace(url, budget=None):
    """Politeness pause, measured PER SERVICE rather than globally.

    DELAY exists so we do not hammer any one ATS. It used to be an unconditional
    sleep after every request, which charged the pause to the WRONG party: the
    inner loop walks every supported cheap ATS in a row (see the tuple in
    assess()), so all but one of every full cycle's pauses were spent being
    polite to a host we were not about to contact.

    That was not merely inelegant, it is what made the 60s cap unusable. A
    19-variant name like "Palo Alto Networks" issues one request per variant per
    cheap ATS -- 114 of them when this was measured against six adapters, and it
    grows with every adapter added -- so
    the old global pause put a ~40s floor under the cheap phase alone -- two
    thirds of the budget in time.sleep() before a single byte moved -- and the
    Workday walk the cap was written to bound could never be reached. Measured
    2026-09-03: the cheap phase for that name took 77s, of which 40s was sleep.

    Per-service is also the stricter reading of politeness where it counts. Each
    ATS still sees at most one request per DELAY, and in practice far fewer,
    because a full cycle across every cheap ATS takes longer than DELAY on its own.
    """
    svc = _service(url)
    with _service_lock(svc):
        wait = DELAY - (time.monotonic() - _SERVICE_LAST_HIT.get(svc, 0.0))
        if wait > 0:
            if budget is None:
                time.sleep(wait)
            else:
                budget.sleep(wait)
        _SERVICE_LAST_HIT[svc] = time.monotonic()


# Connect timeout, kept separate from the read timeout (added 2026-09-17).
#
# A SCALAR `timeout` IS NOT A WALL-CLOCK BOUND, which is what Budget.timeout()'s
# docstring quietly assumed. requests applies the value to the connection and
# then to each socket read, and urllib3 tries EVERY address a hostname resolves
# to, so one dead host with two A records costs 2 x TIMEOUT before it raises.
# Measured 2026-09-17: https://remohealth.com/careers spent 40.1s reaching a
# ConnectionError against TIMEOUT=20 -- two thirds of that name's 60s budget
# burnt by a single request that never reached a server -- and nothing here
# could stop it, because expired() only gates BETWEEN requests.
#
# 5s is well clear of a normal handshake: across the 827 requests measured that
# day the slowest one that actually ANSWERED took 3.3s end to end, connect
# included. A public ATS API or careers host that has not completed TCP+TLS in
# 5s is not going to answer.
#
# What this still does not bound: DNS. getaddrinfo runs before the socket exists
# and no requests timeout covers it.
CONNECT_TIMEOUT = 5


def _timeout(budget):
    """(connect, read) for the next request, both inside the remaining budget."""
    read = TIMEOUT if budget is None else budget.timeout()
    return (min(CONNECT_TIMEOUT, read), read)


# ---------------------------------------------------------------------------
# Throttling: the third answer a probe can give (added 2026-09-17)
# ---------------------------------------------------------------------------
# Every probe used to have two answers: None ("no board at this ats/slug") and
# a list ("board, with these jobs"; [] meaning resolved-but-empty). _get turned
# EVERY non-200 into None, so a rate-limited request read as proof that no board
# existed. Measured 2026-09-17 during the probe_cheap timing study:
# apply.workable.com answered HTTP 429 to 55 of 94 requests (59% before the
# fan-out landed, 64% after, so parallelism is not the cause -- Workable
# throttles this walk hard), and every one of them was scored "no Workable
# board".
#
# That is not a slow-run problem, it is a data-loss problem. A company resolved
# as having no board anywhere is rejected with `unpollable: true`, the flag that
# stops it ever being re-checked and puts it on the weekly manual punch list. A
# throttled Workable board could therefore permanently write off a real
# company: the same failure class as the Comeet (Upwind, 2026-09-02) and
# SmartRecruiters (2026-09-03) false negatives, reached through a status code
# instead of a missing adapter.
#
# THROTTLED is that third answer: "the ATS refused to say". It is a singleton
# compared by identity, and it RAISES on bool()/len()/iteration. That is
# deliberate. Nearly every caller in this file tests a probe result with `if not
# r` or `len(jobs)`, and a sentinel that quietly evaluated falsy would slide
# straight back into the no-board branch this exists to keep it out of. A caller
# that forgets to check `is THROTTLED` crashes loudly instead of lying.
class _Throttled:
    __slots__ = ()

    def _refuse(self, *_a):
        raise TypeError("THROTTLED is not a board answer; test `is THROTTLED` "
                        "before treating a probe result as a list or a bool")

    __bool__ = __len__ = __iter__ = _refuse

    def __repr__(self):
        return "THROTTLED"


THROTTLED = _Throttled()

# Only 429. It is the status every measured throttle used, and it means one
# thing. 503 is deliberately NOT included: it is also what a dead or
# misconfigured host serves, and reading it as "unknown" would hold companies
# open on noise that has never been observed as a throttle here.
THROTTLE_STATUSES = frozenset((429,))

# One retry, after Retry-After when the server sends one, else this. 2s matches
# _confirm_empty's pause, the existing figure for "let a burst drain".
RETRY_FALLBACK_WAIT = 2.0
# A Retry-After longer than this is not worth waiting out inside a per-company
# walk: the result stays THROTTLED and the company is reported unresolved,
# which a later targeted --names run can settle.
RETRY_AFTER_MAX = 10.0


def _retry_after_seconds(r):
    """Seconds a 429 asks us to wait: Retry-After if parseable, else the fallback.

    Accepts delay-seconds (read with float(), which also tolerates "1.5") and
    the HTTP-date form. Anything unparseable falls back rather than raising.
    """
    raw = (getattr(r, "headers", None) or {}).get("Retry-After")
    if raw is None:
        return RETRY_FALLBACK_WAIT
    raw = str(raw).strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        import datetime as _dt
        when = parsedate_to_datetime(raw)
        return max(0.0, (when - _dt.datetime.now(when.tzinfo)).total_seconds())
    except Exception:
        return RETRY_FALLBACK_WAIT


def _is_throttled(r) -> bool:
    return r is not None and getattr(r, "status_code", None) in THROTTLE_STATUSES


def _send(method, url, budget=None, **kw):
    """One request, plus AT MOST ONE retry if it was throttled.

    Returns the final response (which may still be a 429), or None on network
    failure. Callers decide what a 429 means; this only decides whether to ask
    twice. The retry is skipped, leaving the 429 as the answer, when:

      - Retry-After exceeds RETRY_AFTER_MAX, or would outlast the remaining
        per-company budget. The budget is never slept past: a wait that cannot
        finish in time buys nothing, and sleeping a partial wait and retrying
        early would ignore what the server asked for.
      - This service has already failed a retry during this company's walk
        (budget.retry_exhausted). The cheap walk sends ~20 slug variants to
        every ATS, so without this a service throttling for the whole walk
        would cost ~20 retry waits -- 40s of a 60s budget at the fallback --
        and time the company out, which is worse than one honest THROTTLED.
        Requests are still SENT, because Workable's throttling is partial (41%
        of requests got through on 2026-09-17) and any one of them might be
        the board; only the retry is withheld. With no budget (prune, or
        --budget-seconds 0) there is no walk to protect, so every request keeps
        its one retry.
    """
    send = getattr(requests, method)
    r = None
    for attempt in (0, 1):
        _pace(url, budget)
        try:
            r = send(url, headers=UA, timeout=_timeout(budget), **kw)
        except Exception:
            return None
        if not _is_throttled(r):
            return r
        svc = _service(url)
        if attempt:
            if budget is not None:
                budget.retry_exhausted.add(svc)
            return r
        if budget is not None and svc in budget.retry_exhausted:
            return r
        wait = _retry_after_seconds(r)
        if wait > RETRY_AFTER_MAX:
            return r
        if budget is not None and wait >= budget.remaining():
            return r
        if budget is None:
            time.sleep(wait)
        else:
            budget.sleep(wait)
    return r


def _get(url, budget=None):
    """200 -> the response; throttled (after one retry) -> THROTTLED; else None."""
    if budget is not None and budget.expired():
        return None
    r = _send("get", url, budget)
    if r is None:
        return None
    if r.status_code == 200:
        return r
    return THROTTLED if _is_throttled(r) else None


def _post(url, payload, budget=None):
    """200 -> the response; throttled (after one retry) -> THROTTLED; else None.

    Same contract as _get, for the one probe (Gem) whose API is POST-only.
    """
    if budget is not None and budget.expired():
        return None
    r = _send("post", url, budget, json=payload)
    if r is None:
        return None
    if r.status_code == 200:
        return r
    return THROTTLED if _is_throttled(r) else None


def _raw_get(url, budget=None):
    """GET returning the response on ANY HTTP status; None only on network failure.

    _get collapses "the host does not exist" and "the host exists and 404'd"
    into the same None, which is exactly the distinction the Comeet careers-page
    walk needs: a dead domain should be abandoned after one request, while a
    live domain that 404s on /careers is worth trying /jobs on. Every ATS probe
    above genuinely only cares about 200, so they keep using _get.

    A 429 is retried once like any other request here (see _send) and, if it
    persists, returned as-is: callers that care test _is_throttled(r).
    poll_builtin.py also calls this and reads any non-200 as a failure, which
    the one retry only improves.
    """
    if budget is not None and budget.expired():
        return None
    return _send("get", url, budget, allow_redirects=True)


def _confirm_empty(ats: str, slug: str, budget=None):
    """Re-probe a board that came back empty, to tell a real empty board from load noise.

    Added 2026-08-31, from a false positive that reached the repo. A 30-company
    backlog run reported FOUR resolved-but-empty boards -- workable/microsoft-inc,
    workable/lime, workable/frame, workable/trustonic. Re-probed slowly and in
    isolation, every one of them returns 404. Microsoft plainly does not recruit
    through a Workable board called "microsoft-inc"; the signal was an artifact.

    The mechanism: `_get` returns None on any non-200 and the caller turns a 200
    into a list, so a 200 carrying an empty jobs array is indistinguishable from a
    real empty board. Under burst load Workable evidently serves exactly that.
    Greenhouse and Pinpoint appear honest -- greenhouse/appomni and
    pinpoint/coursedog re-confirm as genuinely empty -- but the guard is applied
    uniformly because there is no reason to trust that asymmetry to hold.

    Empties are rare, so this costs almost nothing: one extra request, after a
    pause, only when a board reports zero jobs. Returning False makes the caller
    treat it as no-board, which is the safe direction: under-claiming a board
    costs one missed re-check, over-claiming writes a wrong ats/slug onto a
    company's permanent record and suppresses the manual search that would have
    found the real one.

    Returns THROTTLED (not False) when the re-probe was rate-limited, added
    2026-09-17: Workable is both the host that serves false empties under load
    and the host that 429s this walk, so a throttled confirm is the likeliest
    way this guard runs at all, and "could not confirm" is not "no board".
    """
    if budget is None:
        time.sleep(max(DELAY, 2.0))
    else:
        budget.sleep(max(DELAY, 2.0))
    again = probe(ats, slug, budget)
    if again is THROTTLED:
        return THROTTLED
    return again is not None and len(again) == 0


# SmartRecruiters is the one cheap probe whose endpoint is NOT hardcoded here.
# Every other branch of probe() builds a URL from a literal, which is fine because
# those URLs have never moved; the SmartRecruiters one has already been edited once
# (the limit=100 pagination fix of 2026-08-06) and a second copy of it in this file
# would be a second thing to remember to change. Read it from the same
# `_endpoints` block fetch_smartrecruiters reads, cached so a 15-name harvest does
# not re-parse a 1500-line watchlist per probe.
_SR_ENDPOINT = None

# Pagination cap for the SmartRecruiters probe, matching poll_ats.py's
# SMARTRECRUITERS_MAX_POSTINGS so discovery judges the same board the poller will
# read. NOT first-page-only, unlike the Rippling branch below, and the difference
# is not stylistic: SmartRecruiters serves 100/page and its large boards are the
# ones this project has already been burned by. See the branch for the Canva case.
SMARTRECRUITERS_PROBE_MAX = 500


def smartrecruiters_endpoint():
    """`_endpoints["smartrecruiters"]` from the watchlist, read once."""
    global _SR_ENDPOINT
    if _SR_ENDPOINT is None:
        with open(WATCHLIST, encoding="utf-8") as f:
            _SR_ENDPOINT = json.load(f)["_endpoints"]["smartrecruiters"]
    return _SR_ENDPOINT


# Rippling's public board API, read from the same `_endpoints` block as
# fetch_rippling for the reason given above for SmartRecruiters. Used only for a
# board whose listing redirects off ats.rippling.com; see probe()'s rippling
# branch.
_RIPPLING_API_ENDPOINT = None


def rippling_board_api_endpoint():
    """`_endpoints["rippling_board_api"]` from the watchlist, read once."""
    global _RIPPLING_API_ENDPOINT
    if _RIPPLING_API_ENDPOINT is None:
        with open(WATCHLIST, encoding="utf-8") as f:
            _RIPPLING_API_ENDPOINT = json.load(f)["_endpoints"]["rippling_board_api"]
    return _RIPPLING_API_ENDPOINT


# iCIMS URL template, read from the same `_endpoints` block fetch_icims reads
# (see poll_ats.py), same one-source-of-truth reasoning as the two readers
# above. ats_icims.ICIMS_HOST_TMPL is only the fallback for direct/test callers.
_ICIMS_ENDPOINT = None


def icims_endpoint():
    """`_endpoints["icims"]` from the watchlist, read once."""
    global _ICIMS_ENDPOINT
    if _ICIMS_ENDPOINT is None:
        with open(WATCHLIST, encoding="utf-8") as f:
            _ICIMS_ENDPOINT = json.load(f)["_endpoints"]["icims"]
    return _ICIMS_ENDPOINT


def _rippling_board_api(slug, budget=None):
    """[(title, location)] from Rippling's board API, or None on any failure.

    Reshaped through poll_ats.rippling_api_items, the poller's own normalizer,
    so a multi-location posting counts once here exactly as it does in the
    daily fetch.
    """
    import poll_ats as _P
    r = _get(rippling_board_api_endpoint().format(slug=slug), budget)
    if r is THROTTLED:
        return THROTTLED
    if not r:
        return None
    try:
        rows = r.json()
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    return [(j["name"], ", ".join(l["name"] for l in j["locations"]))
            for j in _P.rippling_api_items(rows)]


# ATSes that can never serve a board at a DOTTED slug (added 2026-09-17).
# slug_variants() emits dotted forms (`unit21.ai`) on purpose, because Ashby
# board names really do keep the dot (ambient.ai, far.ai, mistral.ai,
# happyrobot.ai on the watchlist) and so does at least one Lever site
# (lever/regal.ai). Sending them everywhere was not free, though. The same
# 2026-09-17 timing study that found the Workable 429s counted, from dotted
# variants alone:
#
#   jazzhr           15 SSL errors   {slug}.applytojob.com: a dot makes it a
#   pinpoint         15 SSL errors   {slug}.pinpointhq.com: second-level
#                                     subdomain the wildcard cert cannot cover
#   smartrecruiters  15 HTTP 400s    path-addressed, but the API rejects the
#                                     identifier outright rather than 404ing
#
# The first two address the board by SUBDOMAIN, so a dotted slug is not a
# plausible board address at all. SmartRecruiters is path-addressed, but a 400
# on every dotted identifier is the API saying the same thing. Greenhouse,
# Workable, and Rippling keep receiving them: they 404 cleanly and nothing
# measured says a dot is invalid there. Ashby and Lever keep them because a
# dotted slug is legitimate on both. probe() answers None for these pairs
# without sending anything: "no board can exist at this address" is exactly
# what None means.
#
# "icims" added 2026-09-18 BY ANALOGY, not by measurement -- no dotted-slug
# timing study has been run against it the way the 2026-09-17 study covered
# the other three. iCIMS addresses a board the same way JazzHR/Pinpoint do
# (tenant folded into a hostname label, `careers-{tenant}.icims.com`), so a
# dotted tenant would push the dot into a new DNS label the same way it does
# for those two, which is the shape that breaks a wildcard cert. Revisit if a
# real iCIMS tenant is ever found with a literal dot in its name.
NO_DOTTED_SLUG_ATSES = frozenset(("jazzhr", "pinpoint", "smartrecruiters", "icims"))


class Postings(list):
    """probe()'s [(title, location)] list, plus the board's newest posting date.

    `newest` is a date, or None when the ATS shows no posting dates (see
    FROZEN_BOARD_DAYS). It rides on the list so that every existing caller
    still reads a plain list, and so the date comes out of the same response
    the fit-titles did instead of costing a second request: Workable's
    allowance has none to spare.
    """

    def __init__(self, jobs=(), newest=None):
        super().__init__(jobs)
        self.newest = newest


def _newest_posted(rows, ats):
    """Newest posting date among an ATS's raw postings, or None if none has one.

    Read through poll_ats.extract_posted_date, so a board is dated here by the
    same fields the poller will date its postings by once it is enrolled.

    A posting whose date field will not parse is skipped, whatever it raises.
    The poller only ever dates postings that passed its title gate; this reads
    every posting on every board a name variant reaches, and a probe that
    raises aborts the whole run (see probe_cheap). A date is not worth that.
    """
    import poll_ats as _P
    dates = []
    for j in rows:
        try:
            d = _P.extract_posted_date(j, ats)
        except Exception:
            continue
        if d:
            dates.append(d)
    return max(dates) if dates else None


def _workday_newest(postings, board_url, budget=None):
    """Newest posting date on a Workday board's first page, or None if unknown.

    The CXS list is newest-first (checked 2026-10-10 on four boards; neighbours
    swap by a day at most) and dates each posting with a relative string, which
    poll_ats.extract_posted_date parses. "Posted 30+ Days Ago" is a FLOOR, and
    30 is under FROZEN_BOARD_DAYS, so a first page of nothing but floors cannot
    tell a 31-day-old board from a dead one. Only then are the first few
    postings resolved through the detail endpoint, with the poller's own
    resolver. If none resolves the answer is None, not a guess from the floor.

    That resolver sends its own request with the poller's timeout, outside
    _pace and the budget, so the budget is only consulted between lookups.
    Like _newest_posted, nothing here may raise on an odd field: the str()
    calls and the except are for a postedOn or externalPath that is not text.
    """
    import poll_ats as _P
    dates, floored = [], []
    for p in postings:
        raw = str(p.get("postedOn") or "")
        if "+" in raw:
            floored.append(p)
            continue
        try:
            d = _P.extract_posted_date({"_posted": raw}, "workday")
        except Exception:
            continue
        if d:
            dates.append(d)
    if dates:
        return max(dates)
    for p in floored[:WORKDAY_FLOOR_LOOKUPS]:
        if budget is not None and budget.expired():
            break
        d = _P._resolve_workday_start_date(board_url + str(p.get("externalPath") or ""))
        if d:
            dates.append(d)
    return max(dates) if dates else None


def board_age_days(res, today=None):
    """Days since the newest posting on the board assess() resolved, or None.

    None means the board cannot be judged: its ATS shows no posting dates, or
    the dates it shows could not be read. Callers must treat that as unknown,
    never as frozen, the same rule extract_posted_date sets for a single
    posting.
    """
    newest = res.get("newest_posting")
    if newest is None:
        return None
    return ((today or date.today()) - newest).days


def _freshness_note(res, skipped=False):
    """Enrollment-reason clause recording what the frozen-board check saw."""
    age = board_age_days(res)
    if age is None:
        return "; no posting dates read, so the frozen-board check did not run"
    note = f", newest posting {res['newest_posting'].isoformat()}"
    if skipped and age > FROZEN_BOARD_DAYS:
        note += (f", {age} days old and past the {FROZEN_BOARD_DAYS}-day "
                 f"frozen-board cutoff: enrolled by hand with --skip-freshness")
    return note


def probe(ats: str, slug: str, budget=None):
    """[(title, location)] if the board resolves, None if not, THROTTLED if unknown.

    THROTTLED means the ATS rate-limited the request (after _send's one retry),
    so nothing is known about this (ats, slug). It must never be read as None:
    see the THROTTLED block above.

    The list is a Postings on the five ATSes that date their postings
    (Greenhouse, Ashby, Lever, Workable, SmartRecruiters), which is where
    assess() reads the board's newest posting date from. The other branches
    return a plain list on purpose: see FROZEN_BOARD_DAYS.
    """
    if "." in slug and ats in NO_DOTTED_SLUG_ATSES:
        return None
    if ats == "greenhouse":
        r = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        rows = r.json().get("jobs", [])
        return Postings(
            [(j.get("title", ""), (j.get("location") or {}).get("name", ""))
             for j in rows],
            _newest_posted(rows, ats))
    if ats == "ashby":
        # The country stamp mirrors parse_location's ashby branch in poll_ats.py.
        # workplaceType is deliberately NOT mirrored here: it only ever ADDS
        # "Remote"/"Hybrid" to the string, which matters for scoring an enrolled
        # role and not for judging whether a board carries US-reachable fit-space.
        r = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        rows = r.json().get("jobs", [])
        out = Postings(newest=_newest_posted(rows, ats))
        for j in rows:
            addr = ((j.get("address") or {}).get("postalAddress") or {})
            out.append((j.get("title", ""),
                        countries.stamp(j.get("location", ""),
                                        addr.get("addressCountry"))))
        return out
    if ats == "lever":
        r = _get(f"https://api.lever.co/v0/postings/{slug}?mode=json", budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        rows = r.json()
        return Postings(
            [(j.get("text", ""),
              countries.stamp((j.get("categories") or {}).get("location", ""),
                              j.get("country")))
             for j in rows],
            _newest_posted(rows, ats))
    if ats == "workable":
        # Location comes from the poller's own parser (fixed 2026-09-17). This
        # branch used to read `location or city`, which is empty for a fully
        # remote Workable posting: those carry city "" and state "" and put the
        # facts in `country` and `telecommuting` instead. The probe therefore
        # scored every city-less remote-US role as location "", us_reachable
        # said no, and the company was rejected as "zero qualifying fit-titles"
        # while the daily poller would have read the same record as "Remote
        # United States". Whip Around was the case: a tier1 remote-US
        # "Operations Manager, Customer Success & AI Enablement", rejected
        # 2026-09-17 and caught only because Aneesh pasted the link.
        import poll_ats as _P
        r = _get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true",
                 budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        rows = r.json().get("jobs", [])
        out = Postings(newest=_newest_posted(rows, ats))
        for j in rows:
            loc = _P.parse_location(j, "workable")
            out.append((j.get("title", ""), "" if loc == "Unknown" else loc))
        return out
    if ats == "pinpoint":
        r = _get(f"https://{slug}.pinpointhq.com/postings.json", budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        out = []
        for j in r.json().get("data", []):
            loc = j.get("location") or {}
            parts = [p.strip() for p in [loc.get("city"), loc.get("province")] if p and p.strip()]
            label = ", ".join(parts) if parts else (loc.get("name") or "")
            out.append((j.get("title", ""), label))
        return out
    if ats == "jazzhr":
        # JazzHR answers 200 for a slug with no board, serving a fixed "JazzHR -
        # Inactive Career Page" instead of redirecting or 404ing. So the title
        # check below is the whole probe: without it a name-variant sweep would
        # "resolve" amazon, microsoft, oracle, cisco and capitalone, all of which
        # return that page (verified 2026-09-03). Reuses the poller's own parser
        # so the probe and the daily fetch cannot drift apart.
        import poll_ats as _P
        r = _raw_get(f"https://{slug}.applytojob.com/apply/", budget)
        if _is_throttled(r):
            return THROTTLED
        if not _P.jazzhr_board_live(r):
            return None
        out = []
        for block in _P.JAZZHR_ITEM_RE.split(r.text)[1:]:
            m = _P.JAZZHR_LINK_RE.search(block)
            if not m:
                continue
            loc = _P.JAZZHR_LOC_RE.search(block)
            out.append((_P._jazzhr_text(m.group(2)),
                        _P._jazzhr_text(loc.group(1)) if loc else ""))
        return out
    if ats == "rippling":
        # First page only (20 postings) -- enough to judge fit-space; the real
        # daily poll (fetch_rippling in poll_ats.py) paginates fully once a
        # company is actually enrolled.
        #
        # _raw_get, not _get: a custom-domain board's listing redirects to the
        # company's own careers page (Nutrient, 2026-09-11), and that page's
        # status says nothing about the board. Landing off ats.rippling.com
        # means the board exists and is served elsewhere, so read the board API
        # the same way fetch_rippling does. An unknown slug still 404s ON
        # ats.rippling.com, so the slug walk never reaches the fallback.
        r = _raw_get(f"https://ats.rippling.com/{slug}/jobs", budget)
        if r is None:
            return None
        if (urlsplit(r.url).hostname or "") != "ats.rippling.com":
            return _rippling_board_api(slug, budget)
        if _is_throttled(r):
            return THROTTLED
        if r.status_code != 200:
            return None
        m = re.search(
            r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
            r.text, re.DOTALL)
        if not m:
            return None
        try:
            next_data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            return None
        queries = (next_data.get("props", {}).get("pageProps", {})
                   .get("dehydratedState", {}).get("queries", []))
        job_query = next(
            (qy for qy in queries
             if isinstance(qy.get("queryKey"), list) and "job-posts" in qy["queryKey"]),
            None)
        if not job_query:
            return None
        items = job_query.get("state", {}).get("data", {}).get("items", []) or []
        out = []
        for j in items:
            locs = j.get("locations") or []
            names = [l.get("name") for l in locs if l.get("name")]
            out.append((j.get("name", ""), ", ".join(names)))
        return out
    if ats == "icims":
        # Added 2026-09-18. Unlike SmartRecruiters, JazzHR, and Comeet, iCIMS
        # DOES 404 a bad tenant cleanly (verified live against six bogus
        # tenants -- see ats_icims.py's module docstring), so this branch can
        # sit anywhere in CHEAP_ATSES on collision-risk grounds; it is placed
        # right before smartrecruiters purely on cost (one classic-HTML GET,
        # same class as jazzhr/pinpoint above it).
        #
        # PAGINATES, same reasoning as the SmartRecruiters branch below: the
        # only board big enough to prove this live (Peraton, 1526 reqs / 31
        # pages) would have its later-page fit-titles invisible to a
        # first-page-only probe, same failure class as Canva's SmartRecruiters
        # miss. Shares parse_icims_page/icims_page_count with fetch_icims in
        # poll_ats.py so discovery and the daily fetch read the same markup.
        base_template = icims_endpoint()
        jobs = []
        page = 0
        total_pages = None
        while len(jobs) < ats_icims.ICIMS_MAX_POSTINGS:
            r = _get(ats_icims.icims_search_url(slug, page, base_template), budget)
            if r is THROTTLED:
                # Page one throttled: nothing known about this tenant. A later
                # page throttled: a truncated read of a board already proven
                # real, kept exactly like any other short read below.
                if not jobs:
                    return THROTTLED
                break
            if not r:
                # _get folds a 404 and a network failure into the same None.
                # Page one is the no-board decision either way; a later page
                # doing this just ends the walk with what was already read.
                if not jobs:
                    return None
                break
            if page == 0 and not jobs and ats_icims.looks_like_redirect_skin(r.text):
                # A real tenant (confirmed live: GitHub) that serves a
                # custom-skinned front end this parser cannot read. Not proof
                # of "no board" (the 200 says the tenant exists) and not a
                # genuine empty board either, so this must not fall through to
                # the ordinary empty-board path (which would get "confirmed"
                # by _confirm_empty and recorded as a real empty board). None
                # is the honest answer this probe can give: "could not be
                # read", which is what a no_board rejection already says.
                return None
            page_jobs = ats_icims.parse_icims_page(r.text)
            if page == 0:
                total_pages = ats_icims.icims_page_count(r.text)
            if not page_jobs:
                break
            jobs.extend(page_jobs)
            page += 1
            if total_pages is not None and page >= total_pages:
                break
            if len(page_jobs) < ats_icims.ICIMS_PAGE_SIZE:
                break
        return [(j["title"], j["location"]) for j in jobs[:ats_icims.ICIMS_MAX_POSTINGS]]
    if ats == "gem":
        # See ats_gem.py's module docstring for the full account. Short version:
        # jobs.gem.com is ONE fixed POST GraphQL endpoint for every company, slug
        # passed as a variable, never as part of the URL, so unlike every other
        # branch here this can't be a plain _get. It CAN cleanly 404-equivalent a
        # bad slug, though (jobBoardExternal is null, verified live and with a
        # dotted bogus slug), so it earns a slot in the normal cheap walk rather
        # than being held back to last like SmartRecruiters.
        r = _post(ats_gem.GRAPHQL_URL, ats_gem.build_list_payload(slug), budget)
        if r is THROTTLED:
            return THROTTLED
        if not r:
            return None
        try:
            board_exists, postings = ats_gem.parse_board_response(r.json())
        except (ValueError, KeyError, IndexError, TypeError):
            return None
        if not board_exists:
            return None
        return [(j.get("title", ""), ats_gem.location_string(j)) for j in postings]
    if ats == "smartrecruiters":
        # Added 2026-09-03, the SmartRecruiters half of the same gap probe_comeet
        # closed the same day: poll_ats.py has read this ATS since 2026-06-30
        # (fetch_smartrecruiters, ServiceNow and Nexthink polled through it daily)
        # while discovery could not resolve it, so a SmartRecruiters-hosted company
        # was written to `rejected` with unpollable=True -- the one flag that stops
        # it ever being re-checked. Unlike Comeet this needed no new resolution
        # model: the boards ARE slug-addressed, and slug_variants() has generated
        # the capitalised forms they require since 2026-08-27.
        #
        # RETURNS None, NEVER [], AND THAT IS THE WHOLE DIFFICULTY. The postings
        # API answers 200 with {"totalFound": 0, "content": []} for a slug that
        # does not exist rather than 404ing, so "no such company" and "real board,
        # nothing posted" are the same response. An empty result here is therefore
        # overwhelmingly a slug collision, not a quiet board, and it must not reach
        # assess()'s _confirm_empty path: that guard exists to re-probe a flaky
        # 200-with-no-jobs, and a re-probe of a nonexistent slug returns the same
        # confident 200, so it would CONFIRM the collision and write a wrong
        # ats/slug onto the company's permanent record. This is not hypothetical --
        # it is the failure probe_workday's docstring cites, where a 2026-08-28
        # sweep reported ten companies resolved and every one was a collision.
        #
        # PAGINATES, and must. This was first-page-only for a few hours on
        # 2026-09-03, copying the Rippling branch's "enough to judge fit-space"
        # reasoning, and that reasoning is wrong for this ATS specifically -- it
        # reintroduced one layer up the exact bug _smartrecruiters_notes records
        # fetch_smartrecruiters being fixed for on 2026-08-06, where a live
        # Atlanta CSM role at ServiceNow was invisible because it sorted past
        # position 100. Caught the same day on Canva: 267 postings, and all FOUR
        # of its US Implementation Manager reqs (tier2) sit past the first page,
        # so the probe reported the board as having zero fit-space and the
        # company stayed rejected. A board big enough to need page two is exactly
        # the board most likely to be carrying something.
        #
        # Cost is negligible because pagination only happens on a board that has
        # already resolved, which is rare -- 12 of 213 names in the backlog sweep.
        base = smartrecruiters_endpoint().format(slug=slug)
        sep = "&" if "?" in base else "?"
        postings = []
        offset = 0
        while offset < SMARTRECRUITERS_PROBE_MAX:
            r = _get(f"{base}{sep}offset={offset}", budget)
            if r is THROTTLED:
                # Page one throttled: nothing known about this slug. A later
                # page throttled: a truncated read of a board that has already
                # proven real, kept exactly like any other short read below.
                if not postings:
                    return THROTTLED
                break
            if not r:
                break
            try:
                data = r.json()
            except ValueError:
                break
            page = data.get("content") or []
            total = data.get("totalFound")
            # The no-board test is the FIRST page's answer only. A later page
            # failing or coming back short is a truncated read of a real board,
            # which is worth keeping; page one coming back empty is a collision.
            if not postings and (not page or (isinstance(total, int) and total <= 0)):
                return None
            if not page:
                break
            postings.extend(page)
            offset += len(page)
            if isinstance(total, int) and offset >= total:
                break
        if not postings:
            return None
        out = Postings(newest=_newest_posted(postings, ats))
        for j in postings:
            # Same location assembly as poll_ats.py's smartrecruiters branch in
            # extract_location, so a board scores here the way it will score once
            # enrolled -- including folding `remote` into the string, which is what
            # us_reachable / tier3_location_ok read.
            loc = j.get("location") or {}
            full = loc.get("fullLocation") or ", ".join(
                p for p in [loc.get("city"), countries.display(loc.get("country"))] if p)
            if loc.get("remote"):
                full = f"Remote {full}".strip()
            out.append((j.get("name", ""), countries.stamp(full, loc.get("country"))))
        return out
    return None


# The slug-addressed ATSes, in the order assess() EVALUATES a slug's results.
# SmartRecruiters stays last for the collision reason given in assess(); the
# order is load-bearing there and nowhere else. iCIMS and Gem sit before it
# (not after) because both CAN reject a bad slug (iCIMS 404s a bogus tenant;
# Gem answers jobBoardExternal null -- see their probe() branches and
# ats_icims.py / ats_gem.py), so neither carries SmartRecruiters' collision risk.
CHEAP_ATSES = ("greenhouse", "ashby", "lever", "workable", "pinpoint",
               "rippling", "jazzhr", "icims", "gem", "smartrecruiters")


def probe_cheap(slug, atses, budget=None):
    """{ats: probe(ats, slug)} for several ATSes at once, one thread per ATS.

    Added 2026-09-17, after two consecutive daily runs were dominated by
    timeouts (16 of 30 companies on 09-16, 10 of 30 plus 2 of 5 on 09-17) and
    companies were being written off as unresolvable without evidence.

    THE CAP WAS NOT THE PROBLEM AND NEITHER WAS WORKDAY. Measured that day with
    a 300s budget, the Workday walk cost 1.7-3.4s per name -- its 422
    short-circuit fires exactly as documented, 5 requests per tenant -- while
    this loop alone cost 46-69s:

        name                  cheap walk        rest of the name
        TriNet                130 req  49.5s     2.0s comeet   1.7s workday
        Remo Health           152 req  62.8s    43.4s comeet   3.4s workday
        WealthCounsel, LLC    168 req  69.0s     3.4s comeet   3.3s workday
        Allegis Group         152 req  60.7s     2.1s comeet   2.9s workday
        Unit21                128 req  46.4s     2.1s comeet   2.2s workday

    No request in that phase came near TIMEOUT and none was retried. It is
    simply 16-21 slug variants times eight ATSes -- 130-170 requests at a median
    0.14s (Greenhouse) to 0.83s (JazzHR) -- issued one after another. The names
    printed as timing out "during the Workday tenant walk" had already spent
    their 60s here and merely tripped the cap at the next gate, which made
    Workday look guilty for a bill this loop ran up.

    The eight ATSes are eight INDEPENDENT hosts, so the serialization bought
    nothing. Probing them concurrently makes the wall clock the slowest single
    ATS rather than the sum of all eight. Same six names, whole-company wall
    clock, before -> after (this change plus CONNECT_TIMEOUT):

        TriNet 57.5 -> 23.8   M-Files 4.4 -> 1.4   Remo Health 111.2 -> 33.3
        WealthCounsel 76.9 -> 21.5   Allegis 66.7 -> 20.7   Unit21 51.0 -> 46.3

    Unit21 is the honest caveat: two Greenhouse 404s in that run took 18.6s and
    13.4s, against a 0.14s median and a 2.7s worst case when the same probes ran
    serially. Tightening the spacing to ~0.85s does occasionally provoke a stall
    on that host. Two requests in 93 is not enough to tune against, and 46.3s is
    still inside the 60s cap, so it is left alone and written down instead.

    What this does NOT change:
      - Politeness. DELAY is enforced per SERVICE in _pace, now under a
        per-service lock, so each ATS still sees at most one request per DELAY.
        The fan-out tightens the real spacing from ~3.3s to ~0.85s, which is
        still more than twice DELAY.
      - Evaluation order, and therefore every collision rule that depends on it.
        assess() reads this dict back in CHEAP_ATSES order, so the first board
        with fit-titles still wins and SmartRecruiters is still considered last.
      - Any probe's own logic: probe() is called unmodified, so the
        SmartRecruiters None-vs-[] distinction, the JazzHR inactive-page check,
        the Rippling custom-domain fallback and _confirm_empty are untouched.
      - Exceptions. fut.result() re-raises rather than swallowing, so a probe
        that raises still aborts the run exactly as it did before.

    What it does change: on a slug where an early ATS would have answered,
    the later ones are now probed too, because they are already in flight. That
    is at most seven extra one-shot API calls per resolved company, spread over
    seven different hosts, and it is the price of not knowing the winner until
    the round is over. The worst case -- a name that resolves nothing -- issues
    exactly the same requests as before.

    Values are passed through untouched, so a dict entry can be THROTTLED as
    well as None or a list; assess() owns telling them apart.
    """
    if len(atses) == 1:
        return {atses[0]: probe(atses[0], slug, budget)}
    with ThreadPoolExecutor(max_workers=len(atses)) as pool:
        futures = [(ats, pool.submit(probe, ats, slug, budget)) for ats in atses]
        return {ats: fut.result() for ats, fut in futures}


WORKDAY_HOSTS = ["wd1", "wd5", "wd3", "wd12", "wd101"]
WORKDAY_SITES = ["Careers", "External", "ExternalCareers", "External_Career_Site",
                 "Search", "careers", "Jobs", "US", "Global", "ext", "CareerSite"]


def probe_workday(slug: str, budget=None):
    """Resolve a Workday board. Returns ([(title, location)], meta) or (None, None),
    or (THROTTLED, None) when a host rate-limited the walk and nothing resolved.

    Workday is addressed by THREE parts (tenant, host, site) rather than the
    single slug every other ATS here uses, so it gets its own function instead
    of being bent into probe(). Added 2026-08-28: harvest_ats.py probed five
    ATSes and never Workday, which is why it rejected General Motors, Brown &
    Brown, and Reputation as unpollable even though all three had large live
    Workday boards. The documented site:myworkdayjobs.com fallback was supposed
    to catch those by hand and reliably did not, because the rejection reason
    said "worth one manual search if the company matters" and nobody ran it.

    Cost is controlled by the STATUS CODE, not by DNS. myworkdayjobs.com serves
    wildcard DNS -- every tenant name resolves, including gibberish -- so a DNS
    gate was tried first and did nothing but add latency ahead of 55 requests per
    slug variant (5 hosts x 11 sites), which timed out a three-company test run at
    600s. The CXS endpoint distinguishes the two failures cleanly and fast (~0.3s):

        422  tenant does not exist on this host  -> stop, skip its 11 site names
        404  tenant exists, wrong site name      -> keep walking the site list
        200  hit

    So one request rules a host out. The common all-miss case is 5 requests per
    slug variant instead of 55, and the full site walk only happens on a host that
    has already proven the tenant is real.

    Requires total > 0. An empty-but-valid board is treated as no board, matching
    how assess() already handles the other ATSes -- and more sharply, a probe that
    accepts a zero count is how the 2026-08-28 sweep initially reported ten
    companies as resolved when every one was a slug collision (the SmartRecruiters
    API returns totalFound:0 rather than 404 for nonexistent slugs).
    """
    # Static site names plus ones derived from the tenant. The derived forms are
    # not speculative: crowdstrikecareers, TrimbleCareers, and SynechronCareers
    # are all real boards resolved by hand, and they share this shape. They cost
    # nothing in the common case, because a 422 short-circuits the whole list
    # before any of them is tried; they only lengthen the walk on a host where the
    # tenant has already proven real, which is exactly when trying harder pays.
    sites = WORKDAY_SITES + [
        f"{slug}careers", f"{slug}Careers", f"{slug}_careers",
        f"Careers_{slug.upper()}",
    ]
    body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}
    # A 429 here used to fall through to `continue` and read as "404, wrong
    # site name", and a host that throttled every site read as a clean miss.
    # Now it ends that HOST (a 429 says nothing about the tenant, and the
    # remaining sites would be asked of a host that is refusing) and, if
    # nothing resolves anywhere, the whole answer is THROTTLED. 2026-09-17.
    throttled = False
    for host in WORKDAY_HOSTS:
        if budget is not None and budget.expired():
            return None, None
        fqdn = f"{slug}.{host}.myworkdayjobs.com"
        for site in sites:
            # Checked per SITE, not just per host. The 422 short-circuit only
            # helps when the tenant is absent; the expensive case is a tenant
            # that RESOLVES and 404s on all ~15 site names, and that walk lives
            # entirely inside this inner loop.
            if budget is not None and budget.expired():
                return None, None
            url = f"https://{fqdn}/wday/cxs/{slug}/{site}/jobs"
            r = _send("post", url, budget, json=body)
            if r is None:
                break          # network trouble on this host; try the next one
            if _is_throttled(r):
                throttled = True
                break
            if r.status_code == 422:
                break          # no such tenant here -- don't try the other sites
            if r.status_code != 200:
                continue       # 404: wrong site name, keep walking
            try:
                d = r.json()
            except Exception:
                continue
            if not isinstance(d.get("total"), int) or d["total"] <= 0:
                continue
            postings = d.get("jobPostings", [])
            jobs = [(p.get("title", ""), p.get("locationsText", "")) for p in postings]
            return jobs, {"wd_host": fqdn, "wd_tenant": slug, "wd_site": site,
                          "total": d["total"],
                          "newest_posting": _workday_newest(
                              postings, f"https://{fqdn}/wday/cxs/{slug}/{site}", budget)}
    return (THROTTLED, None) if throttled else (None, None)


# ---------------------------------------------------------------------------
# Comeet
# ---------------------------------------------------------------------------
# Added 2026-09-03, from the FOURTH instance of the "unsupported-ATS-looks-like-
# no-ATS" miss class named in watchlist_companies.json -> _comeet_notes (Napier
# AI/Pinpoint, Nerdio/Rippling, Stampli/Comeet were one through three). Upwind
# Security is the sharpest of the four, because Comeet is NOT unsupported here:
# poll_ats.py has had fetch_comeet since 2026-08-20 and polls Stampli through it
# daily. Only DISCOVERY was broken, and it was broken structurally rather than
# by a missing slug guess.
#
# WHY NO AMOUNT OF SLUG WIDENING COULD EVER HAVE FIXED THIS. Every other adapter
# in this file is addressed by a name-derived string, so slug_variants() is the
# whole resolution strategy and widening it (as on 2026-08-31) buys real
# coverage. Comeet has no slug at all: its API is keyed by a per-company
# `comeet_uid` ("49.004", "F6.007") and a public widget `comeet_token`, neither
# of which is derivable from anything -- they exist only in the company's own
# careers page. So Upwind was rejected on 2026-09-02 with "No board resolved
# from deterministic name-variant slugs", which was true and useless: it had a
# live 58-position board carrying a "Technical Account Manager (US Remote)" req,
# and the LinkedIn harvest had surfaced that same req twice while the poller
# structurally could not see it.
#
# The resolution path is therefore inverted from every other probe: name ->
# careers page -> scraped credentials -> board, instead of name -> slug ->
# board. That is more speculative than a slug guess, so it runs LAST among the
# cheap probes and its result is written with the careers URL it came from
# (comeet_careers_url on the watchlist entry) so a wrong-company hit is
# auditable rather than silent.
COMEET_ENDPOINT = ("https://www.comeet.co/careers-api/2.0/company/{uid}/positions"
                   "?token={token}&details=false")

# details=false, unlike poll_ats.py's ATS_ENDPOINTS["comeet"]. The position list
# is identical either way; `details` only adds the Description/Requirements HTML,
# which the poller flattens for the industry exclusion and this file has no use
# for. Dropping it takes the Upwind payload from ~287KB to a fraction of that.

# Markup the Comeet widget leaves on a careers page. The class names come from
# the widget's own DOM; the rest come from the three embed shapes below.
COMEET_MARKERS = ("comeet-outer-wrapper", "comeet-groups-list", "comeet-position-info",
                  "comeetvar", "careers-api/2.0/company",
                  "COMEET.init", "careers-api/api.js")

# Paths worth trying on a domain that has proven live. Ordered by how common
# they are; /careers alone covers both companies confirmed on Comeet so far.
CAREERS_PATHS = ("/careers", "/jobs", "/company/careers", "/about/careers", "/join-us")

# TLDs tried when guessing a company's own domain. Deliberately short: this is
# the speculative half of the walk and each miss is a DNS failure, which is
# cheap but not free.
DOMAIN_TLDS = ("com", "io", "ai", "co")

# A domain that resolves but has no Comeet widget still costs a full path walk,
# so cap how many live domains are walked. Two is enough in practice (the apex
# and one alternate spelling); the third is slack for names whose first-word
# guess collides with an unrelated live site.
MAX_CAREERS_DOMAINS = 3

# Same-origin scripts followed when a page shows Comeet markup but no inline
# credentials -- see comeet_credentials().
MAX_SCRIPT_HOPS = 3

# Embed shape 1, the Comeet WordPress plugin: a wp_localize_script block reading
# `var comeetvar = {"comeet_token":"...","comeet_uid":"...", ...}`. Both
# companies confirmed live on Comeet (Stampli 2026-08-20, Upwind 2026-09-03) use
# this, and in both the credentials sit inline in the raw careers HTML.
_COMEET_WP_UID = re.compile(r'"comeet_uid"\s*:\s*"([^"]{2,32})"')
_COMEET_WP_TOKEN = re.compile(r'"comeet_token"\s*:\s*"([^"]{8,64})"')

# Embed shape 2, the generic script embed: the credentials ride in the URL of a
# comeet.co careers-api include rather than in a JS object. Matched against the
# page source AND against followed script bodies, since a bootstrap loader can
# build this URL rather than emitting it.
_COMEET_API_URL = re.compile(
    r'careers-api/2\.0/company/([A-Za-z0-9][A-Za-z0-9.\-]{1,30})'
    r'/[A-Za-z_]+\?[^"\'\s>]{0,200}?token=([A-Za-z0-9]{8,64})')

# Embed shape 3, the Comeet JS API: a hand-written `COMEET.init({ token: '...',
# 'company-uid': '...', ... })` call, with the loader pulled from
# comeet.co/careers-api/api.js. Found 2026-09-11 on alice.io (Alice, formerly
# ActiveFence), where it resolved to nothing for two reasons at once: none of
# the markers above appear on that page, and the uid key is the quoted,
# hyphenated 'company-uid', which the loose `\buid\s*[:=]` pattern cannot
# reach past its closing quote. The two keys are read only from inside the
# init object, so a `token:` in some unrelated analytics script can't pair
# with it. The `}\s*\)` terminator is what ends the object: an inner object
# closes on `},` rather than `})`.
_COMEET_INIT_BLOCK = re.compile(r'COMEET\.init\(\s*\{([\s\S]{0,2000}?)\}\s*\)')
_COMEET_INIT_UID = re.compile(r'["\']?company-uid["\']?\s*:\s*["\']([^"\']{2,32})["\']')
_COMEET_INIT_TOKEN = re.compile(
    r'(?<![\w-])["\']?token["\']?\s*:\s*["\']([A-Za-z0-9]{8,64})["\']')

# Loose fallback for a hand-rolled embed that assigns the two values separately.
# Kept tight on SHAPE rather than on key name -- a Comeet uid is two chars, a
# dot, three chars ("49.004", "F6.007"), and the token is a long hex string --
# because bare `uid`/`token` keys appear all over a marketing page's analytics
# and consent scripts. Only consulted once the markers above already proved the
# page is a Comeet page.
_COMEET_LOOSE_UID = re.compile(
    r'\buid\s*[:=]\s*["\']([A-Za-z0-9]{2}\.[A-Za-z0-9]{3})["\']')
_COMEET_LOOSE_TOKEN = re.compile(
    r'\btoken\s*[:=]\s*["\']([A-Fa-f0-9]{16,64})["\']')

_COMEET_SCRIPT_SRC = re.compile(r'<script[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)


def looks_like_comeet(html: str) -> bool:
    return any(m in html for m in COMEET_MARKERS)


def _credentials_from_text(text: str):
    """(uid, token) from one document, or None. Tries all three embed shapes."""
    uid = _COMEET_WP_UID.search(text)
    token = _COMEET_WP_TOKEN.search(text)
    if uid and token:
        return uid.group(1), token.group(1)
    for block in _COMEET_INIT_BLOCK.finditer(text):
        uid = _COMEET_INIT_UID.search(block.group(1))
        token = _COMEET_INIT_TOKEN.search(block.group(1))
        if uid and token:
            return uid.group(1), token.group(1)
    pair = _COMEET_API_URL.search(text)
    if pair:
        return pair.group(1), pair.group(2)
    uid = _COMEET_LOOSE_UID.search(text)
    token = _COMEET_LOOSE_TOKEN.search(text)
    if uid and token:
        return uid.group(1), token.group(1)
    return None


def comeet_credentials(html: str, page_url: str, budget=None):
    """Scrape (comeet_uid, comeet_token) from a careers page, or None.

    The credentials are usually inline (the WordPress plugin emits them in a
    `comeetvar` block), but they do not have to be: a site can include a
    bootstrap script that carries them instead, leaving the raw HTML with only
    the widget's wrapper divs. So when the page is recognisably a Comeet page
    and yet holds no credentials, follow its own comeet-named scripts and look
    there. Bounded at MAX_SCRIPT_HOPS and to same-origin comeet-named includes
    -- this is a credential scrape, not a crawl, and following arbitrary
    third-party scripts off a marketing page is not something this script should
    ever do.
    """
    found = _credentials_from_text(html)
    if found:
        return found
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(page_url))
    hops = 0
    # A throttled script hop means the credentials may well be in it: return
    # THROTTLED rather than None if nothing else yields them (2026-09-17).
    throttled = False
    for m in _COMEET_SCRIPT_SRC.finditer(html):
        if hops >= MAX_SCRIPT_HOPS:
            break
        src = m.group(1)
        if "comeet" not in src.lower():
            continue
        if src.startswith("//"):
            src = "https:" + src
        elif src.startswith("/"):
            src = origin + src
        elif not src.startswith("http"):
            continue
        if urlsplit(src).netloc not in (urlsplit(page_url).netloc, "www.comeet.co",
                                        "comeet.co"):
            continue
        hops += 1
        r = _get(src, budget)
        if r is THROTTLED:
            throttled = True
            continue
        if r is None:
            continue
        found = _credentials_from_text(r.text)
        if found:
            return found
    return THROTTLED if throttled else None


def domain_candidates(name: str):
    """Plausible own-domains for a company, most-specific first.

    Comeet is reached through the company's own site, so this is the one place
    in the file that has to guess a DOMAIN rather than a board slug. Full name
    before first word ("upwindsecurity.com" before "upwind.com") because the
    longer form is far less likely to collide with an unrelated business; the
    hit that matters, Upwind's real "upwind.io", is found on the first-word pass.
    """
    n = re.sub(r"[''`]", "", name.strip().lower())

    # A name that already IS a domain resolves to itself and nothing else.
    if re.search(r"\.(io|com|ai|co|dev|so|app|net|org|xyz)$", n):
        return [re.sub(r"[^a-z0-9.\-]+", "", n)]

    words = re.sub(r"[^a-z0-9 ]+", " ", n).split()
    nospace = "".join(words)
    stripped = re.sub(r"(inc|llc|ltd|corp|co|company|labs|technologies|technology)$",
                      "", nospace)
    # A hyphen in the name can be part of the real domain, so it goes first when
    # there is one. Global-e's board lives at global-e.com; dropping the hyphen
    # gave only globale.com and global.com, and the probe missed it (2026-10-20).
    hyphenated = (re.sub(r"[^a-z0-9\-]+", "", re.sub(r"\s+", "", n)).strip("-")
                  if "-" in n else "")
    bases, seen = [], set()
    for b in (hyphenated, nospace, stripped, _first_word(n)):
        if b and len(b) > 2 and b not in seen:
            seen.add(b)
            bases.append(b)
    return [f"{b}.{tld}" for b in bases for tld in DOMAIN_TLDS]


def _redirected_home(response) -> bool:
    """True if a careers URL landed on the site root -- i.e. the path did not exist.

    A soft 404. It matters more here than the status code does, because the two
    pages this walk must tell apart are "the careers page" and "the homepage",
    and a homepage on a Comeet-using site trips looks_like_comeet() on its
    sitewide script and CSS includes while carrying no credentials at all. That
    is not hypothetical: upwindsecurity.io is a parked domain that redirects
    every path to https://www.upwind.io/, whose 490KB homepage matches the
    markers, yields no credentials, and then costs three script hops to
    disprove.
    """
    return urlsplit(response.url).path.strip("/") == ""


def probe_comeet(name: str, budget=None):
    """Resolve a Comeet board from a company NAME. ([(title, location)], meta) or (None, None),
    or (THROTTLED, None) if a 429 anywhere on the walk left the answer unknown.

    Walks name-derived domains, and on each one that actually answers, walks a
    short list of careers paths looking for the widget.

    Three rules keep this from turning into an open-ended fetch of company
    marketing pages, which is the real cost risk here -- a careers page is
    hundreds of KB where an ATS API response is a few. All three were added
    after measuring the Upwind walk at 63s standalone, against a 60s
    per-company budget that also has to cover the slug walk. With them it is
    22s, and the whole harvest of that name went 57.5s -> 47.6s. Measured
    misses are cheaper still (Nscale 3.4s, 11 requests), because rule three
    ends most domains after a single page:

      - A path that redirects to the site root did not exist (_redirected_home).
        Skip it, and abandon that domain: a domain that answers /careers from
        its homepage is ignoring paths, so its other paths will do the same.
        Re-queue where it redirected TO instead, which is how a parked
        name-variant domain leads to the real site rather than wasting the walk.
      - A domain whose careers page resolves onto a host already walked is a
        duplicate, not a second chance.
      - A 200 careers page WITHOUT Comeet markup ends that domain's walk. The
        careers page has been found and it is not Comeet; trying four more paths
        on the same site cannot change that.

    Requires a non-empty board, matching probe() and probe_workday(): an
    empty-or-invalid response must not be allowed to write a uid/token pair onto
    a company's permanent record.
    """
    queue = list(domain_candidates(name))
    seen_domains = set(queue)
    walked_hosts = set()
    walked = 0
    # Any 429 on the way -- careers page, script hop, or the Comeet API itself
    # -- turns a final miss into THROTTLED instead of (None, None). 2026-09-17.
    throttled = False
    while queue:
        if budget is not None and budget.expired():
            return None, None
        if walked >= MAX_CAREERS_DOMAINS:
            break
        domain = queue.pop(0)
        first = _raw_get(f"https://{domain}{CAREERS_PATHS[0]}", budget)
        if first is None:
            continue          # domain does not resolve; nothing else to try here
        if _is_throttled(first):
            throttled = True
            continue
        host = urlsplit(first.url).netloc
        if host in walked_hosts:
            continue          # a second spelling of a site already walked
        if _redirected_home(first):
            # Parked or path-ignoring domain. Follow it to the host it actually
            # serves, and try the careers paths there.
            if host and host not in seen_domains:
                seen_domains.add(host)
                queue.append(host)
            continue
        walked_hosts.add(host)
        walked += 1
        for path in CAREERS_PATHS:
            if budget is not None and budget.expired():
                return None, None
            url = f"https://{domain}{path}"
            r = first if path == CAREERS_PATHS[0] else _raw_get(url, budget)
            if _is_throttled(r):
                throttled = True
                continue
            if r is None or r.status_code != 200 or _redirected_home(r):
                continue
            html = r.text
            if not looks_like_comeet(html):
                break         # real careers page, different ATS -- stop here
            creds = comeet_credentials(html, r.url or url, budget)
            if creds is THROTTLED:
                throttled = True
                continue
            if not creds:
                continue
            uid, token = creds
            api = _get(COMEET_ENDPOINT.format(uid=uid, token=token), budget)
            if api is THROTTLED:
                throttled = True
                continue
            if api is None:
                continue
            try:
                positions = api.json()
            except (json.JSONDecodeError, ValueError):
                continue
            if not isinstance(positions, list) or not positions:
                continue
            jobs = []
            for p in positions:
                if p.get("is_internal"):
                    continue
                loc = p.get("location") or {}
                # Mirrors parse_location's comeet branch in poll_ats.py: city +
                # state, falling back to the location name, then the country
                # stamp. is_remote is deliberately NOT consulted -- it was true
                # on 19/19 Stampli postings, 17 of which describe in-office days,
                # and reading it here would hand tier3's location gate a
                # constant. `country` is the opposite case: a real ISO code per
                # posting, and without it Dot Compliance's Canadian role read
                # "Montreal, Remote" and counted as fit-space.
                parts = [q.strip() for q in (loc.get("city"), loc.get("state"))
                         if q and q.strip()]
                label = ", ".join(parts) if parts else (loc.get("name") or "")
                jobs.append((p.get("name", ""),
                             countries.stamp(label, loc.get("country"))))
            if not jobs:
                continue
            # time_updated, not a publication date: Comeet shows nothing closer
            # (see extract_posted_date). An edit to an old req makes the board
            # look fresher than it is, so the frozen-board check can miss a
            # Comeet board but cannot refuse one a posting date would have passed.
            return jobs, {"comeet_uid": uid, "comeet_token": token,
                          "comeet_careers_url": r.url or url, "total": len(jobs),
                          "newest_posting": _newest_posted(
                              [p for p in positions if not p.get("is_internal")],
                              "comeet")}
    return (THROTTLED, None) if throttled else (None, None)


def comeet_slug(name: str) -> str:
    """Human-readable stand-in for the slug Comeet does not have.

    validate_config.py requires `slug` on every watchlist entry and the poller
    prefixes dedup keys with it, but for Comeet it addresses nothing -- the API
    is keyed by comeet_uid/comeet_token. Stampli's hand-written entry set it to
    'stampli', so follow that: the company name, lowercased and hyphenated.
    """
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def probe_successfactors(host: str, budget=None):
    """[(title, location)] if an SF RMK board resolves at `host`, None if not
    (dead host, non-RMK site, or a /sitemap.xml that doesn't parse), THROTTLED
    if a rate limit anywhere left the answer unknown.

    HAND-ENROLLED ONLY, like Paylocity (contract section 2, model 3): a
    SuccessFactors board lives on a per-company HOST with no slug a name can be
    turned into, so this validates a KNOWN host rather than searching for one --
    it is NOT wired into assess()'s name-variant walk, and no amount of budget
    would make a name resolve to a host this way. Use it (a) before hand-
    enrolling a candidate host found on a company's careers page, and (b) to
    re-check an already-enrolled one. `slug` is still required on the watchlist
    entry as the human-readable dedup prefix (comeet_slug()-style: the company
    name, lowercased and hyphenated), same convention as Comeet/Paylocity.

    Shares ats_successfactors.resolve_board with fetch_successfactors so
    discovery and the daily poll read the exact same feed the exact same way
    (contract's "scrapers share one parser" rule) -- the only thing this
    function adds is translating harvest's own budgeted `_raw_get`/THROTTLED
    into the callable + sentinel that module expects, so ats_successfactors.py
    never has to import anything from this file.
    """
    def _get_fn(url):
        r = _raw_get(url, budget)
        if r is None:
            return None
        if _is_throttled(r):
            return ats_successfactors.THROTTLED
        return r

    try:
        status, postings, _total = ats_successfactors.resolve_board(
            host, _get_fn, budget=budget)
    except Exception:
        return None
    if status == "throttled":
        return THROTTLED
    if status != "ok":
        return None
    return [(p.get("title", ""), p.get("location", "Unknown")) for p in postings]


def _names_non_us(loc: str) -> bool:
    """True if a lowercased location string carries a non-US country, region,
    or city marker. Shared by us_reachable() and tier3_location_ok()."""
    if countries.is_non_us(loc):
        return True
    for place in US_LOOKALIKES:
        loc = loc.replace(place, " ")
    if any(m in loc for m in NON_US_MARKERS):
        return True
    return bool(NON_US_CODES & set(re.split(r"[^a-z0-9-]+", loc)))


def us_reachable(loc: str) -> bool:
    """Any US place, or a remote/anywhere string with no non-US marker.

    Broad on purpose (tier3_location_ok is the narrow one), but a bare "remote"
    is not evidence of the US. SmartRecruiters folds its remote flag into the
    string, so Trustonic's Bangkok and Mexico City TAM roles read "Remote
    Bangkok, , Thailand" and made the company enrollable on zero US titles
    (found 2026-09-11). A non-US marker disqualifies the string unless it also
    names the US outright ("Remote - US or Canada", "New York; London"), the
    same dual-region rescue poll_ats.location_relevant() applies.

    A STAMPED country skips that rescue and answers False outright. The marker
    scan reads free text, where a second region genuinely can be co-listed; the
    stamp comes from a per-posting country field, and an ATS that returns one
    returns exactly one (Comeet duplicates a posting per location). See
    countries.py.
    """
    loc = (loc or "").lower()
    if countries.is_non_us(loc):
        return False
    names_us = bool(US_TOKEN.search(loc)) or any(h in loc for h in US_PLACE_HINTS)
    if _names_non_us(loc):
        return names_us
    return names_us or any(h in loc for h in US_GENERIC_HINTS)


def tier3_location_ok(loc: str) -> bool:
    """Narrower than us_reachable(): Atlanta or remote-US only.

    us_reachable() is deliberately broad (any US state or major city), which is
    right for tier1/tier2 but wrong for tier3 -- a Customer Success Manager in
    Boston is the stretch title WITHOUT the location premium that justifies
    taking it. This predicate is what makes the tier3 gate meaningful, so keep it
    strict; loosening it to any US city silently restores the ungated behaviour.
    """
    loc = (loc or "").lower()
    if _names_non_us(loc):
        return False
    if any(h in loc for h in ATLANTA_HINTS):
        return True
    # A bare "Remote" with no country marker is read as remote-US. Slight
    # over-admission risk on non-US boards, accepted because auto-enrollment is
    # LOW priority and every enrollment is reported in the run digest.
    return any(h in loc for h in REMOTE_HINTS)


def tier_breakdown(strong):
    """'2 tier2, 1 tier3(location-gated)' -- so an enrollment reason records WHICH
    tiers carried it, not just a count. Without this a tier3-only enrollment is
    indistinguishable from a tier1 one when reviewing the watchlist later."""
    counts = {}
    for _, _, tier in strong:
        label = tier.split("_")[0]
        if tier == TIER3_TIER:
            label += "(location-gated)"
        counts[label] = counts.get(label, 0) + 1
    return ", ".join(f"{n} {t}" for t, n in sorted(counts.items()))


def load_known():
    wl = json.load(open(WATCHLIST, encoding="utf-8"))
    q = json.load(open(QUEUE, encoding="utf-8"))
    names = {c["name"].lower() for c in wl["companies"]}
    pairs = {(c.get("ats"), (c.get("slug") or "").lower())
             for c in wl["companies"] if c.get("ats") and c.get("slug")}
    # Deliberately excludes "pending": --from-pending sources its targets from
    # that same bucket, so including it here made every pending entry match its
    # own name and get skipped as "already known" -- --from-pending was a silent
    # no-op until this fix (found 2026-08-01, targets always skipped in the same run
    # that built them).
    for bucket in ("enrolled", "rejected"):
        for e in q.get(bucket, []):
            if e.get("name"):
                names.add(str(e["name"]).lower())
    return wl, q, names, pairs


def _score_board(jobs, matcher, hard_excluded):
    """Split a board's titles into the strong-fit subset used for enrollment."""
    strong = []
    for title, loc in jobs:
        if hard_excluded(title):
            continue
        m = matcher.match_exact(title)
        if not m:
            continue
        tier = m[0]
        if tier in STRONG_TIERS and us_reachable(loc):
            strong.append((title, loc, tier))
        elif tier == TIER3_TIER and tier3_location_ok(loc):
            strong.append((title, loc, tier))
    return strong


def _norm_title(t) -> str:
    # "&" reads as the word "and" (2026-11-26). A LinkedIn card spelled a title
    # "Strategy, and Operations" while the employer's own board spelled it
    # "Strategy, & Operations"; with "&" dropped as punctuation neither string
    # contained the other, and the company's real board was rejected as a
    # probable name collision.
    s = str(t or "").lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


_WHY_TITLE = re.compile(r"^LinkedIn alert [0-9-]+: (.+?) \[")


def card_title_of(entry: dict):
    """The LinkedIn card title that queued this company, if it came from one.

    harvest_linkedin.py stores it as `card_title` since 2026-09-10. Older pending
    entries only carry it inside `why` ("LinkedIn alert <date>: <title> [<loc>] ..."),
    so fall back to parsing that instead of skipping the check for the backlog.
    """
    if not entry:
        return None
    if entry.get("card_title"):
        return entry["card_title"]
    m = _WHY_TITLE.match(entry.get("why") or "")
    return m.group(1) if m else None


def board_has_title(titles, card_title) -> bool:
    """True if the LinkedIn card's role appears on the resolved board.

    Compared after normalizing case, punctuation, and whitespace, in either
    direction, because LinkedIn republishes the ATS title nearly verbatim but
    sometimes trims a suffix such as '(Remote)'. A miss is not proof of a
    collision -- the req may simply have closed -- which is why the caller routes
    it to the Manual channel for a human look instead of silently rejecting it.
    """
    want = _norm_title(card_title)
    if not want:
        return True
    for t in titles or ():
        have = _norm_title(t)
        if have and (want in have or have in want):
            return True
    return False


def _on_record(res) -> str:
    """Progress-line tag for a board that came off the rejection record."""
    trust = res.get("recorded_board")
    return {"given": " [--board]", "own": " [board on record]",
            "suspect": " [collision board on record, carries the card's role]"}.get(trust, "")


def _throttle_summary(pairs) -> str:
    """'workable x14, workday x1' -- which services refused, and how often."""
    counts = {}
    for ats, _slug in pairs or ():
        counts[ats] = counts.get(ats, 0) + 1
    return ", ".join(f"{a} x{n}" for a, n in sorted(counts.items()))


def _throttle_clause(res) -> str:
    """Reason-text sentence for a record whose walk hit rate limits, or ''."""
    pairs = res.get("throttled_probes") or []
    if not pairs:
        return ""
    return (f" {len(pairs)} probe(s) were rate-limited (HTTP 429) and never "
            f"answered ({_throttle_summary(pairs)}), so a board at one of those "
            f"addresses was not ruled out.")


def probe_adp(cid: str, budget=None, get=None):
    """Validate a KNOWN ADP WorkforceNow cid: None, [], or [(title, loc), ...].

    ADP is hand-enrolled like Paylocity: a cid is a GUID with no relationship
    to a company name (see ats_adp.py's module docstring), so this function
    can VALIDATE a cid someone already found -- a careers-page link, a
    posting URL, a job-alert email -- but can never DISCOVER one by name. It
    is deliberately NOT wired into CHEAP_ATSES / probe_cheap's automatic
    name-variant walk, the same way no probe_paylocity exists at all; call it
    directly (e.g. via --names once a cid is known) instead. The `no_board`
    reason text below says so explicitly, mirroring the existing Paylocity
    caveat.

    Paginates exactly like poll_ats.fetch_adp (same ADP_PAGE_SIZE /
    ADP_MAX_POSTINGS / de-dup-by-itemID logic, kept in ats_adp.py so both
    copies can't drift), through this module's own `_get`/`_pace`/Budget/
    THROTTLED machinery -- a first-page failure (404 for an unknown cid,
    confirmed live) or malformed body means no board; a LATER page failing is
    a truncated read of a real board and keeps what was already collected,
    same rule as the SmartRecruiters and Workday probes.

    `get` is an injectable `(url, timeout) -> response-like object with
    .status_code and .json()` callable. Two uses: pipeline/test_adp.py's
    synthetic "real board, zero postings" / "malformed JSON body" fixtures
    (no live ADP board with either was found among the five backlog
    companies), and pipeline/test_adp_budget.py's simulated-hang proof, which
    points it at a local socket that never answers to prove the BUDGET is
    honored even when this path is taken. `budget`, when given, still gates
    it exactly like the default `_get` path: `budget.expired()` is checked
    before every page and `budget.timeout()` (floored at 1s) is passed as
    `timeout` instead of the fixed constant, so an injected `get` that
    actually respects its `timeout` argument (a real socket/requests client
    does) cannot overrun the per-company cap. Leave `get` as None for every
    production call; that path goes through `_get`/`_pace` and additionally
    honors THROTTLED.
    """
    import ats_adp

    def _fetch_page(skip):
        url = ats_adp.requisitions_url(cid, skip=skip, top=ats_adp.ADP_PAGE_SIZE)
        if get is not None:
            if budget is not None and budget.expired():
                return "NO_BOARD"
            timeout = TIMEOUT if budget is None else budget.timeout()
            r = get(url, timeout)
            if r is None or getattr(r, "status_code", None) != 200:
                return "NO_BOARD"
            try:
                return r.json()
            except ValueError:
                return "NO_BOARD"
        r = _get(url, budget)
        if r is THROTTLED:
            return "THROTTLED"
        if r is None:
            return "NO_BOARD"
        try:
            return r.json()
        except ValueError:
            return "NO_BOARD"

    def _as_result(postings):
        out = []
        for req in postings:
            if ats_adp.is_internal(req):
                continue
            norm = ats_adp.normalize(req, cid)
            out.append((norm["title"], norm["_adp_location"]))
        return out

    postings: list[dict] = []
    seen_ids: set = set()
    total = None
    skip = 0
    while skip < ats_adp.ADP_MAX_POSTINGS:
        data = _fetch_page(skip)
        if data == "THROTTLED":
            return THROTTLED if not postings else _as_result(postings)
        if data == "NO_BOARD":
            return None if not postings else _as_result(postings)
        page, page_total = ats_adp.extract_page(data)
        if page_total is not None:
            total = page_total
        if not page:
            break
        new_count = 0
        for req in page:
            iid = req.get("itemID")
            if iid is not None and iid in seen_ids:
                continue
            if iid is not None:
                seen_ids.add(iid)
            postings.append(req)
            new_count += 1
        skip += len(page)
        if total is not None and len(seen_ids) >= total:
            break
        if new_count == 0:
            break
    return _as_result(postings)


def assess(name, matcher, hard_excluded, known_pairs, skip_workday=False,
           skip_comeet=False, budget_seconds=PER_COMPANY_BUDGET, recorded=(),
           card_title=None):
    """Resolve a company to (ats, slug, strong_hits, total_jobs) or a reason.

    skip_workday=True stops before the Workday tenant walk; skip_comeet=True
    stops before the Comeet careers-page walk. See main().

    recorded is [(ats, slug, trust)] probed before the name walk (2026-11-29;
    see the RECORDED BOARDS block). card_title is the LinkedIn card's role, which
    is what lets a "suspect" board on record be taken.

    budget_seconds caps the WALL CLOCK for this one company across every probe
    (see the Budget class). On a trip this returns a `timed_out` result rather
    than raising: a name that ran out of clock is a name we could not resolve,
    which is the same actionable state as no-board, and the caller records it
    with a reason that says so. Raising would abort the whole batch, which is
    the failure mode being fixed here -- the point is that one slow name must
    not cost the other fourteen. 0 or None disables the cap entirely.
    """
    budget = Budget(budget_seconds) if budget_seconds else None
    t0 = time.monotonic()

    def timed_out(phase):
        return {"timed_out": True, "phase": phase, "empty_hits": empty_hits,
                "throttled_probes": list(throttled),
                "elapsed": budget.elapsed(), "budget": budget.seconds}

    # (ats, slug) pairs whose probe came back THROTTLED (added 2026-09-17; see
    # the THROTTLED block). Each one is a place a board may exist that we were
    # not allowed to look at, so a walk that finds nothing while this is
    # non-empty has NOT shown the company has no board, and must not return
    # the None that main() writes up as unpollable. It returns a `throttled`
    # result instead, the same unresolved-not-a-finding shape as timed_out().
    throttled = []

    def _note(res):
        """Attach the throttled pairs to a result that is returned anyway."""
        if throttled and isinstance(res, dict):
            res["throttled_probes"] = list(throttled)
        return res

    # Boards that resolved but returned zero jobs. Remembered rather than
    # discarded (added 2026-08-31): continuing to look is right, but FORGETTING
    # was a reporting bug. Before this, a company whose only hit was an empty
    # board fell through to `return None` and was written up as "No board
    # resolved from deterministic name-variant slugs ... worth one manual
    # site:myworkdayjobs.com search", tagged unpollable=True. That is false on
    # both counts: the board was found, and no search can help.
    #
    # AppOmni is the case. greenhouse/appomni resolves and returns 0 jobs; it was
    # rejected 2026-08-04 as no-board, which put it on the weekly unpollable
    # punch list and cost a manual search on 2026-08-31 that could never have
    # paid off. "Board found, currently empty" and "no board exists" need
    # different reasons because they need different actions: the first is one
    # cheap API re-check, the second is human research.
    empty_hits = []
    # NAME-COLLISION GUARD (added 2026-09-10). A board that answered with jobs but
    # ZERO fit-titles used to end the walk on the spot. That is right when it
    # answered on the company's own full name, and wrong when it answered on a
    # REDUCED form: slug_variants strips "technologies"/"inc"/etc., so "Bark
    # Technologies" probes plain `bark` before `bark-technologies-inc`, and
    # greenhouse/bark (a different company, one job) answered first. The real
    # board, rippling/bark-technologies-inc, carried a tier1 Head of AI Support
    # Operations and was never reached. Now a no-fit answer on a reduced form is
    # HELD while the cheap walk continues: the first board WITH fit-titles wins,
    # and the held board is returned only if nothing better turns up. A no-fit
    # answer on a full-name form is still trusted immediately, so a company whose
    # own board simply has nothing open costs no extra probes.
    #
    # A trailing LEGAL FORM is not part of the full name (2026-11-29). A
    # LinkedIn card naming "<Brand>, Inc." walks `<brand>inc` first; a one-job
    # SmartRecruiters board answered there with no fit-titles, the suffixed slug
    # counted as the full name, and the walk ended before the bare `<brand>`
    # reached the company's own Ashby board, which carried the card's role.
    # Companies name their boards after the brand, not the legal entity, so the
    # full forms are built from the name with the legal suffix dropped, and the
    # suffixed spellings are held like any other reduced form.
    _n = re.sub(r"[''`]", "", name.strip().lower())
    _words = re.sub(r"[^a-z0-9 ]+", " ", _n).split()
    while len(_words) > 1 and _words[-1] in LEGAL_FORM_WORDS:
        _words = _words[:-1]
    full_forms = {"".join(_words), "-".join(_words)}
    nofit_hit = None

    # RECORDED BOARDS FIRST (2026-11-29). A re-check of a rejected company used
    # to start from the name alone, so a board its record already names was
    # reached only if a slug variant happened to rebuild it. Two of the week's
    # resurfacing companies had their own board on record, carrying the LinkedIn
    # card's exact role, under a slug that slug_variants() never produces for the
    # bare name (a "<brand>medical" or "<brand>usa" form). So the record's boards
    # are probed before the walk, and the walk skips them afterwards.
    #   "given"   --board, a board a person read: taken as the answer outright.
    #   "own"     the board the rejection says the company has: taken when it
    #             carries fit titles, otherwise HELD like a reduced-form no-fit
    #             answer while the walk goes on, because a no-fit board on
    #             record may itself have been another company's (the legal-
    #             suffix case above wrote exactly that kind of record).
    #   "suspect" a collision board, which by the record's own account looked
    #             like a different company's. Taken only when the card's role is
    #             on it. Any other answer leaves it to the walk, which reaches it
    #             under its usual rules if a name variant produces it: this block
    #             must never be stricter than the walk about a board the walk
    #             would have found anyway (a collision board that has since
    #             grown fit titles is enrolled by the walk, as before).
    probed = set()
    for r_ats, r_slug, trust in recorded or ():
        if (r_ats not in CHEAP_ATSES or (r_ats, r_slug) in known_pairs
                or (r_ats, r_slug) in probed):
            continue
        if budget is not None and budget.expired():
            return nofit_hit or timed_out("recorded-board re-probe")
        jobs = probe(r_ats, r_slug, budget)
        if trust == "suspect":
            if (jobs is not None and jobs is not THROTTLED and jobs and card_title
                    and board_has_title([t for t, _ in jobs], card_title)):
                return _note({"ats": r_ats, "slug": r_slug, "total": len(jobs),
                              "strong": _score_board(jobs, matcher, hard_excluded),
                              "titles": [t for t, _ in jobs],
                              "newest_posting": getattr(jobs, "newest", None),
                              "recorded_board": trust})
            continue
        probed.add((r_ats, r_slug))
        if jobs is THROTTLED:
            throttled.append((r_ats, r_slug))
            continue
        if jobs is None:
            continue
        if not jobs:
            confirmed = _confirm_empty(r_ats, r_slug, budget)
            if confirmed is THROTTLED:
                throttled.append((r_ats, r_slug))
            elif confirmed:
                empty_hits.append((r_ats, r_slug))
            continue
        res = {"ats": r_ats, "slug": r_slug, "total": len(jobs),
               "strong": _score_board(jobs, matcher, hard_excluded),
               "titles": [t for t, _ in jobs],
               "newest_posting": getattr(jobs, "newest", None),
               "recorded_board": trust}
        if trust == "given" or res["strong"]:
            return _note(res)
        if nofit_hit is None:
            nofit_hit = res

    for variant_i, slug in enumerate(slug_variants(name)):
        if budget is not None and budget.expired():
            # A held no-fit board is a real finding; return it rather than
            # discard it for a timeout. The pre-2026-09-10 code would have
            # returned it before the clock ran out anyway.
            return nofit_hit or timed_out("cheap-ATS slug walk")
        # One round trip per slug across every cheap ATS at once (probe_cheap,
        # 2026-09-17), then read the answers back IN ORDER. The order is the
        # part that matters and it is unchanged: SmartRecruiters is evaluated
        # LAST because its API cannot 404 a bad slug, so it is the branch most
        # likely to answer for the wrong company, and letting a genuine
        # Greenhouse or Ashby board answer first removes that chance entirely.
        todo = [a for a in CHEAP_ATSES if (a, slug) not in known_pairs
                and (a, slug) not in probed
                and not (a == "workable" and variant_i >= WORKABLE_MAX_VARIANTS)]
        if not todo:
            continue
        answers = probe_cheap(slug, todo, budget)
        for ats in todo:
            jobs = answers[ats]
            if jobs is THROTTLED:
                throttled.append((ats, slug))
                continue
            if jobs is None:
                continue
            if not jobs:
                # Keep looking under other slugs before concluding anything; an
                # empty board is weak evidence that we found the right company
                # at all. But hold on to it in case nothing better turns up --
                # and only after confirming it is a real empty board rather than
                # a load artifact (see _confirm_empty).
                confirmed = _confirm_empty(ats, slug, budget)
                if confirmed is THROTTLED:
                    throttled.append((ats, slug))
                elif confirmed:
                    empty_hits.append((ats, slug))
                continue
            res = {"ats": ats, "slug": slug, "total": len(jobs),
                   "strong": _score_board(jobs, matcher, hard_excluded),
                   "titles": [t for t, _ in jobs],
                   "newest_posting": getattr(jobs, "newest", None)}
            if res["strong"]:
                if nofit_hit is not None:
                    res["passed_over"] = f"{nofit_hit['ats']}/{nofit_hit['slug']}"
                return _note(res)
            if slug.lower() in full_forms:
                return _note(res)
            if nofit_hit is None:
                nofit_hit = res
        # Re-checked after the round as well as before it. The pre-fan-out loop
        # tested the budget before every single (slug, ATS) probe, so a trip on
        # the LAST slug was reported against this phase; without this line it
        # would instead fall through and be blamed on Comeet or Workday, which
        # is the misattribution probe_cheap's docstring exists to correct.
        if budget is not None and budget.expired():
            return nofit_hit or timed_out("cheap-ATS slug walk")
    if nofit_hit is not None:
        # Still returned: a real board did answer. But if a throttled probe
        # might have been the company's own board, say so, because the held
        # board is by construction a reduced-form match (see above).
        return _note(nofit_hit)

    # COMEET, after every slug-addressable ATS has failed and before Workday.
    #
    # Ordered here for two reasons. It cannot run earlier: resolving a Comeet
    # board means guessing the company's own domain and fetching marketing
    # pages, which is both more speculative and (per page) far heavier than a
    # slug probe, so it must not run against a company whose Greenhouse board
    # would have answered on the first try. And it runs before Workday because
    # it is much cheaper -- a handful of requests that mostly fail at DNS,
    # against Workday's 5 hosts x ~15 site names per tenant.
    #
    # See the Comeet section above for why the discovery gap was structural.
    if not skip_comeet:
        if budget is not None and budget.expired():
            return timed_out("Comeet careers-page walk")
        jobs, meta = probe_comeet(name, budget)
        if jobs is THROTTLED:
            throttled.append(("comeet", comeet_slug(name)))
        elif jobs:
            slug = comeet_slug(name)
            if ("comeet", slug) not in known_pairs:
                res = {"ats": "comeet", "slug": slug, "total": meta["total"],
                       "strong": _score_board(jobs, matcher, hard_excluded),
                       "titles": [t for t, _ in jobs],
                       "newest_posting": meta.get("newest_posting")}
                res.update({k: meta[k] for k in
                            ("comeet_uid", "comeet_token", "comeet_careers_url")})
                return res

    # Workday LAST, and only once every cheaper ATS has failed for every slug
    # variant. It is the most expensive probe here (DNS gate per host, then up
    # to 11 site names) and the least likely to hit, so running it first would
    # slow down the common case for no benefit. Added 2026-08-28 -- see
    # probe_workday for why this gap mattered.
    # BOUND THE WORKDAY SLUG SET (added 2026-08-31, with the slug-variant widening
    # the same day). Workday is by far the most expensive probe -- it walks 11
    # common site names plus 4 derived ones per tenant, ~12s worst case -- and
    # this loop used to run it against EVERY slug variant. Widening the variant
    # list from 13 to ~23 candidates therefore multiplied the slowest probe and
    # pushed a 4-company run past 7 minutes, which would have made the daily
    # 15-company harvest unusable.
    #
    # Workday TENANTS are plain-name-shaped by construction (`equifax`, `humana`,
    # `reputation`, `salesforce`) or a short abbreviation. They are never the
    # Rippling-style `-careers` / `-open-positions` suffixes, never dotted
    # (`ambient.ai`), never brand-suffixed (`gongio`, `ironcladhq`), and case does
    # not matter to the CXS endpoint. So build the tenant-plausible set directly
    # rather than slicing slug_variants positionally -- a positional slice fills
    # up with `+io`/`+hq` forms for single-word names, which are pure waste here.
    # SKIP ENTIRELY on request (added 2026-09-02). The bound above is per slug;
    # it does not bound the batch. On 2026-09-02 a 16-company --from-pending run
    # that included several large enterprises with live Workday tenants (Palo
    # Alto Networks, RSA Security, Forescout, Worldwide Clinical Trials) was
    # SIGKILLed at ~10 min and, re-run, was still silent past 40 min. A tenant
    # that resolves but matches no site name costs the full walk, and five hosts
    # x ~15 sites x TIMEOUT=20s is the worst case per slug, so a handful of such
    # names in one batch is enough. --skip-workday lets the cheap ATSes run to
    # completion so a stuck Workday probe cannot hold the whole queue hostage;
    # the names it leaves unresolved are reported as no-board in the usual way
    # and keep their manual site:myworkdayjobs.com fallback.
    # The wall-clock cap (2026-09-03) is the real fix the flag was standing in
    # for: it bounds the product of the nested loops rather than any one factor,
    # so a Workday walk that would have run for an hour is cut at the cap and
    # reported against a named company instead of stalling the batch.
    wd_slugs = [] if skip_workday else workday_slug_candidates(name)
    for slug in wd_slugs:
        if budget is not None and budget.expired():
            return timed_out("Workday tenant walk")
        if ("workday", slug) in known_pairs:
            continue
        jobs, meta = probe_workday(slug, budget)
        if jobs is THROTTLED:
            throttled.append(("workday", slug))
            continue
        if not jobs:
            continue
        res = {"ats": "workday", "slug": slug, "total": meta["total"],
               "strong": _score_board(jobs, matcher, hard_excluded),
               "titles": [t for t, _ in jobs],
               "newest_posting": meta.get("newest_posting")}
        res.update({k: meta[k] for k in ("wd_host", "wd_tenant", "wd_site")})
        return res

    # A trip on the LAST slug leaves both loops normally, so re-check here.
    # Without this the run would report a truncated walk as a clean no-board,
    # which is the exact conflation this cap exists to prevent: "we looked
    # everywhere and found nothing" and "we ran out of clock" need different
    # follow-ups, and only the second one is worth re-running.
    if budget is not None and budget.tripped:
        return timed_out("Workday tenant walk" if wd_slugs else "cheap-ATS slug walk")

    # Nothing had jobs anywhere. If a board DID resolve and was merely empty,
    # say that instead of claiming no board exists (see empty_hits above).
    if empty_hits:
        ats, slug = empty_hits[0]
        return _note({"ats": ats, "slug": slug, "total": 0, "strong": [],
                      "empty_board": True, "empty_hits": empty_hits})
    # Nothing resolved, but something refused to answer. This is the case the
    # third state exists for: before 2026-09-17 it fell through to the `return
    # None` below and was written up unpollable=true. It is checked AFTER the
    # empty-board branch because an empty board is a real finding and already
    # carries unpollable=false; the throttled pairs ride along on it via _note.
    if throttled:
        return {"throttled": True, "throttled_probes": list(throttled),
                "elapsed": time.monotonic() - t0}
    # The ONLY path to None, and therefore the only path to an unpollable=true
    # no-board record: every probe that ran got an answer, and none was a board.
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", nargs="*", default=[])
    ap.add_argument("--names-file",
                    help="JSON file holding a list of company names. Same effect as "
                         "--names (the already-known check is bypassed), but usable "
                         "with far more names than fit sanely on a command line. "
                         "Added 2026-08-21 to re-check the 66 fit-space rejections "
                         "against the newly location-gated tier3 rule.")
    ap.add_argument("--from-pending", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--prune", action="store_true")
    ap.add_argument("--skip-workday", action="store_true",
                    help="Probe only Greenhouse/Ashby/Lever/Workable/Pinpoint/Rippling/"
                         "JazzHR/SmartRecruiters. "
                         "Added 2026-09-02 after the Workday walk hung two full runs. "
                         "Since the per-company wall-clock cap landed (2026-09-03) this "
                         "is an option for trimming a run, not a requirement for large "
                         "batches; see the Budget class.")
    ap.add_argument("--skip-comeet", action="store_true",
                    help="Skip the Comeet careers-page walk (name -> own domain -> "
                         "scraped comeet_uid/comeet_token). Unlike every other probe "
                         "here this one fetches company marketing pages, so it is the "
                         "one to drop when a run must stay light.")
    ap.add_argument("--skip-freshness", action="store_true",
                    help=f"Enroll a board even when its newest posting is more than "
                         f"{FROZEN_BOARD_DAYS} days old. For hand use with --names, "
                         f"after the company's own careers page has been checked and "
                         f"still links that board. Never pass it in a scheduled run.")
    ap.add_argument("--budget-seconds", type=float, default=PER_COMPANY_BUDGET,
                    help=f"Wall-clock cap per company across all probes "
                         f"(default {PER_COMPANY_BUDGET:g}s). 0 disables the cap and "
                         f"restores the pre-2026-09-03 unbounded behaviour -- only "
                         f"sensible on a one-name run you are watching.")
    ap.add_argument("--board", metavar="ATS/SLUG",
                    help="With exactly one --names: probe this board first and take it "
                         "as the company's (e.g. greenhouse/<slug> read off the posting's "
                         "own apply link). For a board the name walk can't derive. The "
                         "freshness and provenance rules still apply.")
    args = ap.parse_args()

    if args.names_file:
        with open(args.names_file, encoding="utf-8") as f:
            loaded = json.load(f)
        if not isinstance(loaded, list):
            print("--names-file must contain a JSON list of names", file=sys.stderr)
            return 2
        args.names = list(args.names) + [str(n) for n in loaded]

    given = []
    if args.board:
        g_ats, _, g_slug = args.board.partition("/")
        if len(args.names) != 1 or args.from_pending:
            print("--board goes with exactly one --names and no --from-pending",
                  file=sys.stderr)
            return 2
        if g_ats not in CHEAP_ATSES or not g_slug:
            print(f"--board must be ATS/SLUG with ATS one of {', '.join(CHEAP_ATSES)}",
                  file=sys.stderr)
            return 2
        given = [(g_ats, g_slug, "given")]

    sys.path.insert(0, SCRIPT_DIR)
    import poll_ats as P

    wl, q, known_names, known_pairs = load_known()
    P._init_config(wl)
    matcher = P.TitleMatcher(wl)

    if args.prune:
        return prune(wl, matcher, P.title_hard_excluded)

    pending_by_name = {e["name"].lower(): e for e in q.get("pending", []) if e.get("name")}

    # PROVENANCE IS CARRIED ONTO EVERY OUTCOME BUCKET (added 2026-09-07).
    # `source` and `first_seen` used to be dropped the moment an entry left
    # `pending`, so nothing downstream could attribute an outcome back to the
    # channel that found the company. Two things broke because of it:
    # weekly_channel_report.py could only count enrollments recorded on the
    # SAME run as the discovery -- and discovery-to-enrollment always spans at
    # least one run, since this script enrolls what a previous run queued --
    # so every discovery channel read as converting at zero; and the
    # 2026-09-04 timeout attribution had to be reconstructed by replaying the
    # walk from git history (see SESSION_STATE.md). Carrying two strings fixes
    # both. Rejections carry it too: a channel's conversion rate is only
    # meaningful against the companies it fed that actually got resolved.
    PROVENANCE_FIELDS = ("source", "first_seen")
    # Review and card fields that must survive every move out of `pending`
    # (added 2026-09-10; the timeout path used to drop them).
    CARRY_FIELDS = ("manual_review", "manual_review_why", "manual_review_surfaced",
                    "card_title", "card_job_id", "card_url")
    # Flags recording what the PIPELINE already did with a company, not what is
    # true about its board. These survive a supersede only while they still mean
    # something: weekly_report_surfaced exists to stop the punch list printing
    # the same company twice, which only matters if the NEW record is unpollable
    # as well. Carrying it onto a resolved record would just be noise.
    UNPOLLABLE_STICKY = ("weekly_report_surfaced", "weekly_report_surfaced_date")

    def _head(rec, n=140):
        """One-line gist of a record, for quoting inside a supersede note."""
        text = " ".join(str(rec.get("reason") or rec.get("enrolled_via")
                            or rec.get("via") or "").split())
        if not text:
            text = f"{rec.get('ats')}/{rec.get('slug')}"
        return (text[:n].rstrip() + "...") if len(text) > n else text

    def _supersede_note(removed, entry):
        """Why the record that replaced these exists, in the reader's terms.

        An `unpollable: true` record gets called out by name rather than
        summarised away. That flag is not one verdict among several: it is what
        stops a company being re-checked at all, and it is what the weekly
        punch list reads, so a later probe that resolves the board has
        FALSIFIED it rather than merely aged it out. Nutrient (2026-09-11) is
        the case that made this explicit -- a Rippling custom-domain fix made
        the board resolvable, the run wrote a correct fit-space rejection, and
        the 2026-09-08 unpollable record survived beside it, so the company
        still read as unpollable from the older of its two records.
        """
        parts = []
        for old in removed:
            when = (old.get("rejected_date") or old.get("enrolled_date")
                    or old.get("first_seen") or "undated")
            if old.get("unpollable"):
                resolved = (f"resolved {entry.get('ats')}/{entry.get('slug')}"
                            if entry.get("ats") else "reached a different verdict")
                parts.append(
                    f"Supersedes the {when} rejection, which carried "
                    f"unpollable=true: the flag that stops a company being "
                    f"re-checked and that feeds the weekly unpollable punch "
                    f"list. This probe {resolved}, so that claim is FALSIFIED, "
                    f"not merely stale. It read: {_head(old)}")
            else:
                parts.append(f"Supersedes the {when} record: {_head(old)}")
        return " ".join(parts)

    def with_provenance(entry, name, bucket="rejected"):
        """Copy provenance onto `entry` and retire older records for the same name.

        Provenance first: `source` and `first_seen` come from the matching
        `pending` entry, if any. No-ops for a name passed via --names that was
        never queued -- it has no discovery channel to attribute to, and the
        weekly report counts that as unattributed rather than inventing a source.

        Then the supersede. ONE company keeps ONE record per outcome bucket. A
        name that has already left `pending` has no pending entry for a later
        run to copy from, so every re-probe used to APPEND beside the old record
        instead of replacing it, and the two then disagreed with nothing to
        arbitrate them. That was fixed for `timed_out` records on 2026-09-10 and
        generalised on 2026-09-11, because the narrow version left the worst
        case open: an `unpollable: true` record is exactly what a re-probe is
        run to overturn, and it survived the overturning (Nutrient). Fields the
        new record lacks are folded forward from the old one; fields it already
        carries win, since the newer probe is the better evidence.
        """
        key = name.lower()
        origin = pending_by_name.get(key, {})
        for field in PROVENANCE_FIELDS:
            if origin.get(field):
                entry[field] = origin[field]
        # A re-check a resurfacing LinkedIn card asked for (2026-11-29) says so
        # on whatever record it produces, so a reader can tell it from the
        # company's first harvest.
        if (origin.get("resurfaced") or {}).get("date"):
            entry["resurfaced_recheck"] = origin["resurfaced"]["date"]

        stale = [r for r in q.setdefault(bucket, [])
                 if str(r.get("name", "")).lower() == key]
        for old in stale:
            for field in PROVENANCE_FIELDS + CARRY_FIELDS:
                if old.get(field) and not entry.get(field):
                    entry[field] = old[field]
            if entry.get("unpollable"):
                for field in UNPOLLABLE_STICKY:
                    if old.get(field) and not entry.get(field):
                        entry[field] = old[field]
            q[bucket].remove(old)
        if stale:
            entry["superseded_note"] = _supersede_note(stale, entry)
            print(f"       superseded {len(stale)} older {bucket} record(s) for "
                  f"{name}"
                  + (" [one claimed unpollable=true]"
                     if any(r.get("unpollable") for r in stale) else ""),
                  flush=True)
        return entry

    def neutralize_rejections(name, today, res):
        """Retire a company's rejections when THIS run enrols it.

        Cross-bucket is the one place a supersede must not delete. The
        rejection holds the only account of why the company was ever turned
        away and the `enrolled` entry has no field to hold it, so the record
        stays and stops reading as live instead: `unpollable` and
        `recheck_if_resurfaced` go false, `superseded_by_enrollment` is
        stamped, and the reason says what overtook it. This is the disposition
        Aneesh applied by hand to Affirm, Brown & Brown, and Reputation; it is
        automatic now.
        """
        touched = 0
        for r in q.get("rejected", []):
            if str(r.get("name", "")).lower() != name.lower():
                continue
            if r.get("superseded_by_enrollment"):
                continue
            was_unpollable = bool(r.get("unpollable"))
            r["reason"] = (
                f"SUPERSEDED {today}: re-probed and ENROLLED on the watchlist "
                f"({res['ats']}/{res['slug']}, {res['total']} jobs, "
                f"{len(res['strong'])} fit-titles)."
                + (" This record claimed unpollable=true; a live board falsifies "
                   "that claim." if was_unpollable else "")
                + f" Kept as the record of the original rejection, not as a live "
                  f"verdict. Original reason: {_head(r, 400)}")
            r["recheck_if_resurfaced"] = False
            r["unpollable"] = False
            r["superseded_by_enrollment"] = today
            # A frozen-board record asks for one look at the careers page, and
            # an enrollment is that question answered. Close it, or the record
            # goes on counting as an unsurfaced manual review (2026-10-11).
            if r.get("frozen_board"):
                r["manual_review_surfaced"] = True
            touched += 1
        if touched:
            print(f"       neutralized {touched} earlier rejection(s) for {name}",
                  flush=True)

    # A rejection for a company the pipeline is ALREADY POLLING is a
    # contradiction, not a finding, and this script has no way to resolve it: it
    # never removes a watchlist entry (--prune is report-only and owns
    # de-enrolment). Writing one anyway is how Bluehost ended 2026-09-08
    # enrolled at workday/web AND carrying a timed-out rejection with
    # recheck_if_resurfaced=true, which is an instruction to re-probe a company
    # that is already being polled daily. So the rejection is suppressed and
    # printed instead; the operator gets the finding, the file stays coherent.
    # Reachable only via --names, which bypasses the already-known skip.
    polled_names = ({str(c.get("name", "")).lower() for c in wl["companies"]}
                    | {str(e.get("name", "")).lower() for e in q.get("enrolled", [])})
    contradictions = []

    def reject(entry, name):
        if name.lower() in polled_names:
            contradictions.append((name, _head(entry, 110)))
            print(f"  [!!] {name:24s} is already enrolled/on the watchlist; "
                  f"rejection NOT written. Use --prune to audit a dead board.",
                  flush=True)
            return
        q.setdefault("rejected", []).append(with_provenance(entry, name, "rejected"))

    targets = list(args.names)
    if args.from_pending:
        targets += [e["name"] for e in q.get("pending", []) if e.get("name")]
    if not targets:
        print("nothing to do: pass --names or --from-pending")
        return 0

    # PROGRESS IS PRINTED PER COMPANY AND FLUSHED (added 2026-09-03). Every
    # print here used to inherit Python's block buffering, so a run redirected
    # to a file or read through a pipe -- which is how the scheduled pipeline
    # runs it -- emitted absolutely nothing until the process exited. That is
    # why the 2026-09-02 hang was diagnosed only by wall-clock: a stalled run
    # and a slow-but-healthy run looked identical from outside, and there was no
    # way to name the company that was stuck. The `-> name` line goes out BEFORE
    # the probing starts, so whatever company is on the last printed line is the
    # one currently in flight.
    # AGGREGATOR GATE (added 2026-09-08). Reads the SAME
    # _poller_config.linkedin_aggregator_blocklist that harvest_linkedin.py uses,
    # with the same check_company.hit() matcher, so the two layers cannot drift.
    #
    # Why this layer needed it too. On 2026-09-07 this script auto-enrolled Bamboo
    # Works off "jazzhr/bambooworks, 90 jobs, 17 fit-titles (10 tier2, 7 tier3)",
    # which is a textbook enrollable board by every measure here. Bamboo Works is a
    # staffing agency. The 17 fit-titles are OTHER companies' reqs, and the one that
    # reached the next day's shortlist was a contractor placement at $800-1,200 a
    # MONTH on Perth or Manila hours. Step 1d-2 has blocked exactly this class by
    # name since 2026-07-30 (Swooped); nothing taught this script about it, so the
    # front door was shut and the side door was open.
    #
    # A reposter is the one company type where a HIGH fit-title count is evidence
    # AGAINST enrolling, because the score measures other employers' hiring. That
    # inverts the whole scoring premise below, which is why this is a hard gate at
    # the top rather than a penalty inside _score_board.
    #
    # Deliberately placed BEFORE assess(): it costs no network time, and a name
    # that should never be polled should never be probed either. --names overrides
    # it (same escape hatch as the already-known skip) so a false positive can be
    # forced through by hand after a look.
    sys.path.insert(0, SCRIPT_DIR)
    from check_company import hit as _name_hit
    aggregators = list(
        (P.CONFIG.get("_poller_config") or {}).get("linkedin_aggregator_blocklist", {}).get("names", [])
        if hasattr(P, "CONFIG") else []
    ) or list(
        (wl.get("_poller_config") or {}).get("linkedin_aggregator_blocklist", {}).get("names", [])
    )
    if not aggregators:
        print("WARNING: _poller_config.linkedin_aggregator_blocklist is empty or "
              "unreadable; no name will be gated as an aggregator", file=sys.stderr)

    def aggregator_match(company: str):
        for a in aggregators:
            if _name_hit(company, a):
                return a
        return None

    enrollable, no_board, no_fit, empty_board, skipped = [], [], [], [], []
    timed_out, aggregator_blocked, collision = [], [], []
    throttled_unresolved, frozen = [], []
    rechecked, resurface_dropped = [], []
    run_started = time.monotonic()
    total_targets = len(targets)
    for idx, name in enumerate(targets, 1):
        origin = pending_by_name.get(name.lower(), {})
        # A RESURFACED REJECTION (2026-11-29). harvest_linkedin.py queues a
        # rejected company again when a strong card names it and its live
        # rejection says recheck_if_resurfaced. Such an entry is in known_names by
        # construction (that is what the rejection is), so it is let past the
        # already-known skip, unless the company got enrolled in the meantime.
        resurfaced = bool(origin.get("resurfaced")) and args.from_pending
        if resurfaced and name.lower() in polled_names:
            resurface_dropped.append(name)
            print(f"  [{idx}/{total_targets}] -> {name:24s} queued for a re-check but "
                  f"already enrolled; dropped from pending", flush=True)
            continue
        if name.lower() in known_names and not args.names and not resurfaced:
            skipped.append(name)
            print(f"  [{idx}/{total_targets}] -> {name:24s} already known, skipped",
                  flush=True)
            continue
        blocked_by = None if args.names else aggregator_match(name)
        if blocked_by:
            aggregator_blocked.append((name, blocked_by))
            print(f"  [{idx}/{total_targets}] -> {name:24s} 0.0s BLOCKED: job-board "
                  f"aggregator (matched {blocked_by!r} in the blocklist); not probed",
                  flush=True)
            continue
        # The company's live rejection names the boards to try before the walk:
        # its own board, or the board its name collided with. Exact name only,
        # the same key with_provenance() supersedes on.
        live_rec = rejections.live([r for r in q.get("rejected", [])
                                    if str(r.get("name", "")).lower() == name.lower()])
        recorded = given + rejections.recorded_boards(live_rec)
        if live_rec:
            rechecked.append(name)
        print(f"  [{idx}/{total_targets}] -> {name}"
              + (f"  (re-check of the {live_rec.get('rejected_date')} "
                 f"{rejections.kind(live_rec)} rejection)" if live_rec else "")
              + (f"; probing first: "
                 f"{', '.join(a + '/' + s for a, s, _ in recorded)}" if recorded else ""),
              flush=True)
        t0 = time.monotonic()
        res = assess(name, matcher, P.title_hard_excluded, known_pairs,
                     skip_workday=args.skip_workday,
                     skip_comeet=args.skip_comeet,
                     budget_seconds=args.budget_seconds,
                     recorded=recorded,
                     card_title=card_title_of(origin) or (live_rec or {}).get("card_title"))
        took = f"{time.monotonic() - t0:5.1f}s"
        if res is not None and res.get("timed_out"):
            timed_out.append((name, res))
            print(f"  [TO] {name:24s} {took} hit the {res['budget']:g}s cap during "
                  f"the {res['phase']}; unresolved", flush=True)
            continue
        if res is not None and res.get("throttled"):
            throttled_unresolved.append((name, res))
            print(f"  [RL] {name:24s} {took} nothing resolved, but "
                  f"{len(res['throttled_probes'])} probe(s) were rate-limited "
                  f"({_throttle_summary(res['throttled_probes'])}); unresolved, "
                  f"NOT no-board", flush=True)
            continue
        if res is None:
            no_board.append((name, None))
            print(f"  [--] {name:24s} {took} no board resolved from name variants",
                  flush=True)
            continue
        if res.get("empty_board"):
            empty_board.append((name, res))
            print(f"  [00] {name:24s} {took} {res['ats']}/{res['slug']:20s} "
                  f"board resolves but returns 0 jobs", flush=True)
            continue
        if not res["strong"]:
            # Card-title check (added 2026-09-10): a LinkedIn-sourced company whose
            # resolved board does not carry the card's role most likely resolved to
            # a DIFFERENT company. See the collision writer below.
            card_title = card_title_of(pending_by_name.get(name.lower(), {}))
            if card_title and "titles" in res and not board_has_title(res["titles"], card_title):
                collision.append((name, res, card_title))
                print(f"  [??] {name:24s} {took} {res['ats']}/{res['slug']:20s} "
                      f"{res['total']:>4} jobs, 0 fit-titles, and the LinkedIn card's role "
                      f"{card_title[:40]!r} is not on this board: probable NAME COLLISION, "
                      f"routed to the Manual channel", flush=True)
                continue
            no_fit.append((name, res))
            print(f"  [..] {name:24s} {took} {res['ats']}/{res['slug']:20s} "
                  f"{res['total']:>4} jobs, 0 US fit-titles{_on_record(res)}", flush=True)
            continue
        # Frozen-board check (added 2026-10-11; see FROZEN_BOARD_DAYS). Runs only
        # on a board that would otherwise be enrolled, and under --names too:
        # --names is also how Step 6.7 re-probes, so it is not a human's say-so.
        # An age of None (no dates on this ATS) passes, as before.
        age = board_age_days(res)
        if age is not None and age > FROZEN_BOARD_DAYS and not args.skip_freshness:
            frozen.append((name, res))
            print(f"  [FZ] {name:24s} {took} {res['ats']}/{res['slug']:20s} "
                  f"{res['total']:>4} jobs, {len(res['strong'])} fit-titles, but the "
                  f"newest posting is {res['newest_posting'].isoformat()} ({age} days "
                  f"old): board looks FROZEN, not enrolled, routed to the Manual "
                  f"channel", flush=True)
            continue
        enrollable.append((name, res))
        print(f"  [OK] {name:24s} {took} {res['ats']}/{res['slug']:20s} "
              f"{res['total']:>4} jobs, {len(res['strong'])} fit-titles "
              f"({tier_breakdown(res['strong'])}){_on_record(res)}", flush=True)
        for t, l, tier in res["strong"][:3]:
            # tier2c_tooling_systems and tier2_strong_overlap both truncate to
            # "tier2" at 5 chars, so label from the full tier name instead.
            label = {"tier1_true_match": "tier1", "tier2_strong_overlap": "tier2",
                     "tier2c_tooling_systems": "tier2c",
                     TIER3_TIER: "tier3*"}.get(tier, tier[:6])
            print(f"         [{label:6s}] {t[:44]:44s} | {str(l)[:24]}", flush=True)
        if any(tier == TIER3_TIER for _, _, tier in res["strong"]):
            print("         * tier3 counted only because the role is Atlanta or remote-US",
                  flush=True)

    print(f"\nenrollable={len(enrollable)} no_fit={len(no_fit)} "
          f"empty_board={len(empty_board)} no_board={len(no_board)} "
          f"timed_out={len(timed_out)} throttled={len(throttled_unresolved)} "
          f"collision={len(collision)} frozen={len(frozen)} "
          f"already_known_skipped={len(skipped)} "
          f"aggregator_blocked={len(aggregator_blocked)} "
          f"rechecked_rejections={len(rechecked)} "
          f"[{time.monotonic() - run_started:.0f}s total]", flush=True)
    if resurface_dropped:
        print("RE-CHECKS DROPPED (enrolled since they were queued): "
              + ", ".join(resurface_dropped), flush=True)
    if timed_out:
        print("TIMED OUT (unresolved, safe to re-run individually): "
              + ", ".join(n for n, _ in timed_out), flush=True)
    if throttled_unresolved:
        print("RATE-LIMITED (unresolved, re-run individually later): "
              + ", ".join(n for n, _ in throttled_unresolved), flush=True)
    if collision:
        print("PROBABLE NAME COLLISIONS (routed to the Manual channel): "
              + ", ".join(f"{n} -> {r['ats']}/{r['slug']}" for n, r, _ in collision), flush=True)
    if frozen:
        print("FROZEN BOARDS (not enrolled, routed to the Manual channel): "
              + ", ".join(f"{n} -> {r['ats']}/{r['slug']} newest "
                          f"{r['newest_posting'].isoformat()}" for n, r in frozen),
              flush=True)
    if aggregator_blocked:
        print("AGGREGATORS BLOCKED (never probed, never enrollable): "
              + ", ".join(f"{n} ~ {a}" for n, a in aggregator_blocked), flush=True)

    if not args.apply:
        print("dry run; re-run with --apply to enroll", flush=True)
        return 0

    # RELOAD BOTH FILES BEFORE APPLYING (added 2026-09-18). They were read at
    # startup and written whole at exit, so any write another script made in
    # between -- a --from-pending walk runs 30-45 minutes -- was silently
    # reverted. On 2026-09-18 that erased websearch_rotation.py --mark, which had
    # recorded six sources as run; nothing errored, and the rotation would have
    # re-run them the next day while the stale ones kept waiting. Every mutation
    # below happens after this point, and the helpers above (reject,
    # with_provenance) close over these same dict objects, so refreshing them in
    # place keeps the edit window to the few seconds this phase takes.
    for _path, _obj in ((WATCHLIST, wl), (QUEUE, q)):
        with open(_path, encoding="utf-8") as f:
            _fresh = json.load(f)
        _obj.clear()
        _obj.update(_fresh)
    polled_names.clear()
    polled_names.update({str(c.get("name", "")).lower() for c in wl["companies"]}
                        | {str(e.get("name", "")).lower() for e in q.get("enrolled", [])})

    today = __import__("datetime").date.today().isoformat()
    # Aggregators are rejected, not left pending: otherwise the name sits in the
    # queue and is re-gated (cheaply, but noisily) on every future run. unpollable
    # is FALSE on purpose -- the claim is "should not be polled", not "cannot be",
    # and the weekly punch list exists to surface companies a human could reach by
    # hand. A reposter is not one of those.
    for name, matched in aggregator_blocked:
        reject(
            {"name": name, "ats": None, "slug": None,
             "rejected_date": today,
             "reason": (
                 f"Job-board aggregator / reposter: name matched {matched!r} in "
                 f"_poller_config.linkedin_aggregator_blocklist, so it was blocked "
                 f"before any probe ran. These platforms repost other companies' "
                 f"listings, so a board here scores well on fit-titles while "
                 f"containing no reqs the company is actually hiring for -- the "
                 f"one case where a HIGH fit-title count is evidence against "
                 f"enrolling. Enrolling one pollutes the watchlist with duplicated "
                 f"third-party reqs (Bamboo Works, 2026-09-07). If this is a false "
                 f"positive and the company is a real employer, re-run it "
                 f"explicitly with --names, which bypasses this gate."),
             "recheck_if_resurfaced": False,
             "unpollable": False,
             "aggregator_blocked": True}, name)
    for name, res in enrollable:
        entry = {
            "name": name, "ats": res["ats"], "slug": res["slug"],
            "priority": "low",
            "enrolled_date": today,
            # Comeet is not resolved by a slug -- saying so would misdescribe the
            # only entries whose provenance a reader is likely to question, since
            # their uid/token came off a guessed careers URL rather than an API.
            "enrolled_via": (
                "harvest_ats.py Comeet careers-page resolution "
                f"(credentials scraped from {res.get('comeet_careers_url')})"
                if res["ats"] == "comeet"
                else "harvest_ats.py --board (a board read by hand)"
                if res.get("recorded_board") == "given"
                else "harvest_ats.py re-check of the board on its rejection record"
                if res.get("recorded_board")
                else "harvest_ats.py automated slug resolution"),
            # This layer CANNOT assign a vertical bonus. score_bonus/bonus_reason
            # are hand-curated on purpose (a keyword pass was ~40% wrong in both
            # directions -- see CLAUDE.md Scoring Guardrails), so auto-enrolled
            # companies land with none at all and are under-scored by up to 20-30
            # points until a human classifies them. Flag it so the gap is visible
            # and drainable (daily_task_prompt.md Step 1e-2) rather than silent.
            # Found 2026-08-21: 45 auto-enrolled companies had accumulated this
            # way since 2026-07-31, including Snorkel AI (AI/ML), Cribl and Drata
            # (tooling) -- Cribl and Doppel were both fully tailored while
            # carrying the handicap.
            "needs_vertical_classification": True,
            "reason": (f"Auto-enrolled by the ATS harvest layer. Board verified live "
                       f"({res['total']} jobs{_freshness_note(res, args.skip_freshness)}) "
                       f"with {len(res['strong'])} fit-titles at "
                       f"harvest time ({tier_breakdown(res['strong'])}), e.g. "
                       f"{res['strong'][0][0][:60]!r} [{res['strong'][0][1][:40]}]. "
                       f"Qualifying tiers: tier1/tier2/tier2c anywhere US-reachable, "
                       f"plus tier3 in Atlanta or remote-US only. Enrolled at LOW "
                       f"priority by design: auto-enrollment should not outrank "
                       f"hand-vetted companies. Prune via --prune if the board goes "
                       f"dead or fit-space-empty."),
        }
        # Workday needs the full three-part address on the watchlist entry;
        # poll_ats.py cannot reach a Workday board from ats+slug alone. Comeet
        # is the same shape of problem -- its `slug` addresses nothing, so
        # fetch_comeet needs comeet_uid/comeet_token or it errors out (and
        # validate_config.py rejects the entry outright). comeet_careers_url is
        # not read by anything; it records WHICH page the credentials were
        # scraped from, so a domain-guess that landed on the wrong company can
        # be spotted by reading the entry instead of by re-deriving the walk.
        for k in ("wd_host", "wd_tenant", "wd_site",
                  "comeet_uid", "comeet_token", "comeet_careers_url"):
            if k in res:
                entry[k] = res[k]
        wl["companies"].append(entry)
        q.setdefault("enrolled", []).append(with_provenance(
            {"name": name, "ats": res["ats"], "slug": res["slug"],
             "enrolled_date": today, "via": "harvest_ats.py"}, name, "enrolled"))
        polled_names.add(name.lower())
        neutralize_rejections(name, today, res)
    for name, res in no_fit:
        reject(
            {"name": name, "ats": res["ats"], "slug": res["slug"],
             "rejected_date": today,
             "reason": (f"Board resolves and is live ({res['total']} jobs) but ZERO "
                        f"qualifying fit-titles at harvest time: no tier1/tier2/tier2c "
                        f"anywhere US-reachable, and no tier3 in Atlanta or remote-US. "
                        f"Rejected on fit-space, not pollability -- recheck if the "
                        f"company resurfaces. NOTE: a tier3 role outside Atlanta/remote-US "
                        f"does NOT qualify, so this company may still have a Boston or SF "
                        f"CSM open; that is intended." + _throttle_clause(res)),
             "recheck_if_resurfaced": True}, name)
    # PROBABLE NAME COLLISIONS (added 2026-09-10). A board resolved and had jobs,
    # but none of them is the role the LinkedIn card named. The likeliest reading
    # is that a name variant reached a DIFFERENT company's board (Bark vs.
    # greenhouse/bark), so the company's real board is still unfound. That is an
    # unpollable-until-resolved state, not a fit verdict, and the card's role is
    # exactly what the Manual channel exists to surface. So the entry carries the
    # review fields (forced on: the card was real by construction) and
    # unpollable=True, which reaches both the digest's Manual channel and the
    # weekly punch list. Before this, the same case was written as a routine
    # no_fit reject and the role vanished with no trace in either place.
    for name, res, card_title in collision:
        pending_entry = pending_by_name.get(name.lower(), {})
        entry = {"name": name, "ats": None, "slug": None,
                 "rejected_date": today,
                 "reason": (f"PROBABLE NAME COLLISION. A name variant resolved to "
                            f"{res['ats']}/{res['slug']} ({res['total']} jobs, zero "
                            f"fit-titles), but the LinkedIn card that queued this company "
                            f"was for {card_title!r} and no title on that board matches it, "
                            f"so the board most likely belongs to a different company with "
                            f"a similar name. The real board is unfound: open the posting's "
                            f"own apply link, then enroll with the exact slug via --names. "
                            f"(If the req merely closed, this is an ordinary no-fit and can "
                            f"be dismissed.)"),
                 "collision_board": f"{res['ats']}/{res['slug']}",
                 "collision_suspected": True,
                 "recheck_if_resurfaced": True,
                 "unpollable": True,
                 "manual_review": True,
                 "manual_review_why": (pending_entry.get("manual_review_why")
                                       or f"{card_title} -- LinkedIn card role; board "
                                          f"resolved to a different company")}
        for field in ("card_title", "card_job_id", "card_url", "manual_review_surfaced"):
            if field in pending_entry:
                entry[field] = pending_entry[field]
        entry.setdefault("card_title", card_title)
        reject(entry, name)
    # FROZEN BOARDS (added 2026-10-11; see FROZEN_BOARD_DAYS). The board answered
    # and carries fit-titles, so this is neither a no-board finding nor a fit
    # verdict, and unpollable stays FALSE: that flag claims no board was ever
    # found, puts the company on the weekly punch list, and stops it being
    # re-checked. What the record needs is one human look at the company's own
    # careers page, which is what the Manual channel is for, so manual_review is
    # forced on the way the collision writer forces it. ats/slug stay on the
    # record, as on an empty-board one: the board is known. recheck_if_resurfaced
    # is true because a slow poster that resurfaces on a new posting will pass
    # this check on its own.
    for name, res in frozen:
        pending_entry = pending_by_name.get(name.lower(), {})
        board = f"{res['ats']}/{res['slug']}"
        newest = res["newest_posting"].isoformat()
        card_why = pending_entry.get("manual_review_why")
        entry = {"name": name, "ats": res["ats"], "slug": res["slug"],
                 "rejected_date": today,
                 "reason": (f"BOARD LOOKS FROZEN, not enrolled. {board} answers with "
                            f"{res['total']} jobs and {len(res['strong'])} fit-titles "
                            f"({tier_breakdown(res['strong'])}), but its newest posting "
                            f"is dated {newest}, {board_age_days(res)} days before this "
                            f"run (the cutoff is {FROZEN_BOARD_DAYS}). That is what a "
                            f"board looks like after the company moves its jobs to "
                            f"another ATS and leaves the old one answering, and the "
                            f"poller would never get an error from it. It is also what "
                            f"a small company that rarely posts looks like. This is NOT "
                            f"a no-board finding and NOT a fit verdict: open the "
                            f"company's own careers page. If it links a different board, "
                            f"enroll that one. If it still links {board}, enroll it with "
                            f"--names \"{name}\" --skip-freshness --apply."
                            + _throttle_clause(res)),
                 "frozen_board": True,
                 "newest_posting": newest,
                 "recheck_if_resurfaced": True,
                 "unpollable": False,
                 "manual_review": True,
                 "manual_review_why": (
                     (f"{card_why} -- " if card_why else "")
                     + f"board {board} answers but looks frozen (newest posting "
                       f"{newest}); check the company's careers page for the live one"),
                 # Same reasoning as the empty-board writer below: the live
                 # board may be behind a probe that was refused, and an earlier
                 # ATS answering on the recheck is what gets the walk past the
                 # frozen one. Step 6.7 only re-probes records flagged throttled.
                 **({"throttled": True,
                     "throttled_probes": [f"{a}/{s}" for a, s in res["throttled_probes"]]}
                    if res.get("throttled_probes") else {})}
        for field in ("card_title", "card_job_id", "card_url"):
            if field in pending_entry:
                entry[field] = pending_entry[field]
        # with_provenance folds manual_review_surfaced forward from whatever
        # record it supersedes. That is right when the older record is this same
        # frozen-board finding and wrong otherwise: a company surfaced once as
        # rate-limited or no-board has not had its frozen board shown to anyone.
        already_shown = any(r.get("frozen_board") and r.get("manual_review_surfaced")
                            for r in q.get("rejected", [])
                            if str(r.get("name", "")).lower() == name.lower())
        reject(entry, name)
        if not already_shown:
            entry.pop("manual_review_surfaced", None)
    for name, res in empty_board:
        # NOT unpollable: the board was found. A manual site: search cannot help
        # here, so this must never reach the weekly unpollable punch list.
        reject(
            {"name": name, "ats": res["ats"], "slug": res["slug"],
             "rejected_date": today,
             "reason": (f"Board RESOLVED at {res['ats']}/{res['slug']} but returned ZERO "
                        f"jobs, so there was nothing to score. This is NOT an unpollable "
                        f"company and a manual site: search will not help: the slug is "
                        f"known and re-checking costs one API call. Either the board is "
                        f"between postings or the company has paused hiring. Recheck on "
                        f"any resurfacing and enroll directly if it has repopulated. "
                        f"(Slugs that resolved empty: "
                        f"{', '.join(a + '/' + s for a, s in res.get('empty_hits', []))}.)"
                        + _throttle_clause(res)),
             "recheck_if_resurfaced": True,
             "unpollable": False,
             # An empty board plus a probe that was refused is an UNFINISHED
             # walk, not a finding: the company may have moved to the ATS that
             # would not answer. Flag it so Step 6.7's throttle_recheck_pick.py
             # re-probes it; without the flag nothing ever looks again, since
             # the empty board is the only thing the record admits to. The
             # case (2026-09-26): a stale, empty Pinpoint board hid a live
             # Workable board whose probe had hit a 429.
             **({"throttled": True,
                 "throttled_probes": [f"{a}/{s}" for a, s in res["throttled_probes"]]}
                if res.get("throttled_probes") else {})}, name)
    for name, _ in no_board:
        # The old wording here read "across Greenhouse/Ashby/Lever/Workable" long
        # after the probe list had grown past those four, and named a
        # site:myworkdayjobs.com search as the only follow-up. That is what
        # Upwind Security's 2026-09-02 rejection said while it was running a
        # live 58-position Comeet board -- a true sentence pointing at the wrong
        # next step. Keep this text honest about what was actually tried.
        # The skip flags change what was tried, so the text must follow them: a
        # --skip-workday run must not claim "no Workday tenant answered".
        workday_clause = ("Workday was NOT probed (--skip-workday)" if args.skip_workday
                          else "no Workday tenant answered")
        comeet_clause = ("Comeet was NOT probed (--skip-comeet)" if args.skip_comeet
                         else "no Comeet widget was found on a name-derived careers page")
        entry = {"name": name, "ats": None, "slug": None, "rejected_date": today,
                  "reason": ("No board resolved: no deterministic name-variant slug matched "
                             "Greenhouse/Ashby/Lever/Workable/Pinpoint/Rippling/"
                             f"JazzHR/iCIMS/Gem/SmartRecruiters; {workday_clause}; {comeet_clause}. "
                             "May still be pollable under a "
                             "non-obvious slug, on a careers page this script could not "
                             "guess the domain of, or on an ATS with no adapter yet "
                             "(Paylocity and ADP WorkforceNow boards are GUID-addressed "
                             "and SuccessFactors boards are per-company-host RMK sites; "
                             "none can ever be auto-resolved by name. probe_adp and "
                             "probe_successfactors can validate a cid or host found by "
                             "hand, e.g. from a careers-page link or job-alert email, but "
                             "cannot discover one). Worth one manual look at the "
                             "company's own careers page if the company matters."),
                  "recheck_if_resurfaced": True,
                  "unpollable": True}
        pending_entry = pending_by_name.get(name.lower(), {})
        for field in CARRY_FIELDS:
            if field in pending_entry:
                entry[field] = pending_entry[field]
        reject(entry, name)

    # A timeout is NOT a finding about the company, so it gets its own reason and
    # is explicitly not marked unpollable: nothing was learned about whether a
    # board exists, and writing the standard no-board text would put the company
    # on the weekly unpollable punch list on the strength of a clock. The queue
    # entry is still drained (see `handled` below) so the batch makes forward
    # progress, but the reason tells the next reader that a targeted --names
    # re-run is the cheap next step, not a manual search.
    for name, res in timed_out:
        found = ", ".join(a + "/" + s for a, s in res.get("empty_hits", []))
        reject(
            {"name": name, "ats": None, "slug": None, "rejected_date": today,
             "reason": (f"UNRESOLVED ON TIMEOUT, not on evidence. The probe walk hit the "
                        f"{res['budget']:g}s per-company wall-clock cap after "
                        f"{res['elapsed']:.0f}s, during the {res['phase']}, so the "
                        f"remaining probes never ran and nothing is known about whether "
                        f"this company has a board. Typical cause: a Workday tenant that "
                        f"resolves but matches none of the site names tried, which costs "
                        f"the full 5-host walk. Cheap next step is a targeted re-run "
                        f"(--names \"{name}\" --budget-seconds 300), NOT a manual "
                        f"site:myworkdayjobs.com search."
                        + (f" Boards that resolved empty before the cap: {found}."
                           if found else "")
                        + _throttle_clause(res)),
             "recheck_if_resurfaced": True,
             "unpollable": False,
             "timed_out": True,
             # Carry the review and card fields (fixed 2026-09-10): this move used to
             # drop them, so a timed-out LinkedIn lead lost its Manual-channel role
             # and a later --names re-run could no longer surface it.
             **{f: pending_by_name[name.lower()][f] for f in CARRY_FIELDS
                if f in pending_by_name.get(name.lower(), {})}}, name)

    # RATE-LIMITED, NOT NO-BOARD (added 2026-09-17). The same reasoning as the
    # timeout writer above, for a different cause: every probe that answered
    # said "no board", but some did not answer at all (HTTP 429 after one
    # retry), and the board may be behind one of them. Workable refused 55 of
    # 94 requests in the study that found this, and each refusal used to be
    # scored as an absent board, so a throttled Workable company could be
    # written unpollable=true and dropped from re-checking for good.
    #
    # unpollable is FALSE and must stay false: that flag claims a board does
    # not exist, and this record exists precisely because that was not shown.
    # recheck_if_resurfaced is TRUE and the cheap next step is a --names re-run,
    # which a rate limit that has since cleared will answer.
    for name, res in throttled_unresolved:
        pairs = res.get("throttled_probes") or []
        reject(
            {"name": name, "ats": None, "slug": None, "rejected_date": today,
             "reason": (f"UNRESOLVED ON RATE LIMIT, not on evidence. No probe that "
                        f"answered found a board, but {len(pairs)} probe(s) were "
                        f"refused with HTTP 429 even after one retry "
                        f"({_throttle_summary(pairs)}), so nothing is known about a "
                        f"board at those addresses. This is NOT an unpollable company. "
                        f"Cheap next step is a targeted re-run later "
                        f"(--names \"{name}\"), NOT a manual search. Throttled: "
                        + ", ".join(f"{a}/{s}" for a, s in pairs[:12])
                        + (f" (+{len(pairs) - 12} more)" if len(pairs) > 12 else "")
                        + "."),
             "recheck_if_resurfaced": True,
             "unpollable": False,
             "throttled": True,
             "throttled_probes": [f"{a}/{s}" for a, s in pairs],
             **{f: pending_by_name[name.lower()][f] for f in CARRY_FIELDS
                if f in pending_by_name.get(name.lower(), {})}}, name)

    handled = ({n.lower() for n, _ in enrollable} | {n.lower() for n, _ in no_fit}
               | {n.lower() for n, _ in empty_board} | {n.lower() for n, _ in no_board}
               | {n.lower() for n, _ in timed_out}
               | {n.lower() for n, _ in throttled_unresolved}
               | {n.lower() for n, _ in frozen}
               | {n.lower() for n, _, _ in collision}
               | {n.lower() for n in resurface_dropped})
    q["pending"] = [e for e in q.get("pending", [])
                    if str(e.get("name", "")).lower() not in handled]

    # Escaping is per-file and deliberate: enrollment_candidates.json is stored
    # escaped, watchlist_companies.json raw. Writers must not flip either one --
    # a mismatched writer rewrites every non-ASCII line in a 400KB public file.
    for path, data in ((WATCHLIST, wl), (QUEUE, q)):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=(path == QUEUE))
            f.write("\n")
        os.replace(tmp, path)
    if contradictions:
        print("\nREJECTIONS SUPPRESSED (company already enrolled / on the watchlist; "
              "nothing was written for these):", flush=True)
        for name, why in contradictions:
            print(f"  {name:24s} {why}", flush=True)
    print(f"\nenrolled {len(enrollable)}, "
          f"rejected {len(no_fit) + len(empty_board) + len(no_board) + len(collision) + len(frozen)}"
          f"{f' (-{len(contradictions)} suppressed)' if contradictions else ''}, "
          f"unresolved-on-timeout {len(timed_out)}, "
          f"unresolved-on-rate-limit {len(throttled_unresolved)}; "
          f"watchlist now {len(wl['companies'])}", flush=True)
    return 0


def prune(wl, matcher, hard_excluded):
    """Dead-board audit: report enrolled companies whose board 404s or is empty."""
    # `throttled` added 2026-09-17: this audit includes Workable, and a 429 used
    # to be listed as DEAD(404) -- report-only, but it is exactly the list a
    # human reads before de-enrolling a company.
    dead, empty, throttled, ok = [], [], [], 0
    # One probe per enrolled company, several hundred of them, so this is a
    # multi-minute run by nature. It reports each dead/empty board as it finds
    # one (flushed, same reasoning as the harvest loop) instead of holding the
    # entire audit until the last company; a heartbeat every 25 companies keeps
    # an all-healthy stretch from looking like a stall.
    checked = 0
    for c in wl["companies"]:
        ats, slug = c.get("ats"), c.get("slug")
        if ats not in ("greenhouse", "ashby", "lever", "workable") or not slug:
            continue  # Workday and custom hosts are out of scope for this audit
        jobs = probe(ats, slug)
        checked += 1
        if jobs is THROTTLED:
            throttled.append(c["name"])
            print(f"  [RL] {c['name']:32s} {ats}/{slug} 429 rate-limited; unknown",
                  flush=True)
        elif jobs is None:
            dead.append(c["name"])
            print(f"  [XX] {c['name']:32s} {ats}/{slug} 404", flush=True)
        elif not jobs:
            empty.append(c["name"])
            print(f"  [00] {c['name']:32s} {ats}/{slug} 0 jobs", flush=True)
        else:
            ok += 1
        if checked % 25 == 0:
            print(f"  ... {checked} checked", flush=True)
    print(f"live={ok} dead(404)={len(dead)} empty={len(empty)} "
          f"rate-limited={len(throttled)}", flush=True)
    if dead:
        print("DEAD:", ", ".join(dead), flush=True)
    if empty:
        print("EMPTY:", ", ".join(empty), flush=True)
    if throttled:
        print("RATE-LIMITED (unknown, NOT dead; re-run --prune later):",
              ", ".join(throttled), flush=True)
    print("\nReport only; no changes written. Set board_status by hand after review.",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
