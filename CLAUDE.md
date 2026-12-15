# Resume Tailoring Project

## Current Session State

**Live run state lives in `pipeline/SESSION_STATE.md` (gitignored, private).** This repo is
public — surfaced companies, scores, Gmail draft IDs, and the application queue must not be
committed. Read and update `pipeline/SESSION_STATE.md` for the latest run summary, company caps,
and action queue. Do **not** restore that state into this file.

**For a follow-up on today's run, read `pipeline/jobs/handoff.md` first** (gitignored,
rewritten by each run's Step 8). It's an index of the day's evidence and says where the rest is.

**A local commit on `main` here is as good as published.** Other sessions commit and push this
branch (sessions on his word, the portfolio routine; the daily run commits at Step 7 and leaves
the push to a session). Decide whether something is fit for a
public repo when you commit it, not when you push. [D1](DECISIONS.md#d1-a-local-commit-reached-origin-within-the-hour)

**Aneesh's phone number and email addresses never go in a tracked file**, not as a default, not
as an example, and not inside quoted tool output. The PDF renderers read phone and email from
`pipeline/application_profile.json`; examples use `555-555-0100` and `jane.doe@example.com`.
`pipeline/test_contact_source.py` fails when one comes back.
[D35](DECISIONS.md#d35-contact-details-in-published-files)

**This file holds current rules only. The incidents behind them live in `DECISIONS.md`**, and a
rule that came from one links to its entry (`[D7]` and so on). Read an entry when you're about to
change or question that rule, not by default. When a new incident produces a rule, the rule goes
here in a line or two and the story goes there.

---

## What This Is
This is Aneesh Khan's resume optimization project. The master resume is in `master_resume.md`. The PDF generator is `generate_pdf.py`. Tailored versions go in `tailored/`.

## Default Behavior
When the user pastes a job description (or a link to one), do the following:

### 0. Read the writing style guide (mandatory, every task)
Before drafting ANY resume, cover letter, email, or other prose, read
`/Users/aneesh/.claude/projects/-Users-aneesh/memory/user_writing_style.md` in full and apply
it. This is not optional and not satisfied by memory of a previous session — the file changes
(e.g., 2026-07-01 it flagged that past resumes and cover letters were saturated with em-dashes).
Non-negotiables that have already been violated in shipped documents:
- **Em-dash rule:** prefer colons and semicolons for asides and clarifications. Hard cap:
  2 em-dashes per document. `fit_check.py` (Step 5) counts them in the text that renders and
  fails the package when over. `grep -c '—' <file>` is still allow-listed for anything else,
  but it counts lines containing a dash, so read the hits.
- No AI tells (phrase or structural), no corporate speak, varied sentence rhythm, confident
  voice. Run the guide's Gut Check on every finished document.

Also read `.claude/skills/career-narrative/SKILL.md` (auto-triggers as a skill in
interactive sessions; the daily pipeline reads it at Step 0). It owns Aneesh's
POSITIONING: five signature frameworks, STAR story bank, the Agent Operations evidence
map, transferable-parallel template.
Precedence: style guide + the voice rules below govern form; career narrative governs
substance; `master_resume.md` is the only source of factual claims.

### 1. Analyze the JD
- Extract the job title, company name, and key requirements
- Identify keywords that appear in the JD (tools, methodologies, soft skills, industry terms)
- Note any terminology differences from the master resume (e.g., "customer success" vs "support", "account management" vs "client management")
- **Extract the JD's top 15 exact phrases** (hard skills, tools, methodologies, role-specific terminology, responsibility verbs). Save this list — Step 6 verifies coverage. If a JD has fewer than 15 substantive phrases, use all of them.

### 2. ATS & AI Screening Optimization
Before tailoring, apply these principles based on how modern ATS (Greenhouse, Lever, Workday, Taleo) and AI screening tools (HireVue, Pymetrics, Eightfold, etc.) parse and rank resumes:

**Keyword Strategy:**
- Extract EXACT phrases from the JD — AI screeners do literal and semantic matching. If the JD says "cross-functional collaboration," use that exact phrase, not a synonym.
- Include both the spelled-out term AND acronym where applicable (e.g., "Customer Effort Score (CES)", "Key Performance Indicators (KPIs)")
- Embed keywords naturally in achievement bullets, not in a keyword-stuffed block. AI tools now penalize obvious stuffing.
- Match the JD's ratio of hard skills to soft skills. If the JD is 70% technical requirements, the resume should reflect that weighting.

**Formatting for Parsability:**
- Use standard section headers that ATS tools expect: "Professional Experience", "Education", "Skills", "Certifications"
- No tables, columns, headers/footers, or text boxes — these break ATS parsing
- Job titles, company names, and dates must be clearly separated and consistently formatted
- Use standard bullet characters, not custom Unicode symbols

**Semantic Matching (for AI-powered screeners):**
- AI tools like Eightfold and HiredScore do semantic similarity scoring, not just keyword matching. Frame experience using the same *concepts* the JD describes, even when exact keywords differ.
- Quantified achievements score higher — AI tools are trained to identify and weight metrics (%, $, #, time saved, team size)
- Action verbs that match the JD's tone matter. If the JD emphasizes "driving" and "leading," use those over "managed" or "handled"
- Recency weighting: AI screeners weight recent experience more heavily. Ensure the most JD-relevant content is in the current/most recent role.

**First-scan optimization (6-second rule):**
- Human recruiters spend ~6 seconds on initial visual scan before deciding to read or skip. The first bullet of the most recent role is the highest-visibility content after the name and summary.
- The first iApts bullet must lead with a quantified, metrics-dense achievement directly relevant to this JD. Never open with a soft organizational statement ("Lead a globally distributed team...") unless team leadership is the JD's explicit top priority.
- Strong openers: start with an action verb + specific outcome + metric. Weak openers: "Serve as...", "Work with...", "Responsible for...". Recruiters pattern-match on the first 5 words.
- If the most JD-relevant achievement for this application is the Maven AGI deployment, the CES system, the Salesforce admin work, or the scaling story — reorder so that one is bullet #1.

**Role Relevance Scoring:**
- Many AI screeners calculate a "fit score" based on title similarity, years of experience match, industry alignment, and skill overlap. Ensure the summary section explicitly bridges any title gap (e.g., if applying for "Technical Program Manager" but current title is "Technical Support Operations Manager," the summary should frame the overlap clearly).
- **Title bridge rule**: The first sentence of the summary must contain a framing that connects Aneesh to the JD's exact title. If the JD title is "Customer Success Manager," open with language like "Customer success and technical operations leader with 10+ years..." Do not keep the master resume's default "Technical operations leader..." opener when the JD title differs — AI screeners compute title similarity against the summary heavily.

### 3. Tailor the Resume Content
- Read `master_resume.md` as the source of truth — NEVER fabricate experience or skills
- **Summary**: Rewrite to mirror the JD's language, bridge any title gap, and prioritize the most relevant experience
- **Bullet order**: Reorder bullets within each role to front-load the ones most relevant to this JD
- **Bullet selection**: For older roles, you may drop 1-2 less relevant bullets to save space
- **Terminology**: Swap synonyms to match JD language exactly (e.g., if JD says "stakeholder engagement", use that instead of "stakeholder management")
- **Skills section**: Reorder skill categories so the most relevant ones appear first. Mirror the JD's skill language precisely.
- **First bullet rule**: Apply the 6-second rule (see Step 2). The first iApts bullet must be the single most compelling, metrics-dense achievement relative to this JD. Choose from: the Maven AGI deployment, the CES system implementation, the Salesforce automations, the case-volume scale-up, the global team build. The numbers for each come from `master_resume.md`. Which one leads depends entirely on what the JD weights most.
- **Portfolio projects**: `portfolio_projects.md` lists public GitHub projects citable in resumes and cover letters, each with a "cite when" trigger and a resume-ready line. Check it during tailoring; when the JD matches a trigger (AI evaluation, deployment rigor, workflow automation), work the project in — a verifiable public repo is stronger evidence than a claim. Never embellish beyond what that file states. The Friday portfolio routine appends new entries after each build. As of 2026-09-07 the renderer has a dedicated `projects` array (see Step 4), so a cited project goes in its own SELECTED TECHNICAL PROJECTS section rather than being worked into an experience bullet. Pick 2-4 per role, not every entry: `portfolio_projects.md` governs WHEN to cite via its `Cite when:` triggers, `master_resume.md` governs the factual line itself, and the career-narrative skill's Agent Operations evidence map carries the recommended order for agent-operating roles. Omit the field entirely when the JD does not earn the space; it is optional and costs a page.
- **Keep it honest**: Every claim must be backed by actual experience from the master resume

### 4. Save the Tailored Version
- Save the tailored resume as `tailored/Aneesh_Khan_[Company]_[Role]_data.json` (schema: see `pipeline/pdf_helpers.py` docstring; e.g., `tailored/Aneesh_Khan_Datadog_TAM_data.json`). **The JSON is the single source of truth**: the PDF renders from it and the coverage check reads it. Don't also write a markdown twin; write a `.md` only if Aneesh asks for one. [D2](DECISIONS.md#d2-the-tailored-json-became-the-only-resume-copy)
- `projects` is optional and guarded: omit the key and nothing renders. Include it as a list of strings, same shape as `community`, one repo per string. `check_coverage.py` counts it, so project text scores toward JD coverage like any other section.
- Use `Aneesh_Khan_` prefix — recruiter inboxes and ATS systems often surface the filename; including the candidate name improves recognition and reduces the chance of misrouted files
- Use TitleCase for company, short role abbreviation (TAM, CSM, SAM, SE, IC)

### 5. Claim, Render, and Check
**Before writing any file for a new package (before Step 4), claim the stem:**
`.venv/bin/python pipeline/fit_check.py --claim Aneesh_Khan_[Company]_[Role]`
Exit 1 means an earlier package already uses it. Take the suffix it prints.

**Once the resume and letter files exist (after Step 8), one command renders and gates:**
`.venv/bin/python pipeline/fit_check.py --drafted-now Aneesh_Khan_[Company]_[Role]:full`
Use `:light` when there's no letter, and add `--ats` for Workday, Paylocity, Taleo, and iCIMS.
It renders into `tailored/apply_now/` and reports schema, coverage, em-dashes, the voice gate,
the letter's twin check, and both page counts. **The resume is two pages at most and the
letter is one.** Clear every `[FAIL ]` line before the Step 7 summary.

**Adjusting a package from an earlier day:** `fit_check.py` won't render it, on purpose,
because it may already have been sent. Confirm with Aneesh that it hasn't gone out, render
with `render_pdf.py`, then run `fit_check.py [stem]` with no flags to read the page count.

**Fallback (manual mode):** If `render_pdf.py` is unavailable:
- Copy `generate_pdf.py` to `tailored/Aneesh_Khan_[Company]_[Role]_pdf.py`
- Update the content in the copy to match the tailored resume
- Run it using the venv: `.venv/bin/python3 tailored/Aneesh_Khan_[Company]_[Role]_pdf.py`

Output PDF to `tailored/apply_now/Aneesh_Khan_[Company]_[Role].pdf`

### 6. Verify JD Keyword Coverage
- Write the JD's top 15 exact phrases (from Step 1) to `tailored/Aneesh_Khan_[Company]_[Role]_phrases.json`. The `coverage` line of the Step 5 report is this check: each phrase as a literal, case-insensitive substring of the resume JSON (summary, competencies, titles, bullets, projects, education, skills, community; renderer markup stripped). A missing phrases file is a FAIL. `.venv/bin/python pipeline/check_coverage.py <data.json> <phrases.json>` still runs standalone and still accepts a `.md` path for older tailored versions.
- **Target: ≥80% (12 of 15).** If below 80%, revise the JSON: reorder bullets, swap terminology, or re-surface skills — **without fabricating experience** — then re-run the check and re-render the PDF
- **Second-pass rule (apply before accepting any missing phrase as a gap):** For each phrase still missing after the first tailoring pass, check whether a real experience in `master_resume.md` justifies that language. Ask: "Is there something Aneesh actually did that this phrase describes?" If yes, work the phrase in — don't leave achievable coverage on the table. Only flag a phrase as a genuine gap if no honest mapping exists.
- If a JD phrase genuinely cannot be covered because Aneesh doesn't have that experience, flag it in the Step 7 summary as a true gap, don't fake it
- Log the coverage % and the list of missing phrases in the Step 7 summary

### 7. Show a Summary
After generating, display:
- **Targeting**: [Job Title] at [Company]
- **JD Coverage**: N/15 top JD phrases present (exact substring match) + %. This is a pass/fail ATS-parsing gate at 80%, NOT a readiness or fit metric — do not rank roles by it (see the `jd_coverage_pct` note in the tracking-files section for why)
- **Unmet hard requirements**: the count of JD hard requirements that can't be honestly claimed, plus a one-line list. This is the readiness signal; it goes in `outcomes.csv → unmet_hard_reqs`
- **Vendor tool named in the JD**: the incumbent AI/support tool the posting names, if any (`Intercom/Fin`, `Forethought AI`). Goes in `outcomes.csv → vendor_tool_named_in_jd`, blank if none
- **Key changes**: Brief list of what was adjusted and why
- **Keyword match**: List of JD keywords that are now reflected in the resume, grouped by (exact match vs. semantic match)
- **Missing keywords**: Any JD requirements that don't map to actual experience (flag these honestly — do NOT add fake experience)
- **Title gap risk**: If the target title differs significantly from Aneesh's actual titles, flag this and explain how the summary bridges it
- **Recommendations**: Suggest 1-3 things Aneesh could do to strengthen future applications (e.g., "Getting a Salesforce Admin cert would close the certification gap many JDs mention")

### 8. Generate Cover Letter
Always generate a tailored cover letter alongside the resume:
- Save markdown to `tailored/Aneesh_Khan_[Company]_[Role]_cover.md`
- **Preferred:** Save cover data to `tailored/Aneesh_Khan_[Company]_[Role]_cover_data.json`; it's
  rendered to `tailored/apply_now/Aneesh_Khan_[Company]_[Role]_cover.pdf` by the Step 5 command
- **Fallback:** Write a `*_cover_pdf.py` script only if `render_pdf.py` is unavailable
- Mirror the JD's language just like the resume
- Keep it under one page (4–5 short paragraphs)

**Content comes from the career narrative** (`.claude/skills/career-narrative/SKILL.md`):
one framework max per letter, one STAR story, one transferable-parallel connection,
positioning early but never as a templated opener. The voice rules below win any conflict
about how the letter reads.

**Voice rules** (full profile in memory: `feedback_cover_letter_voice.md`):

**OPENER — never start with an observation about the company or industry.**
The #1 failure pattern: opening with a philosophical statement about what the company does or what the industry is experiencing. Examples of what NOT to write: "[Company] is fundamentally about X", "Voice AI is having its enterprise moment", "The hardest part of deploying AI is...". These are AI output and read as such. The opener must be specific to Aneesh — a personal experience with the company/product, a pointed claim about his fit, or something unusual about his candidacy. Self-check: could this sentence have been written by any applicant? If yes, cut it and start on the sentence after it.

**OPENER — never lead with a schedule/location accommodation.** Even when the accommodation is real and easy, a fast resume-screen reads the gap before it reads any qualification. Make the fit case first; if a JD states a timezone/location requirement Aneesh can meet but doesn't natively satisfy, address it later in the letter (middle paragraph or close) and frame it as a settled fact of how he already works rather than a hypothetical adjustment. [D3](DECISIONS.md#d3-cover-letter-opened-on-a-schedule-accommodation)

**Structure — vary it.** Not every letter needs three bold-header bullets. Sometimes a strong paragraph, sometimes two items, sometimes no bullets. The template is visible when every letter has the same "Three specific things I'd bring:" structure.

**Never use these:**
- "genuinely excited," "genuinely committed," "genuine [anything]" — drop the qualifier, just say it
- "maps directly to," "directly relevant," "translates directly" — trust the reader to see the connection
- "~30% of my weekly time in cross-functional meetings" as a verbatim line — it appears in too many letters; show the cross-functional work through a specific example instead
- "Here's how my experience maps to the role:" — just make the case

**Close — be specific.** "I'd welcome the chance to discuss how my experience translates. Thank you for your consideration." adds nothing. The close must include at least one sentence specific to this role or company — an observation about the team structure, a practical note, or the last substantive paragraph itself. Keep it short.

**Warmth: the letter has to sound like he wants the job (added 2026-10-12).** Aneesh read a
sent letter closely and called it "a little disjointed and, honestly, kind of harshly
written"; he wants them "not brutalist." Nearly every rule in this section takes something
out. These six put something back, and they're requirements, not permissions.
[D36](DECISIONS.md#d36-the-letters-went-brutalist)

- **Say which job and why, early.** One plain sentence in the first or second paragraph names
  the role and gives a true reason he wants it at this company. The opener still starts with
  him, so this is never the first sentence. Take the reason from the career narrative's
  target-role criteria or his own words in the voice profile: no "excited," and no invented
  history with the product.
- **One bridge per paragraph.** A short connective that carries the reader in from the last
  paragraph or ties a story to the job, in his transitional-qualifier register. A bridge moves
  the reader along; it doesn't grade the relevance, so the banned labels ("maps directly to")
  stay banned.
- **Don't grade the reader.** Never tell them what their bar is, what their posting really
  means, or what test he'd hold their team to. Say what he read in the posting and what he'd
  bring.
- **No hard-guy hook.** An opener or a punch line can't make him sound cold toward the people
  in the story. Use fewer numbers, each inside a sentence a person would say; a paragraph that
  reads as resume bullets joined by commas gets cut to its best one or two. No paragraph is
  a single short sentence standing alone: the one-line pivot is a longform move, and in a
  letter it's the terse fragment he reads as brutalist.
  [D37](DECISIONS.md#d37-the-one-line-pivot-and-two-new-repeats)
- **No closing question (changed 2026-10-22).** Don't end a letter on a question to the
  reader. He cut it from both Google letters before submitting and called the move "a little
  bit excessive." The letter can end on its last substantive paragraph, often the gap and its
  plan, then the sign-off. Don't swap in a maxim or a stock line either: "X reads (runs,
  looks) differently depending on the answer" closed four of five letters in one week and
  stays retired. He's A/B testing letter output in a separate file, and those results drive
  any larger change to these rules. [D43](DECISIONS.md#d43-the-closing-question-came-out)
- **Sign off.** `Best,` on its own line above his name in the `.md`, which is the copy he
  pastes into forms. The PDF renderer already adds it.

Bridges and closing lines converge the way openers and ramp sentences did, and so does the
Maven sentence. Before saving, read all three in the last five letters in `tailored/` and don't
reuse their wording or their build.
[D37](DECISIONS.md#d37-the-one-line-pivot-and-two-new-repeats)

**People first: one story, and a person is at its center (added 2026-10-13).** The warmth
rules made the letters polite to the reader and left the stories about audits and numbers.
Aneesh read them as "fairly staccato" and said "it wasn't an empathetic writing style." Shown
a rhythm-only rewrite and a letter rebuilt around a person, he picked the person.
[D38](DECISIONS.md#d38-letters-with-no-people-in-them)

- **One story, about someone he helped.** A customer, a site team, a hire, an agent: one line
  that shows he saw them, then what he did. Take it from the career narrative's "Human
  moments" or from a person already in `master_resume.md`. Never invent a person, a feeling,
  a quote, or a detail, and never claim a feeling with an adjective. If no person story fits
  the role, write the letter the earlier way and say so in the Step 7 summary or the digest.
- **Why he does this work, in his words, when it fits.** At most one sentence, from the same
  "Human moments" block, and never in the wording any of the last five letters used.
- **One named gap.** The largest for the role, with its ramp commitment. The others stay in
  the resume and the interview. This narrows the 2026-08-20 rule below, which still governs
  how that one gap is written.
- **Three numbers at most**, each inside a sentence a person would say.
- **A story where only he could help gets its turn.** For a role that manages people or
  process, follow it with what he built so the help doesn't depend on him, from facts in
  `master_resume.md`.

**Honesty moments — keep them, but verify the gap is still real.** When there's a genuine technical gap, acknowledge it directly and without apology. This is a distinctive voice feature that makes letters feel real, and suppressing it costs more than it saves. What it is not is a license to keep repeating a concession after it stops being true. Before conceding any technical gap, read `portfolio_projects.md`, not just `master_resume.md` — the public repos are where a lot of his evidence lives and none of them appear in the master resume.

**Python is no longer one of these.** Don't concede it. `skill-regression-harness` and `deflection-audit` are unit-tested Python tools, and `sf-caseops-mcp` is a working MCP server running daily against a live Salesforce org. Their current sizes and test counts live in `portfolio_projects.md` and each repo's README; quote numbers from there, never from this file. [D4](DECISIONS.md#d4-python-stopped-being-a-conceded-gap)

The replacement is scope, not volume. Claim: Python for tooling and evaluation harnesses, API clients, CLI utilities, unit-tested modules, an MCP server against a live org. Don't claim: software engineer as a role he has held, production application development, or shipping code in a team codebase; there's no code review, no CI, and no on-call for a service behind any of it. `master_resume.md` states exactly this scope under TECHNICAL SKILLS, so match it rather than improvising a fresh hedge per letter. The career-narrative skill's Language calibration paragraph arbitrates anything not covered here.

"I am not a software developer" stays available, because it's still true and it's the right answer when a JD asks for an engineer. Just don't let it carry the Python question — it answers a different one, and pairing it with the repos reads as someone who hasn't looked at his own work.

**Do not edit the five letters that used the old Python line** (sent 2026-04-30 to 2026-07-23; see [D4](DECISIONS.md#d4-python-stopped-being-a-conceded-gap)). They're sent letters, so the sent-letter rule covers them too. They're the record of what those employers read (see the sent-letter rule in the voice-gate section). This correction governs new letters only.

**Always pair a named gap with a concrete ramp commitment (added 2026-08-20, Aneesh's direct ask).** Naming the gap is half the move; the other half is showing he intends to close it and can. A bare admission leaves the reader to decide how much it costs them. Do NOT write generic filler — "I'm a fast learner," "I pick things up quickly," "eager to grow" are exactly the vague fluff the style guide bans, and they read as padding. The commitment has to be specific enough to be checkable, and ideally starts before he's asked:

- **Name when he'll start, and make it early.** A dated, checkable claim about behavior beats any adjective about learning speed. **Don't build it on a stock construction.** Pick the form that fits this gap: something he's already working through this week, a named resource with a start date, a first concrete step already taken, or what he'll have done by the end of his first week in the role. Before saving, read the ramp sentence in the last five letters in `tailored/` and don't reuse its structure; the per-letter voice gate can't see repetition across letters. Promise only work he'll actually do, because a sent letter commits him to it. [D5](DECISIONS.md#d5-ramp-commitments-converged-on-one-sentence), [D28](DECISIONS.md#d28-the-ramp-line-converged-again)
- **Re-read what the requirement actually demands, then aim at that.** Requirements are often looser than they look. Framer's bar was "enough to read our code and dig in from day one," which is a *reading* bar, not a writing one; naming that distinction turned the weakest paragraph in the letter into an argument. Check for this before conceding a requirement wholesale.
- **Cite evidence he ramps fast rather than asserting it.** Real precedents, all in `master_resume.md` (take the numbers from there): sole integration partner on the Maven AGI deployment with no prior AI-vendor experience at the company; training the Resideo agents to absorb an entire support function; the support-org scale-up; teaching himself the Claude Agent SDK and MCP server development (both on the AI & Automation skills line; it gives no automation count, so don't quote one). One concrete precedent beats three claims.
- **Keep it to two or three sentences, in or beside the gap paragraph.** This is a beat inside the honesty moment, not its own section, and it must never turn into a plea.

The move is: gap, dated commitment, re-read the requirement, aim at what it actually asks. The Framer letter (2026-08-20) is the worked example, described in [D5](DECISIONS.md#d5-ramp-commitments-converged-on-one-sentence); its sentences are deliberately not reproduced anywhere.

**Three positive framings to use when relevant (from direct voice interview):**
- *Maven story:* The real achievement isn't the 85% deflection number — it's the feedback loop: customer data flowing back in to auto-audit the knowledge base and feed T1 training. Lead with the loop, land on the number. Most companies skip the spec work and get swept up in vendor promises; Aneesh did the spec work. That's the differentiator.
- *People management:* Don't just say "I lead a team of 8." The stronger claim is: he hires well enough that people management becomes the simplest part of his job — which means his attention goes to the harder operational work. Frame it as an outcome, not a credential.
- *Closing angle:* Aneesh has had two jobs in a decade. He stays where he's constantly building and learning. The honest close isn't "I'm excited about your mission" — it's something that gestures toward the building/learning dynamic and signals he's not a short-tenure risk.

**Opener anti-template log:** `tailored/_cover_openers.md` holds one line per letter (`- [date] [Company]: "first sentence"`). Before writing a new letter, read it — the new opener must not reuse the structure of the last 5 logged openers. After saving the letter, append its first sentence to the log. This catches template convergence that the per-letter self-check misses.

**Final self-check before saving:** (1) Read the first sentence — could it have been written by any LLM for any applicant at this company? If yes, rewrite it. (2) Read the close — is it interchangeable with every other letter? If yes, replace with something specific. (3) Check the opener log for structural repetition. (4) Read it as the hiring manager: does it say which job he wants and why, and does it sound like someone you'd want to talk to? If it reads cold, it isn't done. (5) Find the person: is someone besides him in the story, shown through what he did and not through an adjective?

**Mechanical voice gate:** the Step 5 command runs it and prints the result on its `voice`
line. For a letter outside a package check, run
`.venv/bin/python pipeline/check_voice.py --drafted-now <cover.md>`. It checks
the contraction ratio, the em-dash cap, and sentence-length uniformity, and exits 1 on failure.
The daily pipeline runs this plus a detect pass against his style guide at Step 4.5.
- **Never edit a letter that has already been sent** — the file is the record of what the
  employer read, and editing it makes the archive disagree with the submission. The script
  labels each letter's stage. `surfaced` does NOT mean unsent: it means no confirmation was
  matched. Only `--drafted-now` (letters the current run authored) is safe to edit without asking.
- **Contractions are the one that keeps slipping.** Aneesh's own letters use contractions
  throughout with no expanded forms. No single "I have never" or "does not" looks wrong, so the
  drift only shows in aggregate, which is why it's a script and not a habit.
  [D6](DECISIONS.md#d6-voice-gate-and-the-contraction-slip)

### 9. Put the package on the dashboard (interactive tailoring only)
**Standing rule, changed 2026-10-26 (his card answer; follow-ups ledger `1026-rgb`): the email
is alerts only, and a package is not an alert.** From 2026-10-04 to 2026-10-26 every role
tailored outside the daily run was emailed to him when it was done, after he had to ask "did
you send the email" twice in one week. The picks now live on the Shelf dashboard, which takes
his Sent, Skip, and Later marks, and that covers everything tailored here too: a pasted JD, a
user-surfaced find, a scan, a "tailor that one."
[D45](DECISIONS.md#d45-the-digest-email-became-alerts-only)

- Track it (Step 6 row, `notes` naming the PDFs), add it to the newest
  `pipeline/jobs/brief_[date].json` as a pick in the Step 5a shape (`read`, `commitment`,
  `check`, `changes`; create today's file when none exists in the last five days), then rebuild
  the page with `build_dashboard.py` (Step 6.6). The page joins a pick to its queue row by URL,
  so the URL must equal the tracker row's.
- **Every commitment a cover letter makes goes in the pick's `commitment`**, worded for him to
  confirm before the package goes out; anything unverified goes in `check`. That block used to
  be the email's reason to exist, and the page is where it reads now.
- Say the same in the session's final message: the role, the apply link, the commitments, the
  genuine gaps, and the PDF filenames in `tailored/apply_now/`. He's in the session; the email
  was never the only copy.
- An email goes out only when the daily run fails (`daily_task_prompt.md` Step 5, D69), to
  `DIGEST_RECIPIENT` from `pipeline/local_config.json` (gitignored), same two calls and same
  HTML rules as Step 5. Never write the address into a tracked file.
- **A recruiter note for his own picks (2026-11-08).** A role he found or asked for gets a
  `<stem>_note.md` from `pipeline/tailor_worker.md`'s note rules, and its text goes in the
  pick's `note_draft`. It counts toward the three a week the daily run allows. He sends it
  himself on LinkedIn, only to people at the hiring company.
  [D53](DECISIONS.md#d53-a-note-to-a-person-on-his-top-sends)
- **A posting that asks applicants not to use AI gets no package** from here or the daily
  run. Tell him; it's his to write. Same D53.
- Nothing here authorizes sending anything to an employer.

## Important Rules
- NEVER invent experience, certifications, or skills that aren't in `master_resume.md`
- NEVER modify `master_resume.md` — it is the source of truth
- NEVER modify `generate_pdf.py` — it is the template
- If the user says "update master" or similar, THEN you may update `master_resume.md`
- The PDF venv is at `.venv/` — always activate it before running Python scripts
- If the user asks to adjust a tailored version, edit that version's files, not the master
- **Never use `python3 -c "..."`** for JSON analysis or file updates — multi-line inline scripts with `#` comments trigger a hardcoded security prompt that no permission entry can bypass. Instead: (a) use `grep` for existence checks on seen_jobs.json, (b) write a named `.py` script to `pipeline/_taskname.py`, run it with `.venv/bin/python pipeline/_taskname.py`, then delete it. The `_*.py` pattern is in the allow-list.
- **Never use bash arrays or shell control-flow (`arr=(...)`, `${arr[@]}`, inline `for`/`while`/`if` loops) in Bash commands.** The permission engine cannot statically analyze them, so they prompt *every time* regardless of allow-list entries — and hang autonomous runs. This is the same failure class as `python3 -c`. For the JD keyword coverage check (Step 6 / Step 4), use the permanent helper: write the JD's top phrases to a JSON file, then run `.venv/bin/python pipeline/check_coverage.py <resume _data.json> <phrases.json>` (allow-listed, prints ✓/✗ per phrase + `Coverage: N/M (P%)`; a `.md` path still works for older versions). Do not hand-roll coverage checks with `grep` inside a bash `for` loop.

## Pipeline Routine — Source of Truth

The daily pipeline's canonical, executable spec is **`pipeline/daily_task_prompt.md`** (consolidated 2026-07-01). The scheduled task's SKILL.md (`~/.claude/scheduled-tasks/daily-job-pipeline/SKILL.md`) is a thin loader that reads and executes that file — never add steps, thresholds, or query lists to the SKILL.md, and never maintain a second copy of the routine anywhere. Scoring numbers live in `watchlist_companies.json → _scoring_config`. Tracking-file updates go through `pipeline/update_tracking.py` (never hand-edit `seen_jobs.json`).

### Tracking files: which script owns what (updated 2026-07-28)

| File | Written by | Never do |
|---|---|---|
| `seen_jobs.json`, `seen_urls.json`, new `outcomes.csv` rows | `update_tracking.py` | hand-edit |
| `outcomes.csv` row reopened for a new package (`expired` → `surfaced`) | `update_tracking.py`, when the track-file job carries `"retailor"` | revive a row by editing its stage or `surfaced_date` |
| `outcomes.csv` stage → applied | `mark_applied.py` (from Gmail confirmations, or a Sent mark on the dashboard by way of `shelf_inbox.py`) | hand-edit the stage column |
| `outcomes.csv` outcome (rejected/interview/offer) | `mark_outcome.py` | infer an outcome from silence |
| `outcomes.csv` schema migrations | `repair_outcomes.py` | hand-fix drifted rows |
| `jobs/lead_marks.json` (his Tailor it / Pass on the weekly leads) | `lead_marks.py`, by way of `shelf_inbox.py`; `linkedin_followup.py --requested` stamps each read | hand-edit, or record an answer he didn't click |
| `jobs/interviews.json` (one entry per interview round, dated; the dashboard's Progress charts read it) | `log_interview.py`, run by the interview-loop skill at its Step 5 | hand-edit, or log a round that hasn't happened yet [D42](DECISIONS.md#d42-the-dashboard-got-a-progress-section) |
| `jobs/feed_hits_<date>.json`, `jobs/feed_seen.json` (the open-feed companies' nightly read) | `read_feeds.py` at Step 1c-2a | hand-edit `feed_seen.json` to resurface a hit; rerun with `--dry-run` instead [D64](DECISIONS.md#d64-the-manual-checks-got-read-directly) |

**A receipt or outcome from email carries its `sender`, and `sender_check.py` decides whether
it may move a row:** an ATS domain in `job_mail_terms.json`, LinkedIn's application sender,
Indeed, or the row's own job-URL domain. Anything else moves nothing and goes in the brief's
alerts; he marks the row Sent on the dashboard if it was his.
[D60](DECISIONS.md#d60-a-strangers-receipt-moved-the-tracker)

**`outcomes.csv` canonical schema (17 columns as of 2026-09-30, when `his_verdict` landed):**
`applied_date,company,title,url,fit_score,jd_coverage_pct,stage,outcome,notes,source_channel,surfaced_date,unmet_hard_reqs,vendor_tool_named_in_jd,hard_req_cap_trigger,furthest_stage,ic_scope,his_verdict`

**`his_verdict`** is Aneesh's own call on a tailored role, set only by him: through
`pipeline/mark_verdict.py` (`--todo` lists rows still missing one), or by a Sent or Skip click
on the dashboard, which `pipeline/shelf_inbox.py` carries to that same script. Vocabulary:
`sent_as_is`, `sent_edited`, `skip_fit`, `skip_materials`, `skip_time`, `skip_other`.
Empty means not recorded; never fill it in for him and never infer it from `stage`.

**`furthest_stage`** records the furthest point a role ever reached and **only ever moves right**.
`outcome` is a single terminal-state column, so a role that reached an interview and was then
rejected reads only `rejected`; this column is what keeps the interview.
Vocabulary, weakest to strongest, in `FURTHEST_STAGES` (`repair_outcomes.py`):
`applied` · `assessment` · `interview` · `onsite` · `offer`.
**Empty means NOT RECORDED, not "never interviewed."** Rows that predate the column
(2026-08-27) stay blank on purpose; never backfill them to "no interview." `mark_outcome.py`
writes it (2026-11-12): an `assessment`, `interview`, `onsite`, or `offer` outcome moves the
row there by itself, and a rejection or closure that followed one names the stage on its item
(`"furthest_stage": "interview"`). A stage counts from the invite.
[D7](DECISIONS.md#d7-furthest_stage-and-the-lost-interviews),
[D55](DECISIONS.md#d55-four-repairs-and-the-three-calls-inside-them)

Columns 11–13 [D8](DECISIONS.md#d8-conversion-audit-columns):

- **`surfaced_date`** — when the package on the row was surfaced. `update_tracking.py` writes
  it once, and only a reopen (below) ever restarts it. `age_report.py` reads this column. Rows
  the backfill couldn't recover stay blank rather than guessed.
- **`unmet_hard_reqs`** — count of JD hard requirements that cannot be honestly claimed. This is
  the intended replacement for `jd_coverage_pct` as a readiness signal. Populate it at Step 6
  from the genuine gaps already identified during tailoring.
- **`vendor_tool_named_in_jd`** — the incumbent AI/support tool the JD names, when it names one
  (`Intercom/Fin`, `Forethought AI`, `Zendesk`). Blank when the JD names none. Recorded to test
  whether vendor mismatch is a recurring rejection cause; it's a hypothesis, not a finding.

**`hard_req_cap_trigger`** records whether the HARD-REQUIREMENT TIER CAP fired: a stated
years-minimum in a function Aneesh has zero years in, or a requirement the JD calls
non-negotiable. `unmet_hard_reqs` can't express that, because it counts every disclosed gap and
most are soft. Three states, and the distinction is load-bearing
[D9](DECISIONS.md#d9-hard_req_cap_trigger):

| Value | Meaning |
|-------|---------|
| `""` | not recorded — every row before 2026-08-21, or a run that skipped the check |
| `none` | checked; nothing triggers the cap |
| *verbatim text* | the triggering requirement, quoted (`5+ years in Data Governance or GTM Systems`) |

**Empty is not "no cap."** Populate it at Step 6 whenever you set `unmet_hard_reqs`; write `none`
rather than leaving it blank, because blank is what an unrecorded row looks like. Pre-existing
rows stay empty (no backfill), and `audit_scores.py` falls back to reading their notes,
labelling that inference as a guess.

**Stage vocabulary:** `surfaced` (tailored, not confirmed sent), `applied`, `rejected`, `closed`,
`expired` (retired by `age_report.py` after 45 days with no confirmation), `tailored` (legacy).

**A new package for a posting whose row has retired (2026-10-13).** `update_tracking.py` gives
no row to a job whose dedup key or URL it already knows, and prints each one under `NO ROW
WRITTEN`. When the job is a package Aneesh asked for on a posting whose row is `expired`, put
`"retailor": "[new stem]"` on the track-file job. The script reopens that row in place (stage
`surfaced`, today's `surfaced_date`, the new package's notes, `his_verdict` emptied) and keeps
the row as it stood in `jobs/reopened_rows.jsonl`. One row per URL is the point: every script
that takes a confirmation or a dashboard mark finds the row by its URL. It refuses a row that
shows any sign of a send and a row that is still `surfaced`, and it reopens a `closed` row only
with `"never_sent": true`, which is his word and never a guess. Never revive a row by editing
its stage or date. [D39](DECISIONS.md#d39-a-re-tailored-posting-had-no-row)

**2026-07-28 is the outcome-data epoch. Do not audit, reconcile, or reason about `applied` rows
that predate it.** The Gmail `+jobs` forwarding filter (Step 0.5) went live 2026-07-28; before
that date nothing could confirm a send, so `stage=applied` on an older row is self-reported and
often just means "tailored." [D10](DECISIONS.md#d10-outcome-data-epoch)

**Standing decision (2026-08-20, Aneesh's call): those historical gaps are out of scope. Do not
spend a run trying to reconcile them, do not surface them in digests, and do not propose bulk
audits of them.** The data is unfalsifiable, so the work has no terminal state. Treat 2026-07-28
as the start of trustworthy outcome data instead: conversion rates, send rates, channel
effectiveness, and any claim about what happened to an application should be computed from
`surfaced_date >= 2026-07-28` and say so. A pre-epoch row is fine to leave sitting in whatever
state it is in; correct one only when Aneesh raises that specific role.

`source_channel` is `pipeline`, `user_surfaced`, `referral`, `linkedin`, `recruiter` (a recruiter
brought the role to him), or `community` (a member of a community he belongs to posted or passed
it on), because a referral and a cold ATS apply convert at very different rates. `recruiter` and
`community` were added 2026-11-19 so the people channel gets its own count. Vocabulary lives in `KNOWN_CHANNELS`
(`repair_outcomes.py`); add there first or the migration will treat the row as drifted.

**This schema is duplicated in two places on purpose** (`OUTCOMES_HEADER` in
`update_tracking.py`, `CANONICAL` in `repair_outcomes.py`). Change both together, then run
`.venv/bin/python pipeline/repair_outcomes.py --apply` to migrate. Schema drift here is not
cosmetic: `mark_applied.py` silently skips any row whose column count differs from the header.
[D11](DECISIONS.md#d11-source_channel-and-schema-drift)

**`jd_coverage_pct` is a pass/fail gate, not a ranking signal. Never sort, compare, or
prioritize roles by it.** It measures whether the resume mirrors the posting's language, not
whether Aneesh clears the hiring manager's bar. Step 6 tailors every resume toward the 80% target,
so the metric has almost no variance and no amount of outcome data will make it predictive.
Use it exactly one way: as a gate at 80% during tailoring. For readiness, use `unmet_hard_reqs`.
[D12](DECISIONS.md#d12-jd_coverage_pct-has-no-variance)

### Measuring pipeline quality (set 2026-09-30, Aneesh's call)

The strategy is to **aim high**, so interview rate on its own is not the measure of whether
the pipeline is working: a low rate can mean bad picks or ambitious ones. Judge it on three
separate questions, which `pipeline/pipeline_quality.py` (read-only, on demand) reports:

1. **Are the picks the ones he'd choose?** Send rate, and the `skip_*` split in `his_verdict`.
   Mostly `skip_fit` points at scoring; mostly `skip_materials` points at tailoring.
2. **Are the materials good enough to send?** `sent_as_is` vs `sent_edited`.
3. **Is aiming high getting traction?** Advance rate split into fit vs reach (reach = the
   hard-req cap fired, or 2+ unmet hard reqs). Zero reach advances over ~40 reach sends means
   the ceiling is too high or the materials can't carry a reach; the verdicts say which.

Plus a monthly trend of what gets tailored (median score, pay midpoint, reach share), so "aim
high" is checked as a behavior. Every rate is post-epoch and prints its n; samples are small,
so don't act on a single month.

**"Sent" has one home, `pipeline/stages.py` (2026-11-12).** This report's send count is
`stages.counts_as_sent()`: a stage that proves a send, his `sent_*` verdict, or a `closed` row
whose closing note shows one (an applied-date line, or a company email or notice) and carries
no never-sent marker. A `closed` row with nothing either way isn't a send. The other meanings
(the guard that protects a sent letter, the Sent mark that's already recorded) are named sets
in the same file. A script that needs a new meaning adds a named set there and never keeps a
`SENT_STAGES` of its own. [D55](DECISIONS.md#d55-four-repairs-and-the-three-calls-inside-them)

- **Fit only in the main slots (2026-10-15, narrowed 2026-11-12).** The daily run fills its
  two main tailoring slots with 0-1 unmet roles. Reach roles go to "Cleared, not tailored"
  and he asks by name; unmet counts stated requirements only.
  Spec: `daily_task_prompt.md` Step 2c. [D40](DECISIONS.md#d40-reach-roles-stopped-taking-the-first-slots)
- **Safety slot (2026-10-15).** One likely-yes role a run, outside the five, light tier,
  tagged `lane:safety`: a title he has held, 0 unmet, no score floor. For interview practice;
  judged at the 2026-11-12 reassessment alongside fit and reach. Same spec section and D40.
- **Packages follow his choice (2026-11-12).** He chose to have packages written after he
  picks a role, which replaced his 2026-09-30 call not to cut the cap. Until the dashboard
  has a button for that, the run writes two ahead and lists every other cleared role under
  "Cleared, not tailored", where everything over the threshold stays available by name.
  [D54](DECISIONS.md#d54-packages-follow-his-choice) The button arrived 2026-11-26 (D63);
  the run keeps writing two ahead until he decides whether they stop (his call 2026-11-26:
  a week first; follow-ups ledger `1203-kri`, due 2026-12-03).
- **Judge a pipeline change by the thing it fixed**, not by outcome metrics. A plumbing fix
  (LinkedIn body counts, a poller crash) won't move interview rate, and expecting it to makes
  good fixes look useless.
- The weekly leads page (Step 6.5) carries this report's output in its Channel health panel,
  so it's seen weekly. Question 4 counts his Tailor it and Pass answers on the weekly leads; a
  Tailor it on a "never picked" role is a direct sign the scoring passed over one he wanted.

Title matching is config-driven: `poll_ats.py` builds its matcher at runtime from `watchlist_companies.json → _title_scoring_tiers` + `_poller_config` (stemmed-token matching, so word-form and word-order variants match automatically). To teach the poller a new title, edit the JSON; `poll_ats.py` carries no title lists, endpoints, or scoring numbers of its own. Any `_title_scoring_tiers` key starting with `tier` (except the specially-handled `tier2b_ai_wildcard`) loads automatically as a tier. After ANY hand edit to `watchlist_companies.json` or `enrollment_candidates.json`, run `.venv/bin/python pipeline/validate_config.py` (syntax + schema check). The daily run also runs it at Step 1-pre, and `poll_ats.py` refuses to poll against a malformed watchlist. [D13](DECISIONS.md#d13-config-driven-title-matching)

Spelled-out "Artificial Intelligence" reads as "AI" in every title check (`poll_ats.normalize_ai`), so config titles use the "AI ..." form only. [D61](DECISIONS.md#d61-artificial-intelligence-didnt-read-as-ai)

Quality titles in tier2 are narrow on purpose ("Support Quality Lead", "Operational Excellence Lead"), and "Agentforce" is review-only; bare "Quality Lead" pulls clinical and field quality. [D62](DECISIONS.md#d62-quality-leads-and-operational-excellence-matched-no-tier)

**Only `hard_exclude_title_terms` reaches a tier-1 match.** An exact tier-1 match overrides `TITLE_EXCLUDE` and is a protected tier for `function_mismatch_titles`, and since 2026-09-01 every tier-1 match that clears the gates is shortlisted whatever its rank. The matcher ignores word order, which is how "X Operations Support Manager" read as "Support Operations Manager". Cases live in `pipeline/test_title_matcher.py`. [D30](DECISIONS.md#d30-three-false-title-matches), [D47](DECISIONS.md#d47-the-product-manager-leak-and-two-more)

**JSON escaping is per-file and load-bearing (set 2026-09-07).** `enrollment_candidates.json` is stored ESCAPED (`json.dump(..., indent=2)`, `ensure_ascii` left at its default True); `watchlist_companies.json` is stored RAW (`ensure_ascii=False`). Every writer must match its file, and each write ends with a single `f.write("\n")`. A writer on the wrong setting rewrites every non-ASCII line in a 350-430KB file, so whichever script ran last flips the escaping of the whole file and buries a two-line logical change in a ~180-line diff — in a repo that is pushed publicly. Writers of the queue: `harvest_ats.py`, `poll_builtin.py`, `harvest_linkedin.py`, `poll_remotive.py`, `poll_80k.py`, `harvest_hn_hiring.py`, `harvest_vc_portfolios.py`, `weekly_channel_report.py`. Of the watchlist: `harvest_ats.py`, `websearch_rotation.py`. `harvest_ats.py` writes both in one loop and branches on `ensure_ascii=(path == QUEUE)` — don't collapse that to one setting. Hand edits must also round-trip: a stray `,` on its own line in the watchlist (fixed 2026-09-07) was valid JSON that no writer would emit, so it reflowed on the next run.

## Pipeline Pre-Run: One-Time Notes

At the very start of each pipeline session, before anything else:

1. Check if `pipeline/NEXT_RUN_NOTES.md` exists
2. If it does: read it, incorporate any instructions or context it contains, then **delete the file** before proceeding
3. If it doesn't exist: continue normally

This file is used to pass one-time instructions between sessions (e.g. "new sources added", "config changed", "backlog was reset"). It self-destructs after one read so it doesn't repeat on future runs.

## Pipeline Scoring Tiers

When the daily pipeline surfaces jobs, apply tailoring based on score (thresholds in
`pipeline/watchlist_companies.json` → `_scoring_config`). When a user pastes a JD
directly, always do full tailoring regardless of score.

| Score | Tier | Steps |
|-------|------|-------|
| 110+  | Priority / Full | Full tailoring — required for company-capped roles |
| 88–109 | Full | Summary rewrite, bullet reorder, skills reorder, cover letter |
| 78–87 | Cleared, not tailored | Listed with its apply link; tailored only when he asks by name or clicks Tailor it ([D63](DECISIONS.md#d63-cleared-roles-got-a-tailor-it-button)) |
| <78  | Skip | Do not surface |

The daily run stopped tailoring the 78–87 band on 2026-10-28: he had sent 16 of 75 of those
packages and none reached an interview. [D50](DECISIONS.md#d50-roles-scoring-78-87-stopped-getting-packages)
Light tailoring (summary rewrite + skills reorder only, no bullet reorder, no cover letter)
still covers a higher-scoring role that the hard-requirement cap or the IC-comp rule drops to
light, plus the safety, requested, and industrial-lane slots.

**Workday postings under 110 stopped getting packages on 2026-11-08** (5 of 34 sent, none to
an interview); they go on "Cleared, not tailored" like the 78–87 band, and the five slots
move to the next role in line. The cap is unchanged.
[D52](DECISIONS.md#d52-workday-postings-under-110-stopped-getting-packages)

### Scoring Guardrails (apply when computing the full score)

These prevent company-level attributes from drowning out role fit. Added 2026-06-23 after a
run surfaced four roles from a single company because structural bonuses were stacking.

**These guardrails are checked mechanically after the fact.** `pipeline/audit_scores.py`
re-derives every recorded score from this rubric and flags ones the rubric could not have
produced, plus rows still carrying a bonus a later rule change retired. It runs report-only
at `daily_task_prompt.md` Step 6 item 4 — the spec for it lives there, not here. Relevant when
editing anything below: **changing a rule does not rescore the rows already recorded under
it**, so a guardrail edit strands the existing queue until `--sweep-drift` reconciles it.
**But `--sweep-drift` only ever SUBTRACTS a retired bonus** (see `sweep_drift()`), so a rule
change that RAISES scores leaves the queue under-scored with nothing to reconcile it. Measure
the affected rows by hand when a rule moves scores upward.
[D14](DECISIONS.md#d14-score-audit-and-rule-changes-that-raise-scores)

1. **Count the vertical bonus ONCE.** A watchlist company's `score_bonus` in
   `watchlist_companies.json` IS that company's complete vertical bonus — do **not** add a
   separate generic "+20 AI/ML" or "+20 tooling" on top. Read `bonus_reason` to see which
   vertical it encodes. There are three cases (how many companies sit in each is in the JSON):
   - `20` + "AI/ML platform" — AI-native company
   - `20` + "Developer/infra tooling" — the company's product is a tool: devtools, dev infra,
     observability, security tooling, data/API platforms. Added after Aneesh
     named tool creation and maintenance as his primary interest, AI co-equal secondary.
   - `30` + both — genuinely both, already pre-clamped at the +30 cap

   For a non-watchlist company with no config bonus: +20 once if AI-native, +20 once if a
   tooling company, +30 if clearly both. Never a config bonus and a manual one together.

   **The tooling list is curated by hand and must stay that way.** A keyword pass over the
   `reason` text was tried on 2026-07-28 and got it wrong in both directions. To classify a new
   company, edit its `score_bonus`/`bonus_reason` directly.
   [D15](DECISIONS.md#d15-vertical-bonus-and-the-hand-curated-tooling-list)

   **This rule is about free text, not about publisher-assigned taxonomies.**
   `poll_builtin.py -> INDUSTRY_ALLOW` reads BuiltIn's own closed industry vocabulary with set
   membership, and the tag split itself was curated by hand; its measured error rates are
   recorded on the constant. It does NOT feed scoring — it gates queue admission only, so a
   miss costs a lead, never a wrong score.

2. **Cap total company-level bonuses at +30.** The sum of all structural bonuses that describe
   the *company* rather than the *role* — AI/ML, watchlist (+10), Atlanta-enterprise (+10) /
   Atlanta-startup (+20), IoT (+15), small-company (+15 ≤200 / +8 201-500), passion-domain
   (+10, current domain list lives in `_scoring_config → passion_domains` — that JSON is the
   only source of truth, don't restate the domain names here) — is capped at **+30 combined**.
   Role-fit signal (title match + keyword overlap, max 60) must remain the
   larger share of any score. If the raw structural bonuses exceed 30, clamp to 30.

   **Small-company bonus (added 2026-06-30 to fix the ignored sub-500 segment).** When a company
   entry in `watchlist_companies.json` carries a `headcount_band`, add +15 (≤200) or +8 (201-500);
   absent band = 0, never guess. Because it lives under this +30 cap, a small AI-native company
   (AI +20 + small +15 → clamped to 30) gains little — by design. The lift lands on small NON-AI
   companies (vertical SaaS, dev infra: PermitFlow, Antithesis, Mintlify) that have real role fit
   but no AI/Atlanta bonus to clear threshold. Rationale: at a 150-person company an ops/CSM/
   implementation hire has real scope; at a 3,000-person company it's one of dozens. Full spec:
   `_scoring_config → small_company_bonus`. Companies are enrolled via the standing queue in
   `pipeline/enrollment_candidates.json` (see `daily_task_prompt.md` Step 1b).

3. **Diversity cap — max 2 roles per company per run.** Surface at most 2 roles from any one
   company in a single run, and **fully tailor only the single best-scoring role** at that
   company. List any additional same-company roles as "also live (FYI)" in the digest, not as
   separate tailored applications. `poll_ats.py` already enforces this on the shortlist
   (`MAX_PER_COMPANY_PER_RUN`); apply the same rule to anything added via WebSearch. Rationale:
   applying to 3–4 roles at one company in one day reads as scattershot to that company's
   recruiting team and dilutes the strongest application.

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
   bonus, not fit") and use judgment on the tier rather than deferring to the number.
   [D16](DECISIONS.md#d16-unpollable-companies-score-low)

## Target Roles for Reference

Aneesh's background is Technical Support Operations Manager — runs a support function end-to-end
(hiring, training, AI deployment, knowledge base, Salesforce admin, QA auditing, BPO management).
Score title match using `_title_scoring_tiers` in `watchlist_companies.json`.

**Tier 1 — True match (full tailoring, title match +30):**
- Support Operations Manager / Technical Support Operations Manager
- Customer Operations Manager / Technical Operations Manager
- Technical Support Manager / Support Engineering Manager
- Head of Support / Director of Support Operations

**Tier 2 — Strong overlap (full tailoring, title match +22):**
- Technical Account Manager (TAM) / Support Account Manager (SAM)
- Implementation Manager / Deployment Manager / Deployment Strategist
- AI Engagement Manager / AI Deployment Manager / Forward Deployed Engineer
- Professional Services Manager / Implementation Consultant
- Workforce Manager / Contact Center Manager

**Tier 3 — Reasonable stretch (full tailoring if score ≥88, title match +15):**
- Customer Success Manager (only when JD emphasizes technical depth, deployment, or team mgmt)
- Technical CSM / Customer Success Engineer
- Customer Enablement Manager / Technical Enablement Manager
- Solutions Engineer (when JD allows non-engineering background)

**Tier 2c — Tooling / systems ownership (full tailoring, title match +22):**
Aneesh's stated PRIMARY interest is building and maintaining tools, with AI co-equal
secondary, backed by the Salesforce automation and admin work, the Maven AGI deployment, and the
CES/QA tooling in `master_resume.md`.
- Business Systems Manager / Analyst · Support Systems Manager · Systems Manager
- Platform Operations Manager · Internal Tools Manager · Tooling Manager · Automation Manager
- Applications Manager family (Business / Enterprise / IT Applications Manager)
- Revenue Operations Manager

**Narrow platform-administration variants are DEMOTED.** The governing rule is
Aneesh's own: *"it's the narrow admin work I don't want."* **The line is ALTITUDE, not domain:**
own a function (build the tooling, run adoption, decide what the system does) versus be someone's
platform administrator (configure the tool, work the queue, hold the cert). Use that test on
titles the list has not seen yet; full statement lives in the career-narrative skill's
Target-Role Criteria. Analyst level is fine and this is not a seniority rule; the
*administrator* rung is the one he declines. A "Manager" in the title does not rescue a role
either: check the responsibilities. Don't count on the salary floor to screen the admin end out,
since AI-native companies pay well for that work.

The demoted titles stay in the tier2c list so they still match and surface, but `_poller_config →
function_mismatch_titles` demotes them to digest FYI lines: `GTM Systems`, `Go-to-Market`,
`Revenue Systems`, `Sales Systems`, `Salesforce Administrator`, `Salesforce Business Systems`,
`CRM Administrator`, `Applications Administrator`. Reverting is a one-line delete per pattern.
[D17](DECISIONS.md#d17-tier-2c-and-the-narrow-admin-demotion)

**Tier 4 — Weak stretch (light tailoring only, title match +8):**
- Renewal Manager / Partner Success Manager
- Onboarding Manager / Customer Onboarding
- Product Customer Success

**Stretch lane (added 2026-08-30, Aneesh's explicit risk-accepted ask):** Forward Deployed
Engineer and Solutions Engineer postings that fail the normal bar still get a bounded
conditional review; spec is `daily_task_prompt.md` Step 3.5 (max 2 JD reads/run, four
gates, own digest section, logged even at zero). Visibility only: the tiers above and the
2026-07-09 FDE demotion stand. He is separately working a qualification pathway toward
both titles. As of 2026-09-14 the lane also takes AI-titled engineer/architect/developer
roles carrying an operating word (poller output `ai_engineer_stretch`, config
`tier2b_ai_wildcard → engineer_stretch_route`), which used to go unreviewed (kept off the AI wildcard, then cut by the 20-slot
borderline cap).
Same 2-read cap, same strict coding gate; the domain gate widens to internal AI automation
for those titles only.

**Industrial lane (trial, added 2026-10-10, review 2026-11-09):** a short list of
non-software Atlanta employers gets its own bounded review; spec is `daily_task_prompt.md`
Step 3.6 (location gate, then a function gate from the JD, own digest section capped at 3
lines, at most one tailored package a run outside the five, logged even at zero). Its
candidates come from a lane-only poll, `pipeline/poll_lane.py`, which writes
`jobs/lane_hits_[date].json`. The main poll skips every entry carrying a `lane` marker
(`stats.lane_skipped`), so lane roles never take a shortlist slot or a Step 2-JD card. The list
is the watchlist entries marked `"lane": "industrial"`: polled ones in `companies`, manual
ones in `_blind_spot_companies` and `_unpollable_backlog_companies`. Lane entries are never
scored in Step 2, because the rubric over-ranks them on location and company points. Six
review-only titles reach the lane through `function_mismatch_titles`, and each polled entry
carries a `role_exclusions` guard that is per-company on purpose: don't promote those
terms to `hard_exclude_title_terms`. No new bonus and no tier change. Tailored lane rows
carry `lane:industrial` in `notes`.
[D31](DECISIONS.md#d31-the-industrial-lane-and-what-was-measured-first)

## Supplemental WebSearch Sources (Atlanta + Startup Discovery)

The `_websearch_sources` block in `pipeline/watchlist_companies.json` defines additional sources to run each daily pipeline pass. These catch companies NOT on the ATS watchlist — Atlanta startups plus, as of 2026-06-25, broader ATS-host and AI-vertical discovery.

**These sources are ROTATED, not run exhaustively.** Run
`.venv/bin/python pipeline/websearch_rotation.py` after ATS board polling: it selects the
`rotation_per_run` daily sources with the oldest `last_run` and prints their queries, then
`--mark` records the ones that actually ran. Full spec and rationale:
`pipeline/daily_task_prompt.md` Step 1c. The JSON block is the source of truth for which sources
are active and for the queries themselves; don't list or count them here (it drifts).
[D18](DECISIONS.md#d18-websearch-rotation-and-the-builtin-sources)

- **BuiltIn Remote is disabled**, superseded by `pipeline/poll_builtin.py`, which walks BuiltIn's
  company directory (see `daily_task_prompt.md` Step 1d). **BuiltIn Atlanta stays on
  deliberately:** a live Atlanta role at a company whose board never resolves reaches the
  pipeline only through that role-level dork. That was a judgment call made without data; once a
  few weeks of `source` strings accumulate on `enrolled`/`rejected` entries in
  `enrollment_candidates.json`, re-test whether it earns its rotation slot.
- The `poll_builtin.py` feeder carries two company-level gates: `TARGET_FUNCTIONS` (is it hiring
  in a support-ops function?) and `INDUSTRY_ALLOW` (is it a technology company at all?).
  `--no-fit-gate` turns off `INDUSTRY_ALLOW` to re-measure recall; it's not for daily runs.

**Discovery sources surface COMPANIES, not just today's jobs.** When an ATS-host or vertical query turns up an unfamiliar company with a Greenhouse/Ashby/Lever board, the goal is to **enroll it**: verify the board is live (direct API check, or `pipeline/verify_workday.py` for Workday), then add it to the watchlist so the poller scans its full roster daily. This is how off-watchlist companies become permanently monitored — a one-time add, not a per-run re-discovery.

**Scoring adjustments for WebSearch-sourced roles:**
- Source quality score: 8 (vs. 10 for direct ATS) — WebSearch results are less structured
- Atlanta small company bonus (+20) applies if company HQ is Atlanta and headcount ≤200
- Salary floor still applies ($100K) — Wellfound roles especially may list equity-only or below-floor comp; skip these
- If a WebSearch-sourced company has a Greenhouse/Ashby/Lever board, switch to direct ATS polling and add them to the watchlist for future runs

## Interview Prep & Post-Mortem Workflow

Interview prep docs and post-mortems live under `interview_prep/` in a per-company directory structure:

```
interview_prep/
├── _lessons_learned.md           ← rolling cross-company patterns + active focus areas
├── _template_prep.md             ← reusable prep template
├── _template_postmortem.md       ← reusable post-mortem template
├── [Company]/
│   ├── prep_round[N]_[type].md
│   └── postmortem_round[N]_[type].md
```

### Skill: `postmortem`

The post-mortem workflow is encoded as a project-level skill at `.claude/skills/postmortem/SKILL.md`. It auto-invokes when Aneesh mentions completing an interview ("just had my call," "let's debrief," "post-mortem [Company]") or can be triggered explicitly. It walks through the call chronologically, captures Q&A with self-grades, synthesizes lessons, and promotes generalizable items to `_lessons_learned.md` in the same session. Refer to the SKILL.md for the full behavior spec.

### Prep workflow (no skill yet — manual)

When Aneesh asks to prep for a new interview round:

- Create `interview_prep/[Company]/prep_round[N]_[type].md` from `_template_prep.md`
- Pre-populate role/company/files-submitted from the tailored resume + cover letter
- **Section 0 is generated, never hand-copied.** Run `.venv/bin/python pipeline/rehearsal_block.py`
  and paste its output as section 0 of the prep doc; run it with `--html` and paste that
  fragment at the top of the HTML prep page's "Before the call" block. It carries the active
  focus areas verbatim from `_lessons_learned.md`, the cue-pair table, and the out-loud
  checklist. Then fill the cue pairs: every story or line prepped for the round gets the
  question that will trigger it, written the way they'd ask it. A story with no cue is the
  one that stays in the brief when the question comes.
  [D44](DECISIONS.md#d44-the-prep-page-never-carried-the-focus-areas)
- **The out-loud check is a card, not a line in the brief.** In an interactive session, before
  the call, ask on an AskUserQuestion card whether he said the pitch, the cue pairs, the
  gap-plus-ramp line, and the comp sentence out loud on a timer, and record the answer on
  section 0's "Rehearsed out loud" line. The post-mortem grades that line. Same D44.
- Read `_lessons_learned.md` for patterns relevant to this stage or company type before drafting the rest
- For roles at AI-infra or seed-stage startups specifically: confirm the technical bar with the recruiter before deep prep (this lesson is logged from Kamiwaza R1)

### Rules (apply to both prep and post-mortem)

- Post-mortems should be written within ~24 hours while memory is fresh
- Honest, not flattering — the value is in surfacing blind spots, not making Aneesh feel good
- Generalizable lessons (≥2 future interviews benefit) get promoted to `_lessons_learned.md`. Company-specific notes stay in that company's folder.
- Do NOT fabricate specifics — if Aneesh hasn't told you what was asked or how it landed, leave the section as a placeholder marked with `_[Aneesh — ...]_`
- Voice rules from this CLAUDE.md (no "genuinely," no "directly maps to," no AI tells) apply to any drafted user-facing text — thank-you emails, suggested answer phrasings, etc.
- **The calibration loop closes by script, not by memory.** `.venv/bin/python pipeline/calibration.py`
  lists every post-mortem's predicted and actual outcome, suggests the actual from the ledger
  where the file is blank, and prints the tally. The postmortem skill runs it at close and
  backfills what it flags. A late post-mortem writes `predicted: none (late)` so it counts as
  unscorable, never as open. Silence past a promised date is named as silence and marked as an
  inference; it never becomes an outcome in `outcomes.csv`. The script is read-only. Same D44.
- **A recorded round drafts its own post-mortem (2026-10-26).** The `postmortem-draft` scheduled
  task (weekdays 7 PM) finds interview-shaped Wispr Flow recordings, drafts
  `postmortem_round[N]_[type].md` from the transcript by `pipeline/postmortem_draft_worker.md`,
  saves the transcript beside it, and posts one line to #follow-ups. `pipeline/postmortem_draft.py`
  owns the handled ledger (`pipeline/jobs/postmortem_drafts.json`), the round inference, the shape
  check, and the post, and it never writes over a file already in the company folder. The draft's
  grades are proposals: grade it with the postmortem skill, which promotes the lessons and updates
  the counts. The routine never touches `_lessons_learned.md`, the ledgers, or the interview-loop
  state file. Same D44.

## User-Surfaced Finds Protocol (LinkedIn/Indeed alerts, word of mouth)

When Aneesh mentions a job or company he found outside the pipeline, do all four steps:
1. **Assess** — find the posting at its source ATS (not the aggregator), score it, give an
   honest fit verdict. Tailor only if he asks.
2. **Diagnose the miss** — determine specifically why the pipeline didn't surface it
   (off-watchlist? ATS host uncovered? query term gap? title filter gap?).
3. **Patch the gap** — fix the config/query/filter so that *class* of miss can't recur,
   and enroll the company on the watchlist if it has a pollable board.
4. **Log the tally** — record the miss + root cause in memory (`project_job_pipeline.md`,
   "discovery miss tally").

**The 2026-07-02 standing decision here is SPENT, not open. Don't re-raise it.** It said a third
WitnessAI-class miss triggers building the ATS directory-harvest layer; that fired, and the layer
is `pipeline/harvest_ats.py`. Treat any memory entry describing that build as un-greenlit as
stale on that point. [D19](DECISIONS.md#d19-harvest-layer-and-ats-coverage)

### Poller and harvester invariants

Rules to hold when editing `poll_ats.py`, `harvest_ats.py`, or the location gates. Each links to
the incident that set it.

- **The poller and the harvester keep separate ATS lists and nothing syncs them. When adding an
  ATS adapter to `poll_ats.py`, check whether `harvest_ats.py` can discover it too.** A company
  on a poller-supported but harvester-unknown ATS gets written to `rejected` with
  `unpollable: true`, which is wrong and also stops it being re-checked. Paylocity is still
  uncovered and unfixable by name (GUID-addressed).
  [D19](DECISIONS.md#d19-harvest-layer-and-ats-coverage)
- **The SmartRecruiters probe returns `None`, never `[]`, on an empty result.** That API answers
  200 with `totalFound: 0` for a slug that doesn't exist, and `[]` would route into
  `_confirm_empty`, which would confirm a slug collision onto a company's permanent record. It
  probes last among the cheap ATSes for the same reason, and `prune()` skips SmartRecruiters on
  purpose. [D19](DECISIONS.md#d19-harvest-layer-and-ats-coverage)
- **A bulk `--names-file` run is dry-run only; never pair it with `--apply`.** The harvester's
  name-collision check runs only for pending entries that carry a LinkedIn card title, so names
  fed in by file skip it and short or generic names land on other companies' boards (a
  272-name backlog sweep on 2026-09-30 resolved AT&T to `ashby/attio` and FICO to `lever/fi`
  with `collision=0`). Read the dry run, then apply the verified names one at a time with
  `--names`. The same sweep found nothing new on JazzHR, iCIMS, or Gem.
- **Comeet** boards resolve from the company's own careers page (`probe_comeet`); the JS-API
  embed (`COMEET.init`) is read from inside the init object only, so a stray analytics `token:`
  can't pair with anything. `pipeline/test_comeet_credentials.py` covers all three embed shapes.
  **Rippling** falls back to `_endpoints.rippling_board_api` when, and only when, the listing
  lands off ats.rippling.com, with both files sharing `poll_ats.rippling_api_items`. That API is
  undocumented, so it stays the fallback, not the primary path.
  [D20](DECISIONS.md#d20-comeet-and-rippling-adapter-variants)
- **A duplicate record in `enrollment_candidates.json` is a correctness bug, not clutter.**
  `with_provenance()` retires any older record for the same name in the bucket it writes to and
  folds `PROVENANCE_FIELDS` and `CARRY_FIELDS` forward; `weekly_report_surfaced` carries forward
  only onto another unpollable record. Three dispositions:
  1. **Within a bucket, REPLACE.** One company, one record per bucket; the newer probe's fields
     win and the old one's fill the gaps.
  2. **An enrollment NEUTRALIZES that company's rejections in place, never deletes them.**
     `unpollable` and `recheck_if_resurfaced` go false, the reason gets a `SUPERSEDED <date>`
     preamble, and `superseded_by_enrollment` is stamped.
  3. **A rejection for a company already enrolled or on the watchlist is SUPPRESSED and
     printed.** `harvest_ats.py` never removes a watchlist entry (`--prune` owns de-enrollment and
     is report-only).

  `validate_config.py` warns on both duplicate shapes; that's the guard for the other writers
  and for hand edits. [D21](DECISIONS.md#d21-duplicate-enrollment-records)
- **A board whose newest posting is more than 45 days old is not auto-enrolled**
  (`FROZEN_BOARD_DAYS`). `harvest_ats.py` writes a `frozen_board` rejection with
  `manual_review: true` and `unpollable: false`, because the board was found and the next step
  is a look at the company's careers page. `--skip-freshness` is the hand override; `--names`
  alone isn't one. Pinpoint, Rippling, JazzHR, Gem, iCIMS, and SuccessFactors boards show no
  usable posting date and enroll as before. Cases live in `test_harvest_freshness.py`.
  [D33](DECISIONS.md#d33-frozen-boards-passed-for-live-ones)
- **A rejected company a strong LinkedIn card names again gets re-checked (2026-11-29).**
  `harvest_linkedin.py` queues it back into `pending` with a `resurfaced` block when its live
  rejection asks for a recheck and is at least `RESURFACE_MIN_DAYS` (14) old, at most
  `MAX_RESURFACED_PER_RUN` (5) a run outside the 30. Only those entries get past
  `harvest_ats.py`'s already-known skip. Every run probes the rejection's own board first
  (`rejections.recorded_boards`): taken with fit titles, held without; a collision board is
  taken only when the card's role is on it. The collision and freshness checks run as for any
  name. `--board ATS/SLUG` with one `--names` takes a board read by hand. What a rejection
  says lives in `pipeline/rejections.py`, and the weekly page reads it, so a rejection reads
  "no ATS board" only when none was found. Cases live in `test_harvest_resurface.py`.
  [D66](DECISIONS.md#d66-a-rejected-company-that-came-back-was-never-looked-at-again)
- **`poll_ats.py` location matching is boundary-based.** `_boundary_pattern()` matches each list
  at non-alphanumeric boundaries using lookarounds rather than `\b`, so a period counts as a
  separator on both sides. `LOCATION_LOOKALIKES` blanks out "New Mexico" before the exclusion
  scan and only there. Genuinely ambiguous city names (Dublin, Paris, Berlin, Toronto) are
  deliberately NOT exempted. "remotely" is an explicit `LOCATION_INCLUDE` entry.
  `harvest_linkedin.py`'s `has_us` still carries the trailing-period bug. Cases live in
  `test_tier3_gate.py → POLL_CASES`.
  [D22](DECISIONS.md#d22-boundary-based-location-matching)
- **The poll's pay floor checks the midpoint (Aneesh, 2026-11-12).** When a posting gives both
  ends of a range, `under_salary_floor()` compares the midpoint with `salary_floor_usd`, as the
  JD screen does; with only a minimum it compares that, and unread pay drops nothing. Only
  Ashby and Pinpoint pay is parsed, so the pre-score's pay points are off
  (`_scoring_config.pay_points_enabled`, absent means off) until the ranking rebuild can read
  other boards' pay. `ashby_salary_range()` declines hourly, monthly, and non-USD figures and
  on-target earnings filed as salary. Cases live in `test_ashby_compensation.py`.
  [D55](DECISIONS.md#d55-four-repairs-and-the-three-calls-inside-them)
- **The industry filter matches whole words.** `description_excluded()` runs `EXCLUDED_TERMS`
  through `_boundary_pattern()`, so every spelling has to be listed ("cryptocurrency" is,
  "cryptography" isn't, on purpose), and an empty list excludes nothing. Only payloads with a
  `description` or `content` key reach it (Lever, Workable, Comeet, Pinpoint, SuccessFactors);
  the JD screen's `crypto` flag covers the rest. A drop gets no digest line, but each one is
  written to the hits file and the lane hits file under `industry_excluded`, with the word
  that caused it. Cases live in `test_industry_filter.py`.
  [D32](DECISIONS.md#d32-the-industry-filter-matched-inside-ordinary-words)
- **The unlisted-US-city gap is scoped out (Aneesh, 2026-09-11).** `LOCATION_INCLUDE` is a
  curated city list with a default-exclude behind it, so an on-site role in an unlisted US city
  drops. Adding state names and USPS codes is the fix whenever it becomes worth the wider
  intake; don't do it unasked. One city was added on his pick: "alpharetta" (2026-12-07), which
  also takes the Atlanta pre-score edge. [D73](DECISIONS.md#d73-the-mirror-sweep-of-the-other-workday-boards)
- **Per-posting country stamps** (`pipeline/countries.py`): when an ATS returns a structured
  country and it resolves to a non-US one, `parse_location` and the harvest probes append
  `(non-US: <Country>)`, and `us_reachable`, `tier3_location_ok`, and `location_relevant` check
  that tag first and answer False outright, dual-region rescue included. A US, absent, or
  unrecognised country stamps nothing, and `GE`/`GS` stamp as the bare code because "Georgia" is
  an Atlanta hint. Property checks at the bottom of `test_tier3_gate.py` re-derive both rules.
  [D23](DECISIONS.md#d23-per-posting-country-stamps)
- **Rippling's country field stays unread, by decision**, and Greenhouse, JazzHR, Workday, and
  Pinpoint return no usable one, so `NON_US_MARKERS` is still the only signal for those and for
  the LinkedIn grader. The stamp shrinks what the blocklist has to cover; it doesn't retire it.
  Leave "montreal" where it is.
- **Workday "N Locations" postings** resolve from the detail endpoint (`jobPostingInfo`, after
  the title gate, one cached request shared with the start-date resolver). Primary +
  `additionalLocations` are joined and the primary's country is stamped unless an alternate
  names the US. On a failed detail read the externalPath segment is used to exclude, never to
  include. `harvest_ats.py`'s Workday probe still scores "N Locations" as not US-reachable
  (under-admits rather than leaks; not fixed).
  [D24](DECISIONS.md#d24-workday-locations-and-pagination)
- **Workday pagination:** read `total` once from the offset-0 response and treat a short page
  as the last page. The cap is `WORKDAY_MAX_POSTINGS` (1000).
  `pipeline/test_workday_pagination.py` covers both with a fake session, no network.
- **A throttled read waits and retries; it never just drops the source (2026-12-01).**
  LinkedIn follow-through and the Workday boards each get a paced walk that waits out a 429,
  and nothing else that reads the same host runs alongside either one. Since 2026-12-02 the
  LinkedIn walk reads his dashboard requests and the day's cards in one process, about a
  minute apart, with a 10-minute wait after each 429, for up to 45 minutes. Since 2026-12-03
  the poll reads Workday boards after every other board, longest-unread first
  (`jobs/workday_reads.json`), 1.5 s a request, waiting 1, 3, then 10 minutes on 429s in a
  row and stopping on the fourth, inside 30 minutes; a board it doesn't reach goes first next
  run. The Workday 429 is a Cloudflare challenge: slow down and back off, never disguise the
  poller to get past it.
  [D68](DECISIONS.md#d68-linkedin-and-workday-throttling-ate-two-sources),
  [D70](DECISIONS.md#d70-the-linkedin-walk-slowed-again),
  [D71](DECISIONS.md#d71-workday-reads-got-their-own-walk)
- **Fifteen Workday boards are read from the employer's own site (2026-12-07).** By 12-07 the
  challenge met the script on every Workday page, robots.txt included. A Workday entry with a
  `wd_mirror` object (the watchlist is the list; fifteen after D74) is read by
  `ats_wd_mirror.py` from that employer's Paradox, TalentBrew, or Phenom site, its XML job
  feed, or a page of links to its Workday postings, in the main pass (or the lane poll), and
  skips the walk. A Phenom mirror can name `paths`, category pages read in place of the whole
  search (Humana, D74). A Workday link on such a page is recorded as the apply URL and never
  requested. Postings keep `ats: "workday"` and the slug, so dedup and scoring don't change.
  Eight Workday-only boards (NVIDIA since D74) carry a `manual_check` object and get the weekly Chrome read in the
  manual-checks skill. A mirror that refuses is that day's error; nothing changes how the
  request looks. `pipeline/test_wd_mirror.py` covers it.
  [D72](DECISIONS.md#d72-four-workday-boards-read-from-the-employers-own-site),
  [D73](DECISIONS.md#d73-the-mirror-sweep-of-the-other-workday-boards),
  [D74](DECISIONS.md#d74-humana-read-through-three-category-pages)

## Job Search Dashboard (built 2026-09-19)

`pipeline/build_dashboard.py` writes one self-contained page, `~/Downloads/job_dashboard.html`,
at `daily_task_prompt.md` Step 6.6: the apply queue (`stage=surfaced`, days left against the
45-day retirement), manual checks (the blind-spot and unpollable-backlog companies), and
applications gone quiet (post-epoch only, blank and `pending` outcomes alike). HTML Shelf tracks
that file (its Track Source File feature) and refreshes the page in place under Career, so the
"I checked this site" ticks survive each rebuild. Spec and the decisions behind it:
`pipeline/DASHBOARD_SPEC.md`.

- **The generator is read-only, and it stays that way.** It never imports or calls
  `mark_applied.py`, `mark_outcome.py`, `update_tracking.py`, or `repair_outcomes.py`, and the
  manual-check ticks live in the Shelf, where the pipeline never reads them.
- **The page takes marks, and `outcomes.csv` is still the only record (2026-10-12).** Each
  queue row has Sent, Skip, and Later. The clicks wait in the Shelf's storage for that page, and
  `pipeline/shelf_inbox.py` records them at `daily_task_prompt.md` Step 0 item 4b through
  `mark_applied.py` and `mark_verdict.py`. A Sent mark is his word, and the row's notes say so
  until a confirmation email agrees. A row with a `skip_*` verdict stays `stage=surfaced` but
  is finished: the page hides it, `rotate_apply_folder.py` evicts its PDFs, and nothing lists
  it as unsent. Never write to the Shelf's own files.
  [D34](DECISIONS.md#d34-the-dashboard-takes-marks)
- **The digest is short and the page carries the rest (2026-10-12).** The run writes
  `pipeline/jobs/brief_[date].json` at Step 5a. The page shows the last run's picks on top
  (the read on each, what its letter promises, the tailoring diff) and the FYI lists and run
  audit collapsed. The email kept the picks table, alerts, and "confirm before sending" until
  2026-10-26; since D45 it is alerts-only, and the picks' commitments read on the page.
  [D45](DECISIONS.md#d45-the-digest-email-became-alerts-only)
- **What needs him reaches /flash, not the email (2026-12-02).** The brief's `asks` list (a
  package's open question, an outcome to answer, a promise due, a run problem) goes to the ask
  store through `pipeline/feed_asks.py`, which also adds the weekly manual-checks ask, clears an
  ask once its cause is gone, and applies its 14-day default. The email is for a failed run
  only. Run problems go to #fleet-manage, the rest to #follow-ups.
  [D69](DECISIONS.md#d69-the-runs-asks-went-to-flash)
- **A cleared row he has passed on stays hidden (2026-10-13).** `build_dashboard.py` drops any
  URL listed in `pipeline/jobs/screened_dismissed.json` (gitignored) from "Cleared, not
  tailored". The daily run re-lists a cleared role every day it reads the JD again, so
  taking a row out of one day's `screened_[date].json` never held. To dismiss one, add
  `{"url": "..."}` to that file's `dismissed` list; to bring one back, delete its entry. The
  run still writes `screened_[date].json` as before, and the page has no button for this yet.
- **Cleared rows take Tailor it (2026-11-26).** A click waits under `jobdash.cleared.v1`,
  `shelf_inbox.py` records it in `pipeline/jobs/cleared_requests.json` (gitignored) through
  `cleared_requests.py`, and Step 1d-4 runs `cleared_requests.py --read`: five a run, each
  posting re-read at its own URL, the earlier screen card reused when the text is the same.
  Each gets a full package in the requested slot, never light and never a main slot.
  [D63](DECISIONS.md#d63-cleared-roles-got-a-tailor-it-button)
- **The weekly report is a section of the page, not an email (2026-10-15).** Thursdays,
  `weekly_channel_report.py --page --apply` writes `pipeline/jobs/weekly_leads_[date].json`
  and the page shows it as "This week's leads": every strong LinkedIn role the run didn't turn
  into a package, each with Tailor it and Pass, and the channel numbers collapsed. Clicks wait
  under `jobdash.leads.v1`; `shelf_inbox.py` records them through `lead_marks.py`. A Tailor it
  is read at `daily_task_prompt.md` Step 1d-4 and tailored in Step 2c's requested slot: up to
  three a run, outside the five, light tier at least, `lane:requested` in `notes`.
  [D41](DECISIONS.md#d41-the-weekly-report-became-a-page)
- **Each weekly lead says what its company does (2026-10-15).** `pipeline/company_about.py`
  runs every weekday at Step 6.5 item 5, follows each lead's LinkedIn posting to the
  employer's public page, and caches the About line, industry, and headcount in
  `pipeline/jobs/company_about.json` (gitignored); the dashboard joins on the company name.
  LinkedIn throttles after a short burst, so a pass that stops partway is normal and the next
  run finishes it. Same D41 entry.
- It always exits 0 and prints one line; `dashboard: FAILED ...` means yesterday's page is still
  up, and the page shows its own stale strip when a weekday run should have replaced it.
- The script is committed to a public repo: no company names or sample rows in it or its tests
  (`pipeline/test_build_dashboard.py`, fixtures are made up).
- Manual-check links come from an optional `careers_url` on the watchlist entries, falling back
  to a search link built from `query`.
- An off-schedule rebuild is the same one command. It redraws from the tracker only; it does not
  read Gmail, so new confirmations still wait for Step 0.5.
- **Progress (phase two, 2026-10-15).** The top of the page charts sends a day against his 6-7
  target (Sent clicks count live, before a run records them), interview rounds a week, and what
  came of each send. Rounds come from `pipeline/jobs/interviews.json` (gitignored), written only
  by `log_interview.py` from the interview-loop skill's Step 5.
  [D42](DECISIONS.md#d42-the-dashboard-got-a-progress-section)
- **Who he knows (2026-11-07).** Unsent rows and manual checks carry "You know: name, title"
  when he has a first-degree LinkedIn connection at the company, read at build time from the
  warm-path kit outside this repo (exact names and his confirmed pairs only). No connection
  name ever goes in a tracked file or fixture; `test_build_dashboard.py` checks the tracked
  files against the real export. Spec: `DASHBOARD_SPEC.md`, 2026-11-07 section.
- **Bike ride to the office (2026-11-29).** A row whose company has a mapped Atlanta office says
  how long the bike ride is, from `pipeline/jobs/ride_times.json` (gitignored), which
  `~/Documents/Projects/Career/bike-commute-jobs/export_ride_times.py` writes. The routes start
  near his home, so the start point never goes in a tracked file, a test, or a commit message.
  A role placed remote or in another city gets no line. Spec: `DASHBOARD_SPEC.md`, 2026-11-29
  section. [D65](DECISIONS.md#d65-ride-times-stay-out-of-the-repo)
- **The page shows each unsent letter and takes edits to it (2026-11-12).** A queue row whose
  package has a letter carries a Letter panel: the letter with up to three sentences marked
  (why this job, the tie-back, the promise), Copy letter, and Edit. A saved edit waits in the
  Shelf's storage under `jobdash.letters.v1`, and `pipeline/letter_edits.py` applies it: from
  `shelf_inbox.py --apply` at Step 0 item 4b, or when he says "apply my letter edits" (run
  `.venv/bin/python pipeline/letter_edits.py --apply`, then `build_dashboard.py`). It refuses
  unless the row is plainly unsent (stage exactly `surfaced`, no verdict, no Sent mark
  waiting) and the letter on disk is the one he edited. It keeps the earlier version in
  `tailored/_letter_versions/`, writes the `.md` and the JSON from one function, and
  re-renders the PDF. `check_voice.py` runs for information only: an applied edit is his
  wording, and no run rewrites it. Spec: `DASHBOARD_SPEC.md`, 2026-11-12 section.
- **Open:** deferred on purpose: adapters for the Jobvite and Gem boards a few manual-check
  companies use, and the queue rows that report "N PDFs match" instead of one resume path.

**Queue-vs-Gmail checks.** Before calling a queued role already sent, compare against the
tracker row's URL and notes, not the company alone.
[D25](DECISIONS.md#d25-queue-vs-gmail-check)

**Job mail comes from two inboxes (2026-11-07).** The job account has its own Gmail
connector, and Step 0.5 and Step 1d-2 search it alongside the forwarded `+jobs` copy.
`pipeline/job_mail_terms.json` is the only definition of job mail for that search, copied
from the forwarding filters; change it there, and `job_mail.py` builds every query from it.
`JOB_MAIL_SOURCE` in `local_config.json` says which copy the run acts on. Don't flip it to
`job_account` until `job_mail.py --verdict` says PASS and Aneesh agrees, and leave the
forwarding filters on either way: the inbox skill and the sent-asks watcher read the
forwarded copies, and they're the run's fallback when the job account returns nothing.
The job-account connector is read-only here. [D51](DECISIONS.md#d51-job-mail-from-the-job-account-shadow-week-first)

## JD Screen Fan-out + Rate-Limit Recheck (built 2026-09-25)

The daily run reads every shortlist JD, not only the few it used to pick from listing data.
[D26](DECISIONS.md#d26-why-the-jd-screen-fans-out)
Spec: `daily_task_prompt.md` Step 2-JD and Step 6.7.

- `pipeline/jd_prefetch.py` fetches all shortlist + ai_wildcard + plausible near-window JDs in
  parallel into `jobs/jd_cache/<date>/` (gitignored) with one `batch_NN.json` per 8.
- One Sonnet worker per batch follows `pipeline/jd_screen_worker.md`, writes
  `cards_batch_NN.json` (quoted facts only, never scores), answers in one line.
- `pipeline/jd_screen_table.py` joins cards to one PASS/CHECK/FAIL line per role on location,
  pay midpoint, and hard red flags; the orchestrator scores PASS/CHECK with the normal rubric.
- Tailoring cap is 2 (5 until 2026-11-12, D54; "the five" elsewhere in this file means these
  main slots); every other role at or above the light threshold goes to the digest's
  "Cleared, not tailored" section and `jobs/screened_<date>.json`, which
  `build_dashboard.py` shows on the Shelf (last 7 days, dropped once in `outcomes.csv`).
- Workable gives this machine a fixed request allowance per window (~26-45 requests), not a
  rate, so `harvest_ats.py` probes it with only the first 4 slug spellings
  (`WORKABLE_MAX_VARIANTS`), and on Fridays only (D56) Step 6.7 re-probes ten parked
  `throttled` rejections, rotating through the backlog, via `throttle_recheck_pick.py`.
- Cost: ~150K Sonnet tokens per worker. Since 2026-10-12 `jd_prefetch.py` reuses a card when
  the same URL comes back with the same text and a worker read it in the last two to three
  weeks (`cards_batch_cached.json`, `reused_from`), so a normal run dispatches two or three
  workers, not ten to twelve. Nothing is stored between runs; the earlier cache dirs are the
  state. Run it with `--no-reuse` once after `jd_screen_worker.md` or the card fields change.
- **A trusted screen FAIL is remembered (built 2026-10-28).** `poll_ats.py` reads the recent
  `screen_table.json` files and holds a failed role off the shortlist, the near-window list,
  and the borderline list, in a `screen_failed` section the dashboard shows. Trusted means one
  pay FAIL, or two worker reads of the same text that agree on a location FAIL. A flag alone
  never holds a role. The hold ends when the card is due a fresh read, and nothing is written
  to `seen_jobs.json`. [D48](DECISIONS.md#d48-a-failed-screen-came-back-every-day)
- **A city in a posting's header with a body that states no work arrangement is `unclear`, not
  on-site** (Aneesh, 2026-10-12). `jd_prefetch.py` won't reuse a location-FAIL card until a
  second worker read agrees.
- It works inside scheduled sessions (first scheduled run 2026-09-28, no fallback needed). If
  the Agent tool is ever unavailable, the documented fallback reads the cached JDs for the top
  8 inline.

## Tailoring Writers + Fit Check (built 2026-10-09)

In the daily run, an Opus writer subagent drafts each package from a fixed brief and one
script gates it. [D29](DECISIONS.md#d29-why-tailoring-got-a-fixed-brief-and-one-fit-check)
Spec: `daily_task_prompt.md` Step 4-W, Step 4.5, and Step 8.

- `pipeline/tailor_worker.md` is the writer's brief, and the Step 4-W dispatch prompt names
  every file to read. The orchestrator picks the angle and the files; the writer writes every
  word. The orchestrator never edits a package file, not even one phrase: wording problems go
  back to the writer, described and not rewritten.
- `pipeline/fit_check.py` is the only gate command: schema, coverage, em-dashes, the voice
  gate, the letter's `.md`-against-JSON twin check, both renders, and both page counts in one
  report. Its thresholds are imported from `check_coverage.py` and `check_voice.py`; change
  one there, never in `fit_check.py`.
- **A resume is two pages, hard (Aneesh, 2026-10-09).** Over is a FAIL. A letter is one page,
  and its length is a note at 370 words, never a gate.
- `--claim` runs before a writer is dispatched and refuses a stem an earlier package already
  uses. `--drafted-now [stem]:full` (or `:light`) renders and gates, and the tier marker is
  required. It won't render a package whose tracker row is in a sent stage or was surfaced
  on an earlier day.
- **A Step 6 tracking row's `notes` must name the package's PDFs**
  (`tailored/apply_now/[stem].pdf + _cover.pdf`). That filename is how `fit_check.py`,
  `check_voice.py`, and `rotate_apply_folder.py` find the row.
- The orchestrator runs the detect pass on every letter after the writers return, against
  his style guide rather than the `avoid-ai-writing` skill (D58), and sends the findings
  back. A writer's "clean" is a self-report, not this check.
- The run ends by writing `pipeline/jobs/handoff.md` (gitignored). A follow-up on the day's
  run starts in a new session that reads that file first. Never write it anywhere tracked.
- **Open:** the first real run is Mon 2026-10-12. Unverified until then: whether a writer
  subagent's relative Bash command resolves to the repo and inherits the allow-list, and the
  request count per writer. The ATS variant's page count is a note, not a gate.

## Assisted Apply (on-demand skill)

`assisted-apply` (`.claude/skills/assisted-apply/SKILL.md`, local-only) fills a job
application form in the browser up to but never including submit. **Explicit invocation
only** — "assisted apply", "help me apply to X", "fill out this application". Never
triggered by the daily pipeline, never inferred from a role being tailored.

It's aimed at the high-effort ATSes (Workday, Paylocity, Taleo, iCIMS) that make him retype his
whole work history after an upload. [D27](DECISIONS.md#d27-why-assisted-apply-exists)

Claude never creates accounts, enters passwords, clicks submit, answers EEO or
self-identification questions, answers judgment questions ("why this company", essays,
schedule willingness), or invents a field value. Factual screening fields (work
authorization, sponsorship, notice and start date, the salary field) are filled only from
`screener_answers` in `application_profile.json`, each dated; a blank there stays blank on
the form, and the report lists every screening answer typed.
[D49](DECISIONS.md#d49-factual-screening-answers-get-filled) Aneesh signs in, Claude types
the work history, Aneesh reviews and sends.

Reusable field values live in `pipeline/application_profile.json` (**gitignored** — it
holds a home address and exact employment months, same reasoning as `local_config.json`).
Anything reading `NEEDS_ANEESH` has never been supplied; the skill collects those once,
writes them back, and never asks again. This exists because `master_resume.md` carries a
month only for iApartments while every Workday form demands month and year.

**The paste sheet is written by a script now (2026-10-12).** `pipeline/field_sheet.py <stem>`
builds `tailored/[stem]_fields.md` and `_fields.json` from the package's `_data.json` and
`application_profile.json`, with no model in the loop, and the daily run calls it for every
Workday, Paylocity, Taleo, or iCIMS package (`daily_task_prompt.md` Step 4-W item 5). The
dashboard shows the non-personal fields on that role's row with a copy button each. It holds
the skill's boundaries by construction: a month comes from the profile or stays `MM`, and
screening and self-identification questions are listed and left empty.

Known constraint: the Chrome extension runs in its own isolated tab group and cannot
drive a tab Aneesh already has open, so he signs in on Claude's tab. The no-browser
fallback is a paste-ready field sheet in the form's own section order (example:
`tailored/Aneesh_Khan_BrownBrown_AIAdoption_workday_fields.md`), which is often the
better option anyway.

## Weekly Work Harvest (built 2026-09-24, local-only)

Keeps `master_resume.md` current with the week's real work.

- **Friday sweep:** scheduled task `friday-work-harvest` (Fri 4 PM, `model: opus`) runs
  `pipeline/harvest_work_log.py`, which boils the week's Claude Code transcripts down to
  `work_log/digest_<date>.md`. It keeps the user's typed messages and each turn's final
  summary, and skips scratch dirs, ModelBaseline, headless runs, and job-pipeline
  sessions. Scheduled runs are counted in a census line, not excerpted. The task then
  drafts 3-8 bullets to `work_log/candidates_<date>.md`, each citing its session and
  flagging its gaps, and sends a Discord nag.
- **Interview:** user-level skill `~/.claude/skills/work-interview/` ("work interview")
  asks only about the flagged gaps plus one question about non-Claude work, then writes
  `work_log/master_diff_<date>.md`. It edits `master_resume.md` only on "update master".
- **Nothing here is committed.** `work_log/` is gitignored and also carries its own `*`
  `.gitignore`, because transcripts hold CRM and customer data. Only the script and its
  fabricated-fixture tests (`pipeline/test_harvest_work_log.py`) are in the repo.
- **Sources:** this machine plus the worker Mac, via `--remote worker` over the existing
  ssh host (the script is sent on stdin; nothing is installed or written there). Worktree
  sessions are kept on purpose: they're distinct sessions, not copies. Wispr Flow is a
  possible future source, low priority.

## LinkedIn Role Follow-through (built 2026-10-05)

Spec: `daily_task_prompt.md` Step 1d-3. `pipeline/linkedin_followup.py` reads the day's graded
alert cards, fetches the JD for up to 24 that the company-only harvest would lose (unresolved
companies, aggregator reposts, rejected companies) from LinkedIn's public guest endpoint, and
writes them where the Step 2-JD workers and `jd_screen_table.py --date <date>_linkedin` read
them unchanged.

- **LinkedIn's plain-text alert email and its public job page both omit the Remote/Hybrid
  tag.** A card reading "New York, NY" may be "New York, NY (Remote)" in the app. A US-city
  location on a card means workplace unknown, not on-site; only the source posting settles it.
- Aggregator cards with a strong title are kept in `aggregator_cards` and the `.txt` record
  (`aggregator repost, employer unknown`) so this step reads their JDs; the aggregator
  itself is still never queued.
- **The digest's LinkedIn block is a short list (Aneesh, 2026-10-10), not every card.**
  `harvest_linkedin.py` writes only review-flagged cards that aren't aggregator reposts,
  aren't at a watchlist company, and weren't listed on an earlier day
  (`CHECK_LOOKBACK_DAYS`), under one sentence counting what was left out. The full graded
  list is still `jobs/linkedin_cards_[date].txt`. Don't grow the block back.
- `check_company.hit()`: a one-token name matches a longer one only when at most one core
  token is left over, so "Echo" no longer hits "Echo Base Global".
- The LinkedIn body fetch is split across helpers of 12 message ids; one helper ran out of
  context three runs in a row.
- **Open:** bare "Support Manager" and "AI Services Lead" titles match no tier (Elastic,
  phData); adding them needs a measured scan across boards first. `harvest_ats.py` resolved
  `echo.ai` to an unrelated `greenhouse/echo`; dotted names that are literally the Ashby slug
  should be tried on Ashby first.

## LinkedIn Browser Sweep (on-demand skill)

`linkedin-sweep` (`.claude/skills/linkedin-sweep/SKILL.md`, local-only) drives a logged-in
Claude-in-Chrome session to resolve LinkedIn job-alert emails to real roles, sweep the Jobs
recommendation feed, and run a small tier-title search pack. Tested procedure + constraints:
`pipeline/linkedin_browser_harvest.md` (gitignored). Deliberately NOT part of the scheduled
daily run — it needs Chrome open and connected, so Aneesh triggers it by name ("linkedin
sweep"). It feeds `enrollment_candidates.json` through the same pending-queue rules as Step
1d-2 and never scores, tailors, or clicks anything on LinkedIn. Separately (2026-08-16,
explicitly approved), the LinkedIn alert subscriptions themselves were tier-aligned — 18 daily
email alerts mirroring the scoring tiers — so the email channel Step 1d-2 consumes is now
tuned to the same title set; the live alert list and write mechanics are in the harvest doc.
Open to Work visibility stays recruiters-only; never change it without Aneesh's direct ask.

## Quick Commands
- "Tailor for [JD]" — Full tailoring workflow above
- "Compare [company]" — Show diff between tailored version and master
- "List versions" — Show all tailored versions created so far
- "Prep for [Company] round [N]" — Create round-specific interview prep doc
- "Post-mortem [Company] round [N]" — Walk through post-mortem and update lessons learned
