#!/usr/bin/env python3
"""
ATS Board Poller — runs as a standalone Python script BEFORE Claude's pipeline.

Polls all watchlist companies' ATS endpoints (Greenhouse, Ashby, Lever, Workday,
SmartRecruiters, Workable, Pinpoint, Rippling, Gem),
filters by target titles, deduplicates against seen_jobs.json, applies
company cap and basic filters, and outputs a small JSON file that Claude
reads instead of fetching/processing raw API data in-context.

Usage:
    python pipeline/poll_ats.py [--date 2026-05-01] [--no-fail-memory]

Output:
    pipeline/jobs/ats_hits_YYYY-MM-DD.json  — matched + borderline jobs
"""

import argparse
import glob
import html
import json
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit
import requests

# ── Paths ────────────────────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
WATCHLIST_PATH = os.path.join(SCRIPT_DIR, "watchlist_companies.json")
SEEN_JOBS_PATH = os.path.join(SCRIPT_DIR, "jobs", "seen_jobs.json")
JOBS_DIR = os.path.join(SCRIPT_DIR, "jobs")

# Sibling import, the way harvest_linkedin.py reaches harvest_ats: this module is
# run as a script and imported flat ("import poll_ats") by harvest_ats.py and the
# unit tests, never as pipeline.poll_ats, so SCRIPT_DIR is what resolves it.
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import countries  # noqa: E402  (needs SCRIPT_DIR on the path first)
import ats_icims  # noqa: E402  (leaf module: parser + URL builder shared with harvest_ats.py)
import ats_gem  # noqa: E402  (Gem's fetch/parse logic; see its module docstring)
import ats_successfactors  # noqa: E402  (SuccessFactors fetch/parse; see module docstring)
import ats_wd_mirror  # noqa: E402  (Workday boards read from the employer's own site, D72)

# ── Config plumbing ──────────────────────────────────────────────────────────
# Single source of truth is watchlist_companies.json. Endpoints, the salary
# floor, the company cap, the small-company bonus, and EVERY title list are
# read from it at startup by _init_config() — this module defines no copy of
# anything the JSON defines (that divergence caused the 2026-06/07 miss class;
# see pipeline/audit_recurring_fixes_2026-07.md §3). Constants below are
# poller-only mechanics with no JSON counterpart.

REQUEST_TIMEOUT = 30  # seconds
SMARTRECRUITERS_MAX_POSTINGS = 500  # pagination cap for fetch_smartrecruiters; see its docstring
# Pagination cap for fetch_workday. Raised 200 -> 1000 on 2026-09-11, measured
# across all 46 live Workday boards: 200 costs 296 requests/run and leaves ~230
# fresh (<=MAX_POSTING_AGE_DAYS) title+location matches unread, 1000 costs 641
# and leaves ~18, and reading every board to its end costs 757 for zero. The
# misses are not filler -- a tier1 "Manager, Technical Support Engineering" sat
# at Salesforce #400 and a tier1 "Technical Product Operations Manager" at GM
# #336. Depth does not buy more shortlist slots (MAX_PER_COMPANY_PER_RUN is 2);
# it buys better candidates for the two each board already gets.
WORKDAY_MAX_POSTINGS = 1000
# The Workday walk (2026-12-03, D71; replaced D68's one retry pass). From 11-23 most runs lost
# most Workday boards to 429s (57 of 59 on 12-03; D68's retry pass read 3). The 429 is a
# Cloudflare challenge (`Cf-Mitigated: challenge`, no Retry-After) on every datacenter, and on
# 12-03 it was still on at 2 PM, 11 hours after the poll's last request. Bad days don't follow
# heavy ones (11-23 was bad after two quiet days; 12-02 was good right after a 746-request
# replay), so cutting the day's volume isn't the lever. What the walk does instead:
#   - Workday boards leave the main pass and are read after it, the board read longest ago
#     first (jobs/workday_reads.json, gitignored), so what a bad day can read goes to the
#     boards most overdue and a board can't starve because it sits late in the watchlist.
#   - Every Workday request, list page or detail read, starts WORKDAY_PACE seconds after the
#     last one, give or take WORKDAY_PACE_JITTER (the old pace was 0.2 s between pages).
#   - A 429 waits WORKDAY_BLOCK_WAITS[k] and retries the same board where it stopped; a read
#     resets the ladder, and one more 429 than the ladder has ends the walk for the day. That
#     sends 4 refused requests on a dead day instead of D68's ~120.
#   - No board starts after WORKDAY_WALK_BUDGET seconds. Boards it doesn't reach aren't
#     errors: they're first in line next run.
# D72 (2026-12-07): by 12-07 the challenge met the script on every Workday page, robots.txt
# included, and the walk read 1 board. A board whose watchlist entry has a `wd_mirror` is read
# from the employer's own careers site instead (ats_wd_mirror.py), in the main pass, and never
# enters the walk. The other boards stay in the walk.
WORKDAY_PACE = 1.5
WORKDAY_PACE_JITTER = 0.25
WORKDAY_BLOCK_WAITS = (60, 180, 600)
WORKDAY_WALK_BUDGET = 1800
WORKDAY_READS_PATH = os.path.join(JOBS_DIR, "workday_reads.json")
_PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}
# Shared with harvest_ats.probe_adp per ats_contract.md section 9 ("capped
# pagination (named constant shared by probe and poller)"); the real value
# lives in ats_adp.py so both call sites read the same number without a
# circular import.
from ats_adp import ADP_MAX_POSTINGS  # noqa: E402
DEDUP_WINDOW_DAYS = 30
MAX_PER_COMPANY_PER_RUN = 2  # diversity cap: max roles per company in the surfaced shortlist (prevents one company sweeping the run)
# Raised 25 -> 40 on 2026-07-27. A funnel audit showed 128 title-matched jobs
# survive every downstream filter but only 25 reach the digest, so the cap
# itself was discarding ~100 qualified candidates per run (PointClickCare's five
# remote-US health-tech roles, Huntress TAM, and Smartsheet Sr. CSM were all
# stranded below the line). Costs slightly more tokens per run; the balance
# quotas below still apply.
SHORTLIST_SIZE = 40
NEAR_WINDOW_SIZE = 40  # ranks just below the cutoff, emitted as compressed FYI lines (2026-09-01)

# Populated from watchlist_companies.json by _init_config():
ATS_ENDPOINTS = {}       # ← _endpoints (workday excluded; fetch_workday builds its URL from wd_* fields)
MIN_SALARY = None        # ← _scoring_config.salary_floor_usd
# The pre-score's pay points (+10 at a $130K minimum, +5 at the floor). Off
# unless the JSON says `"pay_points_enabled": true`; the key is absent on
# purpose (2026-11-12). Only Ashby and Pinpoint postings carry a parsed
# minimum, so the points would rank those two boards' roles over every other
# board's for a fact about the board. They come back with the ranking rebuild,
# when other boards' pay can be read too. The floor gate does not use this.
PAY_POINTS_ENABLED = False  # ← _scoring_config.pay_points_enabled (absent = off)
# Hard freshness filter (CLAUDE.md Step 2b) — all ATSes; Workday dates are
# approximate, see extract_posted_date. Raised 21 -> 40 on 2026-07-27 from the
# funnel audit: it was the 2nd-largest killer of title-matched jobs (509 of
# 1,289), and only 24% of matched postings are ever <=20 days old. On the day of
# the change it had just killed three genuinely strong roles (Second Nature
# Manager of Technical Implementations at 53d, Miovision Technical CSM at 48d,
# and EliseAI's entire housing pipeline). 40 days is deliberate, not maximal:
# the audit's age histogram has a large 84d+ zombie/evergreen bucket (230 jobs)
# that a wider window would drag in. Justified by Aneesh's search being
# opportunistic rather than urgent — a five-week-old req is usually still open.
MAX_POSTING_AGE_DAYS = 40

# Top freshness band, run-cadence aware (added 2026-09-07).
# _scoring_config -> freshness_bonus_2d pays its top bonus for "fresh" postings,
# but the band was a fixed 2 calendar days while the task runs `0 3 * * 1-5` and
# a posting is scored ONCE, on the first run that sees it (the seen_jobs dedup
# below). So a Friday posting's only shot at the bonus is Monday's run, where the
# calendar has already made it 3 days old -- a pipeline fact charged to a role,
# the same objection recorded in pre_score_job's freshness comment about
# Outreach. Measured 2026-09-07 (a Monday): of 45 shortlist entries exactly one
# was <=2d and SEVEN were exactly 3d, an entire Friday cohort one day past a line
# drawn by the calendar rather than by the posting.
#
# The band is max(FRESH_TOP_BAND_DAYS, gap since the previous run): 3 on a
# Monday, 2 on Tue-Fri, and wider automatically after a holiday or a skipped run,
# because postings inside that gap genuinely were never seen fresher. Derived
# from the ats_hits_*.json run files rather than from the weekday name, so an
# off-schedule run gets the right answer instead of a hardcoded assumption.
# Both are populated by _init_config() from _scoring_config. They are NOT
# defaulted here on purpose: validate_config.py already errors when either key
# is missing or the wrong type, so a hardcoded fallback could only ever disagree
# with the JSON, which is the divergence the config-plumbing note above exists to
# prevent.
FRESH_TOP_BAND_DAYS = None            # ← _scoring_config.freshness_top_band_days
FRESH_TOP_BAND_TRACKS_RUN_GAP = None  # ← _scoring_config.freshness_top_band_tracks_run_gap


def previous_run_date(run_date: date):
    """Newest ats_hits_*.json dated strictly before run_date, or None."""
    prior = []
    for name in glob.glob(os.path.join(SCRIPT_DIR, "jobs", "ats_hits_*.json")):
        stem = os.path.basename(name)[len("ats_hits_"):-len(".json")]
        try:
            d = date.fromisoformat(stem)
        except ValueError:
            continue  # not a plain YYYY-MM-DD run file; ignore
        if d < run_date:
            prior.append(d)
    return max(prior) if prior else None


def fresh_top_band(run_date: date) -> int:
    """Effective top freshness band in days for a run on `run_date`.

    Reads the band from config rather than a module constant. Setting
    `freshness_top_band_tracks_run_gap` false pins the band to
    `freshness_top_band_days` and gives back the pre-2026-09-07 fixed-window
    behaviour, which is the only way to A/B the change without editing code.
    """
    if FRESH_TOP_BAND_DAYS is None:
        raise RuntimeError("fresh_top_band() called before _init_config(); "
                           "the freshness band lives in _scoring_config")
    if not FRESH_TOP_BAND_TRACKS_RUN_GAP:
        return FRESH_TOP_BAND_DAYS
    prev = previous_run_date(run_date)
    gap = (run_date - prev).days if prev else FRESH_TOP_BAND_DAYS
    return max(FRESH_TOP_BAND_DAYS, gap)
COMPANY_CAP = None       # ← _scoring_config.company_cap_max_applied_pending
CAP_PENDING_MAX_AGE_DAYS = None  # ← _scoring_config.company_cap_pending_max_age_days
SMALL_COMPANY_BONUS = {}  # ← _scoring_config.small_company_bonus
MATCHER = None           # ← TitleMatcher built from _title_scoring_tiers + _poller_config

# JazzHR board scraping (see fetch_jazzhr). Kept module-level so they compile once
# rather than per board.
JAZZHR_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
JAZZHR_INACTIVE_RE = re.compile(r"<title[^>]*>\s*JazzHR\s*-\s*Inactive Career Page",
                                re.I)
JAZZHR_ITEM_RE = re.compile(r'<li\s+class="list-group-item"', re.I)
JAZZHR_LINK_RE = re.compile(
    r'<h3\s+class=[\'"]list-group-item-heading[\'"]\s*>\s*'
    r'<a\s+href="([^"]+)"\s*>(.*?)</a>', re.I | re.S)
JAZZHR_LOC_RE = re.compile(r"fa-map-marker'?\"?></i>(.*?)</li>", re.I | re.S)
JAZZHR_DEPT_RE = re.compile(r"fa-sitemap'?\"?></i>(.*?)</li>", re.I | re.S)


