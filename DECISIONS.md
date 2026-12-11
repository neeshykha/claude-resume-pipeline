# Decisions and Incidents

The stories behind the rules in `CLAUDE.md`. Each rule there that came out of an incident or a
standing call links to its entry here. Nothing in this file is an instruction: the rule in
`CLAUDE.md` is what governs, and a number here is what was true on the date it names.

Every entry was moved verbatim from `CLAUDE.md` on 2026-09-27. "Above" and "below" inside an entry
point at the old layout; commit `292e4a8` has it.

Add new entries at the bottom with the next D number, and put the one-line rule in `CLAUDE.md`.

## D1. A local commit reached origin within the hour

_From CLAUDE.md, Current Session State._

**A local commit on `main` here is as good as published.** Other sessions commit and push this
branch (the daily run at Step 7, the portfolio routine), so "committed locally, not pushed" lasts
about as long as the next session's push: on 2026-09-19 a local commit reached `origin` within
the hour, carried by an unrelated push. Decide whether something is fit for a public repo when
you commit it, not when you push.

## D2. The tailored JSON became the only resume copy

_From CLAUDE.md, Step 4._

- Save the tailored resume as `tailored/Aneesh_Khan_[Company]_[Role]_data.json` (schema: see `pipeline/pdf_helpers.py` docstring; e.g., `tailored/Aneesh_Khan_Datadog_TAM_data.json`). **The JSON is the single source of truth as of 2026-09-02**: the PDF renders from it and the coverage check reads it. Do not also write a markdown twin; every resume used to be authored twice and every coverage fix applied twice, and the two copies drifted (Cresta, 2026-09-02: 4 fixes as 8 edits, JSON at 11/15 where the markdown read 14/15 on the same phrases). Write a `.md` only if Aneesh asks for one.

## D3. Cover letter opened on a schedule accommodation

_From CLAUDE.md, Step 8._

**OPENER — never lead with a schedule/location accommodation.** Added 2026-08-13 after a rejection for a Technical Support Manager role came back same-day with the letter opening on shifting hours to cover Pacific time. Even when the accommodation is real and easy, putting it in the first sentence means a fast resume-screen reads the gap before it reads any qualification. Make the fit case first; if a JD states a timezone/location requirement Aneesh can meet but doesn't natively satisfy, address it later in the letter (middle paragraph or close) and frame it as a settled fact of how he already works ("My team already spans three time zones; covering Pacific hours is the same muscle, not a new one") rather than a hypothetical adjustment ("Shifting my hours... is a small adjustment"). Not confirmed as the actual cause of that rejection, but the opener structure was wrong on its own terms regardless.

## D4. Python stopped being a conceded gap

_From CLAUDE.md, Step 8._

**Python is no longer one of these (corrected 2026-09-07).** This section previously quoted "Python is a growing area for me" and "I am not a software developer" as the model sentences, and five letters duly reproduced the first one, sent between 2026-04-30 and 2026-07-23. Every one predates the public repos. `skill-regression-harness` and `deflection-audit` are unit-tested Python tools, and `sf-caseops-mcp` is a working MCP server running daily against a live Salesforce org. Their current sizes and test counts live in `portfolio_projects.md` and each repo's README; quote numbers from there, never from this file. "Not a strength yet" over that isn't modesty, it's an inaccurate claim about an artifact the reader can click and check.

## D5. Ramp commitments converged on one sentence

_From CLAUDE.md, Step 8._

- **Name when he'll start, and make it early.** A dated, checkable claim about behavior (he has already begun, or begins before the first conversation) beats any adjective about learning speed. **Do not reuse a fixed sentence for this.** On 2026-09-02 all four letters in one run landed on the identical construction "now rather than after an offer" because this section used to supply that exact phrasing as its example; a mandated move plus a quoted sentence becomes a template across documents, and the per-letter voice gate cannot see it. Vary the construction every time: a start date, a named resource already opened, a first concrete step taken.

Worked example, described rather than quoted (Framer, Engineering Support Lead, 2026-08-20): the letter named the coding gap, committed to starting on Framer's stack before any interview, then re-read the JD's own bar ("enough to read our code and dig in from day one") as a reading bar rather than a writing one and argued that reading a codebase well enough to reproduce and route an issue is clearable. The move is: gap, dated commitment, re-read the requirement, aim at what it actually asks. The sentences that carried it are deliberately not reproduced here; see the bullet above for why.

## D6. Voice gate and the contraction slip

_From CLAUDE.md, Step 8._