def _jazzhr_text(raw: str) -> str:
    """Tag-stripped, entity-decoded, whitespace-collapsed inner text."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def jazzhr_board_live(resp) -> bool:
    """Is this response an actual JazzHR board, or JazzHR's way of saying no?

    JazzHR NEVER 404s a bad slug, and it says "no board here" two different ways.
    Both were hit on 2026-09-03 within one probe of each other, and missing either
    one produces a confident wrong answer rather than a failure:

      1. 302 off the tenant host to https://www.jazzhr.com/job-seekers -- what
         `rethinkfirst` does. `requests` follows it, so the caller sees a 200 and
         a 47KB marketing page. This is what made the first version of the probe
         report `jazzhr/rethinkfirst` as a resolved board with 0 jobs, when the
         real board is at the slug `rethink`.
      2. A same-host 200 serving "JazzHR - Inactive Career Page" -- what `amazon`,
         `microsoft`, `oracle`, `cisco` and `capitalone` all do. Without this
         check a name-variant sweep enrolls Amazon on JazzHR.

    Checking the final host catches (1) no matter where JazzHR redirects dead
    slugs next; the title catches (2). Neither test subsumes the other.
    """
    if resp is None or resp.status_code != 200:
        return False
    host = urlsplit(resp.url or "").hostname or ""
    if not host.endswith(".applytojob.com"):
        return False
    return not JAZZHR_INACTIVE_RE.search(resp.text)


def _init_config(watchlist: dict):
    """Load all shared knobs from the parsed watchlist JSON into module globals."""
    global MIN_SALARY, COMPANY_CAP, CAP_PENDING_MAX_AGE_DAYS, MATCHER
    global FRESH_TOP_BAND_DAYS, FRESH_TOP_BAND_TRACKS_RUN_GAP
    global PAY_POINTS_ENABLED
    ATS_ENDPOINTS.clear()
    ATS_ENDPOINTS.update({k: v for k, v in watchlist["_endpoints"].items()
                          if not v.startswith("POST")})
    sc = watchlist["_scoring_config"]
    MIN_SALARY = sc["salary_floor_usd"]
    # Optional, and absent means off. Only a JSON `true` turns the points on:
    # a hand-typed "false" or 1 is not read as yes.
    PAY_POINTS_ENABLED = sc.get("pay_points_enabled", False) is True
    COMPANY_CAP = sc["company_cap_max_applied_pending"]
    CAP_PENDING_MAX_AGE_DAYS = sc.get("company_cap_pending_max_age_days", 60)
    # Direct indexing, like salary_floor_usd above: validate_config.py makes both
    # keys mandatory, so a missing one is a broken config and should say so here
    # rather than silently fall back to a number the JSON does not carry.
    FRESH_TOP_BAND_DAYS = sc["freshness_top_band_days"]
    FRESH_TOP_BAND_TRACKS_RUN_GAP = sc["freshness_top_band_tracks_run_gap"]
    SMALL_COMPANY_BONUS.clear()
    SMALL_COMPANY_BONUS.update(sc["small_company_bonus"])
    HARD_EXCLUDE_TERMS.clear()
    HARD_EXCLUDE_TERMS.extend(
        t.lower() for t in watchlist.get("_poller_config", {})
        .get("hard_exclude_title_terms", {}).get("terms", [])
    )
    MATCHER = TitleMatcher(watchlist)


# Balanced shortlist quotas (added 2026-07-01). The small-company/novelty bonuses
# flipped the shortlist from all-incumbent to all-sub-500 in one run; per Aneesh,
# neither extreme is right. Reserve slots for both pools; the remainder is open
# competition by pre_score. "Small" = headcount_band ≤500; unknown band counts
# as large until the backfill housekeeping fills it in.
MIN_SMALL_SLOTS = 10
MIN_LARGE_SLOTS = 10
SMALL_BANDS = {"1-50", "51-200", "201-500"}

# Reserved quota for TRUE title matches (added 2026-08-02). Same failure mode
# the small-company quota above was built for, and the 2026-08-01 conversion
# audit measured it: tier1 titles are only 8% of what discovery surfaces, and
# applied tier1 roles carry the LOWEST mean fit score of any tier (89.6 vs
# 97.8 for tier2). The cause is structural rather than a scoring bug -- tier1's
# +30 title match beats tier2's +22 by only 8 points, while the company-level
# bonuses it usually lacks (AI/watchlist/Atlanta) are worth up to +30 together.
# So a tier2 role at an AI-native watchlist company outscores a genuine
# title match at a plain company, every time.
#
# Chosen over raising tier1's title_match_score because a score change would
# also push tier1 roles across the 88/110 tailoring-tier thresholds, silently
# redefining what "Priority" means. A reserved slot changes what Aneesh SEES
# without distorting what the score CLAIMS.
MIN_TIER1_SLOTS = 6
TIER1_TIER_NAME = "tier1_true_match"
BORDERLINE_SIZE = 20
MIN_AI_WILDCARD_SLOTS = 10  # reserved quota; see borderline-list build below
AI_ENGINEER_STRETCH_SIZE = 20  # Step 3.5 candidates kept in output; the lane reads at most 2 JDs a run

# ── Title matching (config-driven, stemmed-token-subset) ────────────────────
# History: this used to be two hand-maintained substring lists that only grew
# when a human noticed a miss — at least 6 silent misses in June–July 2026
# alone, including pure word-form gaps ("Manager, Technical Account Management"
# vs "Technical Account Manager"). Now the exact gate is derived at runtime
# from _title_scoring_tiers + _poller_config in watchlist_companies.json, and
# matching is stem-normalized so word order and word form don't matter. Adding
# a title to a tier in the JSON automatically teaches the poller.

_STOPWORDS = {"of", "and", "the", "for", "in", "a", "an", "to"}

# Abbreviations folded to the stem their spelled-out form produces.
_TOKEN_ALIASES = {
    "ops": "operat",     # "Support Ops Manager" == "Support Operations Manager"
    "mgr": "manag",
    "mgmt": "manag",
    "tech": "technical",
    "eng": "engin",
    # Kept whole. The "ist" suffix rule turns "generalist" into "general", so
    # tier2d's "Operations Generalist" matched "General Manager, DC Operations"
    # (2026-10-09). strategist/strategy still collapse; that one is intended.
    "generalist": "generalist",
    "generalists": "generalist",
}

# Spelled-out "Artificial Intelligence" reads as "AI" in every title check: the
# tier tokenizer, the \bai\b tests (AI wildcard, engineer route), and the
# pre-score AI boost. A trailing "(AI)" is absorbed, so "Artificial Intelligence
# (AI) Support Manager" reads as "AI Support Manager", not "AI AI Support
# Manager". Every AI title in the config is written "AI ...", and until
# 2026-11-20 a posting that spelled it out matched none of them:
# "Artificial Intelligence Platform Manager" missed tier2c's "AI Platform
# Manager", and the AI wildcard never saw it.
_AI_SPELLED_OUT = re.compile(r"\bartificial[\s-]+intelligence\b(?:\s*\(\s*ai\s*\))?",
                             re.IGNORECASE)


def normalize_ai(text: str) -> str:
    """Fold spelled-out "Artificial Intelligence" (and "... (AI)") to "AI"."""
    return _AI_SPELLED_OUT.sub("AI", text)

# Suffixes stripped longest-first, repeatedly, with a minimum stem of 4 chars.
# Deliberately tiny (not a full Porter stemmer): just enough that the word
# forms that actually appear in job titles collapse together —
# manager/management/managing → manag, engineer/engineering → engin,
# operations/operation → operat, strategist/strategy → strateg,
# deployed/deployment → deploy, consultant/consulting → consult.
_SUFFIXES = ("ments", "ment", "ings", "ing", "ions", "ion", "ists", "ist",
             "ants", "ant", "ers", "er", "ors", "or", "ies", "ed", "es", "s", "y")


def _stem(tok: str) -> str:
    while len(tok) > 4:
        for suf in _SUFFIXES:
            if tok.endswith(suf) and len(tok) - len(suf) >= 4:
                if suf in ("s", "es") and tok.endswith("ss"):
                    continue  # "success" must not become "succes"
                tok = tok[:-len(suf)]
                break
        else:
            break
    if len(tok) > 4 and tok.endswith("e"):
        tok = tok[:-1]  # manage/manag, engine/engin collapse
    return tok


def tokenize(text: str) -> list[str]:
    """Title → list of normalized word stems ("Artificial Intelligence" folded
    to "AI", lowercased, punctuation-split, stopwords dropped, aliases folded,
    suffix-stemmed)."""
    out = []
    for raw in re.split(r"[^a-z0-9]+", normalize_ai(text).lower()):
        if not raw or raw in _STOPWORDS:
            continue
        out.append(_TOKEN_ALIASES.get(raw) or _stem(raw))
    return out


def _tokens_near(cfg_tokens: frozenset, job_tokens: list, slack: int = 2) -> bool:
    """True if all cfg_tokens appear in job_tokens within a window of
    len(cfg_tokens) + slack positions (any order).

    Pure set-subset matching scatter-matched across long titles: "Senior
    Technical Product Manager, Content Platforms (AI Content Operations)"
    collected {technical, operations, manager} from opposite ends of the title
    and hit tier-1 "Technical Operations Manager". The window keeps legitimate
    reorderings ("Manager, Technical Account Management") while rejecting
    matches whose words are only coincidentally co-present.
    """
    if not cfg_tokens <= set(job_tokens):
        return False
    limit = len(cfg_tokens) + slack
    need = len(cfg_tokens)
    counts = {}
    have = 0
    left = 0
    for right, tok in enumerate(job_tokens):
        if tok in cfg_tokens:
            counts[tok] = counts.get(tok, 0) + 1
            if counts[tok] == 1:
                have += 1
        while have == need:
            if right - left + 1 <= limit:
                return True
            lt = job_tokens[left]
            if lt in cfg_tokens:
                counts[lt] -= 1
                if counts[lt] == 0:
                    have -= 1
            left += 1
    return False


class TitleMatcher:
    """Config-driven title matcher.

    A job title matches a config title when the job title contains ALL of the
    config title's stemmed tokens, in any order and any word form, within a
    small positional window (see _tokens_near). So "Manager, Technical Account
    Management", "Technical Account Manager II", and "Senior Technical Account
    Manager, East" all match the tier-2 title "Technical Account Manager" with
    no per-variant list entries.

    Sources (all in watchlist_companies.json — never hardcode a title here):
    - _title_scoring_tiers tier1..tier4 titles + tier2b explicit_titles
    - _poller_config.supplemental_exact_titles (poller-only, no scoring tier)
    - _poller_config.borderline_fragments (partial-match review list)
    - _poller_config.jd_verification_required_titles (risky-title tagging)
    """

    def __init__(self, watchlist: dict):
        tiers = watchlist["_title_scoring_tiers"]
        pc = watchlist["_poller_config"]

        self.exact = []  # (frozenset tokens, tier_name, prescore)
        # Discover exact-match tiers dynamically rather than listing them here.
        # This used to be a hardcoded 4-tuple, which silently made any NEW tier
        # inert: tier2c_tooling_systems was added to the JSON on 2026-07-28 and
        # matched nothing at all until this loop was generalized, despite
        # CLAUDE.md promising that adding a tier to the JSON is sufficient.
        # tier2b_ai_wildcard is excluded because it is handled separately below
        # (signal words + explicit titles, not a plain title list).
        for tier_name in sorted(k for k in tiers
                                if k.startswith("tier") and k != "tier2b_ai_wildcard"):
            spec = tiers[tier_name]
            for t in spec.get("titles", []):
                self._add_exact(t, tier_name, spec["title_match_score"])
        wc = tiers["tier2b_ai_wildcard"]
        self.ai_wildcard_score = wc["title_match_score"]
        for t in wc.get("explicit_titles", []):
            self._add_exact(t, "tier2b_ai_wildcard", wc["title_match_score"])
        supp = pc["supplemental_exact_titles"]
        for t in supp["titles"]:
            self._add_exact(t, "supplemental", supp["title_match_prescore"])
        # Highest-scoring tier wins when several config titles match.
        self.exact.sort(key=lambda e: -e[2])

        self.tier1_tokens = [frozenset(tokenize(t))
                             for t in tiers["tier1_true_match"]["titles"]]
        frag = pc["borderline_fragments"]
        self.fragments = [frozenset(tokenize(f)) for f in frag["fragments"]]
        self.min_fragments = frag["min_fragments"]
        self.risky_tokens = [frozenset(tokenize(t))
                             for t in pc["jd_verification_required_titles"]["titles"]]
        self.wc_signal = [w.lower() for w in wc["signal_words"]]
        self.wc_exclude = [w.lower() for w in wc["exclude_if_contains"]]
        # AI engineer stretch route (2026-09-14, Aneesh's call: "more
        # case-by-case"). An AI title that wc_exclude would drop is kept for
        # Step 3.5's gated JD read when it carries a routed exclusion word AND
        # an operating word. Missing config block = no route at all.
        route = wc.get("engineer_stretch_route", {})
        self.stretch_routed = [w.lower() for w in route.get("routed_exclusions", [])]
        self.stretch_operating = [w.lower() for w in route.get("operating_words", [])]
        self.stretch_title_score = tiers["tier4_weak_stretch"]["title_match_score"]
        fm = pc.get("function_mismatch_titles", {})
        self.mismatch = [frozenset(tokenize(t)) for t in fm.get("titles", [])]
        self.mismatch_protected = set(fm.get("protected_tiers", []))

    def _add_exact(self, title: str, tier_name: str, score):
        toks = frozenset(tokenize(title))
        if toks:
            self.exact.append((toks, tier_name, score))

    def match_exact(self, title: str):
        """Return (tier_name, prescore) for the best-scoring matching config
        title, or None."""
        toks = tokenize(title)
        for cfg_toks, tier_name, score in self.exact:
            if _tokens_near(cfg_toks, toks):
                return tier_name, score
        return None

    def is_tier1(self, title: str) -> bool:
        toks = tokenize(title)
        return any(_tokens_near(t1, toks) for t1 in self.tier1_tokens)

    def fragment_count(self, title: str) -> int:
        toks = tokenize(title)
        return sum(1 for f in self.fragments if _tokens_near(f, toks))

    def needs_jd_verification(self, title: str) -> bool:
        toks = tokenize(title)
        return any(_tokens_near(r, toks) for r in self.risky_tokens)

    def is_function_mismatch(self, title: str, tier_name) -> bool:
        """True when the title matches a _poller_config.function_mismatch_titles
        pattern AND its best tier match isn't protected. Protected tiers
        (tier1/tier2/tier4 by config) exist because token-subset matching would
        otherwise demote real targets that merely contain a mismatch pattern:
        'Product Engagement Manager, User Operations' (tier1) contains
        'Product…Manager', 'Support Engineering Manager' (tier1) contains
        'Engineering Manager'. Demoted titles go to the output's
        function_mismatch section (digest FYI), not the shortlist."""
        if not self.mismatch or tier_name in self.mismatch_protected:
            return False
        toks = tokenize(title)
        return any(_tokens_near(m, toks) for m in self.mismatch)

    def matches_ai_wildcard(self, title: str) -> bool:
        """Mirror _title_scoring_tiers.tier2b_ai_wildcard: a word-bounded 'AI'
        plus one signal word flags a novel AI-prefixed title for Claude review,
        without needing to clear the generic borderline threshold. Coding/IC
        titles (AI Engineer, AI Architect) are excluded so this doesn't
        re-create the FDE problem under a new name."""
        t = normalize_ai(title).lower()
        if not re.search(r'\bai\b', t):
            return False
        if any(ex in t for ex in self.wc_exclude):
            return False
        return any(sig in t for sig in self.wc_signal)

    def matches_ai_engineer_stretch(self, title: str) -> bool:
        """AI-titled engineer/architect/developer roles with an operating word
        ('AI Automation Engineer', FullStory 2026-09-14). matches_ai_wildcard
        excludes these, and the ones that clear min_fragments were losing the
        20-slot borderline cap; this routes them to the Step 3.5 stretch lane
        instead, never to the shortlist. Exclusions that are NOT routed
        (scientist, researcher) still drop the title outright."""
        t = normalize_ai(title).lower()
        if not self.stretch_routed or not re.search(r'\bai\b', t):
            return False
        if any(ex in t for ex in self.wc_exclude if ex not in self.stretch_routed):
            return False
        if not any(ex in t for ex in self.stretch_routed):
            return False
        return any(op in t for op in self.stretch_operating)

# Location filter — only keep US-relevant roles
LOCATION_INCLUDE = [
    # "remotely" is listed because matching is boundary-based as of 2026-09-11
    # and a suffixed form is no longer reached by the "remote" term. Prefixed
    # and punctuated forms ("Remote-first", "Fully Remote", "Remote/Hybrid")
    # need no entry; only a trailing suffix breaks the boundary.
    "remote", "remotely", "united states", "us", "usa", "u.s.",
    "atlanta", "georgia", "new york", "nyc", "new jersey",
    "boston", "chicago", "san francisco", "los angeles",
    "austin", "denver", "seattle", "portland", "dallas",
    "miami", "charlotte", "raleigh", "nashville",
    "north america", "americas", "anywhere",
    # 2026-12-07 (D73, Aneesh's pick): a metro-Atlanta HQ city that boards print as
    # "Alpharetta, GA", which names neither Atlanta nor Georgia. Only this one city:
    # state names and USPS codes stay out (the 2026-09-11 scoping), and so do the other
    # suburbs in harvest_linkedin.METRO_ATLANTA until he asks for them.
    "alpharetta",
]
LOCATION_EXCLUDE = [
    "emea", "apac", "latam", "anz", "india", "bangalore", "japan",
    "singapore", "australia", "europe", "germany", "france",
    "united kingdom", "uk", "london", "berlin", "paris",
    "canada", "toronto", "vancouver", "brazil", "mexico",
    "israel", "tel aviv", "china", "korea", "spain",
    "italy", "netherlands", "ireland", "dublin",
    # Added 2026-09-11 to close the gap to harvest_ats.NON_US_MARKERS. "remote"
    # is an include term, so any country missing here passed as US-relevant:
    # SmartRecruiters' "Remote Bangkok, , Thailand" and "Remote Johannesburg, ,
    # South Africa", and Comeet's "Montreal, Remote", which names no country.
    # The two lists are separate and nothing syncs them.
    "thailand", "south africa", "philippines", "indonesia", "vietnam",
    "new zealand", "sydney", "latin america", "colombia", "argentina",
    "poland", "sweden", "portugal", "romania", "great britain",
    "montreal", "montréal", "quebec", "québec", "ottawa", "calgary",
    # Added 2026-11-17 with the same terms in harvest_ats.NON_US_MARKERS:
    # Workable's "Remote Venezuela, Boliva" (Huzzle) read as remote.
    # "peru" left out on purpose: Peru, Indiana and Peru, Illinois.
    "venezuela", "bolivia", "boliva", "chile", "ecuador", "uruguay",
    "costa rica",
    # vCluster Labs' "Remote United Arab Emirates" reached the shortlist the same day.
    "united arab emirates", "dubai", "abu dhabi", "saudi arabia", "qatar",
    "mandarin", "cantonese",  # language-specific roles
]

# US places whose names contain an excluded marker even at a word boundary:
# "New Mexico" contains a whole-word "mexico". Blanked out of the string before
# the exclusion scan runs, and ONLY there -- the include scan below still needs
# to see the real location. Mirrors harvest_ats.US_LOOKALIKES, which carries the
# same two entries for the same reason; "indiana" is already safe under boundary
# matching and is kept for parity, so a future loosening of the matcher does not
# silently restore the "india"-inside-"Indianapolis" bug a third time.
#
# Deliberately NOT extended to city names that are genuinely ambiguous: Dublin,
# Paris, Berlin, and Toronto all name a real US town AND the non-US city the
# exclude list is aimed at, so blanking them would open the filter to the
# original. Those need state context to disambiguate, which this filter has no
# way to read.
LOCATION_LOOKALIKES = ("new mexico", "indiana")

# Narrower than LOCATION_INCLUDE on purpose: used only to rescue dual-region
# postings (e.g. "LATAM & USA", "EMEA / US") from the exclusion check below.
# Excludes the generic "remote"/"us"/"north america"/"americas"/"anywhere"
# catch-alls, which also appear in region-locked postings like "Remote
# (Europe only)" and would wrongly un-exclude those if included here.
US_SPECIFIC_INCLUDE = [
    "united states", "usa", "u.s.",
    "atlanta", "georgia", "new york", "nyc", "new jersey",
    "boston", "chicago", "san francisco", "los angeles",
    "austin", "denver", "seattle", "portland", "dallas",
    "miami", "charlotte", "raleigh", "nashville",
    "alpharetta",
]


def _boundary_pattern(terms) -> re.Pattern:
    """Compile an alternation that matches each term only at non-alphanumeric
    boundaries.

    Plain substring matching was wrong in both directions and had been since
    these lists existed (found 2026-09-11): "india" fired inside "Indiana" and
    "Indianapolis", "uk" inside "Milwaukee"/"Waukesha"/"Waukegan", and on the
    include side "us" inside "Belarus"/"Cyprus"/"Mauritius" made non-US
    locations read as US-relevant.

    The boundary is `(?<![a-z0-9])` / `(?![a-z0-9])` rather than `\\b` because a
    period has to count as a separator on BOTH sides: `\\bu\\.s\\.\\b` cannot
    match "Remote U.S.", since the trailing `\\b` wants a word character after
    the final period and there isn't one. harvest_linkedin.py's `has_us` regex
    has that exact bug.

    An empty list compiles to a pattern that never matches. Without the guard
    the alternation is empty and matches at every separator, so emptying a list
    to switch a check off would fire it on nearly every string instead.
    """
    if not terms:
        return re.compile(r"(?!)")
    alt = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<![a-z0-9])(?:{alt})(?![a-z0-9])")


_LOCATION_INCLUDE_RE = _boundary_pattern(LOCATION_INCLUDE)
_LOCATION_EXCLUDE_RE = _boundary_pattern(LOCATION_EXCLUDE)
_US_SPECIFIC_INCLUDE_RE = _boundary_pattern(US_SPECIFIC_INCLUDE)


def _loc_hit(pattern: re.Pattern, text: str) -> bool:
    """Boundary-match against the raw string and its period-stripped form.

    The second pass exists only for dotted acronyms the term list does not spell
    out: "U.S.A." blocks the "u.s." term on its trailing "a", and stripping the
    periods turns it into the "usa" the list already carries. Checking the raw
    string first keeps a period working as a separator, so "Remote.India" is
    still caught.
    """
    return bool(pattern.search(text) or pattern.search(text.replace(".", "")))


# Titles to always exclude (too senior, wrong function).
# NOTE: an exact TIER-1 title match overrides this list (see poll_all) — tier1
# deliberately contains "Head of Support" and "Director of Support Operations",
# which the bare "head of"/"director" entries here would otherwise silently
# kill. Generic Head-of/Director titles that aren't tier-1 stay excluded.
TITLE_EXCLUDE = [
    "vice president", "vp ", "vp,", "head of", "director",
    # Listed separately from bare "director" so the small-company seniority
    # relaxation (SMALL_CO_RELAXED_EXCLUSIONS) does NOT cover them: a Senior
    # Director sits a level above the Director scope that relaxation targets.
    "senior director", "sr director", "sr. director",
    "staff engineer", "principal engineer", "senior staff",
    "staff product", "staff software", "principal product",
    # Plain software-engineering roles. Added 2026-07-27 after provenance
    # tagging surfaced Klaviyo's "Senior Software Engineer, Customer Agent" on
    # the shortlist: the tier3 entry "Customer Engineer" token-matches into
    # "Software ENGINEER, CUSTOMER Agent". No target tier title contains
    # "software engineer", so this is safe.
    "software engineer",
    "chief ", "c-suite",
    # token-subset matching would otherwise let "Product Marketing Manager"
    # match the supplemental "Product Manager" title
    "product marketing",
    # Contiguous "product manager" means an actual PM role. This is a SUBSTRING
    # list, which is exactly what distinguishes it from the stemmed-token
    # matcher: "Group Product Manager, Fleet Operations" contains the phrase and
    # dies, while "Product Operations Manager" does not and survives. Added
    # 2026-07-27 with the product-ops carve-out — without it, token-subset
    # matching let a Group PM role match the new tier2 "Product Operations
    # Manager" entry (product + operations + manager all present, just not
    # adjacent) and ride its protected-tier status past the function-mismatch
    # demotion. No tier title contains the contiguous phrase, so this is safe.
    "product manager",
    # Language-specific roles (Aneesh speaks English/German/Hindi only)
    "mandarin", "cantonese", "spanish speaking", "french speaking",
    "portuguese speaking", "japanese speaking", "korean speaking",
    "thai speaking", "arabic speaking",
]

# Industry exclusions, matched as whole words (see description_excluded). Every
# spelling is listed because nothing here is a substring any more:
# "cryptocurrency" has to be named, and "cryptography" stays out on purpose.
# Compiled once at import, so edit the list here; appending to it at runtime
# does nothing.
EXCLUDED_TERMS = [
    "crypto", "cryptos", "cryptocurrency", "cryptocurrencies",
    "cryptoasset", "cryptoassets",
    "web3", "blockchain", "blockchains", "defi", "nft", "nfts",
]
_EXCLUDED_TERMS_RE = _boundary_pattern(EXCLUDED_TERMS)

# Unconditional title kill-list, loaded from
# _poller_config.hard_exclude_title_terms. Unlike TITLE_EXCLUDE (overridable by
# an exact tier1 match) and function_mismatch_titles (bypassed for protected
# tiers), NOTHING overrides these — see title_hard_excluded().
HARD_EXCLUDE_TERMS = []


def slugify(text: str) -> str:
    """Convert text to dedup-key slug: lowercase, kebab-case (matching seen_jobs.json format)."""
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9\s-]', '', text)  # keep letters, digits, spaces, hyphens
    text = re.sub(r'[\s]+', '-', text)          # spaces → hyphens
    text = re.sub(r'-+', '-', text)             # collapse multiple hyphens
    return text.strip('-')


def make_dedup_key(ats_slug: str, title: str) -> str:
    """Create dedup key: ats_slug::title_slug.
    Uses the ATS slug directly (not the company name) to match existing seen_jobs.json format.
    """
    return f"{ats_slug.lower()}::{slugify(title)}"


def title_excluded(title: str) -> bool:
    """Check if title should be excluded (too senior, wrong function)."""
    t = title.lower()
    return any(excl in t for excl in TITLE_EXCLUDE)


# Seniority terms in TITLE_EXCLUDE that are relaxed at SMALL companies only.
# Rationale (2026-07-27): Aneesh ruled director-level out as above his purview,
# but that judgment was about large orgs. At a 60-person company "Director of
# Customer Success" is typically his current scope with a bigger title, while at
# a 3,000-person company it is a genuine level above. VP/chief/staff/principal
# are deliberately NOT relaxed — those stay too senior at any size.
SMALL_CO_RELAXED_EXCLUSIONS = {"head of", "director"}
SMALL_CO_BANDS_FOR_SENIORITY = {"1-50", "51-200"}


def title_exclusion_reasons(title: str) -> list[str]:
    """Which TITLE_EXCLUDE terms a title trips (empty means none)."""
    t = title.lower()
    return [excl for excl in TITLE_EXCLUDE if excl in t]


def title_excluded_for_company(title: str, headcount_band) -> bool:
    """title_excluded(), but relaxes director/head-of at small companies.

    Only relaxes when EVERY exclusion the title trips is in the relaxed set, so
    "VP, Head of Customer Success" still dies on the "vp " term. A relaxed title
    still has to match a scoring tier to surface at all, so this widens the gate
    without lowering the bar.
    """
    reasons = title_exclusion_reasons(title)
    if not reasons:
        return False
    if (headcount_band in SMALL_CO_BANDS_FOR_SENIORITY
            and all(r in SMALL_CO_RELAXED_EXCLUSIONS for r in reasons)):
        return False
    return True


def title_hard_excluded(title: str) -> bool:
    """Whole job functions Aneesh categorically rules out, killed regardless of
    tier. Separate from title_excluded() because that one is deliberately
    overridable by an exact tier1 match — an override that let Customer.io's
    'Technical Marketing Operations Manager' through as a tier1/prescore-30 hit
    on 2026-07-27 (stemmed-token matching finds 'Technical…Operations Manager'
    inside it). Terms come from _poller_config.hard_exclude_title_terms."""
    t = title.lower()
    return any(term in t for term in HARD_EXCLUDE_TERMS)


# Bare location labels that name a work ARRANGEMENT rather than a place. These
# carry no geographic signal, so they must not be treated as "not US".
GEOGRAPHY_FREE_LOCATIONS = {
    "hybrid", "distributed", "flexible", "various", "multiple locations",
    "multiple", "anywhere", "global", "worldwide", "remote", "onsite",
    "in office", "in-office", "tbd", "na", "n/a", "-", "other",
}


def _norm_loc_label(loc: str) -> str:
    """Normalize a location string for geography-free-label comparison."""
    return re.sub(r"[^a-z/ -]", "", loc.lower()).strip(" -")


def location_relevant(location: str, title: str) -> bool:
    """Check if the job location is US-relevant. Also checks title for region indicators."""
    loc = location.lower()
    t = title.lower()
    combined = loc + " " + t

    # A stamped country outranks every text heuristic below, the dual-region
    # rescue included: parse_location writes that tag only from a structured
    # per-posting country field, so "Montreal, Remote (non-US: Canada)" is not a
    # posting open to two regions, it is one Canadian posting. Checked first so
    # that a country NAME inside the tag can never be read as a location term.
    if countries.is_non_us(location):
        return False

    # Blank out US places whose names contain an excluded marker, for the
    # exclusion scan only -- the include scan below still reads the real string.
    scrubbed = combined
    for place in LOCATION_LOOKALIKES:
        scrubbed = scrubbed.replace(place, " ")

    # Explicit exclusion wins (e.g., "Customer Success Manager, EMEA") --
    # UNLESS the same string also unambiguously names a US option (e.g.
    # "LATAM & USA", "EMEA / US Remote"). A co-listed excluded region
    # shouldn't silently kill a role the company explicitly opened to US
    # candidates too.
    if _loc_hit(_LOCATION_EXCLUDE_RE, scrubbed):
        if _loc_hit(_US_SPECIFIC_INCLUDE_RE, combined):
            return True
        # Bare "US" (e.g. "EMEA / US Remote"). Kept separate from
        # US_SPECIFIC_INCLUDE, which deliberately omits it; the boundary check
        # is the same one _boundary_pattern applies to every other term.
        if re.search(r'\bus\b', combined):
            return True
        return False

    # If location contains any included term, it's relevant
    if _loc_hit(_LOCATION_INCLUDE_RE, loc):
        return True

    # If location is vague/empty but title doesn't have region markers, keep it
    # (Claude can filter further)
    if not loc or loc in ("unknown", ""):
        return True

    # Geography-free labels carry no location signal at all, so excluding them
    # is a false negative, not a filter. Found 2026-07-27 by funnel audit: bare
    # "Hybrid" (37 title-matched jobs) and "Distributed" (17) were being dropped
    # here purely for not matching an include term. Treat them as NEUTRAL, the
    # same way an absent salary or an unparseable posting date is treated —
    # keep the job and let the JD read settle it. Safe because the
    # LOCATION_EXCLUDE check above already ran, so "Hybrid - London" is gone
    # before it reaches this point; only a bare, geography-free label survives.
    if _norm_loc_label(loc) in GEOGRAPHY_FREE_LOCATIONS:
        return True

    # Default: exclude non-matching locations
    return False


def excluded_industry_term(text: str) -> str | None:
    """The excluded-industry word a description names, lowercased, or None.

    poll_all records it with each drop, so a wrong exclusion can be read off
    the output instead of going unseen the way the substring bug did.
    """
    m = _EXCLUDED_TERMS_RE.search(text.lower())
    return m.group(0) if m else None


def description_excluded(text: str) -> bool:
    """Check if description names an excluded industry, as a whole word.

    Until 2026-10-10 this was a substring test, and "defi" fired inside define,
    defined, defining, redefining, definition, and deficiencies. Measured that
    day on the watchlist's Lever, Workable, Comeet, Pinpoint, and SuccessFactors
    boards, the only adapters whose payload hands this a description: 559 of
    4,376 descriptions tripped it, every one on a "defi" word and none a crypto
    posting, and 15 of those had cleared every other gate (a tier1 title among
    them). A dropped posting leaves no trace in the digest, which is how it ran
    unnoticed. On real crypto boards the same day, everything the substring
    rule caught on an actual industry word is still caught. Cases live in
    test_industry_filter.py.
    """
    return excluded_industry_term(text) is not None


_WORKDAY_POSTING_INFO_CACHE: dict[str, dict | None] = {}


def _workday_posting_info(detail_url: str | None) -> dict | None:
    """GET a Workday posting's CXS detail and return its `jobPostingInfo`.

    Shared by the start-date and location resolvers so a posting that needs
    both costs one request. Cached per URL for the life of the process; None on
    any failure, so a network blip degrades the field and never breaks the poll.
    """
    if not detail_url:
        return None
    if detail_url in _WORKDAY_POSTING_INFO_CACHE:
        return _WORKDAY_POSTING_INFO_CACHE[detail_url]
    info = None
    try:
        _WD_PACER.wait()    # the same Cloudflare limit as the list pages (D71)
        resp = requests.get(
            detail_url,
            headers={"Accept": "application/json",
                     "User-Agent": "Mozilla/5.0 (resume-pipeline)"},
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code == 200:
            info = resp.json().get("jobPostingInfo") or None
    except Exception:
        info = None
    _WORKDAY_POSTING_INFO_CACHE[detail_url] = info
    return info


def _workday_path_location(external_path: str) -> str:
    """The location segment of a Workday externalPath, de-hyphenated.

    "/job/UK-Remote/Senior-Solutions-Architect_JR2024526" -> "UK Remote". Empty
    when the path carries no segment ("/job/Solutions-Engineer_R072318", every
    posting whose locationsText is blank). Always the PRIMARY location only: a
    2026-09-14 census of 278 multi-location postings across 46 boards matched
    the segment to jobRequisitionLocation 278 of 278 times.
    """
    m = re.match(r"^/job/([^/]+)/[^/]+$", external_path or "")
    if not m:
        return ""
    return re.sub(r"\s+", " ", m.group(1).replace("-", " ")).strip()


def _workday_location_from_info(info: dict | None, external_path: str) -> str:
    """Assemble a location for a Workday posting whose list view gave none.

    The list view says "2 Locations" (or nothing at all), and that used to pass
    straight through location_relevant() as "Unknown". NVIDIA's UK, Munich, and
    Bengaluru Solutions Architect roles reached ai_engineer_stretch that way on
    2026-09-14. The detail payload names every location and the primary one's
    country, so this joins primary + additionalLocations for the text gate and
    stamps the country when it is non-US.

    The stamp is withheld when any additional location names the US outright,
    because Workday's country field describes the primary location only, and
    countries.is_non_us() shuts the dual-region rescue. Autodesk posts Canada
    primaries with US alternates ("AMER - United States - Ohio - Offsite/Home");
    those go to the free-text gate unstamped, where the rescue can read them.

    With no detail (no URL, network failure) the externalPath segment is used
    only to EXCLUDE: it is returned when it trips an exclusion term, and
    "Unknown" otherwise. The same census is why. A segment the gate reads as
    non-US was the whole story in all but 2 of 278 postings, but a US segment
    the gate simply cannot read ("Louisville KY", whose alternates include
    Charlotte and Dallas) would be dropped by the default-exclude branch, and
    that was 35 of the 278.
    """
    if info:
        req_loc = info.get("jobRequisitionLocation") or {}
        primary = (info.get("location") or req_loc.get("descriptor") or "").strip()
        extras = [str(x).strip() for x in (info.get("additionalLocations") or [])
                  if str(x).strip()]
        parts = [p for p in [primary] + extras if p]
        if parts:
            full = "; ".join(parts)
            country = ((req_loc.get("country") or {}).get("alpha2Code")
                       or (info.get("country") or {}).get("descriptor"))
            extras_name_us = any(
                _loc_hit(_US_SPECIFIC_INCLUDE_RE, x.lower())
                or re.search(r"\bus\b", x.lower()) for x in extras)
            return full if extras_name_us else countries.stamp(full, country)
    seg = _workday_path_location(external_path)
    scrubbed = seg.lower()
    for place in LOCATION_LOOKALIKES:
        scrubbed = scrubbed.replace(place, " ")
    if seg and _loc_hit(_LOCATION_EXCLUDE_RE, scrubbed):
        return seg
    return "Unknown"


def _resolve_workday_start_date(detail_url: str | None) -> date | None:
    """Resolve a Workday posting's true start date from the CXS detail endpoint.

    Only called when the list view reports a FLOOR ("Posted 30+ Days Ago"),
    which is the one case the list response genuinely cannot answer. The detail
    payload carries `jobPostingInfo.startDate` as a real ISO date: Jackson
    Healthcare's Enterprise AI Enablement Lead returns "Posted 30+ Days Ago" in
    the list and startDate 2026-06-02 (84 days) in the detail.

    Cost is bounded by where this sits in the pipeline: extract_posted_date runs
    AFTER the title, exclusion, and location gates, so it sees only matched
    candidates (~650 of ~22,600 scanned), and only the Workday subset of those
    showing a "+" floor reaches here — a few dozen requests per run at most.
    Results are cached per URL for the life of the process.

    Returns None on any failure so the caller can fall back; a network blip must
    degrade the date, never break the poll.
    """
    info = _workday_posting_info(detail_url)
    try:
        raw = (info or {}).get("startDate")
        if raw:
            parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
            # Guard against clock skew / bad data the same way the Comeet
            # branch does: a future start date is treated as no-data rather
            # than as ultra-fresh.
            if parsed <= date.today():
                return parsed
    except Exception:
        return None
    return None


def extract_posted_date(job_data: dict, ats: str) -> date | None:
    """Extract the posting's first-published date, normalized to a date object.

    Every supported ATS now yields a date (Workday's is approximate, parsed
    from its relative "Posted N Days Ago" string). Returns None only when the
    field is missing or unparseable — callers must treat None as
    neutral/unknown, never as stale, per the same "no data → don't filter"
    rule used for salary.
    """
    try:
        if ats in ("greenhouse", "greenhouse_eu"):
            raw = job_data.get("first_published") or job_data.get("updated_at")
            if raw:
                return datetime.fromisoformat(raw).date()
        elif ats == "paylocity":
            raw = job_data.get("PublishedDate")
            if raw:
                return datetime.fromisoformat(raw).date()
        elif ats == "adp":
            # postDate is a real ISO-8601 timestamp with a UTC offset
            # ("2026-09-18T12:36:00.000-04:00") -- unlike Workday's relative
            # "Posted N Days Ago" string, no floor-resolution or detail-page
            # lookup is needed. fromisoformat handles the offset directly.
            raw = job_data.get("postDate")
            if raw:
                return datetime.fromisoformat(raw).date()
        elif ats == "ashby":
            raw = job_data.get("publishedAt")
            if raw:
                return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        elif ats == "lever":
            raw = job_data.get("createdAt")
            if raw:
                return datetime.fromtimestamp(int(raw) / 1000).date()
        elif ats == "smartrecruiters":
            raw = job_data.get("releasedDate")
            if raw:
                return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        elif ats == "workable":
            # published_on is a plain ISO date ("2026-07-23"). Prefer it over
            # created_at, which is when the req was opened internally and can
            # predate publication by months.
            raw = job_data.get("published_on") or job_data.get("created_at")
            if raw:
                return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
        elif ats in ("pinpoint", "rippling", "jazzhr"):
            # None of these list responses exposes a posting-creation date
            # (Pinpoint: only deadline_at, the application cutoff, not when it
            # opened; Rippling: the SSR job-list payload carries
            # id/name/url/department/locations only, and the board API used
            # for custom-domain boards has no date either; JazzHR: the board page
            # renders title, location and department and nothing else). Always
            # neutral, same "no data -> don't filter" treatment as a missing
            # salary. For JazzHR this means MAX_POSTING_AGE_DAYS never filters
            # its boards and they never earn the freshness bonus either.
            return None
        elif ats == "icims":
            # Posted date is TENANT-CONFIGURABLE, not universal: Peraton's
            # "header right" listing field is a posted timestamp, RealPage's
            # same slot is a bare requisition ID (verified live 2026-09-18;
            # see ats_icims.py's docstring). ats_icims._posted_date_raw()
            # already gates on the field's own label before returning
            # anything, so a present-but-unparseable value here is a format
            # this build never saw, not evidence to guess at -- same
            # "no data -> don't filter" treatment as every other neutral ATS.
            raw = job_data.get("posted")
            if raw:
                return datetime.strptime(raw, "%m/%d/%Y %I:%M %p").date()
            return None
        elif ats == "gem":
            # The board-LIST query (what the daily poll reads) exposes no
            # publish/created timestamp at all -- only the single-job detail
            # query does (firstPublishedTsSec, used by fetch_jd.py's fetch_gem
            # for a JD lookup, never by the poller). Always neutral here, same
            # "no data -> don't filter" treatment as Pinpoint/Rippling/JazzHR.
            return None
        elif ats == "comeet":
            # Comeet exposes time_updated but no creation/publication date.
            # Use it as an approximation, same precedent as greenhouse's
            # updated_at fallback: a recently-touched old req can wrongly earn
            # the small freshness bonus, but the alternative (always neutral)
            # filters nothing at all. Guard added 2026-08-20: a future-dated
            # time_updated (clock skew or a scheduled-refresh artifact on
            # Comeet's side) is treated as no-data rather than ultra-fresh,
            # so bogus timestamps can't earn the freshness bonus.
            raw = job_data.get("time_updated")
            if raw:
                parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
                return parsed if parsed <= date.today() else None
        elif ats == "successfactors":
            # Neither feed shape exposes a real posting-creation date. The
            # urlset shape's sitemap <lastmod> is a crawl/regeneration
            # timestamp (verified 2026-09-18: every entry on a board shares
            # the same day), not when the req opened, so it is not read here.
            # Always neutral, same treatment as pinpoint/rippling/jazzhr above.
            return None
        elif ats == "workday":
            # Workday's CXS list response has no ISO date, only a relative
            # "postedOn" string ("Posted Today" / "Posted Yesterday" /
            # "Posted 19 Days Ago" / "Posted 30+ Days Ago"), stashed by
            # fetch_workday as _posted. Exact "N Days Ago" values are used
            # directly. "N+ Days Ago" is a FLOOR, not a value, and is resolved
            # against the CXS detail endpoint — see _resolve_workday_start_date.
            #
            # Why the floor can't just be approximated (fixed 2026-08-25): this
            # branch used to parse "30+" as 31 days, justified by a comment
            # saying that "correctly trips the 21-day staleness filter". That
            # was true when MAX_POSTING_AGE_DAYS was 21. It was raised to 40 on
            # 2026-07-27 and this approximation was never revisited, so from
            # that date every Workday req older than 30 days reported as
            # exactly 31 and sailed through the filter. Caught when Jackson
            # Healthcare's "Enterprise AI Enablement Lead" reached the
            # shortlist as 31 days old while its JD said 2026-06-02, i.e. 84
            # days. Two other options were rejected: returning None makes such
            # reqs permanently un-ageable (strictly worse), and treating the
            # floor as over-limit would drop genuinely fresh 30-40 day reqs,
            # which disproportionately costs Atlanta coverage since most
            # Atlanta employers on this watchlist are Workday-hosted.
            #
            # (Added 2026-07-19: Workday hosts the enterprise segment where
            # stale postings are common — Cengage's Sr Manager Customer
            # Support was 19 days old and only discoverable via JD fetch.)
            # A board read from the employer's own site (D72) carries a real date.
            if job_data.get("_posted_date"):
                return date.fromisoformat(job_data["_posted_date"][:10])
            raw = (job_data.get("_posted") or "").lower()
            if "today" in raw:
                return date.today()
            if "yesterday" in raw:
                return date.today() - timedelta(days=1)
            m = re.search(r"(\d+)(\+?)\s*days?\s+ago", raw)
            if m:
                days = int(m.group(1))
                if not m.group(2):
                    return date.today() - timedelta(days=days)
                resolved = _resolve_workday_start_date(job_data.get("_detail_url"))
                if resolved:
                    return resolved
                # Detail lookup unavailable (no URL, network error, or field
                # absent). Fall back to the floor itself rather than floor+1:
                # "30+" means at least 30, so 30 is the only defensible claim.
                return date.today() - timedelta(days=days)
    except (ValueError, TypeError, OSError):
        return None
    return None


# ── Ashby pay (added 2026-11-12) ────────────────────────────────────────────
# Ashby's posting API returns pay only when asked (`?includeCompensation=true`,
# which _endpoints.ashby has carried all along), in a shape extract_salary_min
# never read:
#
#   compensation = {
#     "compensationTierSummary": "$95.8K – $140K • Offers Bonus",
#     "scrapeableCompensationSalarySummary": "$95.8K - $140K",
#     "summaryComponents": [{"compensationType": "Salary", "interval": "1 YEAR",
#                            "currencyCode": "USD", "minValue": 95800,
#                            "maxValue": 140000}, ...one per pay type],
#     "compensationTiers": [{"title", "additionalInformation", "tierSummary",
#                            "components": [the same five fields plus a
#                                           free-text "summary"]}],
#   }
#
# So salary_min was null on every Ashby row (17 of the 56 matched on
# 2026-11-10), and neither the floor gate nor the pre-score's pay points ever
# fired for them.
#
# A read of all 251 Ashby boards on the watchlist on 2026-11-12 (11,704
# postings, 5,814 with pay) is what the rules below come from:
#   - "Salary" is not always base pay. Ashby has no OTE type, so companies file
#     OTE as Salary and say so only in free text: the component's own label
#     ("OTE $217K – $298K", "On-Target Earnings ..."), the tier title ("OTE"),
#     or the tier note ("75/25 split", "Target total cash compensation ...").
#     Roughly one Salary component in ten carries such a label, and the label
#     is NOT in summaryComponents or in the summary string.
#   - interval is "1 YEAR" on most but also "1 HOUR", "1 MONTH", "1 WEEK", and
#     the currency is one of 19 others on 626 postings.
#   - The numbers are typed by hand: hourly rates filed as yearly ($23 – $25),
#     a dropped "K" ($110 – $165,000), a zero minimum ($0 – $298K).
# Whatever cannot be read with confidence comes back (None, None). An unread
# salary is neutral everywhere downstream; a misread one drops the role at the
# floor gate or pays it pre-score points it did not earn.
ASHBY_PLAUSIBLE_ANNUAL_USD = (15_000, 1_000_000)   # a full-time year at the US federal minimum wage is $15,080
_ASHBY_NOT_BASE_RE = re.compile(r"\bote\b|on[- ]target|\bsplit\b|\btcc\b|\bcash\b", re.I)
_ASHBY_LABEL_NOT_BASE_RE = re.compile(r"commission|bonus", re.I)   # "Base + Commission $X – $Y"
_ASHBY_MONEY = r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([KkMm])?"
_ASHBY_RANGE_RE = re.compile(rf"{_ASHBY_MONEY}(?:\s*(?:[–—-]|to)\s*{_ASHBY_MONEY})?")


def _ashby_plausible(lo: int, hi) -> tuple:
    """(lo, hi) when both read as a yearly USD salary, else (None, None)."""
    floor, ceiling = ASHBY_PLAUSIBLE_ANNUAL_USD
    if not floor <= lo <= ceiling:
        return (None, None)
    if hi is None:
        return (lo, None)
    if not lo <= hi <= ceiling:
        return (None, None)
    return (lo, hi)


def ashby_salary_range(compensation) -> tuple:
    """(annual USD base-salary minimum, maximum) from an Ashby posting's
    `compensation` object, or (None, None).

    Structured values first: the Salary entry of `summaryComponents` (Ashby's
    own roll-up, one per posting), and when that one is not yearly USD, the
    yearly USD Salary entries of `compensationTiers` (some boards list a CAD
    roll-up over US tiers). The summary string is read only when the posting carries no
    structured Salary entry at all, so a string can never overrule an entry
    that says hourly, monthly, or another currency.

    Not read as base salary, on purpose: any interval but "1 YEAR", any currency
    but USD, the Bonus / Commission / Equity entries, a figure outside
    ASHBY_PLAUSIBLE_ANNUAL_USD, and any posting whose free text says the figure
    is on-target earnings, a base/variable split, or total cash.
    """
    nothing = (None, None)
    if not isinstance(compensation, dict):
        return nothing

    def dicts(value):
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    def salary(parts):
        return [c for c in parts if c.get("compensationType") == "Salary"]

    def yearly_usd(parts):
        return [c for c in salary(parts)
                if c.get("interval") == "1 YEAR" and c.get("currencyCode") == "USD"]

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    tiers = dicts(compensation.get("compensationTiers"))
    tier_parts = [c for t in tiers for c in dicts(t.get("components"))]
    summary_parts = dicts(compensation.get("summaryComponents"))

    notes = [compensation.get("compensationTierSummary")]
    for t in tiers:
        notes += [t.get("title"), t.get("additionalInformation"), t.get("tierSummary")]
    labels = [c.get("summary") for c in salary(tier_parts)]
    if any(isinstance(s, str) and _ASHBY_NOT_BASE_RE.search(s) for s in notes + labels):
        return nothing
    if any(isinstance(s, str) and _ASHBY_LABEL_NOT_BASE_RE.search(s) for s in labels):
        return nothing

    picked = yearly_usd(summary_parts) or yearly_usd(tier_parts)
    if picked:
        lows = [c.get("minValue") for c in picked]
        highs = [c.get("maxValue") for c in picked if number(c.get("maxValue"))]
        if not all(number(v) for v in lows):
            return nothing
        return _ashby_plausible(int(round(min(lows))),
                                int(round(max(highs))) if highs else None)
    if salary(summary_parts) or salary(tier_parts):
        return nothing  # pay is stated, and not as a yearly USD salary

    # No structured entry: the first "•" segment of the tier summary is the
    # salary ("$95.8K – $140K • Offers Bonus"). fullmatch, so "CA$120K – CA$150K",
    # "$32 – $39 per hour" and "$40K – $60K Commission" all fail to read.
    text = compensation.get("compensationTierSummary")
    if isinstance(text, str) and text.strip():
        text = text.split("•")[0]
    else:
        text = compensation.get("scrapeableCompensationSalarySummary")
    m = _ASHBY_RANGE_RE.fullmatch(text.strip()) if isinstance(text, str) else None
    if not m:
        return nothing

    def amount(digits, suffix):
        scale = {"k": 1_000, "m": 1_000_000}.get((suffix or "").lower(), 1)
        return int(round(float(digits.replace(",", "")) * scale))

    lo = amount(m.group(1), m.group(2))
    return _ashby_plausible(lo, amount(m.group(3), m.group(4)) if m.group(3) else lo)


def extract_salary_min(compensation) -> int | None:
    """Try to extract minimum salary from various ATS compensation formats."""
    if not compensation:
        return None
    if isinstance(compensation, dict):
        # Flat keys (fetch_pinpoint writes {"min": ...}). Not Ashby's shape.
        for key in ("min", "minimum", "minValue", "floor"):
            if key in compensation:
                try:
                    return int(compensation[key])
                except (ValueError, TypeError):
                    pass
        # Try nested
        for key in ("salary", "compensation", "range"):
            if key in compensation and isinstance(compensation[key], dict):
                return extract_salary_min(compensation[key])
        # Ashby (2026-11-12). Reached only by a dict the two loops above could
        # not read, which used to fall through to None, so every input they
        # handle returns what it always did.
        return ashby_salary_range(compensation)[0]
    if isinstance(compensation, str):
        # Try to extract number from string like "$120,000" or "120000"
        nums = re.findall(r'[\$]?\s*([\d,]+)', compensation)
        if nums:
            try:
                return int(nums[0].replace(',', ''))
            except ValueError:
                pass
    return None


def extract_salary_max(compensation) -> int | None:
    """Top of the posted range, from the dict shapes extract_salary_min reads a
    minimum from: flat keys (fetch_pinpoint writes {"min": ..., "max": ...}),
    one nested level, and Ashby's object. Added 2026-11-12 for the floor gate.

    None when only a minimum is posted. None for a plain string too: the string
    branch of extract_salary_min takes the first number it finds, and a second
    number in free text ("$32 - $39 per hour", "$120K plus $20K bonus") is not
    a maximum anyone can vouch for. A role read that way is judged on its
    minimum, as it always was.
    """
    if not compensation or not isinstance(compensation, dict):
        return None
    for key in ("max", "maximum", "maxValue", "ceiling"):
        if key in compensation:
            try:
                return int(compensation[key])
            except (ValueError, TypeError):
                pass
    for key in ("salary", "compensation", "range"):
        if key in compensation and isinstance(compensation[key], dict):
            return extract_salary_max(compensation[key])
    return ashby_salary_range(compensation)[1]


def salary_floor_basis(salary_min, salary_max=None):
    """The one figure the pay floor is compared with, or None when no pay was read.

    The MIDPOINT of the posted range when both ends are known, the minimum when
    only a minimum is. His call, 2026-11-12: the JD screen already judges pay on
    the midpoint (jd_screen_table.py), and a floor on the minimum dropped 46
    gate-passing Ashby roles of which 29 had a midpoint at or over $100K
    ($95.8K to $140K, $90K to $120K). A maximum under its own minimum is a
    typo, not a range, and is ignored.
    """
    if not salary_min:
        return None
    if salary_max and salary_max >= salary_min:
        return (salary_min + salary_max) / 2
    return salary_min


def under_salary_floor(salary_min, salary_max=None, floor=None) -> bool:
    """True when the posted pay puts the role under the floor (MIN_SALARY unless
    `floor` is given). Unread pay is never under it: no figure, no drop."""
    basis = salary_floor_basis(salary_min, salary_max)
    if basis is None:
        return False
    return basis < (MIN_SALARY if floor is None else floor)


def _apply_workplace_type(full: str, workplace_type) -> str:
    """Prefix a location string with its workplace type when the ATS states one.

    Ashby uses "Remote"/"Hybrid"/"OnSite"; Lever uses lowercase
    "remote"/"hybrid"/"on-site". Both are normalised here.

    A missing or unrecognised value returns the location unchanged, so an ATS
    that doesn't set the field degrades to the old behaviour rather than
    guessing. "OnSite" is deliberately NOT prefixed: the bare city is already
    what the location bucketing expects, and prefixing it would only add noise.
    """
    wt = (workplace_type or "").strip().lower()
    full = (full or "").strip()
    if wt in ("remote", "hybrid"):
        label = wt.capitalize()
        # Don't double up when the location already says it ("Remote - Nationwide").
        if label.lower() not in full.lower():
            full = f"{label} {full}".strip()
    return full or "Unknown"


def parse_location(job_data: dict, ats: str) -> str:
    """Extract location string from ATS job data."""
    if ats in ("greenhouse", "greenhouse_eu"):
        loc = job_data.get("location", {})
        if isinstance(loc, dict):
            return loc.get("name", "Unknown")
        return str(loc) if loc else "Unknown"
    elif ats == "ashby":
        # Ashby exposes TWO remote-ish fields and only one of them is usable.
        #
        # `isRemote` is very nearly a constant: on 2026-08-28 it was true on
        # 78/80 Baseten postings (including the two marked OnSite) and on 32/32
        # at 7AI. Treating it as "this role is remote" would hand +16 location
        # points to on-site roles across whole boards.
        #
        # `workplaceType` ("Remote" / "Hybrid" / "OnSite") is the real signal,
        # and it IS set meaningfully when a company bothers: Maven AGI's board
        # splits 8 Remote / 8 Hybrid / 1 OnSite, and its Remote roles carry
        # explicit "Remote - EST/CST/MST/PST" secondary locations.
        #
        # Fold it into the location STRING rather than adding a new field, so
        # the location bucketing further down (which matches on the words
        # "remote"/"hybrid") picks it up without a second code path. Same
        # convention the workable / smartrecruiters / comeet branches use.
        #
        # Why this matters: without it an Ashby posting labeled "San Francisco"
        # that is actually Remote is indistinguishable from an on-site one, and
        # the 2026-08-02 location rule is worth 16-20 points. Added 2026-08-28
        # after three hybrid-in-a-non-Atlanta-city roles were scored as remote
        # US and reached full tailoring (Baseten, 7AI, Benchling).
        loc = job_data.get("location", "")
        full = ", ".join(loc) if isinstance(loc, list) else (str(loc) if loc else "")
        full = _apply_workplace_type(full, job_data.get("workplaceType"))
        # addressCountry is a NAME here ("United States"), not a code.
        addr = ((job_data.get("address") or {}).get("postalAddress") or {})
        return countries.stamp(full, addr.get("addressCountry"))
    elif ats == "lever":
        cats = job_data.get("categories", {})
        full = cats.get("location", "") if isinstance(cats, dict) else ""
        # Lever's workplaceType is lowercase ("remote"/"hybrid"/"on-site").
        full = _apply_workplace_type(full, job_data.get("workplaceType"))
        return countries.stamp(full, job_data.get("country"))
    elif ats == "workday":
        loc = job_data.get("_workday_location")
        if loc and loc != "Unknown":
            return loc
        # "N Locations" or blank in the list view. parse_location runs only
        # after the title gate, so this detail read is bounded to candidates.
        # `_posting_info` lets a test hand in a trimmed detail payload.
        info = job_data.get("_posting_info")
        if info is None:
            info = _workday_posting_info(job_data.get("_detail_url"))
        return _workday_location_from_info(info, job_data.get("id", ""))
    elif ats == "workable":
        parts = [job_data.get("city"), job_data.get("state"), job_data.get("country")]
        full = ", ".join(p for p in parts if p)
        if job_data.get("telecommuting"):
            full = f"Remote {full}".strip()
        # Workable already spells the country out, so the stamp usually collapses
        # to a bare "(non-US)" -- what it adds is that the gate stops depending on
        # NON_US_MARKERS carrying that particular country ("Iceland" is not in it).
        full = countries.stamp(full, job_data.get("country"))
        return full or "Unknown"
    elif ats == "smartrecruiters":
        loc = job_data.get("location", {}) or {}
        # The city-only fallback used to append `country.upper()` as a bare ISO
        # code, which is the ambiguity this module exists to avoid: "Toronto, CA"
        # reads as California. It spells the country out now instead, keeping the
        # old behaviour of naming the country in that path -- the fallback only
        # runs when fullLocation is absent, and fullLocation carries it already.
        full = loc.get("fullLocation") or ", ".join(
            p for p in [loc.get("city"), countries.display(loc.get("country"))] if p)
        if loc.get("remote"):
            full = f"Remote {full}".strip()
        full = countries.stamp(full, loc.get("country"))
        return full or "Unknown"
    elif ats == "pinpoint":
        # Pinpoint's location object is inconsistent: sometimes city+province
        # are populated (Wilmington/Virginia), sometimes only a coarse `name`
        # is (bare "USA", or a city standing in for name like "Belfast").
        # Build from city+province when present, fall back to name.
        loc = job_data.get("location") or {}
        parts = [p.strip() for p in [loc.get("city"), loc.get("province")] if p and p.strip()]
        base = ", ".join(parts) if parts else (loc.get("name") or "Unknown")
        wtype = job_data.get("workplace_type_text") or ""
        if wtype and base != "Unknown" and wtype.lower() not in base.lower():
            base = f"{base} ({wtype})"
        return base or "Unknown"
    elif ats == "paylocity":
        # LocationName only. IsRemote is NOT consulted: it disagrees with
        # LocationName in both directions on a real board (33 city-named jobs
        # flagged remote because they are home-based field-sales territories,
        # 13 "Remote, US" jobs flagged not-remote). See fetch_paylocity.
        #
        # JobLocation.Country ("USA") is the one location field on this ATS that
        # is not self-contradictory, and it is read only to stamp a non-US
        # posting -- every Paylocity tenant polled so far is US-only, so this
        # fires on nothing today and exists so it cannot silently stop firing.
        loc = job_data.get("JobLocation") or {}
        return countries.stamp(job_data.get("LocationName") or "",
                               loc.get("Country")) or "Unknown"
    elif ats == "adp":
        # Precomputed by ats_adp.normalize() from requisitionLocations, since
        # that same assembly is needed by harvest_ats.probe_adp too. See
        # ats_adp.location_string() for the shortName-vs-address fallback and
        # why country is not stamped (no non-US posting observed live yet).
        return job_data.get("_adp_location") or "Unknown"
    elif ats == "rippling":
        locs = job_data.get("locations") or []
        names = [l.get("name") for l in locs if l.get("name")]
        return ", ".join(names) if names else "Unknown"
    elif ats == "jazzhr":
        # Already a flat display string off the board page ("Remote",
        # "Atlanta, GA"), normalized in fetch_jazzhr. JazzHR has no separate
        # remote flag to second-guess it with, which given the Ashby /
        # Paylocity / Comeet history with those flags is no loss.
        return job_data.get("location") or "Unknown"
    elif ats == "icims":
        # Already a flat display string off the listing page ("US-FL-MacDill
        # AFB", "US-TX-Remote"), normalized in ats_icims.parse_icims_page. No
        # separate country/remote field is exposed on the listing to
        # second-guess it with -- see fetch_icims's docstring.
        return job_data.get("location") or "Unknown"
    elif ats == "comeet":
        # Comeet location: {"name": "Austin, TX", "city": ..., "state": ...,
        # "is_remote": bool}. Build city+state, fall back to name.
        #
        # `is_remote` is DELIBERATELY IGNORED (2026-08-31). It is a constant,
        # exactly like Ashby's `isRemote` (fixed 2026-08-28) and Paylocity's
        # `IsRemote` (see fetch_paylocity): it was true on 19/19 Stampli
        # postings, and 17 of those 19 describe in-office days in the body
        # ("...office (Tuesday, Wednesday, and Thursday)", "Hybrid", "days a
        # week"). Prefixing "Remote" handed +16 to hybrid Bay Area roles and
        # produced the string "Remote Mountain View, CA" for an
        # Implementation Consultant that is 3 days/week in Mountain View at
        # $80-95K base. That role took the TOP pre-score of the 2026-08-31
        # run (74) on the strength of this field alone.
        #
        # Comeet exposes no trustworthy remote flag, so a genuinely remote
        # Comeet posting will now read as its city and score 0 on location.
        # That is the correct trade: a false negative costs one missed role,
        # a false positive costs a tailored application to a role requiring
        # relocation. Revisit only if a Comeet board is found where the field
        # actually varies.
        #
        # `country` IS read (2026-09-11), and is the reason this branch no longer
        # needs "montreal" in NON_US_MARKERS: it is a real ISO code per posting
        # ("CA", "IL", "JP" on live Dot Compliance / Stampli / Upwind boards) and
        # city+state alone produced "Montreal, Remote", which names no country at
        # all. Non-US only -- Upwind returns country "" on four live US postings,
        # so absence cannot be read as "not US". See countries.py.
        loc = job_data.get("location") or {}
        parts = [p.strip() for p in [loc.get("city"), loc.get("state")] if p and p.strip()]
        full = ", ".join(parts) if parts else (loc.get("name") or "")
        return countries.stamp(full, loc.get("country")) or "Unknown"
    elif ats == "gem":
        # Delegated to ats_gem: see its location_string() docstring for why
        # only a non-remote location's isoCountry is trusted for the stamp.
        return ats_gem.location_string(job_data)
    elif ats == "successfactors":
        # Pre-resolved by ats_successfactors.fetch_successfactors: the "rss"
        # feed shape gives a real <g:location> per posting; the "urlset" shape
        # resolves it from the detail page's og:title. Neither exposes a
        # country field to stamp, unlike Comeet/SmartRecruiters/Ashby -- see
        # the module docstring's Known Limitations.
        return job_data.get("_sf_location") or "Unknown"
    return "Unknown"


def build_apply_url(job_data: dict, ats: str, slug: str) -> str:
    """Build the apply URL for a job."""
    if ats in ("greenhouse", "greenhouse_eu"):
        jid = job_data.get("id", "")
        return f"https://job-boards.greenhouse.io/{slug}/jobs/{jid}"
    elif ats == "ashby":
        jid = job_data.get("id", "")
        return f"https://jobs.ashbyhq.com/{slug}/{jid}"
    elif ats == "lever":
        return job_data.get("hostedUrl", job_data.get("applyUrl", ""))
    elif ats == "workday":
        return job_data.get("_apply_url", "")
    elif ats == "workable":
        return (job_data.get("shortlink") or job_data.get("url")
                or job_data.get("application_url", ""))
    elif ats == "smartrecruiters":
        jid = job_data.get("id", "")
        return f"https://jobs.smartrecruiters.com/{slug}/{jid}"
    elif ats in ("pinpoint", "rippling", "jazzhr", "icims"):
        return job_data.get("url", "")
    elif ats == "paylocity":
        # Precomputed in fetch_paylocity, which knows the tenant host; the
        # job objects themselves carry only a numeric JobId.
        return job_data.get("_paylocity_url", "")
    elif ats == "adp":
        # Precomputed by ats_adp.normalize() (reuses the same generic
        # "_apply_url" key Workday's branch above reads). Built from the
        # requisition's ExternalJobID, NOT its itemID -- see
        # ats_adp.apply_url()'s docstring for the live verification.
        return job_data.get("_apply_url", "")
    elif ats == "comeet":
        return (job_data.get("url_comeet_hosted_page")
                or job_data.get("url_active_page")
                or job_data.get("position_url", ""))
    elif ats == "gem":
        return ats_gem.apply_url(slug, job_data.get("extId", ""))
    elif ats == "successfactors":
        return job_data.get("_apply_url", "")
    return ""


def fetch_greenhouse(slug: str, eu: bool = False) -> list[dict]:
    """Fetch jobs from Greenhouse API."""
    endpoint = ATS_ENDPOINTS["greenhouse_eu" if eu else "greenhouse"]
    url = endpoint.format(slug=slug)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        return data.get("jobs", [])
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_ashby(slug: str) -> list[dict]:
    """Fetch jobs from Ashby API."""
    url = ATS_ENDPOINTS["ashby"].format(slug=slug)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT, stream=True)
        # Guard against huge responses (OpenAI)
        content_length = resp.headers.get("content-length")
        if content_length and int(content_length) > 5_000_000:
            return [{"_error": f"Response too large: {content_length} bytes"}]
        resp.raise_for_status()
        data = resp.json()
        return data.get("jobs", [])
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_workable(slug: str) -> list[dict]:
    """Fetch jobs from Workable's public job-board widget API.

    Added 2026-07-27. Workable had been documented as unsupported since the
    poller was written, which silently made every Workable-hosted company
    permanently invisible — a whole-ATS blind spot rather than a policy choice.
    The public widget endpoint needs no auth and returns everything the poller
    needs: title, city/state/country, published_on (real ISO date, so the
    freshness filter works properly rather than being neutral), telecommuting
    (remote flag), description (for the industry exclusion), and url.
    `?details=true` is required for the description field.
    """
    url = ATS_ENDPOINTS["workable"].format(slug=slug)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        return data.get("jobs", [])
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_lever(slug: str) -> list[dict]:
    """Fetch jobs from Lever API."""
    url = ATS_ENDPOINTS["lever"].format(slug=slug)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return data
        return []
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_smartrecruiters(slug: str) -> list[dict]:
    """Fetch jobs from the SmartRecruiters public postings API.

    Returns the `content` array, normalizing each posting's title into a "title"
    key (SmartRecruiters uses "name") so the shared title-extraction path in
    poll_all works unchanged. Paginates (limit=100/page) up to SMARTRECRUITERS_MAX_POSTINGS
    total, since large boards (ServiceNow: 400+) silently hid postings past the first
    page under the old single-page fetch — confirmed 2026-08-06 when a live, Atlanta-based
    "Manager, Customer Success Management" posting never appeared in poller output because
    it sorted past position 100.
    """
    base_url = ATS_ENDPOINTS["smartrecruiters"].format(slug=slug)
    postings: list[dict] = []
    offset = 0
    try:
        while offset < SMARTRECRUITERS_MAX_POSTINGS:
            resp = requests.get(
                base_url,
                params={"offset": offset},
                timeout=REQUEST_TIMEOUT,
                headers={"Accept": "application/json"},
            )
            resp.raise_for_status()
            data = resp.json()
            page = data.get("content", []) or []
            postings.extend(page)
            total_found = data.get("totalFound", len(postings))
            offset += len(page)
            if not page or offset >= total_found:
                break
        for p in postings:
            p["title"] = p.get("name", "")
        return postings
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


class _WorkdayPacer:
    """Spaces Workday requests: each starts at least WORKDAY_PACE seconds (jittered by
    WORKDAY_PACE_JITTER either way) after the one before it, list pages and detail reads
    alike. `sleep`, `clock`, and `rand` are for tests; by default they're looked up on the
    time and random modules at call time."""

    def __init__(self, sleep=None, clock=None, rand=None):
        self._sleep, self._clock, self._rand = sleep, clock, rand
        self.reset()

    def reset(self):
        self.last = None
        self.requests = 0

    def wait(self):
        clock = self._clock or time.monotonic
        if self.last is not None:
            jitter = (self._rand or random.uniform)(-WORKDAY_PACE_JITTER, WORKDAY_PACE_JITTER)
            delay = self.last + WORKDAY_PACE * (1 + jitter) - clock()
            if delay > 0:
                (self._sleep or time.sleep)(delay)
        self.last = clock()
        self.requests += 1


_WD_PACER = _WorkdayPacer()


def _workday_key(company: dict) -> str:
    """A board's key in jobs/workday_reads.json: its CXS address, not its display name."""
    return f"{company.get('wd_host')}/{company.get('wd_tenant')}/{company.get('wd_site')}"