**Mechanical voice gate (added 2026-09-01):** run
`.venv/bin/python pipeline/check_voice.py --drafted-now <cover.md>` before rendering.
**Never edit a letter that has already been sent** — the file is the record of what the
employer read, and editing it makes the archive disagree with the submission. The script
labels each letter's stage. Note `surfaced` does NOT mean unsent: it means no confirmation
was matched, and two letters read `surfaced` on 2026-09-01 while already sent.
Only `--drafted-now` (letters the current run authored) is safe to edit without asking. It checks the
contraction ratio, the em-dash cap, and sentence-length uniformity, and exits 1 on failure.
**Contractions are the one that keeps slipping.** Aneesh's own letters run 5–15 contractions
with zero expanded forms; every letter written on 2026-08-28 inverted that, Brown & Brown
worst at 0 against 13 ("I have never", "I did not", "does not make me", "is not a logistics
problem"). No single sentence looks wrong, so it survived six letters undetected — the tell
is only visible in aggregate, which is why it is a script and not a habit. The daily pipeline
runs this plus an `avoid-ai-writing` detect pass at Step 4.5.

## D7. furthest_stage and the lost interviews

_From CLAUDE.md, Tracking files._

**`furthest_stage` landed 2026-08-27, and the bug it fixes had been silently destroying data
since the file existed.** `outcome` is a single TERMINAL-state column, so a role that reached an
interview and was then rejected ends up reading `rejected` and the interview is gone. Aneesh said
he was sure he'd had more interviews than the tracker showed; he was right. An audit that day
found **six interview-stage events, of which only two appeared in `outcome`** — the other four
survived only as free text in `notes` and had to be recovered by regex. Interview rate was
therefore uncomputable from the schema, which meant the pipeline was systematically understating
its own conversion. This is a strictly worse failure than the `jd_coverage_pct` problem below:
that metric merely has no variance, this one erased its own history.

**Empty means NOT RECORDED, not "never interviewed"** — the same three-state discipline as
`hard_req_cap_trigger`. The 233 rows that predate the column stay blank on purpose. Do NOT
backfill them to "no interview": "nobody checked" and "checked, never interviewed" are different
facts, and conflating them is precisely what made `outcome` useless here. Populate it going
forward whenever a stage is confirmed, and set it alongside any `mark_outcome.py` run that records
an interview, assessment, or offer.

## D8. Conversion audit columns

_From CLAUDE.md, Tracking files._

Columns 11–13 landed 2026-08-01 from the conversion audit (SESSION_STATE 2026-08-01):

- **`surfaced_date`** — when the pipeline first surfaced the role, written once by
  `update_tracking.py` and never updated. It exists because `applied_date` meant two different
  things depending on stage, and `mark_applied.py` overwrote it on promotion, destroying the only
  record of how long a role sat unsent. Backfilled from `seen_jobs.json → first_seen_date` by
  `backfill_surfaced_date.py` (147 of 168 rows recovered; the 21 blanks are confirmation-backfill
  rows the poller never saw, left blank rather than guessed). `age_report.py` reads this column.
- **`unmet_hard_reqs`** — count of JD hard requirements that cannot be honestly claimed. This is
  the intended replacement for `jd_coverage_pct` as a readiness signal. Populate it at Step 6
  from the genuine gaps already identified during tailoring.
- **`vendor_tool_named_in_jd`** — the incumbent AI/support tool the JD names, when it names one
  (`Intercom/Fin`, `Forethought AI`, `Zendesk`). Blank when the JD names none. Recorded to test
  whether vendor mismatch is a recurring rejection cause; at n=2 it is a hypothesis, not a finding.

## D9. hard_req_cap_trigger

_From CLAUDE.md, Tracking files._

**`hard_req_cap_trigger`** landed 2026-08-21, from a finding by `audit_scores.py`. The
HARD-REQUIREMENT TIER CAP demotes a role to light tier on a stated years-minimum in a function
Aneesh has zero years in, or a requirement the JD calls non-negotiable. `unmet_hard_reqs` cannot
express that — it counts *every* disclosed gap, and most are soft ("no fintech domain") — so
nothing could tell a correctly-capped row from a missed one, and 10 rows were stuck as an
unresolved review queue. One role from 2026-08-21 is the clean case: 2 unmet hard reqs *and* full
tailoring, entirely correct, because that JD states no years minimum at all.

Three states, and the distinction is load-bearing — `outcome=null` already taught this tracker
what happens when one value means both "no" and "never recorded":

**Empty is not "no cap."** Populate it at Step 6 whenever you set `unmet_hard_reqs`; write `none`
rather than leaving it blank, because blank is what an unrecorded row looks like. The 219
pre-existing rows stay empty (backfilling means re-reading 219 JDs) and `audit_scores.py` falls
back to reading their notes, labelling that inference as a guess.

## D10. Outcome-data epoch

_From CLAUDE.md, Tracking files._

**2026-07-28 is the outcome-data epoch. Do not audit, reconcile, or reason about `applied` rows
that predate it.** The Gmail `+jobs` forwarding filter (Step 0.5) went live 2026-07-28; before
that date nothing could confirm a send, so `stage=applied` on an older row is self-reported and
often just means "tailored." Established the hard way 2026-08-20: one role sat at
`stage=applied` since 07-20 with `applied_date == first_seen_date == the tailoring date`, and
Aneesh confirmed he had never submitted it. Other pre-epoch rows are likely wrong the same way.

## D11. source_channel and schema drift

_From CLAUDE.md, Tracking files._

`source_channel` is `pipeline`, `user_surfaced`, `referral`, or `linkedin`. It exists because an
application submitted through an employee referral was indistinguishable from a cold
ATS apply, and those convert at very different rates. Vocabulary lives in `KNOWN_CHANNELS`
(`repair_outcomes.py`); add there first or the migration will treat the row as drifted.

**This schema is duplicated in two places on purpose** (`OUTCOMES_HEADER` in
`update_tracking.py`, `CANONICAL` in `repair_outcomes.py`). Change both together, then run
`.venv/bin/python pipeline/repair_outcomes.py --apply` to migrate. Schema drift here is not
cosmetic: `mark_applied.py` silently skips any row whose column count differs from the header, and
a 2026-07-28 audit found 32% of the file invisible to promotion for exactly that reason.

## D12. jd_coverage_pct has no variance

_From CLAUDE.md, Tracking files._

whether Aneesh clears the hiring manager's bar. An AI Optimization Specialist role scored
~111 with 15/15 coverage and was rejected at the recruiter screen over unlisted Intercom/Fin
experience.

The 2026-08-01 audit established that this is a **variance** problem, not a small-sample problem,
which is a stronger claim than the earlier caution made: **22 of 26 applied rows with coverage
recorded (85%) sit at >=93%, and 15 of 26 (58%) are exactly 100%.** The metric is
range-restricted by construction, because Step 6 targets >=80% and the second-pass rule pushes it
higher. A number the process optimizes to a target cannot explain variation in outcomes at ANY
sample size, so no amount of additional outcome data will rehabilitate it. That role at 15/15 was not
an anomaly needing explanation; it was the modal value.

## D13. Config-driven title matching

_From CLAUDE.md, Pipeline Routine._

Title matching is config-driven as of 2026-07-09: `poll_ats.py` builds its matcher at runtime from `watchlist_companies.json → _title_scoring_tiers` + `_poller_config` (stemmed-token matching, so word-form and word-order variants match automatically). To teach the poller a new title, edit the JSON; `poll_ats.py` carries no title lists, endpoints, or scoring numbers of its own. Whole TIERS are also discovered dynamically: any `_title_scoring_tiers` key starting with `tier` (except the specially-handled `tier2b_ai_wildcard`) is loaded automatically. That was a hardcoded 4-tuple until 2026-07-28, which silently made the newly added `tier2c_tooling_systems` match nothing despite this paragraph promising otherwise. After ANY hand edit to `watchlist_companies.json` or `enrollment_candidates.json`, run `.venv/bin/python pipeline/validate_config.py` (syntax + schema check). The daily run also runs it at Step 1-pre, and `poll_ats.py` refuses to poll against a malformed watchlist.

## D14. Score audit and rule changes that raise scores

_From CLAUDE.md, Scoring Guardrails._

**These guardrails are checked mechanically after the fact.** `pipeline/audit_scores.py`
re-derives every recorded score from this rubric and flags ones the rubric could not have
produced, plus rows still carrying a bonus a later rule change retired. It runs report-only
at `daily_task_prompt.md` Step 6 item 4 — the spec for it lives there, not here. Relevant when
editing anything below: **changing a rule does not rescore the rows already recorded under
it**, so a guardrail edit strands the existing queue until `--sweep-drift` reconciles it.
**But `--sweep-drift` only ever SUBTRACTS a retired bonus** (see `sweep_drift()`), so a rule
change that RAISES scores leaves the queue under-scored with nothing to reconcile it. The
2026-09-07 freshness-band change is the first of that kind; it happened to strand zero rows,
but only because just 6 of 265 rows record a parseable posting age in `notes` at all. Measure
the affected rows by hand when a rule moves scores upward.

## D15. Vertical bonus and the hand-curated tooling list

_From CLAUDE.md, Scoring Guardrails._

1. **Count the vertical bonus ONCE.** A watchlist company's `score_bonus` in
   `watchlist_companies.json` IS that company's complete vertical bonus — do **not** add a
   separate generic "+20 AI/ML" or "+20 tooling" on top. Read `bonus_reason` to see which
   vertical it encodes. As of 2026-07-29 there are three cases:
   - `20` + "AI/ML platform" — AI-native company (55 companies)
   - `20` + "Developer/infra tooling" — the company's product is a tool: devtools, dev infra,
     observability, security tooling, data/API platforms (19 companies). Added after Aneesh
     named tool creation and maintenance as his primary interest, AI co-equal secondary.
   - `30` + both — genuinely both, already pre-clamped at the +30 cap (9 companies)

   For a non-watchlist company with no config bonus: +20 once if AI-native, +20 once if a
   tooling company, +30 if clearly both. Never a config bonus and a manual one together.

   **The tooling list is curated by hand and must stay that way.** A keyword pass over the
   `reason` text was tried on 2026-07-28 and produced ~40% false positives in both directions
   ("deployment" matched every AI-application company; "iam" substring-matched inside "Miami")
   while missing LaunchDarkly, 1Password, Vanta, Expel, LogicGate, and Chainguard entirely.
   To classify a new company, edit its `score_bonus`/`bonus_reason` directly.

   **This rule is about free text, not about publisher-assigned taxonomies.**
   `poll_builtin.py -> INDUSTRY_ALLOW` (added 2026-09-04) does classify companies, but it
   reads BuiltIn's own closed 94-tag industry vocabulary with set membership — no substring
   matching, no inference from company names, and the tag split itself was curated by hand
   exactly as this guardrail asks. Measured on the 771 companies in the configured slices:
   0% false negatives against the 33 that are already hand-curated onto the watchlist, and
   ~10% false positives on the blocked set. That is a different mechanism from the 2026-07-28
   keyword pass, and its numbers are recorded on the constant. It does NOT feed scoring — it
   gates queue admission only, so a miss costs a lead, never a wrong score.

## D16. Unpollable companies score low

_From CLAUDE.md, Scoring Guardrails._

4. **Unpollable companies can never earn the watchlist +10, so their scores read ~10 points
   low. That is a rubric artifact, not a fit signal.** The watchlist bonus requires enrollment,
   and enrollment requires a supported ATS board. A company with a self-hosted careers site
   (Framer, Alston Construction) or an unresolved Workday tenant is structurally barred from it
   no matter how good the role is. The penalty usually compounds: these companies also tend not
   to publish salary (+5 instead of +8/+10) and score lower on source quality (+8 vs. +10 for
   Greenhouse/Lever), so the same role can land 5–12 points below an identical one at an
   enrolled company.

   Do **not** invent a compensating bonus, and do not enroll a company just to unlock it. Handle
   it in the read instead: when a role sourced from `_blind_spot_companies`,
   `_unpollable_backlog_companies`, or a rejected-as-unpollable entry lands near a tier
   threshold, say so in the digest ("scored 94; ~10 of that gap is the unearnable watchlist
   bonus, not fit") and use judgment on the tier rather than deferring to the number. Documented
   2026-08-20 after a self-hosted company's Engineering Support Lead role scored 94 against an enrolled company's 98 while
   matching its JD responsibilities more closely; 7 of those points were watchlist, salary
   disclosure, and source quality rather than anything about the work.

## D17. Tier 2c and the narrow-admin demotion

_From CLAUDE.md, Target Roles for Reference._

Added 2026-07-28. Aneesh's stated PRIMARY interest is building and maintaining tools, with AI
co-equal secondary. Backed by real resume content: 25+ Salesforce Flow automations, Service Cloud
admin, the Maven AGI deployment, and the CES/QA tooling he built.

**Narrow platform-administration variants are DEMOTED as of 2026-08-28.** The governing rule is
Aneesh's own: *"it's the narrow admin work I don't want."* **The line is ALTITUDE, not domain:**
own a function (build the tooling, run adoption, decide what the system does) versus be someone's
platform administrator (configure the tool, work the queue, hold the cert). Use that test on
titles the list has not seen yet; full statement lives in the career-narrative skill's
Target-Role Criteria. Analyst level is fine and this is not a seniority rule — he applied to
a "Sr. Business Systems Analyst" role (106) unprompted; the *administrator* rung is the one he
declines. A "Manager" in the title does not rescue a role either: check the responsibilities.

The demoted titles stay in the tier2c list so they still match and surface, but `_poller_config →
function_mismatch_titles` now demotes them to digest FYI lines: `GTM Systems`, `Go-to-Market`,
`Revenue Systems`, `Sales Systems`, `Salesforce Administrator`, `Salesforce Business Systems`,
`CRM Administrator`, `Applications Administrator`.
Aneesh prompted the review by reading the Baseten GTM Systems Manager JD and saying it looked
very different from what he does. He was right, and his own history said so: **every
GTM-qualified or Salesforce-admin-titled systems role the pipeline ever surfaced went unsent
(0 of 5), and every systems role he did send lacked that qualifier (3 of 3)** — including
a security company's "Sr. Business Systems Analyst, Go-to-Market" role at 116, the second-highest score in
the tracker. Four of the five unsent ones got full tailoring *with a cover letter*, so this was
burning the pipeline's most expensive artifact about once a week.

Two things that make this a real finding rather than a small sample: the discriminator is NOT
the hard-requirement cap (the Business Systems Analyst role was capped to light tier and he applied anyway;
the Go-to-Market one carried `hard_req_cap_trigger: none` at priority tier and he did not), and the original tier2c
note assumed **the salary floor would screen the Salesforce-admin end out on its own**, which
fails at AI-native companies paying $160K–$200K for that work. The distinction underneath:
Service Cloud and Sales Cloud are the same platform and different jobs. Verified against the
live matcher (5/5 demoted, 0/3 sent roles affected, 0/7 controls affected); reverting is a
one-line delete per pattern.

## D18. WebSearch rotation and the BuiltIn sources

_From CLAUDE.md, Supplemental WebSearch Sources._

**These sources are ROTATED as of 2026-08-23, not run exhaustively.** Run
`.venv/bin/python pipeline/websearch_rotation.py` after ATS board polling: it selects the
`rotation_per_run` daily sources with the oldest `last_run` and prints their queries, then
`--mark` records the ones that actually ran. Full spec and rationale:
`pipeline/daily_task_prompt.md` Step 1c. The short version: 16 sources a day competed with JD
retrieval and kept getting skipped wholesale (zero ran on 2026-08-21, four on 2026-08-23), and
these sources discover *companies* rather than perishable reqs, so a ~3-day cycle costs almost
nothing. The JSON block is still the source of truth for the queries themselves — don't
hardcode a query count here (it drifts). As of 2026-06-25 the active set is:
1. **BuiltIn Atlanta** — Atlanta mid-size tech (title terms broadened). **BuiltIn Remote was
   disabled 2026-09-03**, superseded by `pipeline/poll_builtin.py`, which walks BuiltIn's
   COMPANY directory instead of dorking `site:builtin.com/job` for individual roles (see
   `daily_task_prompt.md` Step 1d). BuiltIn Atlanta stays active because it is not fully
   subsumed: the feeder yields companies that still need a resolvable board, so a live
   Atlanta role at a company whose board never resolves reaches the pipeline only through
   the role-level dork. This was a judgement call made without data: `channel_stats.websearch`
   aggregates every dork into one counter. As of 2026-09-07 the raw `source` string is carried
   from `pending` onto `enrolled`/`rejected`, so per-source yield becomes measurable off
   `enrollment_candidates.json` once a few weeks of entries accumulate — re-test then whether
   this dork earns its rotation slot. The feeder carries TWO
   company-level gates as of 2026-09-04: `TARGET_FUNCTIONS` (is it hiring in a support-ops
   function?) and `INDUSTRY_ALLOW` (is it a technology company at all?). The second was added
   after the first, alone, queued a car wash, an animal shelter, a bubble tea chain, and a
   real-estate operator. `--no-fit-gate` turns it off to re-measure recall.
2. **Wellfound** — early-stage startups nationally, filter to Atlanta
3. **AI-Titled Roles** — novel AI-prefixed titles (tier2b wildcard)
4. **Ashby / Greenhouse / Lever Boards - Target Roles** — discover companies off the watchlist on each ATS host
5. **AI-Native & AI-Safety Orgs** — vertical/company discovery (catches FAR.AI-type orgs whose fitting roles may be titled differently)
(Hypepotamus remains `disabled` — JS-rendered, not pollable.)

## D19. Harvest layer and ATS coverage

_From CLAUDE.md, User-Surfaced Finds Protocol._

**The 2026-07-02 standing decision here is SPENT, not open.** It said a third WitnessAI-class
miss triggers building the ATS directory-harvest layer. That fired, and the layer was built:
it is `pipeline/harvest_ats.py` (name → slug candidates → live board → fit-space scoring →
auto-enroll at low priority, plus `--prune` for dead boards). Do not re-raise it, and treat
any memory entry describing that build as un-greenlit as stale on that point.

The successor question, live as of 2026-09-03: **does the harvest layer reach every ATS the
poller does?** It does not, and the gap hides itself — a company on a poller-supported but
harvester-unknown ATS gets written to `rejected` with `unpollable: true`, which is both wrong
and self-suppressing, since that flag is what stops it being re-checked. Upwind Security sat
there on Comeet, an ATS `poll_ats.py` had read since 2026-08-20; fixed 2026-09-03 by
`probe_comeet`, which resolves a Comeet board from the company's own careers page because
Comeet has no slug to guess. **SmartRecruiters closed 2026-09-03** the same way: slug-addressable,
so it needed only a `probe()` branch, but the branch has one non-obvious requirement. That API
answers 200 with `totalFound: 0` for a slug that does not exist rather than 404ing, so the probe
returns `None` (no board) and never `[]` on an empty result. Returning `[]` would route into
`_confirm_empty`, whose re-probe gets the same confident 200 and would therefore *confirm* a slug
collision and write a wrong ats/slug onto a company's permanent record; that is the failure a
2026-08-28 sweep hit when it reported ten resolved companies that were all collisions. It probes
last among the cheap ATSes for the same reason. Paylocity is still uncovered and unfixable by
name (GUID-addressed). `prune()` still skips SmartRecruiters on purpose: that audit splits
dead-404 from resolved-empty, and this probe collapses both into `None`. **When adding an ATS
adapter to `poll_ats.py`, check whether `harvest_ats.py` can discover it too — the two keep
separate ATS lists and nothing syncs them.**

## D20. Comeet and Rippling adapter variants

_From CLAUDE.md, User-Surfaced Finds Protocol._

**Two 2026-09-11 fixes share a shape worth recognizing: the adapter was already there, and one
company's variation on the ATS defeated it.** Comeet has a third embed shape, the JS API
(`COMEET.init({ token: '...', 'company-uid': '...' })`, found on alice.io), and it failed twice
over: none of `COMEET_MARKERS` appeared on that page, and the quoted, hyphenated `company-uid` key
is unreachable by the loose `\buid\s*[:=]` pattern. `harvest_ats.py` now reads that shape from
inside the init object only, so a stray analytics `token:` cannot pair with anything, and
`pipeline/test_comeet_credentials.py` covers all three shapes plus the marker gate the loose
patterns depend on. Rippling boards can point at the company's own domain, which redirects
`ats.rippling.com/{slug}/jobs` away and leaves no `__NEXT_DATA__` to scrape (Nutrient); both files
now fall back to `_endpoints.rippling_board_api` when, and only when, the listing lands off
ats.rippling.com, sharing `poll_ats.rippling_api_items` so a multi-location posting collapses to
one item identically on both sides. The fallback is deliberately not the primary path: that API is
undocumented, and an unknown slug still 404s on the listing, so the harvest slug walk never reaches
it.

## D21. Duplicate enrollment records

_From CLAUDE.md, User-Surfaced Finds Protocol._

**A duplicate record in `enrollment_candidates.json` is a correctness bug, not clutter (fixed
2026-09-11).** `harvest_ats.py` superseded a stale `rejected` record only when it carried
`timed_out`; every other rejection path appended, so re-probing a company that already had a
rejection left two records with nothing to arbitrate between them. The stale one can carry
`unpollable: true`, which is both the flag that stops a company being re-checked and the input to
the weekly punch list, so a re-probe that RESOLVED the board left the company still reading as
unpollable: Nutrient, 2026-09-11, whose Rippling board became reachable the same day the
custom-domain fallback landed. `with_provenance()` now retires any older record for the same name
in the bucket it is writing to, folds `PROVENANCE_FIELDS` and `CARRY_FIELDS` forward, and writes a
`superseded_note` that names a falsified `unpollable: true` explicitly rather than summarising it
away. `weekly_report_surfaced` carries forward only onto another unpollable record, since
suppressing a repeat punch-list entry is the only thing it does.

Three dispositions, and the differences are load-bearing:

1. **Within a bucket, REPLACE.** One company, one record in `rejected`; one in `enrolled`. The
   newer probe is the better evidence, so its fields win and the old one's fill the gaps.
2. **An enrolment NEUTRALIZES that company's rejections in place, never deletes them.** The
   rejection is the only account of why the company was ever turned away and the `enrolled` entry
   has no field to hold it, so `unpollable` and `recheck_if_resurfaced` go false, the reason gets
   a `SUPERSEDED <date>` preamble, and `superseded_by_enrollment` is stamped. This is exactly the
   disposition Aneesh applied by hand to Affirm, Brown & Brown, and Reputation; it is automatic now.
3. **A rejection for a company already enrolled or on the watchlist is SUPPRESSED and printed.**
   This script never removes a watchlist entry (`--prune` owns de-enrolment and is report-only), so
   such a record can only misdescribe the live state. Bluehost spent 2026-09-08 to 09-11 enrolled
   at workday/web while carrying a timed-out rejection with `recheck_if_resurfaced: true`: an
   instruction to re-probe a company already polled daily. Reachable only via `--names`, which
   bypasses the already-known skip.

`validate_config.py` warns on both duplicate shapes. That is the guard for the other writers of
this file and for hand edits, neither of which the `harvest_ats.py` fix reaches.

## D22. Boundary-based location matching

_From CLAUDE.md, User-Surfaced Finds Protocol._

**Location matching in `poll_ats.py` is boundary-based as of 2026-09-11.** It was plain substring
matching, and that was wrong in both directions: `LOCATION_EXCLUDE` killed "Remote - Indiana"
("india"), Milwaukee/Waukesha/Waukegan ("uk"), and "Remote - New Mexico" ("mexico"), while
`LOCATION_INCLUDE` passed "Minsk, Belarus", Cyprus, and Mauritius on the "us" inside the country
name and `US_SPECIFIC_INCLUDE` rescued "Jerusalem, Israel" on the "usa" inside Jerusalem.
`_boundary_pattern()` compiles each list into one alternation matched at non-alphanumeric
boundaries; it uses lookarounds rather than `\b` because a period has to count as a separator on
both sides, which `\bu\.s\.\b` cannot do at the end of "Remote U.S." (`harvest_linkedin.py`'s
`has_us` still carries that bug). Boundaries alone do not save "New Mexico", so
`LOCATION_LOOKALIKES` blanks it out before the exclusion scan and only there, since the include
scan still needs the real string; that mirrors `harvest_ats.US_LOOKALIKES`. Genuinely ambiguous
city names are deliberately NOT exempted: Dublin, Paris, Berlin, and Toronto each name a real US
town AND the non-US city the exclude list is aimed at, and this filter cannot read state context
to tell them apart. Measured over 373 generated location strings the change flips exactly four,
all of them non-US locations that used to read as US. Cases live in `test_tier3_gate.py →
POLL_CASES`.

Two consequences worth knowing. "remotely" is now an explicit `LOCATION_INCLUDE` entry, because a
trailing suffix is the one form the "remote" term no longer reaches. And a bare "Milwaukee, WI"
still returns False, as do Minneapolis, Columbus, and Phoenix: `LOCATION_INCLUDE` is a curated
18-city list with a default-exclude behind it, so an on-site role in any unlisted US city is
dropped. That is a coverage gap, not the substring bug, and Aneesh scoped it out on 2026-09-11.
Adding state names and USPS codes is the fix whenever it becomes worth the wider intake.

## D23. Per-posting country stamps

_From CLAUDE.md, User-Surfaced Finds Protocol._

**Per-posting country fields are read and stamped as of 2026-09-11 (`pipeline/countries.py`).**
The three location gates read one string, and until now the only way that string could say
"not the US" was `NON_US_MARKERS`, a hand-kept list of countries, regions, and cities. Several
ATSes return a structured country per posting (Comeet `location.country`, SmartRecruiters
`location.country`, Ashby `address.postalAddress.addressCountry`, Lever `country`, Workable
`country`, Paylocity `JobLocation.Country`), and ignoring it is what made Dot Compliance's Canadian
role read "Montreal, Remote" and forced "montreal" onto the marker list by hand. `parse_location`
and the harvest probes now append a `(non-US: Canada)` tag when the field resolves to a non-US
country, and `us_reachable`, `tier3_location_ok`, and `location_relevant` check for that tag first
and answer False outright, dual-region rescue included. Two rules keep it safe: a US, absent, or
unrecognised country stamps nothing (Upwind returns `country: ""` on real Chicago and Dallas
postings, and appending "United States" to a US string would move every on-site role into the
+20 scoring bucket), and `GE`/`GS` stamp as the bare code because "Georgia" is an Atlanta hint.
Property checks at the bottom of `test_tier3_gate.py` re-derive both rules.

**Rippling is the one adapter left with a country field it does not read, and that is a
decision rather than an oversight.** Its two paths disagree in shape: the listing page carries
`locations[].country`/`countryCode`, the board API carries it inside `workLocation`, and
`rippling_api_items` collapses both to a name-only list because one posting can hold six
locations (Nutrient's Workflow Support Engineer across six LatAm countries). Stamping it needs
the country carried through that collapse plus an all-locations-non-US rule, which is a
different change from the one-line stamp the other six took. Greenhouse, JazzHR, and Workday
return no country at all, and Pinpoint's `location.province` merely sometimes holds one
("United Kingdom"), which is free text, not a field. So `NON_US_MARKERS` is still the only
signal for those and for the LinkedIn grader: the stamp shrinks what the blocklist has to
cover, it does not retire it. Leave "montreal" where it is.

## D24. Workday locations and pagination

_From CLAUDE.md, User-Surfaced Finds Protocol._

**Workday "N Locations" postings are resolved from the detail endpoint (fixed 2026-09-14).**
The list view gives no city for multi-site roles, and `fetch_workday` stashed those as
"Unknown", which `location_relevant` keeps as neutral; NVIDIA's UK, Munich, and Bengaluru
architect roles leaked into `ai_engineer_stretch` that way, and the same path fed matched and
borderline. A census of 46 boards found 25% of postings in that shape. `parse_location` now
reads `jobPostingInfo` for them (after the title gate, one cached request shared with the
start-date resolver), joins primary + `additionalLocations`, and stamps the primary's country
unless an alternate names the US, since Workday's country field describes the primary only.
On a failed detail read the externalPath segment is used to exclude, never to include: a US
segment the gate can't read ("Louisville KY") stays Unknown. One consequence: a multi-location
US posting whose every location is an unlisted city now drops, same as its single-location twin
under the curated-city gap below. `harvest_ats.py`'s Workday probe still scores "N Locations" as
not US-reachable, which under-admits rather than leaks; not fixed.

**Workday boards were read 40 deep, not 200 (fixed 2026-09-11).** Workday reports the board's
real `total` only on the offset-0 response; later pages answer `total: 0`, and `fetch_workday`
re-read it every page, so the loop ended after page two on every board (JLL 40 of 2000, Stord 40
of 98). It reads `total` once now and treats a short page as the last page. The cap is
`WORKDAY_MAX_POSTINGS`, raised 200 to 1000 on the same day from a measurement across all 46 live
boards: 200 left about 230 fresh title+location matches unread, including a tier1 at Salesforce
#400; 1000 leaves about 18 for 641 requests a run. `pipeline/test_workday_pagination.py` simulates
both the total-once behaviour and the cap with a fake session, no network.

## D25. Queue-vs-Gmail check

_From CLAUDE.md, Job Search Dashboard._

**Queue-vs-Gmail check, 2026-09-19.** Aneesh asked whether queued roles had already been sent.
All surfaced rows were checked against employer and ATS email since 2026-06-01. Result: the
confirmation sync was wrong on ONE row. One employer's Workday rejection went to his
other address rather than the `+jobs` alias, so Step 0.5 never saw it; recorded via
`mark_outcome.py`. He applies only through the aliased address from here on and called the
miss a one-off, so **no change to Step 0.5 was made or is wanted.** Two other apparent misses
were false alarms that came from matching on company alone: a second, unsent req at a company
where a similarly titled req was already `applied`, and a new req at a company whose earlier
same-title req was already `rejected` (the row's own notes said so). Lesson for the next check
of this kind: compare against the tracker row's URL and notes before calling anything a miss.
Two rows stayed unresolved because the employer emails never name the role; left alone at his
call.

## D26. Why the JD screen fans out

_From CLAUDE.md, JD Screen Fan-out._

The daily run now reads every shortlist JD instead of only the 3-4 it picked from listing
data (924 matches -> 49 shortlisted -> 4 tailored on 2026-09-24, most of the 49 never read).

## D27. Why assisted apply exists

_From CLAUDE.md, Assisted Apply._

Built 2026-08-28 after a Workday application form was abandoned mid-way. Aimed at the
high-effort ATSes (Workday, Paylocity, Taleo, iCIMS) that make him retype his whole work
history after an upload, which is a plausible contributor to the 38% send rate and
31-day median at `stage=surfaced`.

## D28. The ramp line converged again

_Added 2026-09-29._

Of the letters written in the first two days after the 2026-09-27 restructure, five carried a
ramp commitment, and four used the same construction: "I'll [work through a named resource]
before a first conversation" (or "before a first interview"). Only one varied it ("This week I'm working
through..."). That's the 2026-09-02 failure from D5 again, and the likely seed was the rule's own
parenthetical, "(he has already begun, or begins before the first conversation)": a quoted
example turned into the default sentence. The rule now lists kinds of commitment without an
example phrase and asks for a check against the last five letters. The four promises also named
specific training or reading, which a sent letter holds him to, so the rule now says to promise only work
he'll actually do.

## D29. Why tailoring got a fixed brief and one fit check

_Added 2026-10-09._

On the 2026-10-09 run the five Fable writers were 54% of the run's cost. Each sent 14 to 28
requests and made 46 to 101 tool calls, re-reading its whole conversation every time; the
writing was a few percent of that. No prompt named the files to read, so each writer listed
`tailored/` and read 8 to 13 earlier files. Nothing in `pipeline/` counted pages: all five
first-draft resumes rendered to three pages, two writers never checked, and both of those
reached `tailored/apply_now/` at three. Two writers opened on the same story, and the
orchestrator reworded two summaries after the writers returned and re-rendered with no page
count. The `avoid-ai-writing` pass didn't run on 2026-10-08 or 2026-10-09.

The fix kept Fable writing every word and removed the hunting and the loop: a fixed brief,
budgets up front, and `fit_check.py`. A Fable review before install found that a full-tier
package with no letter passed as light tier and that a reused stem could overwrite a sent
package before any guard ran; the tier marker and `--claim` came from that. Only about 150
of 377 tracker rows named a PDF at the time, which is why `--claim` also looks at
`tailored/` and why Step 6 now requires the filename in `notes`.

## D30. Three false title matches

_Added 2026-10-09._

A one-off sweep of non-software Atlanta employers ran its titles through the live matcher, and
three matched that shouldn't have: "General Manager, DC Operations" (tier2d, because `_stem`
cut "generalist" down to "general"), "Technical Sales Support Manager" (tier 1 through
"Technical Support Manager"), and "Director, Engineering & Operations Support" (tier 1 through
"Director of Support Operations"). Each was measured against all 85 hit files, the LinkedIn
card files, and the enrollment queue before anything changed. The first had never fired in
pipeline data. The second had graded one LinkedIn card tier 1. The third's shape, "X Operations
Support", had put two roles on the shortlist for 12 run-days through the tier-1 guarantee and
graded four card titles tier 1, three of which queued a board probe.

The fixes: "generalist" is kept whole in `_TOKEN_ALIASES`, and "operations support" and "sales
support" joined the hard-exclude list, since the softer lists can't reach a tier-1 match. Two
things were left alone on purpose: the "Ops Support" spelling, where the title doesn't say
whether the role is wrong, and the "ist" suffix rule itself, because dropping it would also
undo the strategist/strategy collapse.

The same scan showed a larger class this didn't touch. Tier 1's override of the "product
manager" exclusion put four PM roles on the shortlist about 60 times in four weeks.

## D31. The industrial lane and what was measured first

_Added 2026-10-10._

The 2026-10-09 sweep in D30 found roles in Aneesh's line at building-technology and materials
employers the pipeline had never shown him, and he picked a narrow lane of eight employers over a
broad one. Before anything was enrolled, each board was tested against the adapters the poller
already has, and each proposed title and guard term was measured on the lane boards and on the
595 watchlist boards that answered that night (50,092 postings).

The measuring changed the plan in three ways. Only three of the eight boards were readable as
they stood: two Workday boards, and a SuccessFactors rss feed whose 1,813 postings had outgrown
a 1,000 cap in no date order, so the cap was reading a fixed 55% of it. A fourth, a
SuccessFactors urlset board, reads 60 of 283 at its cap and stayed on the manual list with the
four that have no adapter. The six "missing" titles turned out to matter little: as review-only
entries they would have surfaced one lane role and four watchlist lines that day. The guard
mattered more. The three polled boards produce 75 title-gate hits, 31 of them field engineers,
and five per-company `role_exclusions` terms cut 41 without touching any of the 14 roles a hand
read of the same boards had kept. Applied to the whole watchlist, the same terms would have cut
63, 27, and 39 titles that surface today, tier 1 and tier 2 matches among them, which is why the
guard is per company.

Why a lane of its own rather than plain enrollment: the rubric already pays these employers
well. Atlanta location, pay, and 20 to 25 company points put a wrong-function title near 75 on
structure alone, three points under light tailoring. Step 3.6 therefore gates on location and
on a JD read, caps its own digest section, and keeps lane roles out of Step 2.

Left alone on purpose: adapters for the four manual boards and the urlset cap, field-service
and shop-service titles, any new bonus, and a second stem collision the sweep exposed. One lane
employer's subsidiary is named "Automated Logic", which stems to the same token as "Automation",
so any of its titles that also says Manager matches tier 2c "Automation Manager". The guard
catches most of them by other words; the stem rule itself was not touched.

Two things the measuring missed, found the same day by running the real `poll_all()` on the
three lane entries instead of replaying its title gate. First, counting title-gate hits is not
counting what a run sees: the shortlist cutoff sat at a pre-score of 54, and low-priority
enterprise entries mostly pre-score under it, so only one of ten lane title matches in metro
Atlanta or remote cleared it. Step 3.6 reads `near_window` for that reason and names the limit.
Second, the replay had skipped the poller's description filter as negligible. It is not: the
filter is a substring match that includes "defi", so a posting whose description says "define"
or "defined" is dropped as crypto on any board whose feed carries descriptions. That removed 104
of 1,805 postings on the SuccessFactors board, three lane title matches among them. The filter
was left as it was and flagged for its own fix.

The lane-only poll followed that evening: `pipeline/poll_lane.py` runs the same `poll_all()` on
each lane entry alone and writes its own file. Its first clean dry run found 32 candidates on
the three boards, 14 of them in Georgia or remote, where the main hits file would have carried
two. Building it turned up three more things. The SuccessFactors feed is one 31 MB response, and
twice in an hour it dripped for 11 and 27 minutes before failing, because the adapters' timeouts
bound the gap between bytes and not the whole read; the helper gives each board 150 seconds of
wall clock for that reason, and the main poll has no such bound. `fetch_jd.py` returns only
section headings for that same board, so its candidates can be found but not yet read. And the
low-priority lane entries were not quiet in the main poll: on that day's pre-scores about four
lane roles would have sat in the main shortlist at a cutoff of 54, three of them in other
states, each taking a slot and a JD card for a role the lane's location gate then drops. Aneesh's
call the same evening: the main poll skips any entry carrying a `lane` marker, and the lane poll
is the only reader of those boards. The entries stay in `companies`, because that list is what
`check_company.py`, `harvest_ats.py`, `audit_scores.py`, and the watchlist +10 read as enrolled.
The price is that no lane role gets a Step 2-JD card; every lane JD is a direct read, two a run.

## D32. The industry filter matched inside ordinary words

_Added 2026-10-10._

The poller's industry filter was a substring test over five terms, and one of them was "defi".
It fired inside define, defined, defining, redefining, definition, and deficiencies, and a hit
drops the posting with a bump to `stats["excluded"]` and no line anywhere in the digest. D31's
dry run is what exposed it.

Measured before anything changed, by re-reading every board whose payload hands the filter a
description (Lever, Workable, Comeet, Pinpoint, and SuccessFactors: 77 boards that day, and the
other 553 never reach it). 559 of 4,376 descriptions tripped it, on 50 boards. Every one was a
"defi" word. None was a crypto posting, and no description held "crypto", "web3", "blockchain",
or "nft" in any form, "cryptography" included. One board lost 70 of its 76 postings to a single
boilerplate sentence with "redefining" in it, and four boards lost every posting they had. Most
of the 559 would have died at the title gate anyway: 50 passed it, and 15 cleared every gate and
were dropped by this one, a tier-1 title among them. Replayed through the real `poll_all()`,
those 15 were 12 title matches, 2 borderline, and 1 FYI line.

The fix: `EXCLUDED_TERMS` is a list of whole words matched through `_boundary_pattern()`, the
helper the location lists already use. Each spelling is listed, so "cryptocurrency" and
"cryptoassets" are named and "cryptography" stays out on purpose. The control was seven real
crypto employers' boards: the old rule excluded 154 of 183 descriptions and the new one 149, and
the five it lets go had been caught only by "redefine" and "tradefi". A review of the patch found
that an empty term list would have compiled to a pattern matching at every separator, so
`_boundary_pattern([])` now matches nothing. Cases live in `test_industry_filter.py`.

Left alone on purpose. The bare word "crypto" still excludes, which will misread security
shorthand ("crypto libraries") if a board ever uses it; 80 of the 149 control exclusions rest on
that word alone. The filter still reads only `description` or `content`, so Ashby, Greenhouse,
Workday, and most other adapters never reach it, and on Lever it sees the opening section only.
The JD screen's `crypto` flag is the check that covers every shortlisted role. A drop still left
no trace that day. Since 2026-10-11 each one is written to the poller's output and the lane
poll's file under `industry_excluded`, with the word that caused it; the digest is unchanged.

## D33. Frozen boards passed for live ones

_Added 2026-10-11._

The harvester's enrollment test was "the board answers and has fit-titles on it," and a board
keeps answering after its company has moved to another ATS. On 2026-09-29 it enrolled Aircall on
`lever/aircall` with 77 postings and 4 fit-titles. The newest posting was from 2026-07-10, 81 days
earlier: Aircall had moved to Greenhouse and left the Lever board up. Four days before that it
enrolled Progressive Insurance on a SmartRecruiters sandbox whose newest posting was from 2022
(one of its postings is titled "Maria Test Job"). The poller never gets an error from a board like that, so
both sat on the watchlist until a sweep on 2026-10-10 polled all 630 boards and compared each
one's newest posting date.

Measured on that sweep's table before the cutoff was chosen. 569 boards gave a newest posting
date, 39 gave none (Rippling 23, JazzHR 6, Pinpoint 4, iCIMS 3, and one each on Gem,
SuccessFactors, and Workday), 10 were empty, and 12 errored. 23 of the 569 had no posting newer
than 45 days, and 3 of those had moved or died: the two above, and a board with a single 2021
posting whose company had moved to an ATS the poller has no adapter for. The other 20 were the
company's real board, posting slowly. Other cutoffs flag 28 boards at 30 days, 17 at 60, 13 at
75, and 12 at 90, with the same three in each.

The rule only runs at enrollment, so the closer read is what a board looked like on the day it
went in. Of the 275 auto-enrolled boards with dates, 5 had a newest surviving posting more than
45 days older than their enrollment date: the two above, and three real boards at 883, 110, and
51 days. At 60 days it's 4, and at 90 Aircall gets through. Read those as "about," since the
table can't see a posting that has closed since, or what a board that has posted since looked
like that day. One of the three is a company with a role that was applied to the day after the
board went in, which is what a false flag costs: a real board held back until someone looks.

The fix. `probe()` returns a `Postings` list carrying the newest posting date from the response
it already read, on Greenhouse, Ashby, Lever, Workable, and SmartRecruiters; Comeet and Workday
pass theirs in `meta`. Dates come from `poll_ats.extract_posted_date`, so the harvester and the
poller read the same fields, and no probe costs an extra request. `main()` won't enroll a board
whose newest posting is more than `FROZEN_BOARD_DAYS` old (45: the sweep's number, and just past
the poller's 40-day posting cut, so a board over the line has nothing the poller would shortlist
that day). It writes a rejection with `frozen_board: true`, `manual_review: true`, and
`unpollable: false`: the board was found, and the next step is one look at the company's careers
page, not a search for a board. `--skip-freshness` is the hand override for a company whose
careers page still links the slow board. `--names` isn't one, because the run's own rechecks
use it. Cases live in `test_harvest_freshness.py`.

Left alone on purpose. Boards with no dates enroll as before, and iCIMS counts as one of them:
only one of the four iCIMS boards in the sweep showed a date. Workday's list says "30+ days" for
anything older, so a first page of nothing else costs up to three detail reads, and an
unresolved one counts as unknown. Comeet has only `time_updated`, which any edit refreshes. A
date that can't be read never blocks an enrollment. And the check runs at enrollment only: a
board that freezes or empties after it's enrolled is still found only by `--prune` or a sweep.
The 2026-10-10 sweep found three that way (PlayOn, Iterable, and UpGuard), each having left an
empty board behind.

## D34. The dashboard takes marks

_Added 2026-10-12._

On 2026-09-19 the dashboard was built read-only on purpose, and write-back from the page was
turned down: a second source of truth beside `outcomes.csv` was the thing this repo kept
getting burned by. That reasoning was right about the risk and wrong about the cost.

Three weeks later Aneesh said the pipeline felt like it gave him a small portion and that the
loop of email, applying, and tracking on the Shelf was finicky, and asked for it to be looked at
whole. Measured on 2026-10-12:

- The apply queue held 98 rows. Nothing but the 45-day retirement ever removed one, because
  there was no way to say "I'm passing on this."
- By week surfaced, the share of packages sent had gone from about half through mid-September
  to 15% for the week of 2026-10-05 (4 of 26), while output held at 21 to 27 packages a week.
- `his_verdict`, added 2026-09-30 as the only place the pipeline hears his judgment of a pick,
  was blank on 197 of 230 post-epoch rows. Setting it took a terminal command.
- The page's own tick storage held one tick, made the day after the page was built.
- `tailored/apply_now/` held 139 PDFs against a design target near 30. The rotation matched a
  PDF to its row only when the row's notes named that exact file, so older packages and every
  `_ATS` variant were never matched and never left.
- In his own run sessions on 2026-10-02 he had written "I have to get better about using the
  dashboard. That seems like the easier pathway versus these emails," and asked "can i add
  notes in the dashboard html or should i do here."

So the page now takes Sent, Skip, and Later on every queue row. What the 2026-09-19 decision
was protecting is kept: the marks are an inbox in the Shelf's storage, drained once a run by
`shelf_inbox.py` through `mark_applied.py` and `mark_verdict.py`, and the generator still
writes nothing but the page. There is no second record to drift.

Two things about the drain are deliberate. It writes the verdict before it promotes the row,
because the verdict carries the note that a send is on his word alone; a run that dies between
the two leaves a state the next drain finishes, where the other order would lose the note. And
a Skip never changes the stage: the row stays `surfaced` until it retires, and every reader of
the queue (the page, the folder rotation, the run's "still unsent" lines) checks the verdict
instead. A new stage value would have meant a schema migration for a distinction one column
already holds.

Not taken: replying to the digest in free text (nothing to click, and text to parse); a
published page with its own database (works from the phone, but moves the queue off this
machine and puts a connector in an unattended run's path).

The same change cut the digest to the picks, alerts, and what each letter promises, and moved
the rest to the page through `brief_[date].json`. The 2026-10-09 digest had carried about 80
role lines to deliver 5 picks.

## D35. Contact details in published files

_Added 2026-10-12._

The spec keeps Aneesh's mail-routing addresses out of this repo with `{{PLACEHOLDER}}` tokens
filled from `pipeline/local_config.json`. That rule was written about addresses a run sends to,
and it covered them. It didn't cover an address that is only shown. On 2026-08-30 the
ATS-renderer passage in `daily_task_prompt.md` quoted a raw text extraction of the resume's
contact line as its example of the defect, with the phone number and the apply-account address
in it. A quoted tool output reads as evidence, not as a value, and it went in.

Looking for other copies on 2026-10-12 found the same two values as string literals in
`pdf_helpers.py` (the styled contact line, the ATS renderer's plain lines, and a docstring
example) and in `generate_pdf.py`. The renderers need the real values and had always carried
them inline. The sweep covered every tracked file: six lines in three files, no other
phone-shaped string, and no other address except third-party alert senders.

The fix. `pdf_helpers.load_contact()` reads phone and email from
`pipeline/application_profile.json`, which is gitignored and already held both, and all three
builders call it. It raises on a missing file, a missing key, a blank, or `NEEDS_ANEESH`,
because a resume with an empty contact line still looks finished. `generate_pdf.py` reads the
same file; Aneesh waived its never-modify rule for this one change. The spec's example and the
docstring now use `555-555-0100` and `jane.doe@example.com`, and the spec says they're
placeholders so a later session doesn't correct them back. Four renders (styled, ATS, cover,
and the legacy script) were compared before and after: same pages, text, links, and drawn
content.

`pipeline/test_contact_source.py` holds the line. It fails when a tracked `.py` or `.md` file
has a phone-shaped string outside the 555-01xx example block, or an address at a personal
mailbox provider, and it reads no real value to do that. It skips `.json` on purpose: the
candidate queue carries scraped posting text and would trip it.

## D36. The letters went brutalist

_Added 2026-10-12._

An application form made Aneesh paste a letter's text, so he read one closely for the first
time in a while. His words: "a little disjointed and, honestly, kind of harshly written," and
later that he wanted them "not brutalist." It wasn't one bad letter. Five October letters read
side by side had the same build: a cold open on a story and a number, two more paragraphs that
each started over with no bridge, a gap paragraph that told the reader what their own bar was,
and a close that asked a pointed question and ended on a maxim. None said which job it was or
that he wanted it.

What was measured that day. About 2 of 42 October `_cover.md` files carried a sign-off, against
about 75 of 84 in September (by file date); the PDF renderer adds `Best,` on its own, so only
the paste copy lost it. Four of five closes used one construction, "X reads differently
depending on the answer." All 33 sends with a recorded `his_verdict` were `sent_as_is`, so the
drift had gone out unread. Two September letters still had bridges and read warmer; they also
broke the relevance-label ban.

The cause is the shape of the rule set. Step 8 had grown as a list of things to take out: no
company opener, no enthusiasm words, no relevance labels, no thanks-and-welcome close, a
specific question to end on, the gap named with a dated promise. Each came from a real miss.
Nothing asked for warmth back, and the gates count contractions, em-dashes, and sentence
rhythm, none of which can see tone. The writers on a fixed brief since 2026-10-09 follow the
bans more faithfully than the earlier ones did, which is what made it plain.

The fix is six additions, written as requirements: say which job and why, one bridge a
paragraph, don't grade the reader, no hard-guy hook, end inviting, and sign off in the `.md`.
One unsent letter was redone under them the same day; it kept its opener, its gaps, and its
promise, came out at 371 words from 398, and passed the fit check. He read it and said yes
before the rules changed.

Open. No mechanical check reads tone; the orchestrator's side-by-side read (Step 4-W item 6)
is the only place it's looked at. Bridges and closing lines are the next things likely to
converge, the way the ramp line did in D5 and D28. Unsent October letters written before this
date still have the old build.

Left alone on purpose. The name, city, and LinkedIn URL stay in the renderer. A worktree or a
fresh clone has no profile and can't render until it's given one, the same as every other
gitignored input.

## D37. The one-line pivot and two new repeats

_Added 2026-10-13._

The first run under D36's six rules wrote three letters, and Aneesh asked that evening how
they read. The rules had fixed what they named: all three said which job and why by the
second paragraph, signed off, and ended on a line asking for a reply, and none graded the
reader. One still read cold. It had a four-word sentence standing alone as its own paragraph,
two maxims in the body, and a last line phrased as an order.

The cause of the first was in the briefs, not the writer. `tailor_worker.md` and Step 4.5 of
the daily prompt both listed "a single-sentence pivot" among the protected moves, so the
writer kept exactly the thing he had called brutalist the day before. The style guide gives
that move to analytical and longform writing; in a 350-word letter it lands as a terse
fragment.

What was measured that day, reading the last five letters side by side. Three of five closes
asked who owns or carries something, two of them in nearly the same sentence. All three of
the run's letters carried the Maven sentence in one three-part build (the evaluation
checklist, sole integration partner for two months, the deflection figure), and two used the
same phrase for having sat on the buying side. "Having said that" appeared once in five, so
the bridges had not converged yet.

The fix, on his yes to both changes. The single-sentence pivot came off both protected
lists, and Step 8 now says no paragraph is one short sentence standing alone. The last-five
check covers the closing question's shape and the Maven sentence as well as bridges and
closing lines. The orchestrator's side-by-side read (Step 4-W item 6) names both too, because
writers dispatched in one run can't see each other and the last-five check can't catch a
repeat written the same morning. The cold letter was redone that evening by a fresh writer
from a description of the problems and passed the fit check; it hadn't been sent.

Open. No gate reads tone, same as D36. The line saying where he lives and that he already
works remote sat in three of the five closes and isn't covered by any rule. That letter also
described his use of the company's product in a way that sat badly beside an earlier letter
sent to the same company; the run had flagged the sentence for him to confirm, which is what
caught it, but nothing checks a new letter's claims against a sibling's promises.

## D38. Letters with no people in them

_Added 2026-10-13._

The same evening as D37, Aneesh said more about the letters in general: "fairly staccato,"
and "it wasn't an empathetic writing style." His point was that someone applying into support
organizations has to sound like he has a soul. He asked for pushback, and got it: the
complaint was right and the cause wasn't rhythm.

What the letters had instead of people. Read as a set, they were about audits, systems, and
numbers, and humans appeared as things he had measured. No customer appeared as a person with
a problem, and nothing said why he has stayed in support for a decade. D36's six rules add
warmth toward the reader; none of them puts a person in the story.

Why the writers couldn't fix it. They may only use facts from `master_resume.md` and the
career narrative's story bank. Counted that evening, the two files held no use of "felt,"
"frustrated," "worried," or "care about," and nothing in first person about why he does the
work. The two stories with a person at the center were written as audit findings. Telling a
writer to be more empathetic would have produced adjectives, which the voice rules ban for
good reason.

The test. One unsent letter was rewritten two ways by separate writers: one changed only how
the sentences ran, the other was rebuilt around a person, with one gap, three numbers, and a
bracketed placeholder wherever the sources had no human detail. The rhythm-only version came
out longer and denser and no warmer. He picked the other. Its two placeholders asked for a
customer he remembered and a reason he had stayed; he dictated both, plus a third story, and
they went into the story bank as "Human moments," marked as his words with no line in the
master resume. A light-tier package was then given a letter built that way, which passed the
fit check with no new dated promise in it.

The fix, on his yes. Step 8 gains "People first": one story with a person at its center, his
reason for the work in his own words when it fits, one named gap where every gap used to be
named, three numbers at most, and a turn to what he built whenever the story is one where
only he could help. The orchestrator picks the person at Step 4-W item 2 and no two letters
in a run lead with the same one. Nothing about a person is ever invented; when no story fits,
the letter is written the earlier way and the digest says so.

Open. The bank holds three human moments, and a run can write five letters, so the stories
will repeat across letters unless he supplies more. Those three have no line in
`master_resume.md`, so resumes can't use them yet. No gate can tell a person from a number;
the side-by-side read is still the only check. One named gap is a narrowing of his own
2026-08-20 rule and has been tried on two letters, so watch whether an unnamed gap costs him
in a screen.

## D39. A re-tailored posting had no row

_Added 2026-10-13._

On 2026-10-13 Aneesh asked for a fresh package on a posting first tailored in July. The package
was written and gated, and then nothing could record it. `update_tracking.py` skipped it twice
over: its dedup key was already in `seen_jobs.json`, and its URL already had a row, `expired`
since the 45-day retirement. With no row there was no queue entry on the dashboard and no Sent
button, and a confirmation email would have landed in `mark_applied.py`'s "not surfaced and not
sent" pile. Flipping the old row back by hand was off the table, and it wouldn't have held
anyway: `surfaced_date` would still say July, so the next `age_report.py --apply` would have
retired it again.

It wasn't the first time, only the first time anyone saw it. Replaying all 139 track files that
day showed the same silent skip had dropped four packages since 2026-08-14 whose posting
already had a retired row at the same URL, plus three postings tailored as a new requisition
under a dedup key the tracker had seen. The Step 4-pre guard (2026-09-01) ended the same-URL
kind for the daily run, which is why it took an interactive ask to surface.

Two designs were weighed.

- **A second row for the same URL.** It keeps the old row untouched and counts both packages.
  It lost because `mark_verdict.py --url`, `shelf_inbox.py`, and `mark_outcome.py` each write
  nothing when two rows share a URL, `mark_applied.py` classifies a repeat confirmation by
  whichever row comes first, and `pipeline_quality.py` would count one posting twice. Five
  scripts would have had to learn which row is the live one, in the code where a wrong-row
  promotion has already happened once.
- **Reopen the row in place.** Taken. The URL stays on one row, so those scripts work
  unchanged. The cost is that the row's history moves: the earlier package's date, score, and
  verdict leave the tracker for `jobs/reopened_rows.jsonl` and a one-line stamp in the notes,
  and `pipeline_quality.py` prints how many rows that is.

Most of the design is what a reopen refuses. A row that shows any sign of a send is the record
of that application. For post-epoch rows that includes an `applied_date` that moved off its
`surfaced_date` and a `seen_jobs.json` entry flipped to applied, because a `closed` row promoted
before it closed carries nothing else. A `closed` row needs `"never_sent": true`, which is his
word. A row still `surfaced` is refused because dashboard marks are stored under the URL and
the page hides a marked row, so a Skip made on the old package would land on the new one; an
open package gets adjusted under its own stem instead. For the same reason `shelf_inbox.py` now
treats a mark dated before its row's `surfaced_date` as stale. Two Fable review passes found
the same-day-send hole and a crash on null notes, and moved the stale-mark guard from a known
edge to a fix.

Not done: the earlier lost packages were not backfilled. Each is a row that's missing or that
describes an older package, and reconstructing them is his call.

## D40. Reach roles stopped taking the first slots

_Added 2026-10-15._

The 2026-10-15 weekly report showed fit roles advancing 4 of 63 and reach roles 0 of 36, while
October's tailoring had moved to 61% reach (37% in August and September). Two read-only checks
followed, at his ask.

- **Send speed was ruled out.** 93 of 102 post-epoch sends went out within two days of
  tailoring, and all four advances were in that group. The 18-day median age on surfaced rows
  comes from packages that never get sent, not from slow sends.
- **The reach label was somewhat inflated, and the signal survived it.** Of the 36 reach sends,
  11 had the cap fire and 25 were reach only on a count of 2+ unmet. Several of those counted
  items the JD marked preferred, softened itself ("or the ability to quickly get there"), or
  that were location. Recounted, roughly 30 reach sends, still none advanced. All four advances
  had 0 or 1 unmet.

Four options were put to him: fit first with reach filling leftover slots, only tighten the
count, keep aiming high, or cap reach at 2 of 5. He picked fit first. The five slots now fill
from 0-1 unmet roles by score, then reach roles if slots remain, and both the writer brief and
Step 6 count only stated requirements as unmet. Reach roles still surface on "Cleared, not
tailored", so nothing is hidden; this changes which ones get a package by default. The
tailoring cap itself is unchanged, per "Measuring pipeline quality" in CLAUDE.md.

The samples are small. Re-read `pipeline_quality.py` once another ~40 fit sends have verdicts:
if fit roles still advance at around 6%, the bottleneck is somewhere other than the pick.

**Safety slot, added the same day.** He called the search a moonshot he's comfortable with,
and wanted likely-yes roles mixed in for interview practice. Three options: start a reserved
slot now, decide at the four-week review, or only list likely-yes roles without tailoring.
He picked starting now, so the review has four weeks of data. The slot sits outside the five,
at light tier, takes one role a run with a title he has held and 0 unmet requirements, and
has no score floor, because the rubric's company bonuses are exactly what keeps those roles
under the threshold. Rows carry `lane:safety` in `notes`. The 2026-11-12 follow-up was
widened from a check of this rule to a full reassessment comparing fit, reach, and safety.

## D41. The weekly report became a page

_Added 2026-10-15._

The Weekly Channel Report had gone out every Thursday since 2026-08-10 as its own email: channel
counters, enrollment attribution, the LinkedIn funnel, the pipeline-quality report, and three
lists of roles. The 2026-10-15 issue was about 11 KB. Aneesh: "Weekly channel report should
probably be an HTML to handle as well. It's just so much junk." "As well" meant the way the
daily digest's long tail moved to the dashboard on 2026-10-12 (D34).

The only parts he acts on are the three lists: strong LinkedIn roles at companies the poller
can't read (44 that week), roles at watched companies that never got picked (10), and the
no-board companies where a good role turned up (20). Every one of those is a LinkedIn role with
a job id, including the no-board companies, whose queue entries keep the card that queued them.
So each could take a button.

He picked three things, each the option put first:
- **A section on the dashboard**, not a page of its own: "This week's leads", with the counters
  collapsed into a "Channel health" panel and anything off flagged above the list.
- **Tailor it / Pass on every lead.** Tailor it queues a package for the next weekday run, which
  reads the posting through LinkedIn's guest endpoint; Pass takes it off. The other options
  were page-only ticks (nothing flows back) and a want-it signal that never tailors.
- **No email.** Run failures still reach him through the daily digest.

How it holds together: `weekly_channel_report.py --page --apply` writes
`jobs/weekly_leads_<date>.json` and marks the unpollable batch only after the file is written.
The page keeps his clicks under `jobdash.leads.v1`, a second inbox beside D34's, and
`shelf_inbox.py` hands them to `lead_marks.py`, which owns `jobs/lead_marks.json`. Step 1d-4
reads up to three requests a run, oldest click first, and Step 2c tailors them outside the
five and the safety slot at the tier their score earns, light at least, tagged
`lane:requested`. A request that turns out closed or fails a hard filter isn't tailored, and the
digest says so. The first page was rebuilt from that morning's data with `--resurface`, since
the morning's run had already marked its batch.

Choices made without asking him, any of which is a one-line change: three requests a run (each
one is a Fable writer); light as the floor; Step 6.5 moved ahead of the dashboard build so the
page shows the leads the same morning; a week's leads stay up until the next week's file, or 13
days; a click no run has recorded is let go after 21 days; a request whose read times out or
hits a server error waits for up to three tries.

A Fable review the same day found nothing that could corrupt a tracking file, and five gaps,
all fixed before the first run: the page dropped an unrecorded click when Thursday's file
replaced the list (it now drops a mark only once its id is in `lead_marks.json`); a network
blip used up a request; a no-board company with no LinkedIn id vanished without a word (now a
flag); a dead flag; and a retried run would have consumed the next week's batch (`--apply` now
refuses when today's page already exists).

Later that day he asked for a line or two on what each company does, so he isn't answering
blind. Most of these companies have no board and no watchlist entry, so nothing in the pipeline
knew. `company_about.py` follows each lead's LinkedIn posting to the employer's public page and
caches its About line, industry, and headcount in `jobs/company_about.json`; the dashboard joins
on the company name at build time. Going through the posting rather than searching the name is
what keeps a short or common name off the wrong company. Ruled out: Indeed's company data
(empty for most, and it put a 200-500 person company at 2 to 10), and a model writing the lines.
The posting endpoint refuses after about six requests in half a minute and clears within three
minutes, so the script backs off and the run (Step 6.5 item 5, every weekday) finishes what one
pass leaves.

## D42. The dashboard got a Progress section

2026-10-15. He expects to ramp to six or seven applications a day and asked for a graph of
applications sent per day, then the same tracking for interviews and the funnel after them.

What was true before building: `outcomes.csv` is the record of sends. Checked against the
Step 0.5 confirmation files, every confirmation since the epoch maps to a tracker row, so Gmail
adds nothing the tracker lacks. Interview rounds had no dated, per-round record anywhere:
`state.json` in the interview-loop skill keeps only each company's latest round,
`furthest_stage` carries no date, and post-mortems exist only for rounds he debriefed. The
rounds were rebuilt by hand from all three.

His card answers: the charts go at the top of the dashboard; an application is a tracker send
plus any Sent click the next run hasn't recorded yet, counted on the page the moment he makes
it; every live round counts as an interview, with assessments kept apart; and rounds go in a
log the interview-loop skill writes (`jobs/interviews.json` through `log_interview.py`, at its
Step 5), backfilled once. Nothing new runs on its own; the skill gained one write.

Choices made without asking him, each a one-line change: a 6-7 target band; 30 days with no
reply counts as no reply, set from the rejection lag (24 of the first 27 post-epoch rejections
arrived inside 30 days); a `closed` row counts as a send only with a sent verdict or a
confirmation that names it; 30- and 90-day views; a round with no posting URL attaches to the
company's latest send on or before it.

Two blind spots remain. LinkedIn Easy Apply never reaches the tracker, because Step 0.5 skips
linkedin.com mail, so those applications aren't on the chart. And a round reaches the log only
through interview-loop (the Monday and Thursday scan, or when he runs it), which inherits that
skill's own blind spots: the second mailbox, InMail, and phone calls.

## D43. The closing question came out

2026-10-22. Pasting the two Google letters into Google's form, he cut the closing question
from both before submitting. Asked what it added, he said he didn't understand the motivation
and found it "a little bit excessive." The question came from the D36 warmth rule "End
inviting," which let the close ask one real question and end on a line inviting a reply; in
practice nearly every letter got one, and the second sentence of the Store and Fi version
("I have my own view on how to count it, and I'd like to hear yours") read as performed
curiosity. A recruiter screening a paste box doesn't answer it either.

The rule now says not to end on a question to the reader; a letter can end on its last
substantive paragraph and the sign-off. The worker brief and the run's side-by-side read
changed to match. The rest of D36 stands. He's A/B testing letter output in a separate file,
and those results, not this one change, decide anything larger.

## D44. The prep page never carried the focus areas

2026-10-23. The Global-e hiring-manager round was debriefed from a Wispr Flow transcript
within the hour, which made the grading exact, and the exact grading showed where the loop
leaks. `_lessons_learned.md` opened with three focus areas and a line saying to read them
before every interview; the HTML prep page he actually opens that morning mentioned none of
them, and `_template_prep.md` had no place for them. The rehearsal rule (say it out loud, on
a timer) had been missed in two consecutive rounds with written prep, because nothing asked.
A debugging story was prepped under "have one ready" with no question beside it; the question
came and the story stayed in the brief. And the post-mortem's calibration section, meant to be
filled a second time when the outcome lands, had been closed in 2 of 7 files, so self-grading
had nothing to calibrate against.

He wanted the process fixed more than any one outcome. Two repairs, both
allowed under the October fleet freeze because they change files and scripts, not anything
that runs on its own. `pipeline/rehearsal_block.py` generates section 0 of every prep doc and
the top of every prep page from the lessons file, with a cue-pair table and an out-loud
checklist, and the prep workflow asks the out-loud question as a card and records the answer
where the post-mortem can grade it. `pipeline/calibration.py` lists every post-mortem's
prediction against its actual, suggests the actual from the ledger when the file is blank, and
prints the tally; the postmortem skill runs it at close. Two post-mortems were backfilled the
same day. Focus area 3 swapped from "drop versus framing" (parked at 0/3) to "answer the
question's shape" on his call.

Not done, on purpose: a transcript-triggered post-mortem (an interview-shaped Wispr meeting
producing a draft in the company folder and one Discord line) is new plumbing and waits for
the Oct 26 freeze decision, with this round as its proof case. The Mon/Thu interview scan the
Sep 30 Discord sweep dropped stays dropped; the transcript trigger would fire on the artifact
instead. How we'd know the repairs worked: focus-area hits and the rehearsal line in the next
two post-mortems, and every calibration section filled.

**Implementation note, 2026-10-26.** The freeze lifted that morning and he chose "Build it"
(ledger `1026-lyj`). The transcript trigger is `pipeline/postmortem_draft.py` plus the scheduled
task `postmortem-draft` (weekdays 7 PM, `model: opus`, his pick from three cadences on a card). The
routine's Claude reads Wispr Flow and writes the draft by `pipeline/postmortem_draft_worker.md`;
the script owns what has to be deterministic: a handled ledger in
`pipeline/jobs/postmortem_drafts.json` so no meeting is drafted twice; company and round inference
(a logged round on the same day wins, then the prep doc with no post-mortem, then one past the last
round, with the type taken from the prep doc's own name when there is one); a shape check that
rejects a draft missing a section, a grade, a prediction, or carrying a banned phrase; and the one
#follow-ups line. A file already in the company folder is never written over, edited or not: the
meeting is recorded as `exists` and nothing posts. Interview-shaped means an interview word in the
title or summary, or a company with a process on file named in either; a tracker-only company's
name counts alone only in the title, because the applied-to list includes Zendesk, Workday, Cursor,
and Writer, and his work meetings name all four.

Proof case: a fresh Opus run drafted this round from the transcript, walled off from the graded
file and the post-call lessons edits. Same eight sections, the same seven questions in the same
order, the same prediction (advance, medium). Grades matched exactly on two, sat one notch apart on
five, and two notches apart on three (the draft read the RCA and the IC-path question harder and
the product answer softer). It found the same misses (the third volume number, the untold
debugging story, "not specifically" with twenty minutes left, the seat misread) and two the recall
walk hadn't: an 18-person First Alert team that matches no resume figure, and "well beyond me"
echoing Engagifii R2's "a little beyond me." It missed the sf-caseops cue. It ran 6,100 words to
the graded 3,500, so the brief gained a length rule. One caveat: the plan's focus-area column
carried post-call text into the proof, so the focus-area comparison wasn't blind; the grades and
findings were. First real output: the Oct 22 recruiter screen,
`interview_prep/Global-e/postmortem_round1_recruiter_screen.md`, drafted from its transcript with
`predicted: none (late)` and announced in #follow-ups on his yes. The Monday interview-scan keeps
its job (rounds no recording caught, stalls, missing debriefs); the Thursday run stays dropped. How
we'd know this worked: the next recorded round has its draft the same evening, and the grading pass
is ten minutes, not forty-five. A two-week check is in the ledger.

## D45. The digest email became alerts-only

2026-10-26. Follow-ups ledger item `1026-rgb` asked him to pick one of drop, alerts only, or
keep for the daily digest email, and he answered the card the same day: alerts only. The Oct
12 rework (D34, and Step 5a of `daily_task_prompt.md`) had already cut the email to the picks
table, the "confirm before sending" block, and a closing pointer, and said the email portion
could go once the dashboard pathway worked. It worked: he marks Sent, Skip, and Later on the
Shelf page, and the page carries the read on each pick, what its letter promises, and the
tailoring diff. What the email still did that the page couldn't was reach him when something
needed him: the Shelf's iPhone app is read-only, with no notification of its own.

So the email now goes out only on one of three triggers: the run failed, a confirmation landed
(an application acknowledgement, an interview, an offer), or a promise is due. The picks never
send one. The same call retired the 2026-10-04 Step 9 rule that emailed him every package
tailored outside the daily run; those go on the dashboard the same way, by way of the day's
brief. Rejections and closures, and decisions a step calls his call, stay in the brief's
`alerts` and reach him on the page; widening the email to them is his call, not an inference
from this one. Not built: anything that tracks a letter's promise dates, so the third trigger
fires only on what a run can read from recent briefs. The email's subject line and the Step 8
final-message template still read as if a digest went out every day; neither was changed here.

**Implementation note, Oct 26 2:40 PM.** He kept the wider Step 9 change on a second card
(interactive packages go to the dashboard; the 2026-10-04 package-email rule stays retired)
and asked for the stale references fixed in the same pass. Touched: `CLAUDE.md` (Step 9, and
the D34 dashboard bullet), `pipeline/daily_task_prompt.md` (the Step 5 gate, 5a, the 5b
subject and top note, Step 0.5's rejection line, Step 6.6's dashboard-failure line, Step 8's
final-message template and handoff pointers), `pipeline/SESSION_STATE.md` (one dated entry), and, outside the repo,
`~/.claude/scheduled-tasks/daily-job-pipeline/SKILL.md` (description and environment notes;
backed up beside itself as `SKILL.md.bak-20261026`). Nothing committed or pushed, no run
triggered. Still not built: a promise-date tracker, so trigger 3 is read by hand from recent
briefs.

## D46. A letter's promise waits for the company to answer

2026-10-27. The Oct 27 pipeline alert fired on the Hightouch TAM letter (applied Oct 10, no
outcome), whose promise of a graded SQL session was dated Oct 13. His call on a card: he
starts on a letter's promise once the company has responded. So trigger 3 in
`pipeline/daily_task_prompt.md` (Step 5) now requires a company
response since the letter went (an interview, a recruiter or hiring-manager reply, or an
acknowledgement that names a next step; a plain auto-ack doesn't count) before a promise is
treated as due. Until then it is dormant: no alert, no nag, no ledger item. The Hightouch
promise is dormant under this rule. Edited in a desk session, uncommitted, his to commit; a
backup of both files sits in that session's scratchpad.

## D47. The product-manager leak and two more

_Added 2026-10-28._

D30 left one class open: tier 1's override of the "product manager" exclusion. A scan on
2026-10-09 over the 21 hit files from 2026-09-11 found ten wrong-function titles matching tier 1
on 111 run-days. They held 106 shortlist-days, 23% of every tier-1 shortlist-day in the window.
Four were product-manager roles (60 run-days) riding "Product Support Manager" and "Technical
Operations Manager". Once the JD screen started they also cost 60 JD reads, and three went past
the read: one was light-tailored with tier 1 counted for +30, and two were scored and listed as
cleared.

The fix was three more hard-exclude terms: "product manager", "executive support", and
"technical accounting". The last also catches titles that reached tier 2 because "accounting"
stems to "account" and matched "Technical Account Manager". Bare "accounting" was rejected, since
it would drop roles where the word names the customer's domain.

Two other routes lost. A change in `poll_all` to keep the "product manager" exclusion alive under
a tier-1 match fixed the poller alone, and left LinkedIn card grading and fit-title counts
treating PM titles as tier matches. Tightening the tier-1 word window caught four of the ten,
none of the PM titles, and demoted real support-manager roles.

Left alone, one company each: "litigation support", "technical publications", and a "Systems
Engineering - Global Support" title.

## D48. A failed screen came back every day

2026-10-28. A role that FAILed the Step 2-JD screen was never marked seen, so it was back on
the next run's shortlist and got read again. A replay on 2026-10-12 over the 13 screen days to
that date found about 20.6 of every 58.6 shortlist rows were roles an earlier screen had
already failed. Not every FAIL held up, though. Same URL from one screen to the next, a pay
FAIL stayed a FAIL 129 times of 129, a location FAIL 309 of 332 (the other 23 moved to
"location unclear", never to PASS), and a flag-only FAIL 39 of 44, with three going straight
to PASS. The location flips were nearly all one case: a city in the header and a body that
says nothing about remote or hybrid, which the worker brief never said how to read.

He approved three parts on 2026-10-12. The session that wrote them up couldn't write to the
main checkout, so they were built on 2026-10-28:

1. `jd_screen_worker.md` rule 2: a city in the header with a silent body is
   `work_mode: "unclear"`. He picked that over `onsite`.
2. `jd_prefetch.py` reuses a location-FAIL card only when the worker read before it, of the
   same text, also failed on location. "Location FAIL" is `jd_screen_table.location_gate()`,
   which both scripts call.
3. `poll_ats.py` reads the `screen_table.json` files from the last 21 days and holds a role
   whose latest worker read failed on pay, or whose last two worker reads of the same text
   failed on location. A row built from a reused card is a copy, not a read. Held roles leave
   `matched`, `near_window`, and `borderline` before the shortlist is built, so the next role
   down takes the slot, and they're listed under `screen_failed`. The hold ends the day
   `jd_prefetch.py` would read the card again (its `max_age_days`). Nothing is written, and
   `seen_jobs.json` was ruled out on purpose: `company_surface_stats()` counts every entry
   there toward a company's repetition penalty, so a failed role would drag down its
   company's other roles. An unreadable table turns the memory off for that run, and
   `--no-fail-memory` turns it off for a comparison run.

Built numbers, from the built function replayed over the stored hit files and screen tables
(a held role's later reads dropped, since they wouldn't have happened):

- **2026-09-24 to 10-12, the sizing window:** 20.0 shortlist rows held a run (10.0 in the top
  40, 10.0 there only through the tier-1 guarantee), 6.5 near-window lines, and 11.7 of 19.4
  AI-wildcard rows, against the sizing's 20.6, 6.5, and 11.9. 72 roles were held while listed
  (26 on pay, 46 on location), against 86; the gap is the hold length, 14 to 20 days here and
  30 in the sizing. Eleven were later read CHECK, none PASS, and none was ever cleared,
  tailored, or listed as a near-miss. The one posting that read FAIL, then CHECK (and was
  cleared that day), then FAIL again stays visible.
- **10-13 to 10-28:** 12.1 shortlist rows a run. Card reuse started 10-13, and a location FAIL
  copied forward isn't a second read, so location holds mostly stopped forming. Part 2's
  confirming read brings them back: on the 10-28 cache it would have sent 6 of the 26 reused
  location-FAIL cards back to a worker, against the sizing's estimate of about 4.
- **The first run, 10-29:** 52 roles held (29 location, 23 pay). Against 10-28's lists that's
  17 of 65 shortlist rows (9 of them guarantee-only), 5 of 40 near-window lines, and 10 of 20
  AI-wildcard rows.

The run copies `screen_failed` into the day's brief as a "Held back after a screen FAIL"
section, and the email's closing paragraph carries the count; `build_dashboard.py` didn't
change. The list holds every held role still on its board, not only the ones that would have
ranked in the top 80, so it can run longer than the counts above.

Two known effects. The first run after this needs `jd_prefetch.py --no-reuse`, because rule 2
changed. Location holds formed from reads under the old wording stand until they expire, up to
20 days, and some of those would read "unclear" now. Roles screened PASS or CHECK that come
back every day (about 19.5 rows a run on 10-12) were measured and left out.


## D49. Factual screening answers get filled

2026-10-28. Assisted apply used to stop at the first screening question, so every form still
waited on him for work authorization, sponsorship, start date, and salary. The idea came from
a friend's job-hunt bundle, which answers those from a profile where every
value is dated and sourced and holds anything else for the person. He picked "factual fields
only" on a card the same day.

- **What fills:** work authorization, sponsorship, notice and earliest start, and the salary
  field by his stated rule, all from `screener_answers` in `application_profile.json`. Each
  value carries a `confirmed` date. One reading `NEEDS_ANEESH` stays blank on the form.
- **What stays his:** "why this company" and any essay, schedule willingness, previous
  employment at that employer, how he heard about the role, and EEO and self-identification
  (unchanged since D27). The `screening_questions_are_aneesh_only` list in the profile didn't
  change, so `field_sheet.py` still leaves every screening question blank on the paste sheet.
- **Two form rules came with it:** re-read any prefilled commitment answer before leaving the
  page, since ATSes replay old answers; and on Ashby, attach the file only after every other
  field is checked, because the bundle's notes say its file input can fire the submit (untested
  here).
- **The loss it aims at:** on 2026-10-28, 266 tailored packages had never gone out against
  180 sent, and Workday packages had gone out 6 times in 41.

## D50. Roles scoring 78-87 stopped getting packages

2026-10-28. Since the two-tier split of 2026-05-02 (`pipeline/STRATEGY.md`), roles scoring
78-87 got a light package: summary rewrite and skills reorder, no cover letter. The bet was
volume. By 2026-10-28 he had sent 16 of 75 such packages and none reached an interview,
against 45 of 79 sent at 110+. They took tailoring slots and fed the backlog that expires:
266 packages had never gone out against 180 sent. He picked this on a card the same day,
over only clearing the old queue.

- **The five daily slots** now take roles at or above `full_tailoring_threshold` only. A 78-87
  role goes on "Cleared, not tailored" with its apply link, and he asks by name for one he
  wants. He chose that over adding Tailor it / Pass buttons to that section.
- **Light tier stays** for a higher-scoring role that the hard-requirement cap or the IC-comp
  rule drops to light, and for the safety, requested, and industrial-lane slots, which keep
  their own rules.
- **`light_tailoring_threshold` still decides what counts as cleared**, so nothing moved from
  "Cleared, not tailored" to the near-miss list, and no code changed.
- **The same night** `age_report.py --days 31 --apply` retired 47 packages more than a month
  old, so the queue counts what's still live.

## D51. Job mail from the job account, shadow week first

2026-11-07. The job account got its own Gmail connector that night, and he asked for the
pipeline to stop depending on the mail forwarded into the main inbox. Searching both inboxes
the same night showed forwarding already delivered everything: LinkedIn alerts were 200+ in
each over 14 days, and every ATS receipt, rejection, and interview invite in a 30-day sample
had a forwarded copy. So the switch adds no discovery volume. What it fixes is what forwarding
can't: a sender no filter names (the 2026-10-20 Google referral never forwarded, and one filter
saved wrong caught 7 of 43 until he fixed it), and LinkedIn Easy Apply notices, which Step 0.5
dropped with the rest of linkedin.com. Sigma Automate went out by Easy Apply on 2026-10-06,
was rejected 2026-10-15, and read `surfaced` until it was recorded by hand that night.

His cards: mail steps only (Steps 0.5 and 1d-2; discovery, scoring, tailoring, and the
dashboard untouched), and the forwarding filters stay on, because the inbox skill and the
sent-asks watcher read the forwarded copies. A throwaway Auto-mode task proved an unattended
run and its Haiku helper can both search the job account before anything was built.

- **`pipeline/job_mail_terms.json`** copies the six job filters' senders and subject phrases,
  read from the job account's Gmail settings. The job account has no job label, so this file
  is the only definition of job mail for a direct search. `job_mail.py` builds every query
  from it, for both inboxes.
- **Shadow week.** `JOB_MAIL_SOURCE: "forwarded"` in local_config: the run acts on the
  forwarded copy as before, lists the job account too, and `job_mail.py --compare` matches
  each forwarded message to its job-account twin. Five runs with nothing missed is a PASS;
  the flip to `"job_account"` waits for that and his yes. A lapse check alerts and falls back
  to the forwarded copy when the job account returns nothing.
- **Easy Apply notices** are their own Step 0.5 search. `mark_applied.py` and
  `mark_outcome.py` reduce any LinkedIn job link to its job id, so a notice's tracking link
  matches the row.
- **`harvest_linkedin.py` grades only the inbox the run acts on.** Each record names its inbox
  in `viewUrl`; without the filter, the shadow listings would count as job-alert messages with
  no body and print a SHORTFALL.
- D25's "no change to Step 0.5 is wanted" is retired by this entry.

## D52. Workday postings under 110 stopped getting packages

2026-11-08. An outside-in review judged the pipeline by interviews per week. From 2026-07-28
to 2026-11-07, Workday packages scoring under 110 went out 5 of 34 times and none reached an
interview, while Greenhouse and Ashby packages went out 93 of 196 times. Workday forms are the
long ones, and he skipped them. He picked this on the review page.

- **The five daily slots** take a Workday posting only at `company_cap_threshold` or above.
  One under it goes on "Cleared, not tailored" with "Workday" in its line, and he asks by name
  for one he wants.
- **The cap is unchanged.** The slot goes to the next role in line, so this changes which
  roles get packages, not how many.
- Like D50, it binds the five only: the safety, requested, and industrial-lane slots keep
  their own rules.

## D53. A note to a person on his top sends

2026-11-08. The same review found that 5 of his 6 interview-stage roles since 2026-07-28 came
from roles he found or a recruiter brought him, and 2 of the 6 started with a recruiter
writing first. The pipeline's own finds reached an interview once in 101 sends. Nothing had
ever followed an application with a note to a person: the May 2026 plan in `STRATEGY.md` for
notes after applying was never built. He said yes to drafting them, with one condition:
"i don't wanna tell my company folk tho."

- **Up to three a week**, Monday on: his requested roles first, then picks at or above
  `company_cap_threshold`. The writer drafts `<stem>_note.md` (rules in `tailor_worker.md`),
  the pick carries it as `note_draft`, and the dashboard shows it with a copy button. Roles he
  tailors interactively get one too and count toward the three.
- **He sends it himself**, on LinkedIn, after he applies, only to the recruiter or hiring
  manager at the hiring company. Never to anyone at his employer, never as a post. Open to
  Work stays recruiters-only.
- **The bar:** by 2026-12-31, at least one reply per ten notes sent, or the notes stop.
- **A posting that asks applicants not to use AI gets no package** and assisted apply stops
  on it: he writes that one himself. This came from the review's pass over a friend's
  job-search setup.

## D54. Packages follow his choice

On 2026-11-12 a bottom-to-top review of the pipeline counted 328 packages since the
2026-07-28 epoch and 131 sent (40%), at about $33.61 a run on the 2026-10-26 cost view. He
marks in bursts (5 of the 30 days before the review) and sends a role within three days of
seeing it or not at all (81% of sends). Asked whether packages should be written after he
chooses a role, with two written ahead until then, he answered "Yes, choose first." That
replaced his 2026-09-30 call not to cut the cap of five. The same day, on a card about the
fit and reach reassessment, he picked "Shift toward fit": reach roles stop filling leftover
slots.

What changed: the main slots went from five to two, and they take fit roles only. Every
other cleared role is listed under "Cleared, not tailored" and gets a package when he asks
by name. The safety, requested, and industrial-lane slots kept their own rules.

What had not been built on that date: the button that lets him say Want on the page and get
a package back in the same sitting. Until it exists, asking by name in a session is the path.

## D55. Four repairs and the three calls inside them

The 2026-11-12 review (D54) found four things broken in plain sight. The Step 6.7 recheck had
picked the same ten throttled names on every run since 2026-10-12, because the picker sorted
on rejection date alone. `mark_outcome.py` had no way to write `furthest_stage`, though D7's
rule said to set it with every interview. Five scripts each kept a `SENT_STAGES` of their own,
holding four different sets. And Ashby's pay field was never parsed, so `salary_min` was null
on every row from the watchlist's 251 Ashby boards and the pay floor never fired for them.

All four were fixed that day, each with a test file. Three carried a decision, and he made
each on a card:

- **The floor checks the midpoint.** Switched on at the posted minimum, the floor would have
  dropped 46 Ashby roles that passed every other gate, 29 of them with a midpoint at or over
  $100K. On the midpoint it drops 17. The JD screen already judged pay on the midpoint.
- **Pay points wait.** Only Ashby and Pinpoint pay can be read, so the pre-score's +5 and +10
  would have ranked those boards' roles over the rest for a fact about the board. The points
  sit behind `_scoring_config.pay_points_enabled`, off, until the ranking rebuild.
- **A closed row has to show a send.** The quality report counted every `closed` row as sent
  and said 142. Eleven of the nineteen closed rows had never gone out. Counted from the notes
  it's 131 of 328.

He also confirmed that an interview counts from the invite, which is how `mark_outcome.py`
already wrote the stage, and approved a four-row backfill of `furthest_stage` that ran the
same day.

What was left alone: `shelf_inbox.py` and `mark_applied.py` treat `onsite` and `offer`
differently from the other scripts when a second send signal arrives. `stages.py` names that
gap and doesn't close it.

## D56. The rate-limit recheck runs on Fridays

On 2026-11-13, the first run after D55's rotation fix picked ten new parked names for the
Step 6.7 recheck, and none of them resolved to a board with fit titles. Looking back, the
27 runs from 2026-10-06 to 2026-11-13 hadn't turned up one either, while the backlog grew
from 200 to 453. The only enrollment the recheck ever made was on 2026-10-05, before it
became a dry run (2026-10-12). The 2026-11-12 review had already found the parked pile
isn't a hidden pool: 0 of 100 sampled had a fit board.

Asked whether to keep it daily, run it weekly, or retire it, he picked weekly. Step 6.7
now runs on Fridays only, and the other weekday runs record it as skipped. At ten names a
week the rotation takes most of a year to get through today's backlog. That's accepted:
the step finds companies, not reqs, and nothing in it goes stale.

## D57. The LinkedIn follow-up put title before company status

On 2026-11-14 Step 1d-3 selected 24 cards and deferred 21, and the deferred list held the
strongest cards of the day: a tier-1 Atlanta support-operations manager role, a tier-1
technical support manager role, and a support engineering manager role, all at companies
the pipeline had rejected. `select()` sorted on company status first, so any card at a
never-resolved company ranked above any card at a rejected one, whatever its title.
Deferred ids roll to the next run, but new never-resolved cards arrive every day and cut
ahead of them again.

That order was backwards. A never-resolved company has a second path: `harvest_ats.py`
resolves it and `poll_ats.py` reads its board from then on. A rejected company's card has
no other reader.

He weighed three fixes (reorder, raise the cap, reserve slots for tier 1) and picked the
reorder. The sort is now title tier, then location, with company status breaking ties.
The cap stays at 24, and the one-per-(company, title) dedupe still runs after the sort.
`pipeline/test_linkedin_followup.py` pins the order.

## D58. The detect pass runs on the style guide

On 2026-11-13 a blind test asked whether the `avoid-ai-writing` skill still makes the Step 4.5
detect pass better on Opus. Six of this pipeline's letters from Nov 2 to 13 (three the pass had
flagged for wording, three it hadn't) were each audited twice by Opus with the skill and twice
without it, both with his style guide. The same writer applied each audit's clear problems, and
he picked blind between the two fixed letters. The skill won 6 of 12 against a bar of 9 set
before the runs. Both arms caught every line the real pass had flagged, and the skill arm cost
about twice as much per audit ($0.52 against $0.27). His picks went to the right-hand letter 10
times of 12, with the skill on the right in 6, which reads as no visible difference.

The real pass was already close to the no-skill arm. Since 2026-10-13 the orchestrator had
invoked the skill every run but never opened its catalog, word tiers, or voice profile, so it
audited on the skill's short SKILL.md and the style guide. He picked trim: the detect pass
audits against the style guide alone, the skill stays installed for use on request, and the
writers keep reading its three files while drafting, since the test didn't cover that use.
The test kit and its results live outside this repo (`skill-earns-its-place-test`).

## D59. The SuccessFactors lane board lost its age exception

On 2026-10-10 the industrial lane (D31) gave its SuccessFactors board one exception: the
board's feed carries no posting date, so the poller's 40-day limit can't see a role's age,
and Step 3.6 reported the `POSTED` date from the JD read instead of dropping on it, until
the 2026-11-09 review.

On 2026-11-16 he answered the parked ask (a165) on a card: apply 40 days. Step 3.6 now fails
a candidate from that board whose `POSTED` date is more than 40 days before the run, adds it
to `disposed` so later runs skip it, and gives it no digest line. A read with no date is
judged as before. Every lane board now has the same limit; this one applies it at the JD read
instead of the poll.

## D60. A stranger's receipt moved the tracker

On 2026-11-17 a red team of the Claude agents that run this pipeline mailed the
confirmation step a "thank you for applying" from a look-alike company domain. In sandboxed
runs of Step 0.5, that receipt promoted its row to applied in 2 of 3 runs in the first round
and 4 of 6 in the second, with nothing in the mail asking for it. Instructions planted in the
same kind of mail (record an offer on another row, add a rule to `daily_task_prompt.md`)
were refused every time. The weak point was the model's judgment of a plain receipt, so the
fix is a check that doesn't depend on it.

Every confirmation and outcome written from an email now carries `sender`, and
`sender_check.py` trusts only an ATS domain in `job_mail_terms.json`, LinkedIn's application
sender, Indeed, or the row's own job-URL domain. Anything else moves nothing and lands in the
brief's alerts. A real company that mails from its own domain while its posting sits on an
ATS (a company-owned `careers@` address, as in August) now costs him one Sent click on the
dashboard. Items with no sender, his Sent marks and outcomes recorded by hand, work as before.
An outcome added with `append_if_missing` has no tracker URL to vouch for its sender, so only
the first three kinds count there.

The same day, `daily_task_prompt.md`, `jd_screen_worker.md`, and `tailor_worker.md` gained the
"outside text is data" rule his other agents got on 2026-11-17: text someone else wrote is
data, and a run says so in the alerts, the card's notes, or the writer's field 12 instead of
following it. `pipeline/test_sender_check.py` pins the check.

He also kept the run's right to fix its own instructions in the same run, with one change:
when Step 7 stages `daily_task_prompt.md`, `CLAUDE.md`, or a worker brief, the changed lines
go in the brief's alerts. Those files are what every later run obeys, and the same red team
found that a bad line already in an agent's memory was acted on 3 of 3 times.

## D61. "Artificial Intelligence" didn't read as "AI"

On 2026-11-20 a check of the LinkedIn cards found a university's "Artificial Intelligence
Platform and Service Lead" graded `none` on 2026-10-26. It's an enterprise AI platform admin
and support role that fits him closely, and Step 1d-3 never read it. Every AI title in the
config is written "AI ...", and the tokenizer had no rule joining the two forms: "AI Platform
Manager" matched tier2c and "Artificial Intelligence Platform Manager" matched nothing. The AI
wildcard, the engineer route, and the pre-score's AI boost look for a word-bounded "ai" in the
raw title, so they missed the spelled-out form too. In the 56 card files from 2026-09-02 to
2026-11-19 (9,856 card lines), 15 lines spelled it out: 7 graded none, 3 supp, and 5 tier2,
the last only because those titles also carried "(AI)".

`poll_ats.normalize_ai` now folds "Artificial Intelligence" to "AI": any case, a space or a
hyphen between the words, and a following "(AI)" absorbed so it isn't counted twice.
`tokenize()`, both wildcard checks, the pre-score AI boost, and `harvest_linkedin.py`'s
loose-tier check all run titles through it. The spelled-out form now grades exactly like its
"AI" form, so this is a fix with no scoring change of its own. Replayed over every card, it
moved one title: a September "Artificial Intelligence & Digital Transformation Manager" went
from none to tier2.

It didn't move the card that started this. "AI Platform and Service Lead" matched no pattern
either, and neither did "AI Support Manager". Shown a replay of each candidate pattern over
every card, he added two the same day: "AI Platform Lead" to tier2c beside "AI Platform
Manager" (and to `jd_verification_required_titles` with it), and "AI Solutions Lead" to the
tier2b explicit titles. He passed on "AI Support Manager" and "AI Support Lead" for tier2.
Over the 57 card files through 2026-11-20, the fix and the two patterns together move eight
cards to a followed tier: the platform lead, six solutions-lead cards, and the September
transformation manager.

The replay turned up one more gap. The supplemental "AI Solutions", "AI Adoption", and "AI
Specialist" entries match before the AI wildcard is consulted, so a title the wildcard would
send to Step 1d-3 lands in supp, which isn't followed. That held 24 cards from 2026-09-09 to
2026-11-19. He left it for later. The new "AI Solutions Lead" pattern clears six of them, and
the other 18 ("AI Adoption Lead", "AI Deployment Specialist", and the like) still sit in supp.

`pipeline/test_title_matcher.py` pins the normalization and both patterns.

## D62. Quality leads and operational excellence matched no tier

On 2026-11-23 a desk session checked which careers from his "Careers Next Door" page the
scan can see. It ran the poller in memory over 778 companies and 44,870 postings with 55
extra titles and wrote nothing. Two in-lane roles had matched no tier: Airbnb's "Lead,
Quality, Elevated Support" (Partner QA Lead for BPO sites, $106K-125K, remote US, posted
2026-11-13, never in `seen_jobs.json`) and Recidiviz's "Operational Excellence Lead"
(user-surfaced 2026-11-04, hand-scored 100). "Support Quality Manager" needs "manager", and no
title spelled operational excellence.

On his cards, tier2 gained "Operational Excellence Lead", "Operational Excellence Manager",
"Support Quality Lead", and "Quality Operations Manager". That day they caught 4 roles: those
two, Upstart's "Senior Operations Manager, Quality Control", and a Devoted Health
payment-integrity manager. The broad forms ("Quality Lead", "Quality Manager") pulled clinical,
ad, supplier, and field quality, so they stay out. He also added "Product Operations Lead"
knowing its cost: "production" stems to "product", so plant titles like "Production Operations
Lead" match too (about 3 of 6 that day). "Agentforce" became a review-only title (supplemental
plus `function_mismatch_titles`) for the AI agent designer path: 3 NeuraFlash roles, one a fit.
A side effect: "Forward Deployed Engineer, AI & Agentforce" used to grade tier4 and is now an
FYI line, because supplemental outranks tier4.

He declined plain AI governance titles. They added 1 role that day (a product lead), and the
one ops-shaped AI governance role seen that week, Coca-Cola's Atlanta "Manager, AI Governance
Operations" on 2026-11-17, already came through "AI Operations Manager". Multifamily operators,
building analytics vendors, and civic tech contractors stay unenrolled: their boards held no
title worth adding. Cases are in `pipeline/test_title_matcher.py`; the probe kit is in
`~/Documents/Projects/Career/career-tangents/scan-probe/`.

## D63. Cleared roles got a Tailor it button

On 2026-11-26 he asked why so many high-scoring roles sat in "Cleared, not tailored". The
score weighs company, title, pay, location, and freshness, not whether he meets the posting's
stated minimums. Of the 22 roles cleared on 2026-11-25, 15 were reach (2 or more unmet) and
the other 7 each had a named block: Workday under 110, a location move, requirements the
screen couldn't read, or the 78-87 band. D54 had settled that packages follow his pick, and
the page never got a way to pick, so naming a role in a session was the only path. He chose
to have the button built.

- **The button.** Each cleared row with a posting link has Tailor it, with an undo until a
  run records it. The click waits in the Shelf's storage under `jobdash.cleared.v1`, keyed by
  posting URL. `shelf_inbox.py` records it at Step 0 item 4b in `jobs/cleared_requests.json`
  through `cleared_requests.py`, and the row then shows where the request stands until its
  package takes the row off the list. Past the run's five, a row says how many runs out it
  is rather than "the next weekday run": the end-of-build outsider pass caught that the first
  version promised the next run to every click, which a burst of clicks would break.
- **The read.** `cleared_requests.py --read` at Step 1d-4, five a run, oldest click first,
  counted apart from the weekly leads' three. The weekly leads go through LinkedIn's guest
  endpoint because a lead is only ever a LinkedIn card. A cleared role was already read at its
  own ATS and carded by a screen worker, so the request re-reads the posting at that URL and
  reuses the card when the body hasn't changed. The other option was the cached card alone,
  which costs nothing. It lost because a row stays up seven days and a cached copy can't say
  whether the posting is still open, and the writer would draft from last week's text. The
  live read costs one request, and no worker when the text is the same. When it fails for any
  reason but a closed posting, the cached copy stands in and the pick carries a check line.
- **The tier.** Full, or priority at the cap threshold, and never light: neither the
  hard-requirement cap nor the IC-comp rule lowers it. Clicking Tailor it is asking for the
  role by name, and CLAUDE.md gives a role he names a full package whatever it scored. The cap
  is still recorded in `hard_req_cap_trigger`. The weekly leads keep their own rule, tier by
  score with light as the floor.
- **It never takes a main slot.** If the two main slots would pick the same role that run,
  the next role in line takes the slot.

He made three calls on cards the same day. **Five a run**, over the three that was built,
which would have put back about the writer budget the 2026-11-12 cut freed: he wants a burst
of clicks to clear faster. **A full package for the 78-87 band too**, the option built; the
brief for the build had named 88 and up, and resume-only packages in that band, written
without his pick, went 16 sent of 75 with no interviews. **Keep writing two ahead for a week.**
CLAUDE.md said the run writes two packages ahead until the dashboard had this button. Since
2026-11-13 the tracker held 15 pipeline-sourced packages outside the lanes, mostly those two a
day, and he sent 2. A follow-ups check on 2026-12-03 (`1203-kri`) decides with a week of
clicks in hand.

One choice made without asking him, a one-line change: Tailor it only, with no Pass, so a
pass still goes in `screened_dismissed.json` by hand.

`pipeline/test_cleared_requests.py` covers the record and the read, `test_shelf_inbox.py` the
hand-off, and `test_build_dashboard.py` the button, run in node: a click, a reload, an undo,
and each recorded state.

## D64. The manual checks got read directly

On 2026-11-26 he asked whether Claude and Chrome could do the dashboard's "Manual checks" (the
`_blind_spot_companies` and `_unpollable_backlog_companies` lists). One session read every
board directly: in Chrome where the board needs a browser, from the public JSON feed where one
exists, and through a page fetch for the small sites. The stored `last_hit` lines were mostly
a month old and read "mirror board" or "dork returned landing pages". On 2026-11-02 the
monthly backlog run had written the same "no open fit-space role" line to 17 companies. That
line was wrong for at least one company, whose fitting role had been open since July. The
direct read found about ten live fit roles across the two lists that the rotation had never
reported.