def load_workday_reads(path: str | None = None) -> dict:
    """jobs/workday_reads.json as a dict ({} when missing or unreadable; never raises)."""
    try:
        with open(path or WORKDAY_READS_PATH) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_workday_reads(reads: dict, path: str | None = None) -> None:
    """Write the walk's read dates in one step (temp file, then rename)."""
    path = path or WORKDAY_READS_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(reads, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def _workday_walk_order(boards: list, reads: dict) -> list:
    """Boards never read first, then the oldest last read; ties by watchlist priority,
    then watchlist order."""
    def key(item):
        i, c = item
        last = (reads.get(_workday_key(c)) or {}).get("last_read") or ""
        return (last, _PRIORITY_RANK.get(c.get("priority", "medium"), 1), i)
    return [c for _, c in sorted(enumerate(boards), key=key)]


def _poll_order(companies: list, state: dict, reads: dict | None = None,
                sleep=None, clock=None):
    """poll_all's company order, yielding (company, in_walk).

    Every watchlist entry except the Workday boards, in watchlist order; then the Workday
    walk (D71), longest-unread first. The loop tells the walk how each board went by
    setting state["result"] to "read", "throttled", or "error" before asking for the next.
    A throttled board is yielded again after the next wait in WORKDAY_BLOCK_WAITS; one 429
    more than the ladder holds ends the walk, and so does WORKDAY_WALK_BUDGET (no board, and
    no wait, starts past it). On a stop, state["stopped"] says why, state["blocked"] is the
    board the last 429 came from, and state["not_reached"] lists the boards never yielded.
    Lane-marked Workday entries stay in the main pass, where poll_all skips them, and so do
    entries with a `wd_mirror`, which are read from the employer's own site (D72)."""
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    walk = []
    for c in companies:
        if c.get("ats") == "workday" and not c.get("lane") and not c.get("wd_mirror"):
            walk.append(c)
            continue
        yield c, False
    state["walk_total"] = len(walk)
    if not walk:
        return
    walk = _workday_walk_order(walk, reads or {})
    start = state["walk_start"] = clock()
    blocks, i = 0, 0
    while i < len(walk):
        if clock() - start >= WORKDAY_WALK_BUDGET:
            state["stopped"] = f"the {WORKDAY_WALK_BUDGET} s budget ran out"
            state["not_reached"] = walk[i:]
            return
        c = walk[i]
        state["result"] = None
        yield c, True
        if state.get("result") != "throttled":
            blocks = 0 if state.get("result") == "read" else blocks
            i += 1
            continue
        blocks += 1
        if blocks > len(WORKDAY_BLOCK_WAITS):
            state["stopped"] = f"{blocks} 429s in a row"
            state["blocked"], state["not_reached"] = c, walk[i + 1:]
            return
        wait = WORKDAY_BLOCK_WAITS[blocks - 1]
        if clock() - start + wait >= WORKDAY_WALK_BUDGET:
            state["stopped"] = f"a {wait} s wait would pass the {WORKDAY_WALK_BUDGET} s budget"
            state["blocked"], state["not_reached"] = c, walk[i + 1:]
            return
        print(f"Workday: 429 on {c.get('name')} ({blocks} in a row); waiting {wait} s, "
              f"then the same board again", flush=True)
        sleep(wait)


def _workday_429_note(resp) -> str:
    """How a Workday 429 describes itself: Cloudflare's challenge, or its Retry-After."""
    headers = getattr(resp, "headers", None) or {}
    mitigated = headers.get("Cf-Mitigated") or headers.get("cf-mitigated")
    if mitigated:
        return f"Cloudflare {mitigated}"
    return f"Retry-After: {headers.get('Retry-After', 'none')}"


def fetch_workday(company: dict, resume: dict | None = None) -> list[dict]:
    """Fetch jobs from a Workday CXS board.

    Workday differs from the GET-based ATSs: the public careers page is
    JS-rendered, but its frontend calls an internal JSON API at
        POST https://{host}/wday/cxs/{tenant}/{site}/jobs
    which returns structured postings. The host (including the wdN datacenter),
    tenant, and site are NOT guessable, so they live on the watchlist entry as
    wd_host / wd_tenant / wd_site (verified once via /tmp/verify_workday.py).
    Paginates 20/page up to WORKDAY_MAX_POSTINGS, each request spaced by _WD_PACER. A 429
    returns at once with a `_resume` the walk passes back to carry on from that page (D71).

    Salary is NOT in the list response (it lives on each job's detail page), so
    it stays unset here and is treated as neutral in scoring; Claude fetches the
    exact salary from the JD at tailoring time. The posting date IS available as
    a relative string ("Posted 19 Days Ago"), stashed as _posted and parsed by
    extract_posted_date into an approximate date for the freshness filter.

    Returns dicts carrying the fields poll_all expects, with the apply URL and
    location pre-stashed under _apply_url / _workday_location so the existing
    build_apply_url / parse_location helpers can read them.
    """
    host = company.get("wd_host")
    tenant = company.get("wd_tenant")
    site = company.get("wd_site")
    if not (host and tenant and site):
        return [{"_error": "Workday entry missing wd_host/wd_tenant/wd_site"}]

    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (resume-pipeline)",
    }
    PAGE = 20
    # `resume` is the `_resume` of an earlier call's 429, so a retried board carries on
    # from the page that was refused instead of reading its first pages again (D71).
    resume = resume or {}
    out = list(resume.get("out") or [])
    offset = resume.get("offset") or 0
    # Workday reports the board's real `total` only on the offset=0 response;
    # later pages answer total=0. Re-reading it every page ended this loop after
    # page two, so every board read as 40 postings whatever its size (verified
    # 2026-09-11: JLL 40 of 2000, Stord 40 of 98). Read it once.
    total = resume.get("total")
    try:
        while offset < WORKDAY_MAX_POSTINGS:
            body = {"appliedFacets": {}, "limit": PAGE, "offset": offset, "searchText": ""}
            _WD_PACER.wait()
            resp = requests.post(url, json=body, headers=headers, timeout=REQUEST_TIMEOUT)
            if getattr(resp, "status_code", 200) == 429:
                # No wait here: the walk in _poll_order owns the waiting (D71), and it
                # hands `_resume` back so the retry starts at this page.
                return [{"_error": f"HTTP 429 at offset {offset} ({_workday_429_note(resp)})",
                         "_throttled": True,
                         "_resume": {"offset": offset, "out": out, "total": total}}]
            resp.raise_for_status()
            data = resp.json()
            postings = data.get("jobPostings", [])
            if not postings:
                break
            for p in postings:
                ext = p.get("externalPath", "")
                loc = p.get("locationsText", "") or ""
                # Workday shows "N Locations" for multi-site roles instead of a
                # city, so the list view can't tell US from intl. Stashed as
                # Unknown; parse_location resolves it from the detail payload
                # (_workday_location_from_info) once the title gate has passed.
                if re.match(r'^\s*\d+\s+locations?\s*$', loc, re.I):
                    loc = "Unknown"
                out.append({
                    "title": p.get("title", ""),
                    "_apply_url": f"https://{host}/en-US/{site}{ext}",
                    # CXS detail endpoint for this posting. Used only when
                    # _posted is a "N+ Days Ago" floor, to read the real
                    # startDate — see _resolve_workday_start_date.
                    "_detail_url": f"https://{host}/wday/cxs/{tenant}/{site}{ext}",
                    "_workday_location": loc,
                    "_posted": p.get("postedOn", ""),
                    "id": ext,
                })
            if total is None:
                total = data.get("total") or 0
            offset += PAGE
            # A short page is the last page, whatever `total` says.
            if len(postings) < PAGE or (total and offset >= total):
                break
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]
    if resume:
        # A posting added or closed during the wait shifts the pages, so the retry can
        # see a posting the first pages already had. Keep the first copy.
        seen_ids, deduped = set(), []
        for job in out:
            if job["id"] not in seen_ids:
                seen_ids.add(job["id"])
                deduped.append(job)
        out = deduped
    return out