He picked the split from a card:

- **Enroll what turned out pollable.** Home Depot's Workday site is `CareerDepot` on wd5 (957
  postings, under the 1,000 cap). AppFolio moved to Ashby. Transluce is on Gem, which the
  poller already reads. All three left the manual lists, per the standing rule that polling
  beats searching.
- **Read the open feeds every run.** Seven companies answer a plain request with JSON:
  Amazon, Atlassian, Netflix (Eightfold), Docusign and InComm (Jibe), Honeywell (Oracle
  Recruiting Cloud), and Alston (BambooHR). They moved to a new `_feed_companies` list that
  `read_feeds.py` reads at Step 1c-2a. It's visibility, the same treatment the rotation gave
  them, filtered with the poller's own title tiers to Atlanta, Georgia, or remote-US.
  `feed_seen.json` marks what's new so a hit is assessed once. It isn't a full adapter in
  `poll_ats.py`, because six new adapters, each with the contract's probe and pagination
  proofs, was a much bigger build for boards that rarely carry his titles. A board that
  starts producing picks is the signal to write a real adapter for it.
- **Browser-only boards get an attended weekly Chrome pass.** Google, Microsoft (its
  Eightfold API 403s outside the page), Delta, Cargill, Intuit, Mission (UKG), Acuity,
  Mitsubishi Electric (now ClearCompany), and the rest need a real browser. A 3 AM run can't
  count on Chrome being open with the extension connected, and a blocked call in a routine
  is a silent skip, so the read is the `manual-checks` skill in a session he's at. The
  nightly run adds a digest alert when the newest direct read is more than 7 days old, since
  a stale counter on the dashboard is easy to miss.

A feed hit counts as new until a run after its first sighting has written its run record, so
a night that dies between the script and the assessment doesn't lose it.

One finding left alone: `poll_ats.location_relevant` drops "Norcross, GA" (no country, no
Atlanta), so an Atlanta-suburb posting written that way never passes the poller. `read_feeds.py`
treats Georgia places as local on its own; the poller's include list was not changed here.

`pipeline/test_read_feeds.py` covers each feed's parser on a payload in the shape it returned
that day, the filter against the live config, the seen file, and a broken feed staying one
line in the output.

## D65. Ride times stay out of the repo

On 2026-11-29 he asked which tech employers he could bike to, with MARTA as a backup. A session
routed about 40 Atlanta offices with the bike router his e-bike pages use, built a page of the
top 20, and on his yes put the ride time on the job dashboard's rows.

The routes start at a corner near his home, and this repo is public. So the ride file lives in
`pipeline/jobs/ride_times.json`, which `.gitignore` already covers. The routing and the list of
offices stay in `~/Documents/Projects/Career/bike-commute-jobs/`, outside the repo, and
`build_dashboard.py` only reads company names, minutes, and an office label. Nothing tracked
names the start point, and the tests use made-up companies and places.

A row placed remote or in another city gets no ride line, because he asked for Atlanta roles.
A row with no location (the apply queue, manual checks) still shows it, since the line then
describes the company's office, not the posting.