def fetch_comeet(company: dict) -> list[dict]:
    """Fetch jobs from a Comeet ATS board's public careers API.

    Added 2026-08-18 after Stampli — sitting in the unpollable backlog since
    2026-08-04 as "no ATS host identified" — turned out to run on Comeet with a
    fully public JSON API whose credentials (company uid + widget token) are
    embedded in the careers page source. Third instance of the same class of
    miss (Napier AI/Pinpoint and Nerdio/Rippling, both fixed 2026-08-12): an
    unsupported ATS being indistinguishable from no ATS at all.

    Comeet has no slug-style identifier: the API needs a per-company `uid`
    (e.g. "F6.007") and public `token`, both scraped once from the company's
    careers page at enrollment time and stored on the watchlist entry as
    `comeet_uid` / `comeet_token` (validate_config.py enforces both, same
    pattern as workday's wd_* fields). Takes the company dict like
    fetch_workday for the same reason.

    Normalizations for the generic poll loop: `name` -> `title` (same as
    Rippling/SmartRecruiters); the `details` sections (Description /
    Requirements HTML) are flattened into `description` so the industry
    exclusion works; internal-only postings (`is_internal`) are dropped.
    No salary field is exposed, so comp is always neutral.
    """
    uid = company.get("comeet_uid")
    token = company.get("comeet_token")
    if not uid or not token:
        return [{"_error": "Comeet entry missing comeet_uid/comeet_token"}]
    url = ATS_ENDPOINTS["comeet"].format(comeet_uid=uid, comeet_token=token)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        jobs = resp.json()
        if not isinstance(jobs, list):
            return [{"_error": f"Comeet: unexpected response shape {type(jobs).__name__}"}]
        out = []
        for j in jobs:
            if j.get("is_internal"):
                continue
            j["title"] = j.get("name", "")
            j["description"] = " ".join(
                str(d.get("value", "")) for d in (j.get("details") or [])
                if isinstance(d, dict))
            out.append(j)
        return out
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_jazzhr(slug: str) -> list[dict]:
    """Fetch jobs from a JazzHR board ({slug}.applytojob.com/apply/).

    Added 2026-09-03, resolving RethinkFirst. That company had been rejected as
    unpollable twice (2026-08-31, and again on a deliberate one-name re-probe with
    a 300s budget) while running a perfectly ordinary board with 21 live jobs on
    it, two of them fit-space. Same failure as Paylocity (2026-08-28) and Pinpoint
    (2026-08-12): an ATS-COVERAGE gap reported as a slug gap, because a probe set
    that does not know an ATS exists cannot distinguish "no board" from "a board we
    never asked about."

    Scraped, not an API. JazzHR's public JSON (api.resumatorapi.com) needs a
    per-employer key, but the board page is plain server-rendered HTML: one
    `<li class="list-group-item">` per posting, carrying the title link, a
    location after `fa-map-marker`, and a department after `fa-sitemap`. No
    salary and no posting date are exposed anywhere on it, so both stay absent
    and the generic "no data -> don't filter" path applies to each.

    HOW TO TELL A REAL BOARD FROM A DEAD SLUG, which matters because JazzHR
    answers 200 for both: a slug with no board serves a fixed "JazzHR - Inactive
    Career Page" (byte-identical across slugs -- 79,777b for microsoft, amazon,
    oracle, cisco, capitalone and eight others on 2026-09-03) rather than
    redirecting or 404ing. Matching on the title is what keeps a name-variant
    sweep from enrolling Amazon on JazzHR; matching on the byte count would work
    today and rot the first time JazzHR edits that page.
    """
    url = ATS_ENDPOINTS["jazzhr"].format(slug=slug)
    try:
        resp = requests.get(url, headers={"User-Agent": JAZZHR_UA}, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        if not jazzhr_board_live(resp):
            return [{"_error": f"JazzHR: no board at slug '{slug}' "
                               f"(resolved to {resp.url})"}]
        jobs = []
        for block in JAZZHR_ITEM_RE.split(resp.text)[1:]:
            m = JAZZHR_LINK_RE.search(block)
            if not m:
                continue
            loc = JAZZHR_LOC_RE.search(block)
            dept = JAZZHR_DEPT_RE.search(block)
            jobs.append({
                "title": _jazzhr_text(m.group(2)),
                "location": _jazzhr_text(loc.group(1)) if loc else "Unknown",
                "department": _jazzhr_text(dept.group(1)) if dept else "",
                "url": m.group(1),
            })
        return jobs
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_icims(slug: str) -> list[dict]:
    """Fetch jobs from an iCIMS board (careers-{slug}.icims.com), paginated.

    Added 2026-09-18, closing the GitHub/RealPage/Avalara/Peraton gap from the
    2026-09-11 provider sweep. Scraped, not an API: the classic listing page
    is server-rendered HTML, one `<li class="iCIMS_JobCardItem">` per posting.
    Parsing lives in ats_icims.py (parse_icims_page et al.) so this fetcher and
    harvest_ats.py's icims probe branch read the exact same markup -- see that
    module's docstring for the live evidence behind every decision below.

    NO-BOARD DETECTION is a clean HTTP 404 on a bad tenant (verified against
    six bogus tenants live), unlike JazzHR's same-status "Inactive Career
    Page" trick, so this fetcher does not need a body-content check the way
    fetch_jazzhr does.

    ONE SHAPE THAT IS NOT "NO BOARD": a real tenant (confirmed live: GitHub's
    careers-githubinc.icims.com, which is exactly the `base + "inc"` slug
    slug_variants() already generates) can answer 200 with a page that is
    nothing but a client-side redirect to a custom-skinned front end this
    parser cannot read. ats_icims.looks_like_redirect_skin() catches that
    shape and this fetcher reports it as an _error (an ATS-COVERAGE gap, not
    an empty board) rather than silently returning [] -- which would read as
    "board resolved, zero jobs" and, via _confirm_empty on the harvest side,
    could get written up as a confirmed empty board when the true state is
    "cannot be read this way at all".

    PAGINATION is capped at ats_icims.ICIMS_MAX_POSTINGS (1000, shared with the
    probe). Page 0 failing decides no-board; a later page failing or falling
    short just ends the walk with what was already read (ats_contract.md
    section 3), matching every other paginated adapter here.
    """
    template = ATS_ENDPOINTS.get("icims")
    jobs: list[dict] = []
    page = 0
    total_pages = None
    try:
        while len(jobs) < ats_icims.ICIMS_MAX_POSTINGS:
            url = ats_icims.icims_search_url(slug, page, template)
            resp = requests.get(url, timeout=REQUEST_TIMEOUT,
                                headers={"User-Agent": "Mozilla/5.0 (resume-pipeline)"})
            if resp.status_code == 404:
                if page == 0:
                    return [{"_error": f"iCIMS: no board at tenant '{slug}' "
                                       f"(careers-{slug}.icims.com/jobs/search -> 404)"}]
                break
            resp.raise_for_status()
            if page == 0 and not jobs and ats_icims.looks_like_redirect_skin(resp.text):
                return [{"_error": f"iCIMS: tenant '{slug}' resolves but serves a "
                                   f"custom-skinned front end (client redirect off the "
                                   f"classic search page), which this scraper cannot "
                                   f"read -- not a board-does-not-exist case"}]
            page_jobs = ats_icims.parse_icims_page(resp.text)
            if page == 0:
                total_pages = ats_icims.icims_page_count(resp.text)
            if not page_jobs:
                break
            for j in page_jobs:
                j["url"] = ats_icims.icims_job_url(slug, j["url"])
            jobs.extend(page_jobs)
            page += 1
            if total_pages is not None and page >= total_pages:
                break
            if len(page_jobs) < ats_icims.ICIMS_PAGE_SIZE:
                break
        return jobs[:ats_icims.ICIMS_MAX_POSTINGS]
    except Exception as e:
        if jobs:
            # A later-page failure is a truncated read of a real board; keep
            # what was already read rather than discarding it (section 3).
            return jobs
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_pinpoint(slug: str) -> list[dict]:
    """Fetch jobs from a Pinpoint ATS board's public postings.json endpoint.

    Added 2026-08-12 after Napier AI was user-surfaced (LinkedIn alert) and
    turned out to have a clean, unauthenticated JSON API the whole time — the
    prior "unsupported ATS" verdict was a discovery gap, not a real technical
    one. No pagination wrapper observed (single `data` array holds every
    posting); if a very large Pinpoint board turns up pagination later, this
    will need revisiting, but it's untested as of this writing. Normalizes
    `compensation` into the {"min": ...} shape extract_salary_min already
    understands, so the generic salary path in poll_all works unchanged.

    The top of the range rides along as "max" when the posting has one
    (2026-11-12), so the floor gate can check the midpoint here as it does for
    Ashby. `compensation_maximum` is Pinpoint's sibling of `compensation_minimum`;
    the name was not re-read from a live board when this line was added, and a
    posting without the key is judged on its minimum, as before.
    """
    url = ATS_ENDPOINTS["pinpoint"].format(slug=slug)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        jobs = data.get("data", [])
        for j in jobs:
            if j.get("compensation_visible") and j.get("compensation_minimum"):
                j["compensation"] = {"min": j["compensation_minimum"]}
                if j.get("compensation_maximum"):
                    j["compensation"]["max"] = j["compensation_maximum"]
        return jobs
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_paylocity(company: dict) -> list[dict]:
    """Fetch jobs from a Paylocity Recruiting board.

    Added 2026-08-28. Paylocity SELLS HR and recruiting software and hosts its
    own jobs on its own product, which is why harvest_ats.py rejected it as
    unpollable twice (2026-08-10, and again in the 2026-08-28 sweep that probed
    six ATSes plus Workday tenants). That was an ATS-COVERAGE gap, not a slug
    or scoring gap. Prompted by a user-surfaced LinkedIn alert for "Manager
    Technical Operations (Implementation and Support)", a tier1 title, fully
    remote US, that the poller structurally could not see.

    MULTI-TENANT, so this is worth far more than one company: Paylocity's
    customers host here too. Two host forms, both verified live:
      - `recruiting.paylocity.com`           shared host, customers
      - `<id>recruiting.paylocity.com`       tenant-prefixed (Paylocity = 2000)
    The identifier is a GUID, NOT a name slug, so `slug` holds the GUID and an
    optional `paylocity_host` overrides the default shared host. Verified across
    five distinct tenants (229/24/17/3/94 jobs), all identical schema; a bogus
    GUID returns a page with no Jobs array and is rejected rather than 200-ing
    into an empty board.

    There is no JSON API. The listing page server-renders the complete job array
    into the HTML as `"Jobs":[...]`, which is why a plain requests GET works and
    no browser is needed. Extracted by bracket-balancing from that anchor rather
    than by regex, because Description strings contain braces and quotes.

    IsRemote IS DELIBERATELY IGNORED. It disagrees with LocationName in BOTH
    directions on Paylocity's own board: 33 jobs are IsRemote=true while named
    for a city (field-sales territory roles that are home-based, not
    location-flexible) and 13 read "Remote, US" while IsRemote=false. Same shape
    as Ashby's isRemote, corrected the same day in parse_location. LocationName
    is the field that means what it says.

    Salary is not present in the listing payload; the per-job detail page at
    /Recruiting/Jobs/Details/<JobId> carries the comp text. Left to fetch_jd.py
    rather than paid for on every poll.
    """
    guid = (company.get("slug") or "").strip()
    host = (company.get("paylocity_host") or "recruiting.paylocity.com").strip()
    url = f"https://{host}/Recruiting/Jobs/All/{guid}"
    try:
        resp = requests.get(
            url, headers={"User-Agent": "Mozilla/5.0 (resume-pipeline)"},
            timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        text = resp.text
        anchor = text.find('"Jobs":[')
        if anchor == -1:
            return [{"_error": "Paylocity board has no Jobs array "
                               "(wrong GUID, or the board was removed)"}]
        start = anchor + len('"Jobs":')
        depth = 0
        raw = None
        for i in range(start, len(text)):
            ch = text[i]
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    raw = text[start:i + 1]
                    break
        if raw is None:
            return [{"_error": "Paylocity Jobs array never closed"}]
        jobs = json.loads(raw)
        for j in jobs:
            # Normalize into the shape parse_location / extract_posted_date read.
            j["_paylocity_location"] = j.get("LocationName") or ""
            j["_paylocity_url"] = (f"https://{host}/Recruiting/Jobs/Details/"
                                   f"{j.get('JobId')}")
        # Internal-only reqs are not public applications; drop them.
        return [j for j in jobs if not j.get("IsInternal")]
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def fetch_adp(company: dict) -> list[dict]:
    """Fetch jobs from an ADP WorkforceNow Career Center board.

    Added 2026-09-18 (five-company ADP backlog: Caliber Car Wash, Mountain
    Seed, Parallels, RK&K, Steel Partners). ADP is HAND-ENROLLED like
    Paylocity: `slug` holds the WorkforceNow `cid` GUID (there is no other
    identifier), addressed at the fixed public host workforcenow.adp.com. Of
    the three ADP URL shapes found live on the five backlog companies' own
    careers pages (see ats_adp.py's module docstring), only this one -- cid-
    addressed WorkforceNow -- has a public JSON API; the other two (ADP
    Recruiting/RTI.home, myjobs.adp.com) are unsupported.

    The bulk of the logic (URL building, response parsing, normalization)
    lives in ats_adp.py, shared with harvest_ats.probe_adp and
    fetch_jd.fetch_adp, per the horizon-build convention of keeping new-ATS
    code out of files three other builders are editing in parallel.

    PAGINATES: the API serves ADP_PAGE_SIZE (20) requisitions per page
    regardless of the requested $top (verified live 2026-09-18 against
    Caliber Car Wash: $top=100 still returned 20 rows), up to
    ADP_MAX_POSTINGS. Stops on meta.totalNumber (read from whichever page
    carries it -- unlike Workday, a later page here still returns a non-empty
    meta) or a short/empty page, and de-duplicates by itemID: a live board can
    shift a requisition across the skip boundary between two requests (one
    itemID was observed in both the skip=0 and skip=20 pages of the same
    walk against Caliber's board), so re-reading it once more is expected and
    must not be double-counted.
    """
    import ats_adp
    cid = (company.get("slug") or "").strip()
    if not cid:
        return [{"_error": "ADP entry missing cid (stored in slug)"}]
    postings: list[dict] = []
    seen_ids: set = set()
    total = None
    skip = 0
    try:
        while skip < ADP_MAX_POSTINGS:
            url = ats_adp.requisitions_url(cid, skip=skip, top=ats_adp.ADP_PAGE_SIZE)
            resp = requests.get(
                url, headers={"User-Agent": "Mozilla/5.0 (resume-pipeline)"},
                timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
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
                # Every item on this page was one already seen -- stop rather
                # than loop forever on a board whose total we never learned.
                break
        return [ats_adp.normalize(req, cid) for req in postings
                if not ats_adp.is_internal(req)]
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def rippling_api_items(rows: list) -> list[dict]:
    """Rippling board-API rows reshaped into the listing page's item shape.

    The API returns one row per (posting, location), keyed `uuid`, with a single
    `workLocation`: Nutrient's Workflow Support Engineer is one uuid across six
    LatAm countries and comes back as six rows. Collapsed here to one item per
    uuid carrying every location in `locations`, so parse_location,
    build_apply_url, and the title read in poll() work unchanged. Shared with
    harvest_ats.py's rippling probe so discovery and the daily fetch read the
    same rows.
    """
    by_id: dict[str, dict] = {}
    for row in rows:
        uid = row.get("uuid")
        if not uid:
            continue
        item = by_id.get(uid)
        if item is None:
            name = row.get("name", "")
            item = by_id[uid] = {
                "id": uid, "name": name, "title": name, "url": row.get("url", ""),
                "department": {"name": (row.get("department") or {}).get("label", "")},
                "locations": [],
            }
        label = (row.get("workLocation") or {}).get("label")
        if label and all(l["name"] != label for l in item["locations"]):
            item["locations"].append({"name": label})
    return list(by_id.values())


def fetch_rippling(slug: str) -> list[dict]:
    """Fetch jobs from a Rippling ATS board.

    Added 2026-08-12 after Nerdio was user-surfaced (LinkedIn/Indeed alert).
    The board page (ats.rippling.com/{slug}/jobs) looks JS-rendered but is
    actually server-side rendered: a plain GET with a browser User-Agent
    returns full HTML with a `__NEXT_DATA__` script tag containing the job
    list pre-embedded as a dehydrated TanStack Query cache. No headless
    browser needed — a naive request WITHOUT a User-Agent can trip Cloudflare,
    so one is always sent.

    Paginated server-side at 20/page. Requests additional pages via `?page=N`
    up to RIPPLING_MAX_PAGES, mirroring fetch_smartrecruiters' pagination-cap
    pattern — unverified against a board with more than one page as of this
    writing, so multi-page Rippling boards are lower-confidence until one is
    seen live. Normalizes each item's `name` into `title` (Rippling's own key
    is "name", same normalization fetch_smartrecruiters does for "name").

    CUSTOM-DOMAIN BOARDS (added 2026-09-11, Nutrient). A company can point its
    Rippling board at its own careers page, and then the listing redirects
    there (ats.rippling.com/nutrient/jobs -> www.nutrient.io/company/careers),
    which has no __NEXT_DATA__, even though every posting still lives at
    ats.rippling.com/nutrient/jobs/<uuid>. When page 0 lands off
    ats.rippling.com, read Rippling's public board API instead
    (`_endpoints.rippling_board_api`): the whole board in one unpaginated list,
    404 for an unknown slug, and 43/43 matching ids against the listing on
    steno-careers-page. Fallback only, by Aneesh's call: the API is
    undocumented, and keeping the scrape primary means a change to it can
    break only the custom-domain boards rather than every Rippling board.
    """
    url = ATS_ENDPOINTS["rippling"].format(slug=slug)
    headers = {
        "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
        "Accept": "text/html,application/xhtml+xml",
    }
    RIPPLING_MAX_PAGES = 10  # 20/page -> up to 200 postings; see docstring
    jobs: list[dict] = []
    try:
        page = 0
        while page < RIPPLING_MAX_PAGES:
            resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT,
                                 params={"page": page} if page else None)
            # Checked before raise_for_status: once the listing has left
            # ats.rippling.com, the status belongs to the company's own site.
            if page == 0 and (urlsplit(resp.url).hostname or "") != "ats.rippling.com":
                api = requests.get(ATS_ENDPOINTS["rippling_board_api"].format(slug=slug),
                                   headers={"User-Agent": headers["User-Agent"]},
                                   timeout=REQUEST_TIMEOUT)
                api.raise_for_status()
                rows = api.json()
                if not isinstance(rows, list):
                    return [{"_error": "Rippling board API: unexpected response shape "
                                       f"{type(rows).__name__}"}]
                return rippling_api_items(rows)
            resp.raise_for_status()
            m = re.search(
                r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
                resp.text, re.DOTALL)
            if not m:
                if page == 0:
                    return [{"_error": "Rippling: __NEXT_DATA__ not found in page HTML"}]
                break
            next_data = json.loads(m.group(1))
            queries = (next_data.get("props", {}).get("pageProps", {})
                       .get("dehydratedState", {}).get("queries", []))
            job_query = next(
                (q for q in queries
                 if isinstance(q.get("queryKey"), list) and "job-posts" in q["queryKey"]),
                None)
            if not job_query:
                if page == 0:
                    return [{"_error": "Rippling: job-posts query not found in __NEXT_DATA__"}]
                break
            page_data = job_query.get("state", {}).get("data", {}) or {}
            items = page_data.get("items", [])
            if not items:
                break
            for j in items:
                j["title"] = j.get("name", "")
            jobs.extend(items)
            total_pages = page_data.get("totalPages", 1)
            page += 1
            if page >= total_pages:
                break
        return jobs
    except Exception as e:
        return [{"_error": f"{type(e).__name__}: {e}"}]


def load_seen_jobs() -> dict:
    """Load existing seen_jobs for dedup."""
    if not os.path.exists(SEEN_JOBS_PATH):
        return {}
    with open(SEEN_JOBS_PATH) as f:
        data = json.load(f)
    return data.get("jobs", {})


def company_surface_stats(seen_jobs: dict, today: date) -> tuple[set, dict]:
    """Return (companies_ever_surfaced, recent_surface_counts).

    Used for shortlist diversity: companies the pipeline has never surfaced get
    a novelty bonus, and companies surfaced repeatedly in the last 14 days get a
    repetition penalty. This directly counters the observed failure mode where
    the top 5 employers accounted for ~40% of all surfaced roles.
    """
    ever = set()
    recent = {}
    for entry in seen_jobs.values():
        co = slugify(entry.get("company", ""))
        ever.add(co)
        first_seen = entry.get("first_seen_date")
        try:
            if first_seen and (today - date.fromisoformat(first_seen)).days <= 14:
                recent[co] = recent.get(co, 0) + 1
        except (ValueError, TypeError):
            pass
    return ever, recent


def count_unapplied_by_company(seen_jobs: dict) -> dict[str, int]:
    """Count pending APPLICATIONS per company for cap enforcement.

    Cap rule (canonical, per watchlist_companies.json _scoring_config): only
    entries that have been APPLIED to and have no outcome yet count toward the
    cap. Queued/unapplied roles do NOT count — surfacing a role we haven't
    applied to should never be blocked by other roles we also haven't applied
    to. (Function name kept for caller compatibility.)

    Pending applications also AGE OUT (added 2026-07-27). `outcome: null` was
    doing double duty: it means both "still waiting to hear" and "nobody ever
    recorded a result". After a couple of months of silence an application is
    not in flight, it is an unrecorded rejection — but the cap was treating it
    as live forever. An audit found every capped company was blocked by
    applications 41 or 81 days old with zero recorded outcomes (Samsara 7x81d,
    Anthropic 5x81d, Observe.AI/Hightouch 3x81d). Entries older than
    CAP_PENDING_MAX_AGE_DAYS stop counting, so companies unblock on their own
    instead of being frozen out by silence. Undated applied entries are
    conservatively still counted.
    """
    counts = {}
    today = date.today()
    for entry in seen_jobs.values():
        if not (entry.get("applied", False) and entry.get("outcome") is None):
            continue
        applied_date = entry.get("applied_date")
        if applied_date:
            try:
                age = (today - date.fromisoformat(applied_date)).days
            except (ValueError, TypeError):
                age = None
            if age is not None and age > CAP_PENDING_MAX_AGE_DAYS:
                continue
        company = slugify(entry.get("company", ""))
        counts[company] = counts.get(company, 0) + 1
    return counts


def is_within_dedup_window(seen_entry: dict, today: date) -> bool:
    """Check if a seen job is within the 30-day dedup window."""
    first_seen = seen_entry.get("first_seen_date")
    if not first_seen:
        return False
    try:
        seen_date = date.fromisoformat(first_seen)
        return (today - seen_date).days <= DEDUP_WINDOW_DAYS
    except (ValueError, TypeError):
        return False


# Georgia as the boards spell it. The standalone "ga" token is what catches
# Workday's street-address form ("Kennesaw, GA, 30144 USA"), which names neither
# Atlanta nor Georgia. Boundary-matched, so "Gainesville, FL" stays out.
_FYI_GEORGIA_RE = _boundary_pattern(["atlanta", "georgia", "ga"])


def _fyi_place(location) -> int:
    """0 Georgia, 1 remote, 2 anywhere else. Used for ordering only; nothing is
    gated on it, so a misread costs a line its position and never its place in
    the output. "remote" is the same plain substring pre_score_job() uses."""
    loc = (location or "").lower()
    if _loc_hit(_FYI_GEORGIA_RE, loc):
        return 0
    if "remote" in loc:
        return 1
    return 2


def fyi_sort_key(job: dict) -> tuple:
    """Order for the function_mismatch (digest FYI) list: Georgia, then remote,
    then on-site elsewhere; newest posting first within each, undated last."""
    age = job.get("posting_age_days")
    return (_fyi_place(job.get("location")), age is None, age or 0,
            job["company"], job["title"])


# ── Screen-FAIL memory (added 2026-10-28, Aneesh's call 2026-10-12) ──────────
# A role the Step 2-JD screen FAILs is never marked seen, so it came back on
# the next shortlist: replayed over the 13 screen days to 2026-10-12, about
# 20.6 of every 58.6 shortlist rows were roles an earlier screen had failed.
# This reads the screen_table.json files earlier runs left in
# jobs/jd_cache/<date>/, the same dirs jd_prefetch.py reuses cards from, and
# holds a role whose latest WORKER read failed in a way that held up on re-reads:
#   pay       one read is enough (129 of 129 re-reads agreed)
#   location  two worker reads in a row, of the same text (93% held; the rest
#             moved to "unclear", which is also why jd_prefetch.py won't reuse
#             a lone location FAIL)
#   a flag alone never holds a role (3 of 44 went straight to PASS)
# A row built from a reused card is a copy of an earlier read, not a second
# one, so only rows whose card a worker wrote that day count as reads.
# A held role leaves matched, near_window, and borderline and is listed under
# screen_failed. The hold ends on the day jd_prefetch.py would read the card
# again (its max_age_days), so every held role gets a fresh read every two to
# three weeks. Nothing is written anywhere. Not to seen_jobs.json in
# particular: company_surface_stats() counts every entry there, so a failed
# role would drag down its company's other roles.
JD_CACHE_DIR = os.path.join(JOBS_DIR, "jd_cache")


def load_fail_memory(run_date: date, cache_root: str = None) -> dict:
    """{normalized url: hold} for roles a recent JD screen failed and still holds.

    Raises on a screen_table.json it can't read, so hold_screen_failed() turns
    the memory off for the run rather than trusting a partial history. A day
    with no table (the screen didn't finish) is skipped.
    """
    import jd_prefetch
    from jd_screen_table import fail_kinds
    root = cache_root or JD_CACHE_DIR
    reads = {}   # url -> [(day, row, path of the JD text it was read from)], worker reads only
    try:
        names = sorted(os.listdir(root))
    except FileNotFoundError:
        return {}
    for name in names:
        day = jd_prefetch.parse_day(name)
        if not day or not 0 < (run_date - day).days <= jd_prefetch.REUSE_LOOKBACK_DAYS:
            continue
        path = os.path.join(root, name, "screen_table.json")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
        worker = jd_prefetch.carded_today(os.path.join(root, name))
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("url"), str):
                continue
            url = jd_prefetch.norm_url(row["url"])
            if url in worker:
                # The txt is looked up beside the table, by name, as jd_prefetch does.
                txt = os.path.join(root, name, os.path.basename(str(row.get("file") or "")))
                reads.setdefault(url, []).append((day, row, txt))

    def fails_on(row, kind):
        return row.get("status") == "FAIL" and kind in fail_kinds(row.get("fails"))

    def same_text(a, b):
        h = jd_prefetch.text_hash(a)
        return h is not None and h == jd_prefetch.text_hash(b)

    held = {}
    for url, rs in reads.items():
        rs.sort(key=lambda t: t[0])
        day, row, txt = rs[-1]
        if fails_on(row, "pay"):
            reason = "pay"
        elif (fails_on(row, "location") and len(rs) > 1
              and fails_on(rs[-2][1], "location") and same_text(rs[-2][2], txt)):
            reason = "location"
        else:
            continue
        age = jd_prefetch.max_age_days(url)
        if (run_date - day).days > age:
            continue
        held[url] = {"reason": reason, "fails": row.get("fails") or [],
                     "failed_on": day.isoformat(),
                     "returns_on": (day + timedelta(days=age + 1)).isoformat()}
    return held


def hold_screen_failed(matched: list, borderline: list, run_date: date,
                       cache_root: str = None) -> tuple:
    """Take roles with a trusted screen FAIL out of matched and borderline.

    Returns (matched, borderline, screen_failed, status). Fails open: on any
    error both lists come back untouched and status says why.
    """
    try:
        from jd_prefetch import norm_url
        memory = load_fail_memory(run_date, cache_root)
    except Exception as e:  # noqa: BLE001
        return matched, borderline, [], f"off: {type(e).__name__}: {e}"[:200]
    held = []

    def keep(job, section):
        hold = memory.get(norm_url(job.get("apply_url")))
        if hold:
            held.append({"company": job.get("company"), "title": job.get("title"),
                         "location": job.get("location"), "url": job.get("apply_url"),
                         "pre_score": job.get("pre_score"),
                         "title_tier": job.get("title_tier"), "section": section, **hold})
        return not hold

    matched = [j for j in matched if keep(j, "matched")]
    borderline = [j for j in borderline if keep(j, "borderline")]
    held.sort(key=lambda h: (h["returns_on"], -(h.get("pre_score") or 0)))
    return matched, borderline, held, "on"


def poll_all(run_date: date, fail_memory: bool = True) -> dict:
    """
    Poll all watchlist companies, filter, dedup, and return results.

    Returns a dict with:
    - matched: list of jobs that pass title filter
    - borderline: list of jobs with partial title matches (for Claude review)
    - errors: list of ATS errors
    - stats: polling statistics
    """
    with open(WATCHLIST_PATH) as f:
        watchlist = json.load(f)

    # Refuse to poll against a malformed watchlist (hand-edit protection —
    # trailing commas already parse-fail above; this catches schema breakage).
    from validate_config import validate_watchlist
    config_errors, config_warnings = validate_watchlist(watchlist)
    for w in config_warnings:
        print(f"CONFIG WARN: {w}")
    if config_errors:
        for e in config_errors:
            print(f"CONFIG ERROR: {e}", file=sys.stderr)
        sys.exit(2)

    # All endpoints, thresholds, and title lists come from the JSON.
    _init_config(watchlist)

    companies = watchlist["companies"]
    # Passion-domain keywords (config-driven; see _scoring_config → passion_domains).
    # Poller applies a small pre_score lift and tags the entry; Claude applies the
    # real +10 bonus semantically at full scoring.
    passion_cfg = watchlist.get("_scoring_config", {}).get("passion_domains", {})
    passion_keywords = {
        domain: [kw.lower() for kw in spec.get("poller_keywords", [])]
        for domain, spec in passion_cfg.get("domains", {}).items()
    }
    seen_jobs = load_seen_jobs()
    unapplied_counts = count_unapplied_by_company(seen_jobs)
    ever_surfaced, recent_surfaced = company_surface_stats(seen_jobs, run_date)
    fresh_band = fresh_top_band(run_date)

    matched = []
    borderline = []
    function_mismatch = []  # demoted title classes (PM/TPM/SalesEng...): digest FYI, never shortlisted
    industry_excluded = []  # postings the industry filter dropped, with the word that did it
    ai_engineer_stretch = []  # AI engineer titles routed to the Step 3.5 stretch lane (2026-09-14)
    errors = []
    reseen = []  # existing jobs re-encountered (for last_seen_date update)
    stats = {
        "companies_polled": 0,
        "total_jobs_scanned": 0,
        "title_matched": 0,
        "title_borderline": 0,
        "title_ai_wildcard": 0,
        "ai_engineer_stretch_title_hits": 0,
        "jd_verification_flagged": 0,
        "function_mismatch": 0,
        "dedup_skipped": 0,
        "cap_suppressed": 0,
        "location_filtered": 0,
        "excluded": 0,
        "industry_excluded": 0,
        "errors": 0,
        "lane_skipped": 0,
        "workday_read": 0,
        "workday_429": 0,
        "workday_not_reached": 0,
        "workday_mirror_read": 0,
        "workday_mirror_failed": [],
    }

    # Workday boards are read after everything else, longest-unread first, paced (D71).
    has_walk = any(c.get("ats") == "workday" and not c.get("lane") and not c.get("wd_mirror")
                   for c in companies)
    wd_reads = load_workday_reads() if has_walk else {}
    wd_state, wd_resume, wd_refused = {}, {}, {}
    _WD_PACER.reset()
    for company, in_walk in _poll_order(companies, wd_state, wd_reads):
        # Lane entries (watchlist `lane` marker) are read by poll_lane.py alone;
        # see daily_task_prompt.md Step 3.6. Skipped here so their roles cannot
        # take a shortlist slot: on 2026-10-10 three low-priority lane boards
        # would have put about 4 roles in this shortlist at a cutoff of 54, 3 of
        # them in other states. poll_lane.py drops the marker from its own copy.
        if company.get("lane"):
            stats["lane_skipped"] += 1
            continue
        name = company["name"]
        ats = company["ats"]
        slug = company["slug"]
        priority = company.get("priority", "medium")

        # Fetch from ATS
        if ats in ("greenhouse", "greenhouse_eu"):
            jobs = fetch_greenhouse(slug, eu=(ats == "greenhouse_eu"))
        elif ats == "ashby":
            jobs = fetch_ashby(slug)
        elif ats == "lever":
            jobs = fetch_lever(slug)
        elif ats == "smartrecruiters":
            jobs = fetch_smartrecruiters(slug)
        elif ats == "workable":
            jobs = fetch_workable(slug)
        elif ats == "workday" and company.get("wd_mirror"):
            # The employer's own careers site, in the main pass, never Workday (D72).
            jobs = ats_wd_mirror.fetch(company)
            if jobs and "_error" in jobs[0]:
                stats["workday_mirror_failed"].append(name)
            else:
                stats["workday_mirror_read"] += 1
        elif ats == "workday":
            jobs = fetch_workday(company, resume=wd_resume.pop(_workday_key(company), None))
        elif ats == "pinpoint":
            jobs = fetch_pinpoint(slug)
        elif ats == "rippling":
            jobs = fetch_rippling(slug)
        elif ats == "paylocity":
            jobs = fetch_paylocity(company)
        elif ats == "adp":
            jobs = fetch_adp(company)
        elif ats == "comeet":
            jobs = fetch_comeet(company)
        elif ats == "jazzhr":
            jobs = fetch_jazzhr(slug)
        elif ats == "icims":
            jobs = fetch_icims(slug)
        elif ats == "gem":
            jobs = ats_gem.fetch_gem(slug, timeout=REQUEST_TIMEOUT)
        elif ats == "successfactors":
            jobs = ats_successfactors.fetch_successfactors(company)
        else:
            errors.append({"company": name, "error": f"Unknown ATS: {ats}"})
            continue

        stats["companies_polled"] += 1

        # Check for API errors
        if jobs and isinstance(jobs[0], dict) and "_error" in jobs[0]:
            if in_walk and jobs[0].get("_throttled"):
                # The walk waits and asks for this board again; it's an error only if
                # the walk ends before a read (reported after the loop).
                key = _workday_key(company)
                stats["workday_429"] += 1
                stats["companies_polled"] -= 1
                wd_state["result"] = "throttled"
                wd_resume[key] = jobs[0].get("_resume")
                wd_refused[key] = (company, jobs[0]["_error"])
                wd_reads.setdefault(key, {}).update(name=name, last_429=run_date.isoformat())
                continue
            if in_walk:
                wd_state["result"] = "error"
                wd_refused.pop(_workday_key(company), None)   # reported here, not twice
            errors.append({
                "company": name,
                "ats": ats,
                "slug": slug,
                "error": jobs[0]["_error"],
            })
            stats["errors"] += 1
            continue
        if in_walk:
            key = _workday_key(company)
            wd_state["result"] = "read"
            wd_refused.pop(key, None)
            wd_reads.setdefault(key, {}).update(name=name, last_read=run_date.isoformat())
            stats["workday_read"] += 1

        stats["total_jobs_scanned"] += len(jobs)

        # Company cap check
        company_slug = slugify(name)
        unapplied = unapplied_counts.get(company_slug, 0)
        is_capped = unapplied >= COMPANY_CAP

        # Per-company role carve-outs (watchlist `role_exclusions`): specific
        # roles Aneesh has declined outright, e.g. on ethical grounds. Scoped to
        # the role, NOT the company — other roles there score normally.
        role_exclusions = [r.lower() for r in company.get("role_exclusions", [])]

        for job_data in jobs:
            # "name" is Rippling/SmartRecruiters, "text" is Lever,
            # "JobTitle" is Paylocity (PascalCase throughout its payload).
            title = (job_data.get("title") or job_data.get("text")
                     or job_data.get("JobTitle") or "")
            if not title:
                continue

            # Declined-role check. Until 2026-07-27 this list was config-only
            # documentation that nothing enforced, so an excluded role kept
            # placing high on the shortlist every run (Clutch's collections-agent
            # role sat at prescore 69) and suppression relied on whoever was
            # reading the run remembering the note. Now the poller drops it.
            if any(excl in title.lower() for excl in role_exclusions):
                stats["excluded"] += 1
                continue

            # Check title match
            exact_match = MATCHER.match_exact(title)

            # Hard function exclusion — checked FIRST and never overridden, not
            # even by an exact tier1 match (that override is what let a
            # "Technical Marketing Operations Manager" through at prescore 30).
            if title_hard_excluded(title):
                stats["excluded"] += 1
                continue

            # Title exclusion — but an exact TIER-1 match overrides it: tier1
            # includes "Head of Support" / "Director of Support Operations",
            # which the generic "head of"/"director" exclusions would kill.
            # Non-tier1 senior titles (VP of CS, Director of CSM...) stay out,
            # EXCEPT at small companies, where director/head-of is usually the
            # same scope under a bigger label (see title_excluded_for_company).
            if (title_excluded_for_company(title, company.get("headcount_band"))
                    and not (exact_match and MATCHER.is_tier1(title))):
                stats["excluded"] += 1
                continue

            is_exact = exact_match is not None
            borderline_count = MATCHER.fragment_count(title)
            is_ai_wildcard = not is_exact and MATCHER.matches_ai_wildcard(title)
            # Every non-exact AI engineer title with an operating word takes the
            # stretch route, including ones that clear min_fragments: those
            # landed in borderline and lost the 20-slot cap (FullStory "AI
            # Automation Engineer", 2026-09-14: 2 fragments, 140-entry pool).
            # Exact tier matches keep their normal path.
            is_ai_eng_stretch = (not is_exact and not is_ai_wildcard
                                 and MATCHER.matches_ai_engineer_stretch(title))
            if is_ai_eng_stretch:
                stats["ai_engineer_stretch_title_hits"] += 1

            if (not is_exact and borderline_count < MATCHER.min_fragments
                    and not is_ai_wildcard and not is_ai_eng_stretch):
                continue  # Not relevant at all

            # `or ""`: an adapter can return None for a posting with no location
            # field at all, which crashed the whole poll on 2026-09-30 after ~35
            # minutes. Treat it like any other empty/geo-free location.
            location = parse_location(job_data, ats) or ""

            # Location filter
            if not location_relevant(location, title):
                stats["excluded"] += 1
                continue

            apply_url = build_apply_url(job_data, ats, slug)

            # Freshness hard filter (CLAUDE.md Step 2b: exclude postings >21
            # days old). Only enforced when a date could be extracted; a
            # missing/unparseable date stays neutral, same as the
            # "no salary listed" rule. Found 2026-07-13: 6 of a
            # day's top-25 pre-scored matches (Harvey, PermitFlow, Smile
            # Digital Health, Vanta, Replicant, Chainguard) were 27-84 days
            # old and had been silently wasting full tailoring effort across
            # multiple runs because nothing checked absolute posting age.
            posted_date = extract_posted_date(job_data, ats)
            posting_age_days = (run_date - posted_date).days if posted_date else None
            if posting_age_days is not None and posting_age_days > MAX_POSTING_AGE_DAYS:
                stats["excluded"] += 1
                continue

            dedup_key = make_dedup_key(slug, title)
            # Also check company-name-based key (handles slug ≠ name, e.g. pindropsecurity vs pindrop)
            name_slug = re.sub(r'[^a-z0-9-]', '', name.lower().replace(' ', ''))
            alt_dedup_key = f"{name_slug}::{slugify(title)}" if name_slug != slug.lower() else None

            # Compensation
            comp = job_data.get("compensation") or job_data.get("salary")
            salary_min = extract_salary_min(comp)
            # Top of the range, for the boards that post one in a shape this
            # file reads (Ashby, Pinpoint). Kept only beside a minimum it is
            # not under, and carried on the entry as an optional key.
            salary_max = extract_salary_max(comp)
            if not (salary_min and salary_max and salary_max >= salary_min):
                salary_max = None

            # Salary filter: the MIDPOINT of the posted range against the floor
            # when both ends are known, the minimum when only a minimum is
            # (see salary_floor_basis). No pay read, no drop.
            if under_salary_floor(salary_min, salary_max):
                stats["excluded"] += 1
                continue

            # Industry exclusion. Every drop is written to the output with the
            # word that caused it: this is the one gate that judges free text,
            # and until 2026-10-11 a wrong hit here left only a bump in
            # `excluded` (DECISIONS.md D32). Still counted in `excluded` too.
            desc = job_data.get("content", job_data.get("description", ""))
            term = excluded_industry_term(desc) if isinstance(desc, str) else None
            if term:
                stats["excluded"] += 1
                stats["industry_excluded"] += 1
                industry_excluded.append({
                    "company": name,
                    "title": title,
                    "location": location,
                    "apply_url": apply_url,
                    "term": term,
                })
                continue

            # Dedup check (try both slug-based and name-based keys)
            matched_key = None
            if dedup_key in seen_jobs:
                matched_key = dedup_key
            elif alt_dedup_key and alt_dedup_key in seen_jobs:
                matched_key = alt_dedup_key
            new_req_of_applied = False
            if matched_key:
                seen_entry = seen_jobs[matched_key]
                seen_url = (seen_entry.get("url") or "").rstrip("/").lower()
                new_url = (apply_url or "").rstrip("/").lower()
                same_url = bool(seen_url and new_url and seen_url == new_url)
                # A board read from the employer's site (D72) links its own page; phenom
                # sites also give the Workday URL a role was first seen under.
                wd_url = (job_data.get("_workday_url") or "").rstrip("/").lower()
                same_url = same_url or bool(seen_url and wd_url and seen_url == wd_url)
                # An already-applied posting must never resurface as "new" just
                # because it's been open long enough to outlive the 30-day
                # dedup window (observed 2026-07-06: Assembled's Enterprise
                # Deployment Strategist, applied 2026-05-07, resurfaced as a
                # fresh match on 2026-07-06 because first_seen_date was 61 days
                # old). Same URL + applied = permanent skip regardless of age.
                if seen_entry.get("applied") and same_url:
                    stats["dedup_skipped"] += 1
                    reseen.append(matched_key)
                    continue
                if is_within_dedup_window(seen_entry, run_date):
                    # Title-based keys collide when a company reposts the same
                    # title under a NEW requisition (observed: Ping Identity
                    # Senior TAM). If the stored entry was applied but this
                    # posting has a different URL, it's a new req — surface it
                    # flagged instead of silently skipping. Unapplied
                    # same-title reposts stay skipped (noise within the window).
                    if seen_entry.get("applied") and not same_url:
                        new_req_of_applied = True
                    else:
                        stats["dedup_skipped"] += 1
                        reseen.append(matched_key)
                        continue

            # Company cap check
            if is_capped:
                stats["cap_suppressed"] += 1
                continue

            # Provenance: which 2026-07-27 filter change made this visible?
            # Empty list = would have surfaced under the old rules too. This
            # exists so the widening can be EVALUATED per-change instead of
            # judged on raw volume: five filters were relaxed at once, and
            # without attribution a later quality drop can't be traced to the
            # change that caused it. Digest surfaces these (Step 5).
            provenance = []
            if posting_age_days is not None and posting_age_days > 21:
                provenance.append(f"age_{posting_age_days}d_over_old_21d_limit")
            if _norm_loc_label(location.lower()) in GEOGRAPHY_FREE_LOCATIONS:
                provenance.append("geo_free_location_was_dropped")
            if ats == "workable":
                provenance.append("workable_ats_newly_supported")
            if ats in ("pinpoint", "rippling", "comeet"):
                provenance.append(f"{ats}_ats_newly_supported")
            if (title_excluded(title)
                    and not title_excluded_for_company(
                        title, company.get("headcount_band"))):
                provenance.append("director_relaxed_small_company")

            # Build result entry
            entry = {
                "dedup_key": dedup_key,
                "company": name,
                "title": title,
                "location": location,
                "apply_url": apply_url,
                "ats": ats,
                "slug": slug,
                "priority": priority,
                "salary_min": salary_min,
                "posted_date": posted_date.isoformat() if posted_date else None,
                "posting_age_days": posting_age_days,
                "provenance": provenance,
                "match_type": "exact" if is_exact else "borderline",
                "borderline_score": borderline_count if not is_exact else None,
                "headcount_band": company.get("headcount_band"),
                # Which config tier the title matched (tier1_true_match ...
                # supplemental) and its pre-score — Claude uses this at full
                # scoring instead of re-deriving the tier by hand.
                "title_tier": exact_match[0] if is_exact else None,
                "title_prescore": exact_match[1] if is_exact else None,
            }
            if salary_max:
                entry["salary_max"] = salary_max
            if new_req_of_applied:
                entry["new_req_of_applied_title"] = True
            if is_ai_wildcard:
                # Flags entries that only qualified via tier2b_ai_wildcard so
                # Claude scores them at +18 (not by guessing a tier) and the
                # digest can call out "novel AI title, needs a look."
                entry["ai_wildcard"] = True
            if is_ai_eng_stretch:
                # Step 3.5 candidates only: never matched, borderline, or
                # function-mismatch, so these can't take a shortlist slot.
                entry["ai_engineer_stretch"] = True
                ai_engineer_stretch.append(entry)
                continue
            if MATCHER.needs_jd_verification(title):
                # Known-risky title (per _poller_config): read the full JD
                # before tailoring, and don't let it consume a diversity-cap
                # slot ahead of a clean same-company title (see shortlist build).
                entry["jd_verification_required"] = True
                stats["jd_verification_flagged"] += 1

            # Function-mismatch demotion (config: _poller_config.
            # function_mismatch_titles). These title classes (Product Manager,
            # TPM, Sales Engineer, Engineering Manager...) matched the gate for
            # months but were manually skipped as "poor function fit" in every
            # run — on 2026-07-19 they held ~13 of 25 shortlist slots including
            # the top two pre-scores. They stay visible as digest FYI lines but
            # never consume a shortlist or borderline slot. Tier1/tier2/tier4
            # best-matches are protected (see is_function_mismatch docstring).
            if MATCHER.is_function_mismatch(title, entry["title_tier"]):
                function_mismatch.append({
                    "company": name,
                    "title": title,
                    "location": location,
                    "apply_url": apply_url,
                    "title_tier": entry["title_tier"],
                    "posting_age_days": posting_age_days,
                })
                stats["function_mismatch"] += 1
                continue

            if is_exact:
                matched.append(entry)
                stats["title_matched"] += 1
            else:
                borderline.append(entry)
                stats["title_borderline"] += 1
                if is_ai_wildcard:
                    stats["title_ai_wildcard"] += 1

        # Rate limit: small delay between companies to be polite
        time.sleep(0.3)

    # The Workday walk's outcome (D71). A board that drew a 429 and was never read is an
    # error, as a 429 always was; a board the walk never tried isn't, because it goes first
    # next run. Both stay in jobs/workday_reads.json with their last read.
    stopped = wd_state.get("stopped")
    for key, (company, err) in wd_refused.items():
        errors.append({
            "company": company["name"],
            "ats": company["ats"],
            "slug": company["slug"],
            "error": f"{err}; walk stopped: {stopped}" if stopped else err,
        })
        stats["errors"] += 1
        stats["companies_polled"] += 1   # polled and errored, as a 429 always counted
    not_reached = [c for c in wd_state.get("not_reached", []) if _workday_key(c) not in wd_refused]
    stats["workday_not_reached"] = len(not_reached)
    if wd_state.get("walk_total"):
        elapsed = time.monotonic() - wd_state.get("walk_start", time.monotonic())
        # "" (never read) sorts first, so the oldest comes first either way.
        unread = sorted((wd_reads.get(_workday_key(c), {}).get("last_read") or "", c["name"])
                        for c in not_reached)
        unread = [(d or "never", n) for d, n in unread]
        stats["workday_walk"] = (
            f"read {stats['workday_read']} of {wd_state['walk_total']} boards in "
            f"{round(elapsed / 60)} min ({_WD_PACER.requests} requests, "
            f"{stats['workday_429']} answered 429)"
            + (f"; {len(wd_refused)} refused, {len(not_reached)} not reached (first next run)"
               if wd_refused or not_reached else "")
            + (f"; oldest unread last read {unread[0][0]}" if unread else "")
            + (f"; stopped: {stopped}" if stopped else ""))
        stats["workday_unread"] = [f"{n} (last read {d})" for d, n in unread]
    mirrors = [c for c in companies
               if c.get("ats") == "workday" and c.get("wd_mirror") and not c.get("lane")]
    if mirrors:
        failed = stats["workday_mirror_failed"]
        stats["workday_mirrors"] = (
            f"read {stats['workday_mirror_read']} of {len(mirrors)} boards from the "
            f"employer's own site" + (f"; failed: {', '.join(failed)}" if failed else ""))

    def pre_score_job(job: dict, default_title_prescore: int = 15) -> int:
        """Shared pre-score formula. Used for exact `matched` titles (where
        title_prescore comes from _title_scoring_tiers) AND for ai_wildcard
        borderline entries (title_prescore is deliberately None for those —
        see the entry-building comment above — so they fall back to the
        tier2b_ai_wildcard score the caller passes in). Extracted 2026-07-10
        after Arcadia's "AI Operations Lead" (ai_wildcard borderline, real
        full-score ~112) sat unscored in the borderline list, ranked only by
        a low-fidelity fragment-count borderline_score, and got skipped in a
        busy run — see pipeline/audit_recurring_fixes_2026-07.md."""
        score = 0
        t = job["title"].lower()

        # Title quality — the matched tier's score straight from
        # _title_scoring_tiers / _poller_config (tier1 30, tier2 22, tier2b 18,
        # tier3 15, supplemental 15, tier4 8). This replaces a hardcoded
        # "top titles" list that had drifted from the tier config (it treated
        # tier-3 CSM titles as top-tier and, until 2026-07-09, gave Forward
        # Deployed Engineer a +30 premium despite a near-100% JD miss rate —
        # FDE now inherits tier4's +8 automatically).
        score += job.get("title_prescore") or default_title_prescore

        # Seniority match (senior = ok, principal/staff = excluded already, manager II = ok).
        # A flat -5 for "associate"/"junior" was removed 2026-08-15: it contradicted the
        # tier config (Associate-prefixed titles can be tier-1) and on a 526-match day it
        # sank Ramp's Associate Manager, Premier Support below the top-40 cutoff despite a
        # clean tier-1 match — the full rubric, not the pre-score, owns seniority judgment.
        if "senior" in t or "sr " in t or "sr." in t:
            score += 5

        # Location
        loc = job["location"].lower()
        # Dual-region postings (e.g. "LATAM & USA") already cleared
        # location_relevant()'s gate above by explicitly naming a US option
        # alongside an excluded region -- but without this check they'd still
        # fall to the lowest bucket below since they don't contain the literal
        # word "remote". Treat them the same as a remote US role.
        # Boundary-matched for the same reason location_relevant() is: as a bare
        # substring "usa" fires inside "Jerusalem" and would hand a non-US role
        # the +20 US bucket instead of +3.
        us_named = (_loc_hit(_US_SPECIFIC_INCLUDE_RE, loc)
                    or re.search(r'\bus\b', loc))
        # Atlanta gets a shortlist-selection edge (+4) over the generic
        # remote/US bucket, and must be checked FIRST: "atlanta"/"georgia" are
        # also in US_SPECIFIC_INCLUDE, so before 2026-07-22 the "remote or
        # us_named" branch below caught them first and every US location tied at
        # +20 -- even though the full-scoring rubric (CLAUDE.md Step 2c) ranks
        # Atlanta highest. That let a marginal remote role beat a strong Atlanta
        # one for a top-25 slot before Claude ever scored it. The +4 edge
        # mirrors the rubric's own Atlanta(+20)-over-remote(+16) gap; Aneesh is
        # Atlanta-based and remote roles draw far more applicants, so local
        # roles are a higher-signal, lower-competition target to surface first.
        #
        # Every OTHER US-reachable location intentionally ties at the base US
        # score. There is deliberately NO separate NYC/Boston tier here: those
        # terms are in US_SPECIFIC_INCLUDE too, so pre-2026-07-22 "elif new
        # york"/"elif boston" branches were also dead code -- and reviving them
        # would push US-reachable roles BELOW remote at the shortlist stage,
        # denying them a fair shot at full scoring (where Aneesh's openness to
        # NYC/NJ, and the finer remote/other ordering, is actually weighed).
        # The shortlist stage should be inclusive; the fine location ranking
        # belongs to Step 2c, not here.
        # Alpharetta (2026-12-07, D73) is in metro Atlanta, so it takes the same edge;
        # without it an "Alpharetta, GA" role cleared the gate and then sank to +3.
        if "atlanta" in loc or "georgia" in loc or "alpharetta" in loc:
            score += 24
        elif "remote" in loc or us_named:
            score += 20
        else:
            score += 3

        # Priority — softened 2026-07-01 (was high 15 / medium 8). The priority
        # field describes the COMPANY, not the role, and at +15 it entrenched
        # watchlist incumbents at the top of every shortlist.
        score += {"high": 10, "medium": 6, "low": 3}.get(job["priority"], 5)

        # Small-company bonus (read from _scoring_config → small_company_bonus,
        # not mirrored). Previously only applied in Claude's full scoring —
        # which meant sub-500 companies often never REACHED full scoring
        # because pre_score decides the top-25 shortlist. Absent band = 0,
        # never guess.
        score += SMALL_COMPANY_BONUS.get(job.get("headcount_band") or "", 0)

        # Passion-domain lift (+5, tag for Claude's semantic +10 at full scoring).
        # Matched against title + company name only; description isn't kept on
        # the entry, and false positives are cheap here (Claude re-judges).
        passion_text = t + " " + job.get("company", "").lower()
        for domain, kws in passion_keywords.items():
            if any(kw in passion_text for kw in kws):
                score += 5
                job["passion_domain"] = domain
                break

        # Freshness — a ROLE attribute, added 2026-08-28 after the second
        # documented case of company-level drag sinking a strong fresh role
        # below the shortlist cutoff.
        #
        # Until now every term below the location block described the COMPANY
        # (priority, headcount band, novelty, repetition), and their combined
        # swing is roughly 37 points against a shortlist cutoff that lands in
        # the 50s. CLAUDE.md's Scoring Guardrails already state the principle
        # for full scoring -- "Role-fit signal must remain the larger share of
        # any score" -- but the pre-score, which decides what ever REACHES full
        # scoring, had no counterweight at all: it could not see that a posting
        # was two days old.
        #
        # The two misses, both surfaced by Aneesh rather than by the pipeline:
        #   n8n "Technical Account Manager (US)", 2026-08-26: pre_score 51 vs a
        #     cutoff of 54, published 1 day earlier. Scored 108 once corrected
        #     by hand and was fully tailored.
        #   Outreach "Principal Technical Account Manager", 2026-08-28:
        #     pre_score 46 vs a cutoff of 50. tier2 title, "Remote Atlanta, GA"
        #     (the top location bucket), $120K-$140K disclosed, 2 days old,
        #     department Support / team Technical Support. Lost to priority=low
        #     (+3 rather than +10, because harvest_ats.py auto-enrolls at low so
        #     automation never outranks hand-vetted companies) plus the
        #     repetition penalty for Outreach having surfaced recently. Both of
        #     those are company facts being charged to a role.
        # +8 clears both with margin. It is deliberately BELOW the full rubric's
        # +10 (_scoring_config -> freshness_bonus_2d) because every pre-score
        # term is compressed relative to Step 2c, and small enough that a fresh
        # tier4 role (8 + 20 + 10 + 8 = 46) still cannot reach the cutoff on
        # recency alone. The empirical basis is the same one behind the rubric's
        # bonus: response rates fall sharply after 48 hours.
        #
        # Unknown date scores 0, NOT a bonus. Step 2's "assume <=7 days for
        # direct ATS sources" is a judgment for full scoring where Claude can
        # see the posting; granting points here for absent data would let an
        # ATS with no date field outrank one that publishes it.
        # Band tracks the run cadence -- see fresh_top_band(). On a Monday this
        # is 3, so the Friday cohort stops losing the bonus to the weekend.
        age = job.get("posting_age_days")
        if age is not None:
            if age <= fresh_band:
                score += 8
            elif age <= 7:
                score += 3

        # Novelty / repetition (see company_surface_stats). Companies never
        # surfaced before get a lift; companies surfaced repeatedly in the last
        # 14 days get pushed down so the shortlist rotates.
        co_slug = slugify(job.get("company", ""))
        if co_slug not in ever_surfaced:
            score += 6
        score -= min(recent_surfaced.get(co_slug, 0) * 3, 9)

        # Salary. Behind PAY_POINTS_ENABLED, which is off unless
        # _scoring_config.pay_points_enabled is true (see the note at the top
        # of the file). Switched on, the points are what they always were, on
        # the posted MINIMUM: the floor gate's midpoint rule does not reach here.
        if PAY_POINTS_ENABLED:
            if job.get("salary_min") and job["salary_min"] >= 130_000:
                score += 10
            elif job.get("salary_min") and job["salary_min"] >= MIN_SALARY:
                score += 5

        # AI/voice boost — TITLE ONLY. Previously also matched the company name,
        # which auto-granted +10 to every role at an AI-named company (Cresta,
        # OpenAI, Arize…) regardless of the role's actual relevance. That rewarded
        # company identity over role fit and let one AI company sweep the shortlist.
        # "ai" is word-boundary matched (2026-07-09 fix) — a bare substring check
        # would false-positive on any title containing "domain," "maintain,"
        # "captain," etc.
        if (re.search(r'\bai\b', normalize_ai(t).lower())
                or any(kw in t for kw in ["agentic", "voice", "llm", "machine learning"])):
            score += 10
        # IoT boost — company-name match retained: Aneesh's IoT background is a
        # genuine domain differentiator and few watchlist companies are IoT-named.
        for kw in ["iot", "hardware", "smart home", "connected"]:
            if kw in t or kw in job.get("company", "").lower():
                score += 8
                break

        return score

    # Pre-score and rank matched jobs
    for job in matched:
        job["pre_score"] = pre_score_job(job)

    # Pre-score ai_wildcard borderline entries too (title_prescore is None for
    # these by design — they never hit an exact tier — so fall back to
    # tier2b_ai_wildcard's title_match_score). Without this they only carry a
    # fragment-count borderline_score and can't be triaged by real fit; see
    # the pre_score_job docstring for the miss this fixes.
    tier2b_score = MATCHER.ai_wildcard_score
    for job in borderline:
        if job.get("ai_wildcard"):
            job["pre_score"] = pre_score_job(job, default_title_prescore=tier2b_score)

    # Stretch-route entries score at tier4's title weight, the same +8 FDE
    # inherits, so Step 3.5 can take the highest first.
    for job in ai_engineer_stretch:
        job["pre_score"] = pre_score_job(
            job, default_title_prescore=MATCHER.stretch_title_score)
    ai_engineer_stretch.sort(key=lambda j: -j["pre_score"])
    stats["ai_engineer_stretch"] = len(ai_engineer_stretch)

    # Screen-FAIL memory (see load_fail_memory). Applied before the shortlist
    # is built, so a held role's slot goes to the next role down.
    if fail_memory:
        matched, borderline, screen_failed, stats["fail_memory"] = hold_screen_failed(
            matched, borderline, run_date)
    else:
        screen_failed, stats["fail_memory"] = [], "off: --no-fail-memory"
    stats["screen_failed"] = len(screen_failed)
    stats["screen_failed_by_reason"] = {
        r: sum(1 for h in screen_failed if h["reason"] == r) for r in ("pay", "location")}

    # Sort by pre-score, then apply a per-company DIVERSITY CAP before keeping
    # the top 25. Without this, a single company that posts many CS-adjacent
    # roles (and stacks company-level bonuses) fills the entire shortlist. We
    # surface at most MAX_PER_COMPANY_PER_RUN roles per company so Claude's
    # review set stays diverse; additional same-company roles are dropped from
    # the shortlist (still recorded in stats) and can be revisited next run.
    matched.sort(key=lambda j: -j["pre_score"])
    stats["total_matched_before_cap"] = len(matched)

    # Within each company, demote jd_verification_required titles below that
    # company's clean titles before the diversity cap picks its ≤2 keepers.
    # Without this, a risky high-pre-score title (FDE is the prototype) crowds
    # a safer, genuinely better-fitting title at the same company out of the
    # shortlist entirely — Confido's Implementation Manager was invisible on
    # 2026-07-09 because CSM + FDE took both slots and FDE failed the JD read.
    # Implementation: jobs keep their global slots; only same-company jobs
    # swap among the positions they already occupy, so overall ranking is
    # otherwise untouched. Risky roles still surface when slots remain.
    slots_by_company = {}
    for idx, j in enumerate(matched):
        slots_by_company.setdefault(slugify(j.get("company", "")), []).append(idx)
    for slots in slots_by_company.values():
        if len(slots) < 2:
            continue
        reordered = sorted((matched[i] for i in slots),
                           key=lambda j: (bool(j.get("jd_verification_required")),
                                          -j["pre_score"]))
        for i, job in zip(slots, reordered):
            matched[i] = job

    # Build the shortlist with per-company diversity cap AND small/large balance.
    kept_per_company = {}
    kept_dedup_keys = set()
    sibling_collapsed = []
    diversity_dropped = 0

    def try_take(job, shortlist, taken_keys):
        nonlocal diversity_dropped
        # Same-dedup_key sibling collapse (added 2026-07-31).
        # dedup_key is {company}::{title-slug} with no location or requisition
        # discriminator, so two genuinely distinct reqs with the same title at
        # the same company collapse to one key and would otherwise each consume
        # a shortlist slot for what is effectively one opportunity. Observed
        # twice: Dialpad "Revenue Operations Manager, Downmarket" as job IDs
        # 8606878002 (Austin) and 8610614002 (Tempe), on both 2026-07-29 and
        # 2026-07-31.
        #
        # This was previously only a prose instruction in daily_task_prompt.md
        # Step 2a ("keep the better-located one, put the other in also-live"),
        # and it was skipped on both runs -- hence enforcing it in code.
        # Deliberately does NOT change the key FORMAT: doing that would
        # invalidate every historical key in seen_jobs.json at once and flood
        # the next run with falsely-new jobs. This is a within-run collapse
        # only, so history stays valid. The dropped sibling is preserved in
        # `sibling_collapsed` for the digest's "also live (FYI)" section rather
        # than being silently discarded.
        dk = job.get("dedup_key")
        if dk and dk in kept_dedup_keys:
            sibling_collapsed.append({
                "company": job.get("company"),
                "title": job.get("title"),
                # job dicts carry `apply_url`; reading `url` here silently
                # emitted null for every row (fixed 2026-09-04), which broke
                # the digest's no-exceptions apply-link rule for this section.
                "url": job.get("apply_url"),
                "location": job.get("location"),
                "dedup_key": dk,
            })
            taken_keys.add(id(job))
            return False
        co = slugify(job.get("company", ""))
        if kept_per_company.get(co, 0) >= MAX_PER_COMPANY_PER_RUN:
            diversity_dropped += 1
            taken_keys.add(id(job))  # cap won't free up; don't retry or re-count
            return False
        kept_per_company[co] = kept_per_company.get(co, 0) + 1
        if dk:
            kept_dedup_keys.add(dk)
        shortlist.append(job)
        taken_keys.add(id(job))
        return True

    small_pool = [j for j in matched if (j.get("headcount_band") or "") in SMALL_BANDS]
    large_pool = [j for j in matched if (j.get("headcount_band") or "") not in SMALL_BANDS]
    tier1_pool = [j for j in matched if j.get("title_tier") == TIER1_TIER_NAME]

    top_matched = []
    taken = set()
    # Phase 0: reserve slots for true title matches BEFORE the size pools.
    # Order matters: tier1 is the scarcer resource (8% of surfaced roles vs
    # ~35% sub-500), so it claims first. Jobs taken here still count toward
    # the size quotas below, since try_take() marks them taken -- this shifts
    # WHICH jobs fill the size pools, it does not add slots to the shortlist.
    tier1_taken = 0
    tier1_accepted = set()
    for job in tier1_pool:
        if tier1_taken >= MIN_TIER1_SLOTS or len(top_matched) >= SHORTLIST_SIZE:
            break
        if try_take(job, top_matched, taken):
            tier1_taken += 1
            tier1_accepted.add(id(job))
    # Phase 1: fill each pool's reserved slots (score order within pool).
    # NOTE: `taken` holds jobs try_take REJECTED (sibling/diversity drops) as
    # well as accepted ones, so it cannot be used to decide whether a job
    # occupies a slot. tier1_accepted is the accepted-only set, and a tier1
    # job already in the shortlist must COUNT toward its size quota -- skipping
    # it without counting would over-fill that pool past its intended share.
    for pool, quota in ((small_pool, MIN_SMALL_SLOTS), (large_pool, MIN_LARGE_SLOTS)):
        count = 0
        for job in pool:
            if count >= quota or len(top_matched) >= SHORTLIST_SIZE:
                break
            if id(job) in tier1_accepted:
                count += 1
                continue
            if id(job) in taken:
                continue
            if try_take(job, top_matched, taken):
                count += 1
    # Phase 2: open competition for the remaining slots
    for job in matched:
        if len(top_matched) >= SHORTLIST_SIZE:
            break
        if id(job) in taken:
            continue
        try_take(job, top_matched, taken)

    # Phase 3: TIER1-COMPLETE GUARANTEE (added 2026-09-01, Aneesh's pick).
    # Every tier1_true_match that survived the gates surfaces, rank be damned.
    # Diagnosis behind it: a lifted-cap run showed 676 title matches, 170 at or
    # above the day's cutoff, 40 shown -- and Pinterest's "Manager II,
    # Technical Support Engineer" (tier1, Remote US, $145-300K) at rank 51,
    # alerting Aneesh since 08-07 without ever reaching a shortlist. Same class
    # as the point-patched n8n (08-26, missed cutoff by 3) and Outreach (08-28,
    # by 4) misses; MIN_TIER1_SLOTS only protects tier1 at the TOP of the list.
    # try_take still applies, so the 2-per-company diversity cap and sibling
    # collapse hold -- this cannot let one employer flood the shortlist, and
    # tier1 is ~8% of matches so the overflow is bounded in practice (~5-10
    # entries). Tagged with provenance so a later quality drop is attributable
    # to this change specifically, per the 2026-07-27 widening discipline.
    tier1_guaranteed = 0
    for job in tier1_pool:
        if id(job) in taken:
            continue
        if try_take(job, top_matched, taken):
            job.setdefault("provenance", []).append(
                "tier1_guarantee_over_rank_cutoff")
            tier1_guaranteed += 1
    stats["tier1_guaranteed"] = tier1_guaranteed

    top_matched.sort(key=lambda j: -j["pre_score"])

    # Rank-based provenance: anything past position 25 only exists because
    # SHORTLIST_SIZE was raised 25 -> 40 on 2026-07-27. Tagged after the final
    # sort, since rank isn't knowable per-job earlier.
    for rank, job in enumerate(top_matched, start=1):
        if rank > 25:
            job.setdefault("provenance", []).append(
                f"rank_{rank}_over_old_25_cap")

    stats["provenance_counts"] = {}
    for job in top_matched:
        for tag in job.get("provenance", []):
            key = tag.split("_over_old")[0].split("_was_")[0]
            key = re.sub(r"^age_\d+d", "age_over_21d", key)
            key = re.sub(r"^rank_\d+", "rank_over_25", key)
            stats["provenance_counts"][key] = stats["provenance_counts"].get(key, 0) + 1

    stats["diversity_dropped"] = diversity_dropped
    stats["sibling_collapsed"] = len(sibling_collapsed)
    stats["shortlist_small"] = sum(
        1 for j in top_matched if (j.get("headcount_band") or "") in SMALL_BANDS)
    stats["shortlist_large_or_unknown"] = len(top_matched) - stats["shortlist_small"]

    # Cap borderline at BORDERLINE_SIZE, but reserve slots for ai_wildcard hits
    # first. A plain score-sort-then-slice buries them: ai_wildcard entries
    # often carry a low borderline_score (that's exactly why they didn't clear
    # the generic 2-fragment threshold on their own), so on a busy AI-title day
    # they'd lose every tiebreak against ordinary fragment matches and never
    # reach the output Claude reads — silently defeating the wildcard match in
    # MATCHER.matches_ai_wildcard(). Mirrors the small/large reserved-quota
    # pattern used for the matched shortlist above.
    #
    # Sort the ai_wildcard pool by the real pre_score computed above, not
    # borderline_score (fragment-match count, 1-3 typically — a near-random
    # ranking of actual fit). Fixed 2026-07-10 after Arcadia's "AI Operations
    # Lead" — full score ~112, i.e. would have led the WHOLE shortlist — sat
    # ranked by fragment count alongside noise and was never flagged for
    # priority review. other_pool (non-wildcard borderline) still has no real
    # pre_score computed, so it keeps the old borderline_score sort.
    ai_wildcard_pool = sorted(
        (j for j in borderline if j.get("ai_wildcard")),
        key=lambda j: -j.get("pre_score", j.get("borderline_score", 0)),
    )
    other_pool = sorted(
        (j for j in borderline if not j.get("ai_wildcard")),
        key=lambda j: -j.get("borderline_score", 0),
    )
    reserved = ai_wildcard_pool[:MIN_AI_WILDCARD_SLOTS]
    leftover = ai_wildcard_pool[MIN_AI_WILDCARD_SLOTS:] + other_pool
    leftover.sort(key=lambda j: -j.get("pre_score", j.get("borderline_score", 0)))
    borderline_capped = reserved + leftover[:BORDERLINE_SIZE - len(reserved)]

    # Function-mismatch FYI list: written whole, so stats["function_mismatch"]
    # always equals its length. Until 2026-10-10 it was sorted by company and
    # sliced to 40 in the return below, which on 73-82 hit days (10-05 to
    # 10-09) dropped every company sorting after the 40th line while the stat
    # still counted them. The seen_jobs dedup window is NOT applied here (these
    # are never tracked), so this is the day's full population, ~315 bytes a
    # line. Readers take this list from the top, so the order does the work a
    # cap would: see fyi_sort_key().
    function_mismatch.sort(key=fyi_sort_key)

    # NEAR-WINDOW FYI LIST (added 2026-09-01, Aneesh's pick, alongside the
    # tier1 guarantee above). The next 40 gate-passing jobs below the shortlist
    # cutoff, compressed to one line each. Purpose is visibility parity with
    # Aneesh's LinkedIn alerts, which sample this same population with no rank
    # window: on the diagnosis day 170 jobs cleared the cutoff and 40 were
    # shown, so he kept finding real roles (ranks 41-280) in his inbox that
    # the run had scanned, matched, gated -- and then silently discarded.
    # These are digest one-liners, NOT candidates for scoring or tailoring by
    # default; each entry keeps its url because every digest line that names a
    # role carries its apply link (2026-08-28 rule, no exceptions). Includes
    # diversity-cap casualties (real distinct reqs at over-represented
    # companies); sibling-collapsed duplicates already have their own section
    # and may appear in both, which is harmless.
    shortlisted_ids = {id(j) for j in top_matched}
    near_window = [
        {
            "company": j.get("company"),
            "title": j.get("title"),
            "location": j.get("location"),
            "pre_score": j.get("pre_score"),
            "title_tier": j.get("title_tier"),
            # see the sibling_collapsed note: the key is `apply_url`, not `url`
            "url": j.get("apply_url"),
            "posted_date": j.get("posted_date"),
        }
        for j in matched if id(j) not in shortlisted_ids
    ][:NEAR_WINDOW_SIZE]
    stats["near_window"] = len(near_window)

    return {
        "run_date": run_date.isoformat(),
        "matched": top_matched,
        "near_window": near_window,
        "sibling_collapsed": sibling_collapsed,
        "borderline": borderline_capped,
        "screen_failed": screen_failed,
        "ai_engineer_stretch": ai_engineer_stretch[:AI_ENGINEER_STRETCH_SIZE],
        "function_mismatch": function_mismatch,
        "industry_excluded": industry_excluded,
        "reseen_keys": reseen,
        "errors": errors,
        "stats": stats,
        "capped_companies": {
            company: count
            for company, count in unapplied_counts.items()
            if count >= COMPANY_CAP
        },
        # The walk's read dates. main() saves them to jobs/workday_reads.json and keeps
        # them out of the hits file; poll_lane.py, which only reads, ignores them.
        "_workday_reads": wd_reads if has_walk else None,
    }


def main():
    parser = argparse.ArgumentParser(description="Poll ATS boards for matching jobs")
    parser.add_argument("--date", type=str, default=None,
                        help="Run date (YYYY-MM-DD). Defaults to today.")
    parser.add_argument("--no-fail-memory", action="store_true",
                        help="hold nothing back for an earlier screen FAIL (for a comparison run)")
    args = parser.parse_args()

    run_date = date.fromisoformat(args.date) if args.date else date.today()

    print(f"Polling ATS boards for {run_date.isoformat()}...")
    print(f"Watchlist: {WATCHLIST_PATH}")

    results = poll_all(run_date, fail_memory=not args.no_fail_memory)
    wd_reads = results.pop("_workday_reads", None)
    if wd_reads is not None:
        save_workday_reads(wd_reads)

    # Write output
    os.makedirs(JOBS_DIR, exist_ok=True)
    output_path = os.path.join(JOBS_DIR, f"ats_hits_{run_date.isoformat()}.json")
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2)

    # Print summary
    s = results["stats"]
    print(f"\n=== ATS Polling Complete ===")
    print(f"Companies polled: {s['companies_polled']}")
    print(f"Lane entries skipped (poll_lane.py reads them): {s.get('lane_skipped', 0)}")
    print(f"Total jobs scanned: {s['total_jobs_scanned']}")
    print(f"Title matches (pre-filter): {s['title_matched']}")
    print(f"Top {SHORTLIST_SIZE} by pre-score → output (from {s.get('total_matched_before_cap', s['title_matched'])})")
    prov = s.get("provenance_counts") or {}
    if prov:
        print("Shortlist entries visible ONLY due to the 2026-07-27 filter widening:")
        for k, v in sorted(prov.items(), key=lambda kv: -kv[1]):
            print(f"  {k}: {v}")
    print(f"Borderline (for Claude review): {s['title_borderline']} (of which {s['title_ai_wildcard']} via AI-wildcard)")
    print(f"Dedup skipped: {s['dedup_skipped']}")
    held = results.get("screen_failed") or []
    if s.get("fail_memory") != "on":
        print(f"Held back after a screen FAIL: memory {s.get('fail_memory')}")
    else:
        by = s.get("screen_failed_by_reason") or {}
        print(f"Held back after a screen FAIL: {len(held)} "
              f"({by.get('location', 0)} location, {by.get('pay', 0)} pay)"
              + (f"; first returns {min(h['returns_on'] for h in held)}" if held else ""))
    print(f"Diversity-capped (>{MAX_PER_COMPANY_PER_RUN}/company, dropped from shortlist): {s.get('diversity_dropped', 0)}")
    print(f"Flagged jd_verification_required (risky title, read JD first): {s.get('jd_verification_flagged', 0)}")
    print(f"Function-mismatch demoted (PM/TPM/SalesEng..., digest FYI only): {s.get('function_mismatch', 0)}")
    print(f"Cap suppressed: {s['cap_suppressed']}")
    print(f"Excluded (salary/industry/seniority): {s['excluded']}")
    print(f"  of which dropped by the industry filter (listed in the output): {s.get('industry_excluded', 0)}")
    for j in results.get("industry_excluded", []):
        print(f"    [{j['term']}] {j['company']}: {j['title']}")
    print(f"ATS errors: {s['errors']}")
    if s.get("workday_mirrors"):
        print(f"Workday mirrors: {s['workday_mirrors']}")
    if s.get("workday_walk"):
        print(f"Workday walk: {s['workday_walk']}")
    if results["errors"]:
        print(f"\nErrors:")
        for err in results["errors"]:
            print(f"  {err['company']}: {err['error']}")
    if results["capped_companies"]:
        print(f"\nCapped companies:")
        for co, count in results["capped_companies"].items():
            print(f"  {co}: {count} pending applications")
    ai_wildcard_hits = sorted(
        (j for j in results["borderline"] if j.get("ai_wildcard")),
        key=lambda j: -j.get("pre_score", 0),
    )
    if ai_wildcard_hits:
        print(f"\nTop AI-wildcard borderline hits (now pre-scored — review before finalizing the shortlist, don't just skim):")
        for j in ai_wildcard_hits[:5]:
            print(f"  [{j['pre_score']}] {j['company']}: {j['title']}")
    stretch = results.get("ai_engineer_stretch") or []
    print(f"\nAI engineer stretch candidates (Step 3.5 only, never shortlisted): "
          f"{s.get('ai_engineer_stretch', 0)} after filters, "
          f"{s.get('ai_engineer_stretch_title_hits', 0)} title hits")
    for j in stretch[:5]:
        print(f"  [{j['pre_score']}] {j['company']}: {j['title']} | {j['location']}")
    print(f"\nOutput: {output_path}")


if __name__ == "__main__":
    main()