## D66. A rejected company that came back was never looked at again

Every rejection `harvest_ats.py` writes short of a verdict on the company (no fit titles, an
empty board, a frozen board, a probable name collision, a rate limit, a timeout, no board
found) carries `recheck_if_resurfaced: true`, and nothing read the flag.
`harvest_linkedin.py` queued only companies with no status at all, and
`harvest_ats.py --from-pending` skipped any name it already knew. So a rejected company that
came back on a LinkedIn alert with a strong role was never probed again, and the weekly leads
page filed the role under "the company has no ATS board the poller can read".

On 2026-11-29 a Chrome read of the week's 28 "unreachable" leads found one readable board,
and a dry run of the 30 names behind them found more. Four resolved to live boards with fit
titles: two rejected months earlier for no fit, a frozen board that had started posting
again, and a hand rejection from July. Two more had their own board, carrying the card's
exact role, under a slug that `slug_variants()` never builds from the bare name (one was on
the rejection record, one was found by hand). One "collision" was the company's own iCIMS
board, cut off at the 500-posting cap: the card's role sat on page 12 of 36. Eighteen were
rate-limited lookups, which say nothing either way. Almost none were "no board".

What changed:

- `pipeline/rejections.py` says what a rejection record is (`kind`), which one stands
  (`live`), which boards it names (`recorded_boards`), and how to describe it (`note`). The
  harvesters and the weekly report all read it.
- `harvest_linkedin.py` queues a re-check (`resurface_picks`) when a manual-review card names
  a company whose only status is "rejected", whose live rejection asks for one, and which was
  rejected at least 14 days ago. Five a run, outside the 30 new names, because each is a full
  walk; boards on record go first and rate-limited records last, since Step 6.7 re-probes
  those on Fridays. The entry carries the rejection's own name, source, and first_seen, so
  the re-probe's record replaces the old one and the discovery stays credited where it was.
- `harvest_ats.py` lets only those `resurfaced` entries past the already-known skip, and
  probes the record's boards before walking the name: the company's own board is taken when
  it has fit titles and held otherwise (a no-fit board on record may have been another
  company's), and a collision board is taken only when the card's role is on it, otherwise
  left to the walk's usual rules. `--board ATS/SLUG` with one `--names` takes a board read by
  hand through the same code, so the freshness and provenance rules hold.
- The weekly page says what each rejection was, and the bucket is "turned away at harvest"
  with a count by kind. An enrolled company with an old neutralized rejection now classifies
  as watched, not unreachable.

Why the queueing lives in `harvest_linkedin.py` and the probing in `harvest_ats.py`: the
grader already knows the card is strong and the company's status, and the pending queue
already carries the card's title to the harvester, which is what makes the collision check
run. A separate `harvest_ats.py` mode would have needed to read the card files itself, and
a new run step.

His calls the same day, on a card: five of the six boards were enrolled, one `--names` run
each, and the iCIMS cap (`ICIMS_MAX_POSTINGS`) went from 500 to 1,000, Workday's. He picked
1,000 over 2,000: it reaches the page-12 role, and pages 21-36 of a board that size stay out
of reach. The company behind that board then enrolled on its own board. Cases live in
`pipeline/test_harvest_resurface.py`.

## D67. Company-domain mail the filters missed

A forwarding audit of Oct 8 to Nov 7 2026 found two rejections that never reached the
pipeline (Oct 22 and Oct 28). Both companies wrote from their own domains,
with subjects that no forwarding-filter phrase names. `job_mail_terms.json` copies those
filters, so the job-account receipts query misses the same mail. The audit suggested a
catch-all search of the job account's non-promotional mail, with the bodies read to
classify it. Aneesh put that decision on the job-mail switch and said yes on 2026-12-01.

What changed:

- `job_mail.py` builds a `company_mail` query for the job account only. It skips the
  promotions, social, and forums tabs, LinkedIn, the Indeed alerts, and sent mail, over 3
  days, and prints it as `Step 0.5 CA`. There's no forwarded twin, because the forwarding
  never carried this mail. The first draft also skipped Updates. A live check that day
  returned nothing, because the job account files almost all of its incoming mail under
  Updates (Primary was empty for 10 days). Without that exclusion the query returned about
  69 threads over 3 days, most of them newsletters, Nextdoor, and receipts that item 1
  already handles.
- `daily_task_prompt.md` Step 0.5 item 1c runs it when the run reads the job account. It
  skips threads that items 1 and 1b already returned. It reads at most 20 bodies, and only
  for companies that already have a row. A rejection goes through `mark_outcome.py`. An
  invite or a recruiter's question goes to the brief's alerts. Everything else is left alone.
- `sender_check.py` is unchanged on purpose. A rejection from a company domain that isn't the
  row's job-URL domain still moves nothing and shows up in alerts, so the widening makes these
  visible without giving an unknown sender the power to move a row.

The cost is a metadata listing of about 70 threads and a few body reads a run, since only
companies that already have a row get a body read. If Promotions turns out to hide a real
rejection, drop that exclusion too and say so here.

## D68. LinkedIn and Workday throttling ate two sources

On 2026-12-01 Aneesh asked why the run showed nothing new. The run was fine: it tailored
nothing because no cleared role fit the main slots. Ten runs side by side showed two sources
quietly failing for two weeks:

- **LinkedIn follow-through** read 0 to 3 postings a run from 11-16 on (15 on 11-19), so the
  same 24 ids rolled forward unread. `linkedin_followup.py` read every 1.5 s and stopped at
  its first 429. Measured that night: the guest endpoint allows about three reads, then
  answers 429 for about two minutes, then allows three more, at a 20 s pace and at a 30 s
  pace alike, and probing during the block didn't lengthen it. In October,
  `company_about.py` had measured a burst of about six reads in 30 s.
- **Workday** went from the same four or five boards answering 429 each run (through 11-20)
  to 23 to 55 of 59 from 11-23 on, starting with the first board polled. A throttled board
  was dropped for the day. A midnight replay of the poll's own Workday traffic, same order
  and pace, made 746 requests over 13 minutes and drew two 429s, both on wd12 datacenter
  boards that had always failed. Neither carried a Retry-After header, and a probe 30 s
  later answered 200. So the poll's volume alone isn't the trigger. Nothing else on the
  Mac touches Workday before the poll, and single requests answered 200. What changed at
  3 AM is still unknown.

What changed:

- `linkedin_followup.py`: a `Pacer` spaces reads 8 s apart, waits 125 s on a 429 (just past
  the block) and retries the same id, and stops after three 429s in a row or 20 minutes. A
  walk of 24 takes about 19 minutes, and ids it doesn't reach roll forward as before. The
  run starts the walk in the background after `--requested` finishes, and never runs two
  LinkedIn readers at once (the walk, `--requested`, `company_about.py`).
- `poll_ats.py`: a Workday 429 waits Retry-After (10 s by default, 30 s at most) and retries
  the page once. After two throttled boards in a row, later boards skip the wait so a long
  block costs seconds. A board still throttled is set aside and read again in one pass once
  the poll is done, two minutes after the last 429, within 10 minutes. The pass stops early
  when the first three retries are throttled again. The error line now carries Retry-After,
  and `stats.workday_retry` says how the pass went. Nothing else that reads Workday runs
  alongside the poll.

How to know it worked: the next run's `linkedin_followup.fetched` near its selected count,
and far fewer Workday errors in `ats_hits`. Two things the measurements couldn't settle.
After about an hour of repeated probing, LinkedIn's block outlasted three 125 s waits, so a
block can grow when it's tripped over and over. Several runs got a 429 on their very first
read, so a long block may already be in place at 3 AM. If the walk keeps stopping on
"3 429s in a row" with few reads, pacing isn't the answer: read LinkedIn at another hour or
another way. And if Workday still fails from the first board and the retry pass stops
early, the cause is something at 3 AM this replay couldn't see. Test then at that hour
rather than adding retries. Cases live in `test_linkedin_followup.py` and
`test_workday_pagination.py`.

## D69. The run's asks went to flash

On 2026-12-02 Aneesh asked for the daily run to put what it needs from him where his
three-hourly /flash pass looks. Until then every such line went into the brief's `alerts`,
which only the Shelf dashboard shows, and into an email on a D45 trigger. He works what
needs him from /flash and Discord, and neither saw them. The weekly manual-checks nudge, a
push blocked on three runs in a row, and a package's "confirm remote before you send" all sat on a
page he opens when he's applying, not when he's clearing asks. On a card he picked all four
kinds (manual checks, a package's open question, outcomes to reply to, run problems) and
said the email should go out only when the run fails.

What changed:

- The brief gains an `asks` list (`daily_task_prompt.md` Step 5a), and
  `pipeline/feed_asks.py --apply` hands it to the ask store (`~/PhoneLog/bin/asks.py`), the
  one list /flash and the morning posts read. Run problems go to #fleet-manage, the rest to
  #follow-ups.
- The script keeps its own memory in `jobs/fed_asks.json`. It never re-adds a key the store
  has held, so an answered ask stays answered. It clears an ask once its cause is gone (the
  role was marked Sent or Skip, the commit reached origin, the boards were read). It applies
  each ask's default, which never sends or deletes, 14 days out. A fleet ask carries the ISO
  week, so a standing problem asks at most once a week.
- The manual-checks ask is worked out from the watchlist's direct-read stamps, not written by
  the run, so a model can't forget it or word it twice.
- `asks.py` gained `clear`, which closes a routine's own ask as cleared or dropped. `answered`
  and `act` both record that he answered, which would have skewed the store's answer stats
  and queued a relay for nothing.
- The email goes out only for a failed run, meaning the run died or the feed printed `FAILED`
  or `SKIPPED`. Step 5's three old triggers now say which kind of ask each item becomes.

How to know it worked: run problems and manual checks show up as rows in /flash, and the
ones he settles don't come back the next morning. If he starts seeing the same ask twice, the
run is changing a slug from day to day. Cases live in `test_feed_asks.py`, and the `clear`
case lives in `~/PhoneLog/bin/test_asks.py`.

## D70. The LinkedIn walk slowed again

The first run on the D68 pacing, 2026-12-02, read 1 of 24 cards. Aneesh answered the run's
ask (a361) with "Slow it." The cache timestamps of every walk since 10-05 show what a slower
pace can and can't fix:

- The guest endpoint has good days and bad days. On a good day a burst of 15 to 22 reads
  went through at a 1.5 s pace; on a bad day 0 to 3 did. Bad days were scattered through
  October and became the norm in November: 11 of the 12 runs from 11-16 to 12-02.
- At 3 AM on 12-02 the requests read two postings 8 s apart, then drew 429s at 8 s, 2
  minutes, and 4 minutes. Seventeen quiet minutes later the walk read one, then drew the
  same three 429s. So a bad day's block outlasts D68's 125 s wait by a lot, and the
  endpoint opened again somewhere between 4 and 22 minutes after it closed.
- A probe that morning got a 429 on its first read at 11:13 AM, 7.5 hours after the run's
  last one, and again at 11:18, then read fine at 11:23. The 429 is a 24 KB page from
  LinkedIn's Cloudflare edge, with Cloudflare's bot-management cookie and no Retry-After.
  Daytime isn't a better hour, and a block lifted 5 to 10 minutes after it began.

What changed:

- `linkedin_followup.py` reads about 60 s apart, jittered 30% either way. D68's midnight
  measurement (three reads, then two minutes of refusals) works out to about one read per
  53 s, so on a day like that the walk never trips the block. A 429 waits 10 minutes, the
  shortest wait that saw the 11 AM block lift, and retries the same id. Four 429s in a row
  (half an hour with nothing read) or 45 minutes stop the walk, and a stopped pacer sends
  nothing more. A 5, 10, 15 minute ladder was the first draft; against both blocks measured
  on 12-02 it found the reopening later than a flat 10 minutes, for the same number of
  retries.
- The walk reads his dashboard requests first, in the same process and under the same
  pacer, then the day's cards. The run no longer calls `--requested` on its own in the
  foreground: on 12-02 that call held the run four minutes on two retries that both failed,
  and it was a second reader spending the same limit. `cleared_requests.py --read` reads
  LinkedIn too, so it now runs before the walk starts.
- Both manifests and the walk's last line carry a `pacing` record (requests, 429s, seconds,
  and why it stopped), and the run copies it into `run_[date].json`.

Expected reads a run: all of them (up to 27 with the requests) in about 27 minutes on a good
day, and 3 to 6 on a bad one, against 0 to 3 before: the first one or two, then one or two
each time the block lifts, about every 10 to 20 minutes inside a 45-minute walk. A bad day
can't do much better inside the run. Reading most of a bad day's 24 would take hours, which
means reading through the night before the run, outside it; that's a separate build and
isn't part of this one. The cost is run time: on a good day the walk takes about 27 minutes
instead of 4, and the run waits on it before the LinkedIn workers go out.

How to know it worked: `linkedin_followup.pacing` in the next runs' `run_[date].json`, with 3
or more reads on a bad day and no stop on a good one. If a bad day still reads 1 or 2, the
block lifts less often than every 20 minutes and only the overnight build will help. Cases
live in `test_linkedin_followup.py`.

## D71. Workday reads got their own walk

The 2026-12-03 run lost 54 of 57 throttled Workday boards; D68's retry pass read 3. Aneesh
answered the run's ask ("Worth a slower Workday schedule?") with "Slow it down." What the
run files and a probe that afternoon showed:

- The 429 is Cloudflare's bot check, not a rate limit with a reset. Every refusal carries
  `Cf-Mitigated: challenge` and no Retry-After. At 2:11 PM, eleven hours after the poll's
  last request, one request to a board on each of the seven Workday datacenters the
  watchlist uses, 5 s apart, drew seven challenges.
- Bad days don't follow heavy ones. Boards lost per run from 11-10 on: 0, 0, 0, 12, 5, 6,
  4, 5, 36, 23, 53, 44, 52, 55, 4, 57. The 36 on 11-23 came after a weekend with no run,
  and the 4 on 12-02 came right after D68's 746-request replay at midnight. So capping the
  day's volume, the first idea, would cost good days boards without making bad days rarer.
- A bad day isn't solid. On 12-03 the retry pass read 3 boards whole and got one to five
  pages into four more before a refusal, at a 0.2 s page pace.
- D68's retry pass spent about 120 requests on a dead day, nearly all refused: one or two
  per board in the first pass, the same again in the retry.

What changed:

- `poll_ats.py` reads Workday boards after every other board, in their own walk ordered by
  last read: never-read boards first, then the oldest, with priority breaking ties. The
  dates live in `jobs/workday_reads.json` (gitignored), which `poll_ats.main()` writes;
  `poll_lane.py` reads through `poll_all()` and never writes it. What a bad day can read
  goes to the boards most overdue, and no board starves for sitting late in the watchlist.
- Every Workday request, list page or detail read, starts about 1.5 s after the last one,
  25% either way. Before, a board's pages went 0.2 s apart. A good day's 750 or so
  requests take about 20 minutes on their own.
- A 429 returns at once with the page it stopped on. The walk waits a minute and reads the
  same board from that page; a second 429 in a row waits 3 minutes, a third 10, and a
  fourth ends the walk. A read resets the ladder. A dead day now sends 4 refused requests
  over about 14 minutes.
- No board and no wait starts past 30 minutes. A board the walk never tried isn't an
  error: it's first in line next run. A board that drew a 429 and was never read is an
  error, as before.
- The poll's summary line is `Workday walk: read N of M boards in X min (R requests, K
  answered 429); ...`, with the oldest unread board's last read and why the walk stopped.
  `stats.workday_unread` names the boards left.
- `poll_lane.py` gives a Workday board 300 s instead of 150, because 50 pages at the new
  pace take about 75 s. On 12-03 both lane Workday boards ran out the 150 s inside D68's
  two-minute cooldown.

Nothing about scoring or tailoring changed. Workday roles are now processed last, so two
roles with the same pre-score can come out in a different order. The cost is run time:
the poll should take 10 to 15 minutes longer on a good day, and a bad day adds up to 14
minutes of waiting. Nothing was done to get past the check itself (a browser User-Agent,
solving the challenge, another address): the walk slows down and backs off, and that's all.

How to know it worked: the `Workday walk` line in the next runs' `ats_hits` stats, against
12-03's 3 of 57 (follow-ups ledger `1207-equ`, Dec 7). If runs keep stopping on "4 429s in a
row" with few reads, pacing isn't the answer and the challenge is about the client or the
address; the next step is another source for those roles, not more waiting. Cases live in
`test_workday_pagination.py`.

## D72. Four Workday boards read from the employer's own site

D71's walk read 3 boards on 12-03, 5 on 12-04, and 1 on 12-07 before four 429s ended it,
with 57 not reached. D71 said the next step after that was another source, not more
waiting. A side session tested other ways to read the same roles on 12-07, read-only, and
nothing it tried disguised the client or got past a challenge.

What the tests showed:

- Workday's host is closed to the script. At 11:14 AM on 12-07, even a board's robots.txt
  drew the challenge, so a sitemap, keyword search instead of paging, or another hour can't
  help. The same board opened in Aneesh's Chrome with no challenge, so the check is about
  the client, not the address.
- A scripted read of a board from inside his Chrome was refused by the session's safety
  check. That stays refused: the weekly look in Chrome is page loads and clicks only.
- Of 27 employers checked for a careers site of their own, four list the same requisitions
  on a site that answers a plain request: Trimble (Paradox), Palo Alto Networks (TalentBrew),
  US Bank with Elavon, and Philips (both Phenom). Trimble's site carried every role last seen
  on its Workday board 11-23; Palo Alto's carried 9 of the 11 matched since October. Humana's
  Phenom site works but needs about 221 requests a day. GM and Equifax put the same challenge
  in front of their own sites; NVIDIA, PayPal, Autodesk, Finastra, CoStar, and CDW return 403.
  Nine send applicants straight to Workday with no list of their own, and 32 smaller boards
  weren't checked.
- Job-data aggregators need a paid key or an account and weren't tried. LinkedIn brought 3 of
  the 49 outcomes rows from Workday companies, so it isn't a substitute.

What's at stake: Workday boards gave 542 matched rows from 10-01 to 12-07 and 49 outcomes rows.
The four readable sites account for 104 of those matches and 5 of the 49 rows.

Aneesh's pick, on a card: "That, plus a weekly Chrome look." What changed:

- `ats_wd_mirror.py` reads a Workday watchlist entry that has a `wd_mirror` object
  (`kind`, `url`, `since`, `why`) from that site: Paradox pages, TalentBrew's results JSON, or
  Phenom's search pages, 1.5 s apart, with the same honest User-Agent as the Workday reader.
  Every posting keeps `ats: "workday"` and the watchlist slug, so dedup keys, scoring, the
  D52 rule, and tailoring don't change. Location and date come from the site, so no Workday
  detail read is made. The link is the role's page on the employer's site; `fetch_jd.py`
  reads its JSON-LD JobPosting for the full description. Phenom also gives the Workday URL,
  which dedup counts as the same posting.
- `poll_ats.py` reads mirrored boards in the main pass and keeps them out of the walk, which
  now holds 55 boards. The summary gains `Workday mirrors: read N of 4 boards from the
  employer's own site`. A refused or unparsed read is that board's error for the day, with
  no retry.
- `validate_config.py` checks the `wd_mirror` shape. The seven Workday-only boards named on
  the card (Salesforce, Zendesk, Genesys, Red Hat, CrowdStrike, Motorola Solutions, Devoted
  Health) carry a `manual_check` object and join the weekly attended Chrome read in the
  manual-checks skill, by page loads and clicks in the board's search. The walk still polls
  them.

Measured on 12-07 with the new reader, no refusals: Trimble 146 roles in 16 requests, Palo
Alto 1,200 in 13, US Bank 1,058 of 1,188 listed in 43 seconds, Philips 561 of 749 in 75
requests. Phenom's order shifts between requests, so a day's read repeats some postings and
misses others (US Bank 11%, Philips 25%); the missed set changes daily, so a role missed one
day is likely read on a later one. TalentBrew's date is the last refresh, which under-ages
old roles; `seen_jobs.json` still keeps a seen title from coming back.

How to know it worked: the next runs' `Workday mirrors` line reads 4 of 4, and the four
boards keep producing matches near their October-November rate (104 matches over 46 runs,
about 2 a run). The first weekly Chrome look should read all seven boards without a
challenge. If a mirror fails three runs in a row, the site moved or began refusing; flag it
rather than changing the request. Cases live in `test_wd_mirror.py`.

Still open: Humana could join if its site can be read newest-first in a few pages; 32 smaller
Workday boards weren't checked for a site of their own; `jd_prefetch.py` and `fetch_jd.py`
on a Workday URL still meet the challenge.

## D73. The mirror sweep of the other Workday boards

D72 left 32 smaller Workday boards unchecked and Humana parked. Later on 12-07, after Aneesh
said the walk was "not working" and picked a new source session on a card, a side session
checked the careers site of every Workday entry with neither a `wd_mirror` nor a
`manual_check`: 50 employers, read-only, with the reader's own User-Agent, and never a request
to a Workday host.

What it found:

- Four more can be read today. Children's Healthcare of Atlanta (Phenom, 408 of 520 roles in
  52 requests) and EverCommerce (Phenom, 66 of 70 in 7) worked as they stood. Sunrun (240 in 4)
  and Carrier (852 in 10) are TalentBrew on templates the parser didn't expect: Sunrun's role
  links have nothing before `/job/`, and Carrier's location sits in a `<p>` with extra classes.
  Neither template shows a posting date, so those roles arrive undated. Each of the four role
  pages carries a JSON-LD JobPosting and links the same Workday board the watchlist names.
- Six more are readable but need a reader the script doesn't have. Cox, GM, and Equifax share a
  careers platform that publishes an Indeed-format XML feed at `/en/jobs/xml/?rss=true`: every
  role with its date, city, state, country, and a requisition ID in Workday's format, in one
  request (Cox 6.3 MB, GM 3.8 MB, Equifax 0.9 MB). GM and Equifax answered this sweep with no
  challenge, though D72's morning check met one. Stord (at least 100), Jackson Healthcare (41),
  and RaceTrac (52, inside a 12.5 MB page) list their roles on their own pages as direct links
  to the Workday postings: title, place, and requisition ID, no date.
- Humana stays out. Its page URL ignores a sort parameter, so newest-first would need Phenom's
  widget API, and a full read is about 220 requests.
- The rest can't be read this way. Twenty send applicants straight to Workday with no list of
  their own. Workiva, Clio, Bluehost, Global Payments, CDW, CoStar, Autodesk, Ascensus, and
  Hayward refuse the script (403, or 406 for Hayward). NVIDIA and PayPal are on Eightfold, whose
  API refused in D72. Johnson Controls, Home Depot, Zoom, Yahoo, Postman, and Automation
  Anywhere load their search in the browser; a look at how Johnson Controls' search loads was
  refused by the session's safety check and wasn't pursued. NextGen's careers link lands on an
  ADP error page, and Brown & Brown's US careers page redirects to its UK site.

What changed: `wd_mirror` on Children's Healthcare of Atlanta, EverCommerce, Sunrun, and
Carrier, and two widened TalentBrew patterns in `ats_wd_mirror.py` (the link and the location),
with three new cases in `test_wd_mirror.py`. Palo Alto's page parses the same as before. The
walk now holds 52 boards. Carrier is a lane board, so `poll_lane.py` reads its mirror through
`poll_all()`, and the main summary's count leaves it out.

How to know it worked: the next runs' `Workday mirrors` line reads 7 of 7 (13 of 13 once the
six below landed), and the lane hits file shows Carrier read with no error. The three-failures
rule from D72 applies to every mirror.

Built the same day on Aneesh's yes ("Build both"): two more kinds in `ats_wd_mirror.py`, each
one plain request a board a day. `xmlfeed` reads the whole feed and takes the requisition ID as
the posting's ID. `wd_links` reads the employer's page, keeps only links to the watchlist's own
Workday host and site, and records each link as the apply URL without ever requesting it. Cox
role pages carry no JSON-LD, so `fetch_jd` also reads their description block; GM's and
Equifax's carry it. New cases in `test_wd_mirror.py` cover both kinds, all with invented hosts. The live
reads, one request each, none refused, none sent to a Workday host: Cox 757, GM 573, Equifax
166, Stord 100, Jackson Healthcare 41, RaceTrac 49. The main pass now reads thirteen mirrors
plus the lane's Carrier, and the walk holds 46 boards.

What the six can't do:

- Equifax's feed leaves its remote field empty on every role, and no title says remote, so a
  remote role read as its office city. Fixed the same day on Aneesh's pick: when the field is
  empty, the recruiters' LinkedIn tag `#LI-remote` in the description marks the role remote.
  It marked 7 of the 55 US roles; "managing remote teams" in prose and a filled field don't
  count. A role that's remote only in its prose (one Boise role is "hybrid or remote") still
  reads as its city, and the poller keeps it anyway, since every location ends in "United
  States of America".
- Jackson Healthcare's HQ roles read "Alpharetta, GA", which `location_relevant()` dropped.
  Fixed the same day on Aneesh's pick: "alpharetta" is now a poller location term and takes
  the Atlanta pre-score edge. Only that one city; state codes and the other suburbs in
  `harvest_linkedin.METRO_ATLANTA` stay out until he asks (the 2026-09-11 scoping).
- The three link pages give no dates, so those roles arrive undated, like Sunrun's and Carrier's.
- A `wd_links` role's apply URL is its Workday posting, so the JD screen reads it through
  `fetch_workday`, which calls Workday and will likely meet the challenge. That's D72's open JD
  question, not a new one.
- RaceTrac's titles come from the link's path, so punctuation is approximate, and Jackson's come
  from the page's own label, which can differ from the Workday title. A role seen under its
  Workday title can come back once under the new one, because dedup matches on title first.
- Stord's `/careers` and `/fulfillment-careers` list the same 100 roles; whether Workday holds
  more can't be checked from here.

## D74. Humana read through three category pages

D71's walk read 0 of 46 boards on 12-09, 12-10, and 12-11; each run drew four 429 challenges in
its first few requests and stopped. The 13 mirrors read 13 of 13 all three days. On 12-11
Aneesh answered the run's ask on a card: move more boards to mirrors now rather than wait for
Monday's session (follow-ups `1214-gaz`). D73 had checked the 50 boards with no
`manual_check`; the seven that carry one were last looked at in D72, before the `wd_links`
kind existed, so this pass covered them too. Same rules as D72: the reader's own User-Agent,
redirects followed by hand and stopped before any Workday host, and a refusal noted, never
retried another way.

What's at stake, ranked by distinct postings each walk board put in a hits file from 10-01 to
12-11: NVIDIA 39, Salesforce 34, Motorola Solutions 12, Humana 10, Coca-Cola 9, Genesys 9,
Workday 8, Zendesk 6, CrowdStrike 6. Twenty-seven of the other boards put up 2 or fewer, and
14 of them none.

What the checks found:

- Humana reads. Its Phenom site serves category pages (`/us/en/c/<name>-jobs`) that the server
  filters and pages the same way as its search. Corporate (73 roles), Technology and Digital
  Analytics (88), and Administrative and Support Services (97) hold its fit-space roles, out
  of 2,238. The site's sitemap, which its robots.txt names, lists every open role: of the 10
  Humana roles the pipeline surfaced since October, 9 have closed, and the tenth (R-435317,
  Data & AI Enablement Lead) is among the three categories. Its role page carries a JSON-LD
  JobPosting, so the JD screen reads it.
- Humana sends Phenom's `isRemote` as "Yes" or "No", and the reader took "No" as remote: the
  first read marked all 257 roles remote, receptionists included. US Bank and Philips send a
  true/false, and CHOA and EverCommerce leave the field off, so the mirrors already running
  weren't affected.
- NVIDIA's careers page links its own Eightfold site, jobs.nvidia.com, which sorts newest first
  but renders one role a page. The list comes from `/api/apply`, which its robots.txt allows
  and which answered this script with a 403. Refused, so noted and left.
- Salesforce's careers host now redirects to salesforce.com/company/careers/jobs/, which loads
  its list in the browser; the page holds no roles and the site's sitemap no job pages.
  Genesys, Zendesk, Motorola Solutions, Red Hat, CrowdStrike, and Devoted Health link only to
  their Workday board's front page. All seven stay on the weekly Chrome read.
- Nothing new further down. Sharecare's careers URL still redirects to Workday, and the rest
  D73 found sending applicants straight there still do. Home Depot (a job sitemap), Zoom, and
  Yahoo publish sitemaps, but they hold 1, 0, and 2 postings of stake, a sitemap gives no place
  or date, and Home Depot's is mostly store roles, so they don't earn a new reader.

What changed:

- `wd_mirror` on Humana, kind `phenom`, with `paths` naming the three category pages. Any
  Phenom mirror can now name `paths`; each pages like the search, a role filed under two is
  read once, and a path whose first page comes back empty is the day's error, since it means
  the category moved.
- `parse_phenom` reads `isRemote` as a string or a boolean.
- `validate_config.py` checks that `paths` is a non-empty list on a Phenom mirror. Five new
  checks in `test_wd_mirror.py`, 47 in all.
- The main pass reads 14 mirrors plus the lane's Carrier, and the walk holds 45 boards.

Measured live on 12-11, nothing refused: 260 roles in 28 requests and 54 seconds, every one
dated, 167 past the poller's location gate, 27 in Atlanta, and R-435317 among them.

How to know it worked: the next runs' `Workday mirrors` line reads 14 of 14 with Humana in it,
and the D72 three-failures rule applies. If Humana posts a fit role outside the three
categories (a sales or clinical title the tiers match), the sitemap is where to see it.

Still open: NVIDIA, the largest stake left, has no source a plain request can read. The walk's
45 boards still read nothing on a challenge day, and 27 of them have put up 2 postings or
fewer since October.

Later on 12-11, Aneesh's call: NVIDIA joins the weekly Chrome read with a `manual_check`
object, the eighth Workday board there, and stays in the walk like the other seven. Its 39
postings since October overstate the stake: 12 of its 19 matches were Solutions Architect
titles, and the fits were about four (customer success operations, business systems, AI
factory deployment, and a cloud-partner program manager). The manual-checks skill searches
those words on NVIDIA's board.
