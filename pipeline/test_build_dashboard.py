#!/usr/bin/env python3
"""Tests for build_dashboard.py. Fixtures are built in a temp dir with made-up
companies; nothing here reads the real tracking files.

    .venv/bin/python pipeline/test_build_dashboard.py
"""
import csv
import io
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_dashboard as bd  # noqa: E402

HEADER = ["applied_date", "company", "title", "url", "fit_score", "jd_coverage_pct", "stage",
          "outcome", "notes", "source_channel", "surfaced_date", "unmet_hard_reqs",
          "vendor_tool_named_in_jd", "hard_req_cap_trigger", "furthest_stage", "ic_scope",
          "his_verdict"]
TODAY = date(2026, 9, 19)


def row(**kw):
    base = dict.fromkeys(HEADER, "")
    base.update(source_channel="pipeline", url="https://example.com/job", fit_score="90")
    base.update(kw)
    return [base[h] for h in HEADER]


def fixture(rows, watch=None, queue=None, pdfs=()):
    d = tempfile.mkdtemp(prefix="dash_test_")
    with open(os.path.join(d, "outcomes.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    with open(os.path.join(d, "watchlist.json"), "w", encoding="utf-8") as f:
        json.dump(watch if watch is not None else {"_scoring_config": {}}, f)
    with open(os.path.join(d, "queue.json"), "w", encoding="utf-8") as f:
        json.dump(queue or {}, f)
    os.makedirs(os.path.join(d, "tailored", "apply_now"))
    for rel in pdfs:
        open(os.path.join(d, "tailored", rel), "w").close()
    bd.OUTCOMES = os.path.join(d, "outcomes.csv")
    bd.WATCHLIST = os.path.join(d, "watchlist.json")
    bd.QUEUE = os.path.join(d, "queue.json")
    bd.REPO = d
    bd.TAILORED = os.path.join(d, "tailored")
    bd.APPLY_NOW = os.path.join(d, "tailored", "apply_now")
    bd.JOBS_DIR = os.path.join(d, "jobs")
    os.makedirs(bd.JOBS_DIR)
    bd.WARM_PATH_KIT = os.path.join(d, "kit")  # absent unless a test builds one; never the real export
    return d


def screened_file(day, roles):
    with open(os.path.join(bd.JOBS_DIR, f"screened_{day}.json"), "w", encoding="utf-8") as f:
        json.dump({"run_date": day, "roles": roles}, f)


def test_screened_window_dedupe_and_known_urls():
    fixture([row(company="Tailored", stage="surfaced", surfaced_date="2026-09-18",
                 url="https://example.com/tailored")])
    screened_file("2026-09-19", [
        {"company": "Acme", "title": "Ops Lead", "url": "https://example.com/a", "score": 91},
        {"company": "Tailored", "title": "Now in outcomes", "url": "https://example.com/tailored", "score": 99}])
    screened_file("2026-09-16", [
        {"company": "Acme", "title": "Ops Lead", "url": "https://example.com/a", "score": 88},
        {"company": "Bolt", "title": "Support Mgr", "url": "https://example.com/b", "score": 80}])
    screened_file("2026-09-01", [
        {"company": "Old", "title": "Too old", "url": "https://example.com/old", "score": 95}])
    data = build()
    got = {s["url"]: s for s in data["screened"]}
    assert set(got) == {"https://example.com/a", "https://example.com/b"}, got
    assert got["https://example.com/a"]["score"] == 91          # newest file wins
    assert got["https://example.com/a"]["first"] == "2026-09-16"  # earliest clear kept
    assert data["counts"]["screened_days"] == 2


def test_screened_dismissed_urls_stay_hidden_and_junk_hides_nothing():
    fixture([])
    roles = [{"company": "Acme", "title": "Ops Lead", "url": "https://example.com/a", "score": 91},
             {"company": "Bolt", "title": "Support Mgr", "url": "https://example.com/b", "score": 80},
             {"company": "Cove", "title": "TAM", "url": "https://example.com/c", "score": 79}]
    screened_file("2026-09-19", roles)
    screened_file("2026-09-18", roles)                     # re-listed on a second day
    path = os.path.join(bd.JOBS_DIR, bd.SCREENED_DISMISSED)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"dismissed": [{"url": "https://example.com/a ", "company": "Acme"},
                                 "https://example.com/c", {"company": "no url"}, 7]}, f)
    data = build()
    assert [s["url"] for s in data["screened"]] == ["https://example.com/b"], data["screened"]
    assert data["counts"]["screened_days"] == 2
    for junk in ("not json", '["https://example.com/b"]', '{"dismissed": "https://example.com/b"}'):
        with open(path, "w", encoding="utf-8") as f:
            f.write(junk)
        assert len(build()["screened"]) == 3, junk


def test_screened_absent_is_distinguishable_from_empty():
    fixture([])
    assert build()["counts"]["screened_days"] == 0
    screened_file("2026-09-19", [])
    data = build()
    assert data["screened"] == [] and data["counts"]["screened_days"] == 1


def build():
    return bd.build_data(TODAY, datetime(2026, 9, 19, 7, 0))


def test_queue_dates_and_undated():
    fixture([row(company="Acme", stage="surfaced", surfaced_date="2026-09-19"),
             row(company="Bolt", stage="surfaced", surfaced_date="2026-08-05"),
             row(company="Cask", stage="surfaced", surfaced_date="")])
    q = {i["company"]: i for i in build()["queue"]}
    assert len(q) == 3
    assert q["Cask"]["surfaced"] == "", "undated rows stay on the page with no countdown"
    assert bd.summary(build(), TODAY).startswith("3 queue (1 expiring)"), bd.summary(build(), TODAY)


def test_quiet_blank_and_pending_and_epoch():
    fixture([row(company="A", stage="applied", outcome="", applied_date="2026-08-10", surfaced_date="2026-08-09"),
             row(company="B", stage="applied", outcome="pending", applied_date="2026-08-10", surfaced_date="2026-08-09"),
             row(company="C", stage="applied", outcome="interview", applied_date="2026-08-10", surfaced_date="2026-08-09"),
             row(company="Old", stage="applied", outcome="", applied_date="2026-07-01", surfaced_date="2026-07-01"),
             row(company="NoSend", stage="applied", outcome="", applied_date="", surfaced_date="2026-08-20")])
    d = build()
    names = sorted(i["company"] for i in d["quiet"])
    assert names == ["A", "B", "NoSend"], names
    assert d["counts"]["pre_epoch_quiet"] == 1
    nosend = [i for i in d["quiet"] if i["company"] == "NoSend"][0]
    assert nosend["applied"] == "2026-08-20" and nosend["applied_is_exact"] is False


def test_unknown_stage_and_bad_rows():
    d = fixture([row(company="A", stage="interview"), row(company="B", stage="surfaced", surfaced_date="2026-09-01")])
    with open(os.path.join(d, "outcomes.csv"), "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(["2026-09-01", "Short", "Title"])
    c = build()["counts"]
    assert c["in_process"] == 1 and c["unknown_stages"] == ["interview"]
    assert c["bad_rows"] == 1


def test_coverage_is_a_gate_and_text_unmet():
    fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-10", jd_coverage_pct="73",
                 unmet_hard_reqs="some prose instead of a number", hard_req_cap_trigger="none", ic_scope="IC"),
             row(company="B", stage="surfaced", surfaced_date="2026-09-10", jd_coverage_pct="100",
                 unmet_hard_reqs="2", hard_req_cap_trigger="5+ years in X", fit_score="112")])
    q = {i["company"]: i for i in build()["queue"]}
    assert q["A"]["coverage_ok"] is False and "coverage" not in q["A"], "no raw coverage number ships"
    assert q["A"]["unmet"] == -1 and q["A"]["unmet_text"].startswith("some prose")
    assert q["A"]["cap_trigger"] == "" and q["A"]["cap_checked"] is True and q["A"]["ic_scope"] == "ic"
    assert q["B"]["cap_trigger"] == "5+ years in X" and q["B"]["tier"] == "priority"


def test_pdf_matching():
    fixture([row(company="Smith & Sons", stage="surfaced", surfaced_date="2026-09-10"),
             row(company="Multi Co", stage="surfaced", surfaced_date="2026-09-10"),
             row(company="Nothing Inc", stage="surfaced", surfaced_date="2026-09-10")],
            pdfs=["apply_now/Aneesh_Khan_SmithSons_AIAdoption.pdf",
                  "apply_now/Aneesh_Khan_SmithSons_AIAdoption_cover.pdf",
                  "Aneesh_Khan_SmithSons_OldRole.pdf",
                  "Aneesh_Khan_MultiCo_TAM.pdf", "Aneesh_Khan_MultiCo_CSM.pdf"])
    q = {i["company"]: i for i in build()["queue"]}
    assert q["Smith & Sons"]["resume"].endswith("apply_now/Aneesh_Khan_SmithSons_AIAdoption.pdf")
    assert q["Smith & Sons"]["cover"].endswith("_cover.pdf") and q["Smith & Sons"]["in_apply_now"]
    assert "2 PDFs match" in q["Multi Co"]["note"] and "resume" not in q["Multi Co"]
    assert q["Nothing Inc"]["note"] == "no PDF matched"


def test_ats_variant_is_part_of_the_package_not_a_second_resume():
    fixture([row(company="Smith & Sons", stage="surfaced", surfaced_date="2026-09-10"),
             row(company="Lone Variant", stage="surfaced", surfaced_date="2026-09-10")],
            pdfs=["apply_now/Aneesh_Khan_SmithSons_AIAdoption.pdf",
                  "apply_now/Aneesh_Khan_SmithSons_AIAdoption_ATS.pdf",
                  "apply_now/Aneesh_Khan_SmithSons_AIAdoption_cover.pdf",
                  "apply_now/Aneesh_Khan_LoneVariant_TAM_ATS.pdf"])
    q = {i["company"]: i for i in build()["queue"]}
    s = q["Smith & Sons"]
    assert "note" not in s, "the ATS variant must not read as '2 PDFs match'"
    assert s["resume"].endswith("AIAdoption.pdf") and s["ats"].endswith("AIAdoption_ATS.pdf")
    assert s["cover"].endswith("_cover.pdf")
    assert q["Lone Variant"]["resume"] == "" and q["Lone Variant"]["ats"].endswith("_TAM_ATS.pdf")


def test_notes_naming_the_package_beat_the_company_slug():
    fixture([row(company="Dotted.io", stage="surfaced", surfaced_date="2026-09-10",
                 notes="Full tier. tailored/apply_now/Aneesh_Khan_Dotted_OpsLead.pdf + _cover.pdf"),
             row(company="Two Named", stage="surfaced", surfaced_date="2026-09-10",
                 notes="Aneesh_Khan_TwoNamed_A.pdf, sibling of Aneesh_Khan_TwoNamed_B.pdf")],
            pdfs=["apply_now/Aneesh_Khan_Dotted_OpsLead.pdf", "apply_now/Aneesh_Khan_Dotted_OpsLead_cover.pdf",
                  "apply_now/Aneesh_Khan_Dotted_OpsLead_ATS.pdf", "Aneesh_Khan_Dotted_OpsLead.pdf",
                  "Aneesh_Khan_TwoNamed_A.pdf", "Aneesh_Khan_TwoNamed_B.pdf"])
    q = {i["company"]: i for i in build()["queue"]}
    d = q["Dotted.io"]
    assert d["resume"].endswith("apply_now/Aneesh_Khan_Dotted_OpsLead.pdf"), d
    assert d["cover"].endswith("_cover.pdf") and d["ats"].endswith("_ATS.pdf") and d["in_apply_now"]
    assert "2 PDFs match" in q["Two Named"]["note"], "notes naming two packages settle nothing"


def test_skip_verdict_leaves_the_queue_and_rows_carry_a_mark_key():
    fixture([row(company="Keep", stage="surfaced", surfaced_date="2026-09-18", url="https://Example.com/Jobs/1/"),
             row(company="Sent Verdict", stage="surfaced", surfaced_date="2026-09-18",
                 url="https://example.com/2", his_verdict="sent_as_is"),
             row(company="Skipped", stage="surfaced", surfaced_date="2026-09-18",
                 url="https://example.com/3", his_verdict="skip_fit"),
             row(company="No Url Co", title="Some Role", stage="surfaced", surfaced_date="2026-09-18", url="")])
    d = build()
    q = {i["company"]: i for i in d["queue"]}
    assert set(q) == {"Keep", "Sent Verdict", "No Url Co"}, set(q)
    assert d["counts"]["skipped"] == 1
    assert q["Keep"]["key"] == "https://example.com/jobs/1", "same normalization shelf_inbox.py matches on"
    assert q["No Url Co"]["key"] == "nourlco|somerole"


def test_mark_key_and_inbox_contract_with_shelf_inbox():
    import shelf_inbox
    fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-18")])
    html = bd.render(build())
    assert "IKEY='%s'" % shelf_inbox.INBOX_KEY in html, "page and shelf_inbox.py must share the storage key"
    for reason in shelf_inbox.SKIP_VERDICTS:
        assert reason + ":'" in html, f"skip reason {reason} missing from the page"
    assert "function canMark(q){return /^https?:\\/\\//.test(q.key)&&keyN[q.key]===1}" in html, \
        "rows shelf_inbox.py could never match (no link, or a shared link) must not take marks"
    assert bd.norm_url(" https://X.example/a/ ") == shelf_inbox.norm_url(" https://X.example/a/ ")
    assert 'data-act="bulk"' in html and "bulk:true" in html and 'data-act="unbulk"' in html, \
        "the one-click clear and its undo; shelf_inbox.py reads the `bulk` flag"


def brief_file(day, payload):
    with open(os.path.join(bd.JOBS_DIR, f"brief_{day}.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f)


def test_brief_newest_wins_is_capped_and_survives_junk():
    fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/a")])
    assert build()["brief"] is None
    brief_file("2026-09-10", {"note": "too old to show"})
    assert build()["brief"] is None, "a brief older than the window is ignored"
    brief_file("2026-09-17", {"note": "older"})
    brief_file("2026-09-18", {
        "note": "x" * 2000, "alerts": ["one", 7, ""],
        "picks": [{"url": "https://Example.com/a/", "read": "why", "commitment": "a promise",
                   "check": ["phrase", None], "changes": ["c1", "c2"], "note_draft": "Hi [name], " + "n" * 900},
                  {"read": "no url, dropped"}, "junk"],
        "sections": [{"title": "Near-misses", "note": "n", "lines": ["plain string",
                      {"text": "with link", "url": "https://example.com/x", "label": "board"}, {"url": "no text"}]},
                     {"lines": ["untitled section, dropped"]}, 5]})
    b = build()["brief"]
    assert b["run_date"] == "2026-09-18" and len(b["note"]) == 900
    assert b["alerts"] == ["one"]
    assert list(b["picks"]) == ["https://example.com/a"], "picks are keyed like queue rows"
    assert b["picks"]["https://example.com/a"]["check"] == ["phrase"]
    assert len(b["picks"]["https://example.com/a"]["note_draft"]) == 700, "the recruiter note is clipped like the other fields"
    assert len(b["sections"]) == 1 and [l["text"] for l in b["sections"][0]["lines"]] == ["plain string", "with link"]
    brief_file("2026-09-19", ["not", "an", "object"])
    assert build()["brief"]["run_date"] == "2026-09-18", "an unreadable newer brief falls back, it doesn't blank the page"
    json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',
                         bd.render(build()), re.S).group(1))


def test_field_sheet_embeds_only_sections_marked_non_personal():
    d = fixture([row(company="Smith & Sons", stage="surfaced", surfaced_date="2026-09-10"),
                 row(company="No Sheet", stage="surfaced", surfaced_date="2026-09-10")],
                pdfs=["apply_now/Aneesh_Khan_SmithSons_AIAdoption.pdf",
                      "apply_now/Aneesh_Khan_SmithSons_AIAdoption_ATS.pdf",
                      "apply_now/Aneesh_Khan_NoSheet_TAM.pdf"])
    with open(os.path.join(d, "tailored", "Aneesh_Khan_SmithSons_AIAdoption_fields.json"), "w", encoding="utf-8") as f:
        json.dump({"stem": "x", "sections": [
            {"title": "My information", "personal": True, "fields": [{"label": "Phone", "value": "555-0100"}]},
            {"title": "Unflagged", "fields": [{"label": "Street", "value": "1 Private Way"}]},
            {"title": "Work experience 1", "personal": False, "fields": [
                {"label": "Job title", "value": "Ops Lead"}, {"label": "From", "value": "MM/2020", "needs_you": True},
                {"value": "no label, dropped"}]},
            {"title": "Only you", "personal": False, "fields": [
                {"label": "Legally authorized to work in the US? (a profile question)", "value": "", "needs_you": True}]}]}, f)
    q = {i["company"]: i for i in build()["queue"]}
    f = q["Smith & Sons"]["fields"]
    assert [s["title"] for s in f] == ["Work experience 1"], "personal and unflagged sections never reach the page"
    assert [x["label"] for x in f[0]["fields"]] == ["Job title", "From"] and f[0]["fields"][1]["needs_you"] is True
    assert "fields" not in q["No Sheet"]
    html = bd.render(build())
    assert "555-0100" not in html and "1 Private Way" not in html
    assert "a profile question" not in html, "a section with nothing to paste stays in the .md sheet"


def test_manual_links_and_live_hits():
    watch = {"_scoring_config": {},
             "_blind_spot_companies": {"description": "x", "companies": [
                 {"name": "Has Url", "why": "w", "query": "q", "careers_url": "https://careers.example.com",
                  "last_checked": "2026-09-14", "last_hit": "2026-09-14: Support Ops Manager, Atlanta"},
                 {"name": "Query Only", "why": "w", "query": 'site:example.com "support"',
                  "last_checked": "2026-09-14", "last_hit": "2026-09-14: no US fit-space hit"}]},
             "_unpollable_backlog_companies": {"companies": [{"name": "Monthly", "query": ""}]}}
    fixture([], watch=watch,
            queue={"rejected": [{"name": "r", "manual_review": True},
                                {"name": "s", "manual_review": True, "manual_review_surfaced": True},
                                {"name": "t", "unpollable": True}]})
    d = build()
    m = {i["name"]: i for i in d["manual"]}
    assert m["Has Url"]["link_kind"] == "careers" and m["Has Url"]["hit_is_live"] is True
    assert m["Query Only"]["link_kind"] == "search" and "google.com/search?q=site%3Aexample.com" in m["Query Only"]["link"]
    assert m["Query Only"]["hit_is_live"] is False
    assert m["Monthly"]["group"] == "Backlog" and m["Monthly"]["stale_days"] == 30 and m["Monthly"]["link"] == ""
    assert d["counts"]["manual_review_unsurfaced"] == 1 and d["counts"]["unpollable_unreported"] == 1


def test_hostile_notes_produce_valid_embedded_json():
    fixture([row(company='Evil </script><script>alert(1)</script>', title='Quote " and <!-- comment',
                 stage="surfaced", surfaced_date="2026-09-10")])
    html = bd.render(build())
    blob = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
    assert "</script" not in blob
    assert json.loads(blob)["queue"][0]["company"].startswith("Evil </script>")


def leads_file(day, payload):
    with open(os.path.join(bd.JOBS_DIR, f"weekly_leads_{day}.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f)


def lead_row(jid, lst="unreachable", **kw):
    x = {"id": jid, "list": lst, "company": "Brevik", "title": "Head of Support",
         "url": f"https://www.linkedin.com/jobs/view/{jid}/", "tier": "tier1", "loc": "atlanta",
         "seen": 2, "first": "2026-09-15", "note": "no board"}
    x.update(kw)
    return x


def test_weekly_leads_window_answered_and_junk():
    fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/a")])
    assert build()["leads"] is None
    leads_file("2026-09-05", {"leads": [lead_row("4000001")]})
    assert build()["leads"] is None, "older than LEADS_DAYS is not this week's report"
    leads_file("2026-09-17", {
        "window": {"start": "2026-09-11", "end": "2026-09-17"},
        "flags": ["Remotive was degraded", 7],
        "health": [{"title": "Channels", "lines": ["one", 2]}, {"lines": ["no title"]},
                   {"title": "Pipeline quality", "lines": ["a  b"], "pre": True}],
        "leads": [lead_row("4000001"), lead_row("4000002", lst="never_picked"), lead_row("4000003", lst="no_board"),
                  lead_row("4000001"),                       # duplicate id
                  lead_row("abc"), lead_row("4000004", lst="elsewhere"), "junk",
                  lead_row("4000005", seen=10 ** 6, title="<b>x</b>")]})
    with open(os.path.join(bd.JOBS_DIR, "lead_marks.json"), "w", encoding="utf-8") as f:
        json.dump({"leads": {"4000002": {"action": "pass"},
                             "9000000": {"action": "tailor"}}}, f)  # waiting, from another week
    L = build()["leads"]
    assert [x["id"] for x in L["rows"]] == ["4000001", "4000003", "4000005"], L["rows"]
    assert L["handled"] == 1 and L["waiting"] == 1, L
    assert L["start"] == "2026-09-11" and L["flags"] == ["Remotive was degraded"]
    assert [h["title"] for h in L["health"]] == ["Channels", "Pipeline quality"] and L["health"][1]["pre"]
    assert L["health"][0]["lines"] == ["one"]
    assert L["rows"][2]["seen"] == 1, "an absurd count is reset, not trusted"
    with open(os.path.join(bd.JOBS_DIR, "lead_marks.json"), "w", encoding="utf-8") as f:
        f.write("{broken")
    assert len(build()["leads"]["rows"]) == 4, "a malformed lead_marks.json hides nothing"
    html = bd.render(build())
    assert "<b>x</b>" not in html, "embedded data is escaped for the script block"


def test_leads_key_contract_with_shelf_inbox_and_lead_marks():
    import lead_marks
    import shelf_inbox
    fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-18")])
    leads_file("2026-09-18", {"leads": [lead_row("4000001")]})
    html = bd.render(build())
    assert "LKEY='%s'" % shelf_inbox.LEADS_KEY in html, "page and shelf_inbox.py must share the leads key"
    assert "l:x.list,tier:x.tier,loc:x.loc" in html and "c:x.company,t:x.title" in html, \
        "lead_marks.record reads c, t, u, l, tier, loc"
    assert set(bd.LEAD_LISTS) == set(lead_marks.LISTS)
    assert bd.LEAD_ID_RE.pattern == lead_marks.JOB_ID_RE.pattern
    assert 'data-lact="tailor"' in html and 'data-lact="pass"' in html and 'data-lact="undo"' in html
    with open(os.path.join(bd.JOBS_DIR, "lead_marks.json"), "w", encoding="utf-8") as f:
        json.dump({"leads": {"4000009": {"action": "pass"}}}, f)
    data = build()
    assert data["lead_answered"] == ["4000009"], "the page prunes a lead mark only once a run recorded it"
    assert "done[k]||n==null||n>D.lead_mark_days" in bd.render(data)


# Who he knows (2026-11-07). Every person and company below is made up. The kit is built in the
# temp dir; the real one is read only to borrow its matcher and, in the last test, to check that
# no real name has reached a tracked file.
REAL_KIT = bd.WARM_PATH_KIT
STAND_IN_MATCHER = '''import re
def exact_key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())
def exact_keys(name):
    return [(exact_key(name), name)] if exact_key(name) else []
'''
CONN_HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On"


def kit(people, accept=(), matcher=None, header=CONN_HEADER):
    """A warm-path kit in the fixture's temp dir: LinkedIn's preamble, then the rows."""
    k = bd.WARM_PATH_KIT
    for sub in ("export", "data", "scripts"):
        os.makedirs(os.path.join(k, sub), exist_ok=True)
    lines = ["Notes:", '"When exporting your connection data, you may notice that some of the email addresses are missing."', "", header]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(people)
    with open(os.path.join(k, "export", "Connections.csv"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n" + out.getvalue())
    with open(os.path.join(k, "data", "reviewed_matches.json"), "w", encoding="utf-8") as f:
        json.dump({"accept": [list(p) for p in accept], "reject": []}, f)
    if matcher is None:
        real = os.path.join(REAL_KIT, "scripts", "wpm_names.py")
        with open(real if os.path.exists(real) else os.devnull, encoding="utf-8") as f:
            matcher = f.read() or STAND_IN_MATCHER
    with open(os.path.join(k, "scripts", "wpm_names.py"), "w", encoding="utf-8") as f:
        f.write(matcher)


def person(first, last, company, title="", when="", url="", email=""):
    return [first, last, url, email, company, title, when]


def names(x):
    return [p["name"] for p in x.get("know") or []]


def test_contacts_land_on_unsent_rows_and_manual_checks_only():
    fixture([row(company="Zentrova", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/z"),
             row(company="Quillfern", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/q"),
             row(company="Marrowind", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/m"),
             row(company="Zentrova", stage="applied", applied_date="2026-09-01", surfaced_date="2026-09-01",
                 url="https://example.com/z-sent")],
            watch={"_scoring_config": {}, "_blind_spot_companies": {"companies": [{"name": "Zentrova", "query": "x"}]}})
    screened_file("2026-09-19", [{"company": "Brightwave Labs", "title": "Ops", "url": "https://example.com/b", "score": 90},
                                 {"company": "Zentrova", "title": "Ops", "url": "https://example.com/z2", "score": 90}])
    kit([person("Pat", "Example", "Zentrova", "Director of Support", "21 Jul 2017",
                url="https://www.linkedin.com/in/pat-example-0", email="pat@example.com"),
         person("Riley", "Sample", "Zentrova", "Recruiter", "03 Mar 2023"),
         person("Casey", "Placeholder", "Brightwave Labs", "Engineer", "10 Jan 2020"),
         person("Jamie", "Fictional", "Quillfern", "Analyst", "05 May 2019"),
         person("", "", "Zentrova", "Hidden", "01 Jan 2020"),
         person("Morgan", "Nocompany", "", "Consultant", "01 Jan 2020")],
        accept=[("Brightwave Labs", "Quillfern")])
    data = build()
    q = {x["url"]: x for x in data["queue"]}
    z = q["https://example.com/z"]
    assert names(z) == ["Riley Sample", "Pat Example"], "newest connection first, a nameless row skipped"
    assert z["know"][1] == {"name": "Pat Example", "title": "Director of Support", "since": "2017-07-21"}, z["know"]
    # A confirmed pair counts in the direction he confirmed it, and the line says which company.
    assert names(q["https://example.com/q"]) == ["Casey Placeholder", "Jamie Fictional"]
    assert [p.get("at") for p in q["https://example.com/q"]["know"]] == ["Brightwave Labs", None]
    s = {x["url"]: x for x in data["screened"]}
    assert names(s["https://example.com/b"]) == ["Casey Placeholder"], "a pair never runs backwards"
    assert names(s["https://example.com/z2"]) == ["Riley Sample", "Pat Example"]
    assert "know" not in q["https://example.com/m"]
    assert all("know" not in x for x in data["quiet"]), "already sent: a referral can't ride on it"
    assert names(data["manual"][0]) == ["Riley Sample", "Pat Example"]
    assert data["contacts"]["note"] == "" and data["contacts"]["rows"] == 4
    html = bd.render(data)
    assert "pat@example.com" not in html and "linkedin.com/in/" not in html, "email and profile link are never read"
    assert "4 roles where you know someone" in bd.summary(data, TODAY)


def test_contacts_missing_or_broken_kit_leaves_the_page_whole():
    fixture([row(company="Zentrova", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/z")])
    data = build()
    assert data["queue"] and "know" not in data["queue"][0]
    assert data["contacts"]["note"] == "the connections export wasn't found"
    assert "no contacts (the connections export wasn't found)" in bd.summary(data, TODAY)
    kit([person("Pat", "Example", "Zentrova")], header="Name,Employer")
    assert build()["contacts"]["note"] == "the connections export has no header row"
    kit([person("Pat", "Example", "Zentrova")], matcher="def exact_keys(:\n")
    data = build()
    assert data["queue"] and "know" not in data["queue"][0]
    assert data["contacts"]["note"] == "the connections export couldn't be read (SyntaxError)"
    kit([person("Pat", "Example", "Zentrova")])
    with open(os.path.join(bd.WARM_PATH_KIT, "data", "reviewed_matches.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert "couldn't be read" in build()["contacts"]["note"]
    real = bd.read_contacts
    bd.read_contacts = lambda: 1 / 0
    try:
        data = build()
    finally:
        bd.read_contacts = real
    assert data["queue"] and data["contacts"]["note"] == "the contact lookup failed (ZeroDivisionError)"


def test_contacts_use_the_kits_exact_rules_and_never_a_look_alike():
    if not os.path.exists(os.path.join(REAL_KIT, "scripts", "wpm_names.py")):
        print("    (skipped: the warm-path kit isn't on this machine, so its matcher wasn't tested)")
        return
    fixture([row(company="ZENTROVA", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/z"),
             row(company="Quorvex", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/q"),
             row(company="Lantern", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/l")])
    kit([person("Pat", "Example", "Zentrova, Inc.", "Lead", "21 Jul 2017"),
         person("Riley", "Sample", "Zentrova Labs", "Lead", "21 Jul 2017"),
         person("Casey", "Placeholder", "Nimbara, formerly Quorvex", "Lead", "21 Jul 2017"),
         person("Jamie", "Fictional", "Lantern", "Lead", "21 Jul 2017")])
    q = {x["url"]: x for x in build()["queue"]}
    assert names(q["https://example.com/z"]) == ["Pat Example"], "legal form and case ignored; an extra word is a look-alike"
    assert "at" not in q["https://example.com/z"]["know"][0]
    assert q["https://example.com/q"]["know"][0]["at"] == "Nimbara, formerly Quorvex", "a declared former name counts"
    assert q["https://example.com/l"]["know"][0].get("check"), "an ordinary-word name is flagged for a look"


def ride_file(companies, as_of="2026-09-18"):
    with open(os.path.join(bd.JOBS_DIR, bd.RIDE_TIMES), "w", encoding="utf-8") as f:
        json.dump({"as_of": as_of, "companies": companies}, f)


def test_rides_land_only_where_the_role_is_in_atlanta_or_unplaced():
    fixture([row(company="Zentrova", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/z"),
             row(company="Marrowind", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/m"),
             row(company="Zentrova", stage="applied", applied_date="2026-09-01", surfaced_date="2026-09-01",
                 url="https://example.com/z-sent")],
            watch={"_scoring_config": {}, "_blind_spot_companies": {"companies": [{"name": "Quillfern", "query": "x"}]}})
    screened_file("2026-09-19", [
        {"company": "ZENTROVA", "title": "Ops", "url": "https://example.com/s-atl", "score": 90, "loc": "ATL"},
        {"company": "Zentrova", "title": "Ops", "url": "https://example.com/s-remote", "score": 90, "loc": "remote"},
        {"company": "Zentrova", "title": "Ops", "url": "https://example.com/s-den", "score": 90, "loc": "hybrid Denver"},
        {"company": "Zentrova", "title": "Ops", "url": "https://example.com/s-nyc", "score": 90, "loc": "New York, NY"},
        {"company": "Brightwave Labs", "title": "Ops", "url": "https://example.com/s-far", "score": 90, "loc": "atlanta"}])
    ride_file({"Zentrova": {"min": 5.4, "office": "Old Mill", "sure": True},
               "Quillfern": {"min": 31, "office": "Upper Town", "sure": False},
               "Brightwave Labs": {"far": "Far Suburb"},
               "Junk A": {"min": "5"}, "Junk B": {"min": 0}, "Junk C": {"min": True}, "Junk D": "x", "": {"min": 3}})
    data = build()
    q = {x["url"]: x for x in data["queue"]}
    assert q["https://example.com/z"]["ride"] == {"office": "Old Mill", "sure": True, "min": 5}, "no location: the office line shows"
    assert "ride" not in q["https://example.com/m"], "a company with no mapped office gets nothing"
    assert all("ride" not in x for x in data["quiet"]), "sent rows aren't touched"
    s = {x["url"]: x for x in data["screened"]}
    assert "ride" in s["https://example.com/s-atl"], "the exact match ignores case"
    for u in ("s-remote", "s-den", "s-nyc"):
        assert "ride" not in s["https://example.com/" + u], u + ": a role placed elsewhere gets no ride"
    assert s["https://example.com/s-far"]["ride"] == {"office": "", "sure": True, "far": "Far Suburb"}
    assert data["manual"][0]["ride"]["sure"] is False and data["manual"][0]["ride"]["min"] == 31
    assert data["rides"] == {"as_of": "2026-09-18", "rows": 4, "note": ""}, data["rides"]
    assert ", 4 with a bike ride" in bd.summary(data, TODAY)
    snaps = run_page(bd.render(data), {})
    if snaps is not None:
        drawn = snaps[0]["screened"]
        assert drawn.count("<b>By bike:</b>") == 2, "the ATL role and the far one; remote, Denver, and NYC get none"
        assert "<b>By bike:</b> 5 min to its Old Mill office" in drawn and "Far Suburb, too far to ride" in drawn


def test_rides_missing_or_broken_file_leaves_the_page_whole():
    fixture([row(company="Zentrova", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/z")])
    data = build()
    assert data["queue"] and "ride" not in data["queue"][0]
    assert data["rides"] == {"note": "the ride-time file wasn't found"}
    assert "no ride times (the ride-time file wasn't found)" in bd.summary(data, TODAY)
    with open(os.path.join(bd.JOBS_DIR, bd.RIDE_TIMES), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert build()["rides"]["note"] == "the ride-time file wasn't found"
    real = bd.read_ride_times
    bd.read_ride_times = lambda: 1 / 0
    try:
        data = build()
    finally:
        bd.read_ride_times = real
    assert data["queue"] and data["rides"]["note"] == "the ride-time lookup failed (ZeroDivisionError)"


def test_no_real_connection_name_is_in_a_tracked_file():
    import subprocess
    path = os.path.join(REAL_KIT, "export", "Connections.csv")
    if not os.path.exists(path):
        print("    (skipped: no connections export on this machine)")
        return
    with open(path, encoding="utf-8-sig", errors="ignore") as f:
        rows = list(csv.reader(f))
    head = next(i for i, r in enumerate(rows) if {"first name", "last name"} <= {c.strip().lower() for c in r})
    ci = {c.strip().lower(): i for i, c in enumerate(rows[head])}
    full = {f"{r[ci['first name']].strip()} {r[ci['last name']].strip()}" for r in rows[head + 1:]
            if len(r) > max(ci["first name"], ci["last name"]) and r[ci["first name"]].strip() and r[ci["last name"]].strip()}
    tracked = subprocess.run(["git", "-C", bd.SCRIPT_DIR, "ls-files", "--full-name", ":/"],
                             capture_output=True, text=True, check=True).stdout.split("\n")
    root = os.path.dirname(bd.SCRIPT_DIR)
    bad = []
    for rel in filter(None, tracked):
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="ignore") as f:
                body = f.read()
        except OSError:
            continue
        if any(n in body for n in full):
            bad.append(rel)
    # The files are named and the people aren't, so a failure here doesn't print one.
    assert not bad, f"a connection's full name is in {len(bad)} tracked file(s): {bad}"


def interviews_file(rounds):
    with open(os.path.join(bd.JOBS_DIR, bd.INTERVIEWS), "w", encoding="utf-8") as f:
        json.dump({"rounds": rounds}, f)


def test_progress_counts_sends_from_the_epoch_and_closed_rows_only_with_evidence():
    fixture([row(company="A", stage="applied", applied_date="2026-09-01", surfaced_date="2026-08-30"),
             row(company="B", stage="rejected", applied_date="2026-09-01", surfaced_date="2026-09-01"),
             row(company="C", stage="surfaced", applied_date="2026-09-02", surfaced_date="2026-09-02"),
             row(company="D", stage="applied", applied_date="", surfaced_date="2026-09-03"),
             row(company="Old", stage="applied", applied_date="2026-07-01", surfaced_date="2026-07-01"),
             row(company="Kept", stage="closed", applied_date="2026-09-04", surfaced_date="2026-09-04", his_verdict="sent_as_is"),
             row(company="Never", stage="closed", applied_date="2026-09-04", surfaced_date="2026-09-04"),
             row(company="ByUrl", stage="closed", applied_date="2026-09-05", surfaced_date="2026-09-05",
                 url="https://example.com/byurl"),
             row(company="ByName", stage="closed", applied_date="2026-09-05", surfaced_date="2026-09-05", title="Ops Lead"),
             row(company="WrongTitle", stage="closed", applied_date="2026-09-05", surfaced_date="2026-09-05", title="Ops Lead")])
    with open(os.path.join(bd.JOBS_DIR, "confirmations_2026-09-06.json"), "w", encoding="utf-8") as f:
        json.dump({"confirmations": [{"url": "https://example.com/byurl/", "company": "ByUrl"},
                                     {"company": "ByName"}, {"company": "WrongTitle", "title": "Engineer"}]}, f)
    with open(os.path.join(bd.JOBS_DIR, "confirmations_junk.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    p = build()["progress"]
    assert "error" not in p, p
    sent = sorted(c for v in p["days"].values() for c in v)
    assert sent == ["A", "B", "ByName", "ByUrl", "D", "Kept"], sent
    assert p["days"]["2026-09-03"] == ["D"] and p["inexact"] == 1  # dated by surfacing, and says so
    assert p["pre_epoch"] == 1 and p["funnel"]["sent"] == 6


def test_progress_rounds_attach_to_the_right_send_and_fill_the_funnel():
    fixture([row(company="Acme", stage="rejected", applied_date="2026-08-01", surfaced_date="2026-08-01",
                 url="https://example.com/acme-old"),
             row(company="Acme", stage="applied", applied_date="2026-09-10", surfaced_date="2026-09-10",
                 url="https://example.com/acme-new"),
             row(company="Bolt", stage="applied", applied_date="2026-08-02", surfaced_date="2026-08-02"),
             row(company="Cove", stage="applied", applied_date="2026-09-15", surfaced_date="2026-09-15"),
             row(company="Dune", stage="interview", applied_date="2026-08-20", surfaced_date="2026-08-20"),
             row(company="Eddy", stage="applied", applied_date="2026-08-21", surfaced_date="2026-08-21")])
    interviews_file([
        # No URL: the company's latest send on or before the round, so the OLD Acme posting.
        {"company": "acme", "date": "2026-08-15", "kind": "screen"},
        {"company": "Acme", "date": "2026-08-25", "kind": "interview"},
        {"company": "Eddy", "date": "2026-08-30", "kind": "assessment"},
        {"company": "Elsewhere", "date": "2026-09-01", "kind": "screen", "round": 1},
        {"company": "Bad", "date": "someday", "kind": "screen"},
        {"company": "Bad", "date": "2026-09-01", "kind": "coffee"}])
    p = build()["progress"]
    assert [(r["company"], r["round"]) for r in p["rounds"]] == [
        ("acme", 1), ("Acme", 2), ("Eddy", None), ("Elsewhere", 1)], p["rounds"]
    assert "2 unreadable entries" in p["rounds_note"]
    f = p["funnel"]
    # Acme-old: two rounds, then rejected, so it counts as interviewed and reached a later round.
    # Dune: the tracker says interview with no logged round. Bolt: quiet 48 days. Cove: 4 days.
    assert (f["sent"], f["screen"], f["later"], f["interviewed"]) == (6, 2, 1, 2), f
    assert (f["ghosted"], f["waiting"], f["assessment"], f["rejected"]) == (1, 2, 1, 0), f
    wk = {w["week"]: w for w in p["weeks"]}
    assert wk["2026-07-27"]["screen"] == 1 and wk["2026-09-07"]["waiting"] == 1


def test_progress_without_a_log_and_a_failure_that_spares_the_page():
    fixture([row(company="A", stage="applied", applied_date="2026-09-01", surfaced_date="2026-09-01")])
    p = build()["progress"]
    assert p["rounds"] == [] and "No interview log" in p["rounds_note"]
    with open(os.path.join(bd.JOBS_DIR, bd.INTERVIEWS), "w", encoding="utf-8") as f:
        f.write("[1, 2")
    assert "could not be read" in build()["progress"]["rounds_note"]
    real = bd.read_progress
    bd.read_progress = lambda today: 1 / 0
    try:
        d = build()
    finally:
        bd.read_progress = real
    assert d["progress"]["error"].startswith("ZeroDivisionError") and d["quiet"], "the rest of the page still builds"


def test_page_script_parses_as_javascript():
    # The other tests never execute the page. On 2026-10-12 a one-character slip in the
    # embedded script left every list blank and all of them still passed.
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        print("    (skipped: node is not installed, so the page script was not syntax-checked)")
        return
    d = fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-18", url="https://example.com/a")])
    html = bd.render(build())
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 1, "expected exactly one executable script block"
    path = os.path.join(d, "page_script.js")
    with open(path, "w", encoding="utf-8") as f:
        f.write(scripts[0])
    r = subprocess.run([node, "--check", path], capture_output=True, text=True)
    assert r.returncode == 0, "the page's script does not parse:\n" + r.stderr[:600]


# The letter view (2026-11-12). The letter below is made up, like every company in this file.
STEM = bd.PDF_PREFIX + "Acme_OpsLead"
LETTER_HEAD = "November 9, 2026\n\nHiring Team\nAcme"
LETTER_TAIL = "Best,\nJane Doe"
WHY = ("I'm applying for the Operations Lead role at Acme because the job is the warehouse floor and "
       "the people on it, and that's where I do my best work.")
TIE = "I'd bring that same patience to Acme's floor."
PROMISE = "During my first month I'd spend each morning with the floor leads, learning the scanner flow from them."
LETTER = [
    "A customer of ours once waited nine days for a replacement part, and nobody had told her why. "
    "I called her, found the order stuck in a queue that no one owned, and stayed on it until the part shipped.",
    "That kind of follow-through is why the work suits me. " + WHY + " I'd like the job.",
    "At my last job I rebuilt the intake form, cut the handoffs from five to two, and wrote the guide "
    "the team still uses. The numbers moved, and the questions stopped coming. " + TIE,
    "I've never run a warehouse system. " + PROMISE + " Until that day the vendor's public "
    "manual is my reading, one chapter a night.",
]


def letter_files(d, stem=STEM, paras=LETTER, md_paras=None, json_file=True):
    with open(os.path.join(d, "tailored", stem + "_cover.md"), "w", encoding="utf-8") as f:
        f.write("\n\n".join([LETTER_HEAD] + list(md_paras or paras) + [LETTER_TAIL]) + "\n")
    if json_file:
        with open(os.path.join(d, "tailored", stem + "_cover_data.json"), "w", encoding="utf-8") as f:
            json.dump({"date": "November 9, 2026", "recipient": "Hiring Team<br/>Acme", "paragraphs": list(paras)}, f)


def letter_row(company="Acme", stem=STEM, url="https://example.com/acme", **kw):
    kw.setdefault("notes", f"Full tier. tailored/apply_now/{stem}.pdf + _cover.pdf")
    return row(company=company, stage="surfaced", surfaced_date="2026-09-19", url=url, **kw)


def test_sentence_finder_finds_the_three_and_nothing_it_is_not_sure_of():
    assert bd.find_letter_sentences(LETTER) == {"why": WHY, "tie": TIE, "promise": PROMISE}

    def found(paras, key):
        return bd.find_letter_sentences(paras).get(key)

    def with_p(i, text):
        paras = list(LETTER)
        paras[i] = text
        return paras
    # Why: said outright, once, early.
    assert found(with_p(1, "A floor like that is why I want the Operations Lead role at Acme. I'd like the job."), "why") \
        == "A floor like that is why I want the Operations Lead role at Acme."
    assert found(with_p(1, "What drew me to the Operations Lead role was the floor itself."), "why")
    assert found(with_p(1, "I like the work. I'd like the job."), "why") is None, "no fallback sentence"
    assert found(with_p(1, "Applying the same checklist to every vendor is how I work. I'd like the job."), "why") is None
    assert found(with_p(1, LETTER[1] + " I'm applying now because the timing is right."), "why") is None, "two candidates: not sure"
    assert found([LETTER[0], "I like the work.", LETTER[2], LETTER[1], LETTER[3]], "why") is None, "too late in the letter"
    assert found(with_p(1, "Running that floor as Acme's Operations Lead is the job I'd pick."), "why") is None
    # Tie-back: the last sentence of the paragraph before the last, when there is one to speak of.
    assert found(LETTER[:2], "tie") is None, "two paragraphs have no paragraph to tie back from"
    assert found([LETTER[0], "It suits me. " + WHY, LETTER[3]], "tie") is None, "it would be the why sentence again"
    assert found(with_p(2, "The numbers moved, and the questions stopped coming, which is the patience I'd bring"), "tie") is None
    assert found(with_p(2, 'My manager said it best. "Nobody asks anymore."'), "tie") == '"Nobody asks anymore."'
    # Promise: one sentence in the last paragraph with a time and a commitment.
    for text in ("By November 30, I'll have the scanner flow written up in my public notes.",
                 "I'll have walked a shift at a friend's warehouse before we talk, and I'll bring my notes.",
                 "Its manual is public, and I'm reading the receiving chapter this week.",
                 "Every floor lead would have my written notes on their station by the end of my first month.",
                 "Before I change a single scanner setting, I'd count a full pallet by hand with each lead.",
                 "At the first inventory count after I start, I'll shadow whoever runs it."):
        assert found(with_p(3, "I've never run a warehouse system. " + text), "promise") == text, text
    for text in ("I'd set up my first week differently depending on which it is.",
                 "Glad to walk through how I'd spend the first 30 days.",
                 "Whichever it is shapes my first quarter, and I'd rather know before I start.",
                 "When that system arrived I'd never administered one, and I ran it alone for the first two months.",
                 "The plan only holds if I'm standing on the floor when the leads meet every Monday.",
                 "May I ask how the floor is staffed? I'd like to hear it.",
                 "I'd be glad to learn it. I'm keen on the work from day one.",
                 "I'd love to hear about the floor before we talk terms."):
        assert found(with_p(3, "I've never run a warehouse system. " + text), "promise") is None, text
    two = with_p(3, PROMISE + " By November 30, I'll have the scanner flow written up.")
    assert found(two, "promise") is None, "two promises: it doesn't pick"
    moved = [LETTER[0], LETTER[1], LETTER[3], LETTER[2]]
    assert found(moved, "promise") is None, "a promise that isn't in the last paragraph isn't marked"
    assert bd.find_letter_sentences([]) == {} and bd.find_letter_sentences(["One line, no stop"]) == {}


def test_sentence_spans_keep_abbreviations_and_numbers_whole():
    def cut(text):
        return [text[a:b] for a, b in bd.sentence_spans(text)]
    assert cut("I ran the queue. Then I rebuilt it! Did it hold? It did.") == \
        ["I ran the queue.", "Then I rebuilt it!", "Did it hold?", "It did."]
    assert cut("I reported to the Sr. Manager of the U.S. team. It went well.") == \
        ["I reported to the Sr. Manager of the U.S. team.", "It went well."]
    assert cut("Volume rose 3.5 times, e.g. on Mondays. Tier 1. Then Tier 2.") == \
        ["Volume rose 3.5 times, e.g. on Mondays.", "Tier 1.", "Then Tier 2."]
    assert cut('She said "it works." Then she left') == ['She said "it works."', "Then she left"]
    assert cut("") == []


def test_letter_rides_only_on_unsent_rows_that_have_one():
    other = bd.PDF_PREFIX + "Bolt_SupportMgr"
    d = fixture([letter_row(),
                 letter_row("Light Tier", bd.PDF_PREFIX + "Light_TAM", "https://example.com/light"),
                 letter_row("Sent Verdict", other, "https://example.com/sv", his_verdict="sent_as_is"),
                 letter_row("Skipped", other, "https://example.com/sk", his_verdict="skip_fit"),
                 row(company="Applied", stage="applied", applied_date="2026-09-10", surfaced_date="2026-09-09",
                     url="https://example.com/ap", notes=f"tailored/apply_now/{other}.pdf + _cover.pdf"),
                 letter_row("Files Disagree", bd.PDF_PREFIX + "Drift_Role", "https://example.com/drift"),
                 letter_row("Md Only", bd.PDF_PREFIX + "MdOnly_Role", "https://example.com/mdonly"),
                 letter_row("Slug Matched", "", "https://example.com/slug", notes="Full tier, no file named.")],
                pdfs=[f"apply_now/{bd.PDF_PREFIX}SlugMatched_Role.pdf", f"apply_now/{bd.PDF_PREFIX}SlugMatched_Role_cover.pdf"])
    letter_files(d)
    letter_files(d, other)
    drifted = [LETTER[0], LETTER[1].replace("I'd like the job.", "I'd like this job.")] + LETTER[2:]
    letter_files(d, bd.PDF_PREFIX + "Drift_Role", md_paras=drifted)
    letter_files(d, bd.PDF_PREFIX + "MdOnly_Role", json_file=False)
    letter_files(d, bd.PDF_PREFIX + "SlugMatched_Role")
    data = build()
    q = {i["company"]: i for i in data["queue"]}
    L = q["Acme"]["letter"]
    assert set(L) == {"head", "tail", "paras", "sha", "marks"}, "the words and nothing about the files"
    assert (L["head"], L["tail"], L["paras"]) == (LETTER_HEAD, LETTER_TAIL, LETTER)
    assert L["sha"] == bd.letter_sha(LETTER) and L["marks"] == {"why": WHY, "tie": TIE, "promise": PROMISE}
    assert "letter" not in q["Light Tier"] and "letter_note" not in q["Light Tier"], "no letter is not a fault"
    assert "letter" not in q["Sent Verdict"], "his word that it went out closes the letter"
    assert "Skipped" not in q and all("letter" not in z for z in data["quiet"])
    assert "letter" not in q["Files Disagree"] and "don't hold the same paragraphs" in q["Files Disagree"]["letter_note"]
    assert "letter" not in q["Md Only"] and "no _cover_data.json" in q["Md Only"]["letter_note"]
    slug = q["Slug Matched"]["letter"]
    assert slug["paras"] == LETTER and "don't name its package" in slug["no_edit"], "shown, but an edit couldn't be applied"
    assert data["letter_limits"] == bd.LETTER_LIMITS
    html = bd.render(data)
    assert "raw_md" not in html and "raw_json" not in html


def test_letter_reader_takes_the_archives_shapes_and_survives_junk():
    d = fixture([letter_row()])
    # Bold and an entity differ between the two files and read as the same words; a title line
    # and a salutation above the body are kept as the head.
    with open(os.path.join(d, "tailored", STEM + "_cover.md"), "w", encoding="utf-8") as f:
        f.write("# Cover letter\r\n\r\nNovember 9, 2026\r\n\r\nHiring Team\r\nAcme\r\n\r\nDear team,\r\n\r\n"
                + "\r\n\r\n".join([LETTER[0].replace("nine days", "**nine days**"), LETTER[1] + " R&D too.",
                                   LETTER[2], LETTER[3]]) + "\r\n\r\nBest,\r\n\r\nJane Doe\r\n")
    with open(os.path.join(d, "tailored", STEM + "_cover_data.json"), "w", encoding="utf-8") as f:
        json.dump({"date": "x", "recipient": "y", "closing": "Best,", "paragraphs": [
            LETTER[0].replace("nine days", "<b>nine days</b>"), LETTER[1] + " R&amp;D too.", LETTER[2], LETTER[3]]}, f)
    letter, why = bd.read_letter(bd.TAILORED, STEM)
    assert letter, why
    assert letter["paras"] == [LETTER[0], LETTER[1] + " R&D too.", LETTER[2], LETTER[3]]
    assert letter["head"] == "# Cover letter\n\nNovember 9, 2026\n\nHiring Team\nAcme\n\nDear team,"
    assert letter["tail"] == "Best,\n\nJane Doe"
    assert "**nine days**" in letter["raw_md"][0] and "<b>nine days</b>" in letter["raw_json"][0]
    assert bd.letter_sha(letter["paras"]) == letter["sha"] and len(letter["sha"]) == 16
    # A paragraph in the .md that the JSON lacks is prose the PDF wouldn't carry.
    letter_files(d, md_paras=LETTER + [LETTER[0]])
    assert bd.read_letter(bd.TAILORED, STEM) == (None, "its .md has a paragraph the JSON the PDF renders from lacks")
    for junk in ("{not json", "[1, 2]", '{"paragraphs": "one string"}', '{"paragraphs": []}', '{"paragraphs": ["a", 7]}'):
        with open(os.path.join(d, "tailored", STEM + "_cover_data.json"), "w", encoding="utf-8") as f:
            f.write(junk)
        letter, why = bd.read_letter(bd.TAILORED, STEM)
        assert letter is None and why, junk
        q = build()["queue"][0]
        assert "letter" not in q and q["letter_note"], "the row still builds, and says why"
    assert bd.read_letter(bd.TAILORED, bd.PDF_PREFIX + "Nobody_Home") == (None, "")
    assert bd.package_stem(f"tailored/apply_now/{STEM}.pdf + _cover.pdf") == STEM
    assert bd.package_stem(f"{STEM}_cover.pdf and {STEM}_ATS.pdf") == STEM
    assert bd.package_stem(f"{STEM}.pdf, sibling of {STEM}2.pdf") == "" and bd.package_stem("") == ""
    assert bd.edit_paragraphs(" One  line\nwrapped.\r\n\r\n\n  Two.\n \n") == ["One line wrapped.", "Two."]


def results_file(rows):
    with open(os.path.join(bd.JOBS_DIR, bd.LETTER_RESULTS), "w", encoding="utf-8") as f:
        json.dump({"rows": rows}, f)


def test_letter_states_come_from_the_results_file_and_only_while_they_hold():
    d = fixture([letter_row()])
    letter_files(d)
    key, sha = "https://example.com/acme", bd.letter_sha(LETTER)
    assert "edited" not in build()["queue"][0]["letter"]
    results_file({key: {"applied": {"saved_at": "2026-09-18T23:10:00.000Z", "at": "2026-09-19", "new_sha": sha},
                        "last": {"status": "applied"}}})
    L = build()["queue"][0]["letter"]
    assert L["edited"] == "2026-09-18T23:10:00.000Z" and "refused" not in L
    results_file({key: {"applied": {"at": "2026-09-19", "new_sha": sha}}})
    assert build()["queue"][0]["letter"]["edited"] == "2026-09-19", "no save time recorded: the day it was applied"
    results_file({key: {"applied": {"saved_at": "x", "new_sha": "an older letter's hash"},
                        "last": {"status": "refused", "reason": "The tracker row is applied.", "saved_at": "s", "base_sha": "b"}}})
    L = build()["queue"][0]["letter"]
    assert "edited" not in L, "the letter was rewritten since; it is no longer his version"
    assert L["refused"] == {"reason": "The tracker row is applied.", "saved_at": "s", "base_sha": "b"}
    results_file({key: {"last": {"status": "failed", "reason": "The PDF couldn't be rendered.", "saved_at": 5}}})
    assert build()["queue"][0]["letter"]["refused"]["saved_at"] == "", "a failed render shows the same way; junk is dropped"
    for junk in ("{not json", '{"rows": [1]}', '{"rows": {"%s": "text"}}' % key):
        with open(os.path.join(bd.JOBS_DIR, bd.LETTER_RESULTS), "w", encoding="utf-8") as f:
            f.write(junk)
        L = build()["queue"][0]["letter"]
        assert "edited" not in L and "refused" not in L, junk


def run_page(html, storage, actions=()):
    """Run the page's script in node against a stub DOM and return a snapshot after load and
    after each click: the two queue lists' markup and the page's storage. None without node."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        return None
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))
    data["progress"] = {"error": "not drawn in this harness"}      # the charts need a real DOM
    script = re.findall(r"<script>(.*?)</script>", html, re.S)[0]
    harness = r"""
const fs=require('fs');const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const store=input.storage,els={},handlers={};
function stub(id){return els[id]||(els[id]={id:id,innerHTML:'',textContent:'',style:{},children:[],title:'',
  querySelectorAll:function(){return []},querySelector:function(){return null},scrollIntoView:function(){},
  getAttribute:function(){return null},setAttribute:function(){},removeAttribute:function(){},
  appendChild:function(c){return c},focus:function(){}})}
const doc={getElementById:function(id){return id==='data'?{textContent:input.data}:stub(id)},
  addEventListener:function(t,f){(handlers[t]=handlers[t]||[]).push(f)},
  createElement:function(){return stub('_'+Object.keys(els).length)},
  createElementNS:function(){return stub('_'+Object.keys(els).length)},
  createTextNode:function(){return {}},body:{appendChild:function(){},removeChild:function(){}}};
const ls={getItem:function(k){return k in store?store[k]:null},setItem:function(k,v){store[k]=String(v)},
  removeItem:function(k){delete store[k]}};
new Function('document','localStorage','window','navigator',input.script)(doc,ls,{addEventListener:function(){}},{});
function target(a){return {getAttribute:function(n){return n in a.attrs?a.attrs[n]:null},closest:function(sel){
  if(sel==='.lt')return {querySelector:function(s){return s==='textarea'&&a.value!=null?{value:a.value}:null}};
  if(sel==='.list')return {querySelectorAll:function(){return []}};return null}}}
function snap(){return {today:els.today.innerHTML,queue:els.queue.innerHTML,marknote:els.marknote.textContent,
  strips:els.strips.innerHTML,screened:els.screened.innerHTML,snote:els['screened-note'].textContent,
  store:JSON.parse(JSON.stringify(store))}}
const snaps=[snap()];
input.actions.forEach(function(a){handlers.click.forEach(function(f){f({target:target(a)})});snaps.push(snap())});
process.stdout.write(JSON.stringify(snaps));
"""
    d = tempfile.mkdtemp(prefix="dash_page_")
    with open(os.path.join(d, "harness.js"), "w", encoding="utf-8") as f:
        f.write(harness)
    with open(os.path.join(d, "input.json"), "w", encoding="utf-8") as f:
        json.dump({"data": json.dumps(data), "script": script, "storage": dict(storage), "actions": list(actions)}, f)
    r = subprocess.run([node, os.path.join(d, "harness.js"), os.path.join(d, "input.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, "the page's script threw:\n" + r.stderr[-900:]
    return json.loads(r.stdout)


EKEY, IKEY = "jobdash.letters.v1", "jobdash.inbox.v1"
EDITED = [LETTER[0], LETTER[1], LETTER[2].replace(TIE, "I'd bring that same patience to the floor at Acme."), LETTER[3]]


def saved_edit(paras, sha, saved="2026-09-19T12:00:00.000Z"):
    return {"text": "\n\n".join(paras), "base_sha": sha, "saved_at": saved}


def test_page_draws_the_letter_and_its_three_states():
    d = fixture([letter_row(), letter_row("Bolt", bd.PDF_PREFIX + "Bolt_SupportMgr", "https://example.com/bolt"),
                 letter_row("Cove", bd.PDF_PREFIX + "Cove_TAM", "https://example.com/cove"),
                 letter_row("Dune", bd.PDF_PREFIX + "Dune_Lead", "https://example.com/dune"),
                 letter_row("Eddy", bd.PDF_PREFIX + "Eddy_Lead", "https://example.com/eddy")])
    for stem in (STEM, bd.PDF_PREFIX + "Bolt_SupportMgr", bd.PDF_PREFIX + "Cove_TAM", bd.PDF_PREFIX + "Dune_Lead",
                 bd.PDF_PREFIX + "Eddy_Lead"):
        letter_files(d, stem)
    sha = bd.letter_sha(LETTER)
    results_file({"https://example.com/bolt": {"applied": {"saved_at": "2026-09-18T23:10:00.000Z", "new_sha": sha}},
                  "https://example.com/cove": {"last": {"status": "refused", "saved_at": "2026-09-19T12:00:00.000Z", "base_sha": sha,
                                                        "reason": "The tracker row is applied, so this letter may have gone out."}}})
    html = bd.render(build())
    snaps = run_page(html, {EKEY: json.dumps({"https://example.com/acme": saved_edit(EDITED, sha),
                                              "https://example.com/cove": saved_edit(EDITED, sha),
                                              "https://example.com/dune": saved_edit(LETTER, sha),
                                              "https://example.com/eddy": saved_edit(EDITED, "an older letter's hash"),
                                              "https://example.com/left-before": saved_edit(EDITED, sha, "2026-09-18T12:00:00.000Z"),
                                              "https://example.com/left-after": saved_edit(EDITED, sha, "2026-09-20T12:00:00.000Z")}),
                             IKEY: json.dumps({"https://example.com/dune": {"a": "sent", "d": "2026-09-19", "ts": 1,
                                                                            "u": "https://example.com/dune"}})})
    if snaps is None:
        print("    (skipped: node is not installed, so the page's letter markup was not run)")
        return
    rows = {m.group(1): m.group(0) for m in re.finditer(r'<div class="row wrap[^"]*">.*?<span class="co">(\w+)</span>.*?</details></div></div>',
                                                         snaps[0]["today"], re.S)}
    assert set(rows) == {"Acme", "Bolt", "Cove", "Dune", "Eddy"}, set(rows)
    # Saved, not applied yet: his text shows, and the row says what happens next.
    a = rows["Acme"]
    assert '<span class="tag warn">edit saved</span> Your edit is saved. It\'s applied at the next run, or tell Claude: apply my letter edits.' in a
    assert "<summary>Letter, with your edit</summary>" in a and "the floor at Acme." in a and TIE.replace("'", "&#39;") not in a
    assert '<mark class="lm lm-w" title="why this job">' + WHY.replace("'", "&#39;") + "</mark>" in a, "an untouched sentence keeps its mark"
    assert 'class="lm lm-t"' not in a and 'class="lm lm-p"' in a, "the sentence he rewrote loses its mark"
    assert "the tie-back</span>" not in a and '<i class="sw lm-p"></i>the promise' in a, "and the legend lists only what is marked"
    assert "<b>Why this job, from the letter:</b> " + WHY.replace("'", "&#39;") in a
    assert 'data-lt="copy"' in a and 'data-lt="edit"' in a and 'data-lt="discard"' in a
    assert '<div class="lhd">November 9, 2026\n\nHiring Team\nAcme</div>' in a and '<div class="lhd">Best,\nJane Doe</div>' in a
    # Applied on an earlier run: the files hold his version.
    b = rows["Bolt"]
    assert re.search(r'<span class="tag good">Edited by you, [A-Z][a-z]{2} \d{1,2}</span>', b), b[:400]
    assert "<summary>Letter</summary>" in b and 'data-lt="discard"' not in b and "edit saved" not in b
    assert b.count("<mark ") == 3 and '<i class="sw lm-p"></i>the promise' in b
    # Refused: the reason, and that nothing was lost.
    c = rows["Cove"]
    assert ('<span class="tag bad">edit not applied</span> The tracker row is applied, so this letter may have gone out. '
            "Your text is still saved on this page.") in c
    # The letter was rewritten under a saved edit: the page says so before any run does.
    assert ('<span class="tag bad">edit not applied</span> The letter was rewritten after you saved this edit, '
            "so it won't be applied.") in rows["Eddy"]
    # Marked Sent on the page: readable and copyable, closed to edits.
    u = rows["Dune"]
    assert 'data-lt="copy"' in u and 'data-lt="edit"' not in u and "Marked Sent, so the letter is closed to edits." in u
    # What the page clears by itself on load, and what it keeps.
    left = json.loads(snaps[0]["store"][EKEY])
    assert "https://example.com/dune" not in left, "an edit equal to the letter now embedded was applied (or changed nothing)"
    assert "https://example.com/left-before" not in left, "its row left the queue and the page is newer"
    assert set(left) == {"https://example.com/acme", "https://example.com/cove", "https://example.com/eddy",
                         "https://example.com/left-after"}
    assert "3 letter edits saved. The next weekday run applies them." in snaps[0]["marknote"]


def test_page_edit_box_saves_checks_and_discards():
    d = fixture([letter_row()])
    letter_files(d)
    key, sha = "https://example.com/acme", bd.letter_sha(LETTER)

    def click(act, value=None):
        return {"attrs": {"data-lt": act, "data-k": key}, "value": value}
    wrapped = "\n\n".join(EDITED).replace("the floor at Acme.", "the floor\n   at   Acme.") + "\n\n\n"
    snaps = run_page(bd.render(build()), {}, [
        click("edit"), click("save", "Too short.\n\nStill too short."), click("save", "\n\n".join(LETTER) + "\n\n* * *"),
        click("save", wrapped), click("edit"), click("cancel"), click("edit"), click("save", "\n\n".join(LETTER)),
        click("edit"), click("save", wrapped), click("discard")])
    if snaps is None:
        print("    (skipped: node is not installed, so the page's edit box was not run)")
        return
    load, opened, short, empty, saved, reopened, cancelled, _, back, _, again, gone = snaps
    assert EKEY not in load["store"] and "<textarea" not in load["today"]
    assert '<textarea class="lta" data-ledit="%s"' % key in opened["today"] and "Save edit" in opened["today"]
    assert LETTER[2].replace("'", "&#39;") in opened["today"], "the box opens on the letter as it stands"
    assert "Not saved: that&#39;s 5 words in 2 paragraphs." in short["today"] and EKEY not in short["store"]
    assert "<textarea" in short["today"], "a refused save keeps the box open"
    assert "Not saved: one paragraph has no words in it." in empty["today"] and EKEY not in empty["store"]
    got = json.loads(saved["store"][EKEY])[key]
    assert set(got) == {"text", "base_sha", "saved_at"} and got["base_sha"] == sha, "the shape letter_edits.py reads"
    assert got["text"] == "\n\n".join(EDITED), "saved as paragraphs, his line breaks inside one collapsed"
    assert bd.edit_paragraphs(got["text"]) == EDITED and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", got["saved_at"])
    assert "<textarea" not in saved["today"] and "Your edit is saved." in saved["today"]
    assert "the floor at Acme." in reopened["today"].split("<textarea")[1], "reopening starts from his saved text"
    assert "<textarea" not in cancelled["today"] and json.loads(cancelled["store"][EKEY])[key] == got
    assert json.loads(back["store"][EKEY]) == {}, "typing his way back to the letter as it stands clears the edit"
    assert key in json.loads(again["store"][EKEY]) and json.loads(gone["store"][EKEY]) == {}
    assert "Your edit is saved." not in gone["today"] and "<summary>Letter</summary>" in gone["today"]


def test_page_and_generator_split_paragraphs_the_same_way():
    import shutil
    import subprocess
    node = shutil.which("node")
    src = re.search(r"^function lparas\(t\)\{.*\}$", bd.PAGE, re.M)
    assert src, "lparas() moved; edit_paragraphs() in the generator has to keep matching it"
    if not node:
        print("    (skipped: node is not installed, so lparas() was not run against edit_paragraphs())")
        return
    cases = ["One.\n\nTwo.", " One  line\nwrapped.\r\n\r\n\n  Two.\n \n", "\n\n\n", "", "A\tb\u00a0c.\n \t \nD.",
             "One.\rTwo.\r\rThree.", "Only one paragraph", "x\n\n\n\n\ny\n\nz"]
    d = tempfile.mkdtemp(prefix="dash_page_")
    with open(os.path.join(d, "lparas.js"), "w", encoding="utf-8") as f:
        f.write("const lparas=(" + src.group(0) + ");\n"
                "process.stdout.write(JSON.stringify(JSON.parse(process.argv[2]).map(lparas)));\n")
    r = subprocess.run([node, os.path.join(d, "lparas.js"), json.dumps(cases)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:400]
    assert json.loads(r.stdout) == [bd.edit_paragraphs(c) for c in cases]


# --- Tailor it on "Cleared, not tailored" (D63, 2026-11-26) --------------------------------
CKEY = "jobdash.cleared.v1"


def requests_file(reqs):
    with open(os.path.join(bd.JOBS_DIR, bd.CLEARED_REQUESTS), "w", encoding="utf-8") as f:
        f.write(reqs if isinstance(reqs, str) else json.dumps({"requests": reqs}))


def test_cleared_key_contract_with_shelf_inbox_and_cleared_requests():
    import cleared_requests
    import shelf_inbox
    fixture([])
    screened_file("2026-09-19", [{"company": "Acme", "title": "Ops Lead", "url": "https://example.com/a", "score": 91}])
    html = bd.render(build())
    assert "CKEY='%s'" % shelf_inbox.CLEARED_KEY in html and shelf_inbox.CLEARED_KEY == CKEY
    assert bd.CLEARED_REQUESTS == os.path.basename(cleared_requests.PATH)
    assert bd.CLEARED_PER_RUN == cleared_requests.CLEARED_MAX, "the page's queue estimate uses the run's cap"
    for u in ("https://Example.com/A/", " https://example.com/a", "https://example.com/a?x=1"):
        assert bd.norm_url(u) == shelf_inbox.norm_url(u) == cleared_requests.norm_url(u), u
    assert "c:s.company,t:s.title,s:s.score,g:s.gap" in html, "cleared_requests.record reads a, d, u, c, t, s, g"


def test_cleared_rows_carry_a_key_and_their_recorded_request():
    fixture([])
    screened_file("2026-09-19", [
        {"company": "Acme", "title": "Ops Lead", "url": "https://example.com/Acme/1/", "score": 91},
        {"company": "Bolt", "title": "Support Mgr", "url": "https://example.com/b", "score": 84},
        {"company": "Cove", "title": "TAM", "url": "https://example.com/c", "score": 112}])
    requests_file({"https://example.com/acme/1": {"action": "tailor", "marked": "2026-09-18", "recorded": "2026-09-19"},
                   "https://example.com/c": {"action": "tailor", "marked": "2026-09-16", "recorded": "2026-09-17",
                                             "read": "2026-09-17", "read_status": "closed"},
                   "https://example.com/old": {"action": "tailor", "recorded": "2026-07-01", "read": "2026-07-01"},
                   "https://example.com/gone": {"action": "tailor", "recorded": "2026-09-18"}})
    data = build()
    rows = {s["company"]: s for s in data["screened"]}
    assert rows["Acme"]["key"] == "https://example.com/acme/1"
    assert rows["Acme"]["req"] == {"marked": "2026-09-18", "read": "", "status": ""}
    assert rows["Cove"]["req"] == {"marked": "2026-09-16", "read": "2026-09-17", "status": "closed"}
    assert "req" not in rows["Bolt"]
    assert data["cleared_answered"] == ["https://example.com/acme/1", "https://example.com/c", "https://example.com/gone"], \
        "a request recorded long ago can't have a mark left on the page"
    assert data["cleared_queue"] == ["https://example.com/gone", "https://example.com/acme/1"], \
        "recorded and not read, whether or not its row is still listed, in the order the run takes them"
    assert data["cleared_per_run"] == 5
    for junk in ("not json", '{"requests": []}', '[]'):
        requests_file(junk)
        data = build()
        assert all("req" not in s for s in data["screened"]) and data["cleared_answered"] == [], junk
        assert data["cleared_queue"] == [], junk


def test_page_tailor_it_on_cleared_rows_records_survives_a_reload_and_undoes():
    from datetime import timedelta
    fixture([])
    roles = [{"company": c, "title": "Ops Lead", "url": f"https://example.com/{c.lower()}", "score": s, "gap": "a gap"}
             for c, s in (("Acme", 99), ("Bolt", 97), ("Cove", 95), ("Dune", 93), ("Eddy", 91))]
    roles += [{"company": "Fern", "title": "Ops Lead", "url": "mailto:jobs@example.com", "score": 89},
              {"company": "Gale", "title": "Ops Lead", "url": "https://example.com/gale", "score": 88},
              {"company": "Gale2", "title": "Ops Lead", "url": "https://example.com/Gale/", "score": 87}]
    screened_file("2026-09-19", roles)
    requests_file({"https://example.com/cove": {"action": "tailor", "marked": "2026-09-18", "recorded": "2026-09-19"},
                   "https://example.com/dune": {"action": "tailor", "marked": "2026-09-17", "recorded": "2026-09-18",
                                                "read": "2026-09-18", "read_status": "closed"},
                   "https://example.com/eddy": {"action": "tailor", "marked": "2026-09-17", "recorded": "2026-09-18",
                                                "read": "2026-09-18", "read_status": "live"}})
    html = bd.render(build())
    real_today = date.today()
    recent, stale = real_today.isoformat(), (real_today - timedelta(days=30)).isoformat()
    store = {CKEY: json.dumps({
        "https://example.com/bolt": {"a": "tailor", "d": recent, "ts": 1, "u": "https://example.com/bolt"},
        "https://example.com/cove": {"a": "tailor", "d": recent, "ts": 1},          # recorded by a run: dropped
        "https://example.com/aged-out": {"a": "tailor", "d": recent, "ts": 1},      # row left the list: kept
        "https://example.com/aged-out2": {"a": "tailor", "d": recent, "ts": 1},
        "https://example.com/aged-out3": {"a": "tailor", "d": recent, "ts": 1},
        "https://example.com/stale": {"a": "tailor", "d": stale, "ts": 1}})}        # past the backstop: dropped
    click_a = {"attrs": {"data-cact": "tailor", "data-k": "https://example.com/acme"}}
    snaps = run_page(html, store, [click_a])
    if snaps is None:
        print("    (skipped: node is not installed, so the cleared rows' buttons were not run)")
        return

    def rows(h):
        return {m.group(1): m.group(0) for m in re.finditer(r'<div class="row[^"]*">.*?<span class="co">(\w+)</span>.*?</small></div></div>', h, re.S)}

    first = rows(snaps[0]["screened"])
    assert set(first) == {"Acme", "Bolt", "Cove", "Dune", "Eddy", "Fern", "Gale", "Gale2"}, set(first)
    assert 'data-cact="tailor" data-k="https://example.com/acme">Tailor it</button>' in first["Acme"]
    assert "asked " in first["Bolt"] and "the next weekday run writes it" in first["Bolt"] and 'data-cact="undo"' in first["Bolt"]
    assert "the next weekday run writes it" in first["Cove"] and "data-cact" not in first["Cove"], "recorded: no undo"
    assert "posting closed when the run read it" in first["Dune"] and "data-cact" not in first["Dune"]
    assert "and not tailored; that run's alerts say why" in first["Eddy"]
    assert "data-cact" not in first["Fern"], "no posting URL, nothing the run could read"
    assert "data-cact" not in first["Gale"] and "data-cact" not in first["Gale2"], "two rows, one key: no click"
    assert first["Bolt"].startswith('<div class="row dim">') and first["Acme"].startswith('<div class="row">')
    kept = json.loads(snaps[0]["store"][CKEY])
    assert set(kept) == {"https://example.com/bolt", "https://example.com/aged-out", "https://example.com/aged-out2",
                         "https://example.com/aged-out3"}, kept
    assert snaps[0]["snote"] == ("4 asked here; the next weekday run records them. 1 recorded earlier and still "
                                 "in line. Runs write 5 a run, oldest click first."), snaps[0]["snote"]
    # The click: stored in the shape cleared_requests.record() reads, and drawn as asked. It is the
    # sixth in line (one recorded, four clicked earlier), so it says it's a run further out.
    after = json.loads(snaps[1]["store"][CKEY])["https://example.com/acme"]
    assert after["a"] == "tailor" and after["d"] == recent and after["u"] == "https://example.com/acme"
    assert after["c"] == "Acme" and after["t"] == "Ops Lead" and after["s"] == 99 and after["g"] == "a gap"
    a = rows(snaps[1]["screened"])["Acme"]
    assert "in line, about 2 weekday runs out" in a and ">Tailor it</button>" not in a, a
    assert "the next weekday run writes it" in rows(snaps[1]["screened"])["Bolt"], "earlier clicks keep their place"
    assert snaps[1]["snote"].endswith("so the last of these is about 2 weekday runs out."), snaps[1]["snote"]
    # A reload (a fresh page over the same storage) keeps it; undo takes it back off.
    undo_a = {"attrs": {"data-cact": "undo", "data-k": "https://example.com/acme"}}
    snaps = run_page(html, snaps[1]["store"], [undo_a])
    assert "in line, about 2 weekday runs out" in rows(snaps[0]["screened"])["Acme"], "the click survives a reload"
    assert "https://example.com/acme" not in json.loads(snaps[1]["store"][CKEY])
    assert ">Tailor it</button>" in rows(snaps[1]["screened"])["Acme"]
    # A click on a recorded row's key changes nothing.
    snaps = run_page(html, {}, [{"attrs": {"data-cact": "tailor", "data-k": "https://example.com/cove"}}])
    assert CKEY not in snaps[1]["store"] or "https://example.com/cove" not in json.loads(snaps[1]["store"][CKEY])


def test_failure_exits_zero_and_writes_nothing():
    d = fixture([])
    os.remove(bd.OUTCOMES)
    out = os.path.join(d, "out")
    assert bd.main(["--out", out, "--today", "2026-09-19"]) == 0
    assert not os.path.exists(os.path.join(out, bd.OUT_NAME))
    assert bd.main(["--out", out, "--today", "2026-09-19", "--strict"]) == 1


def test_main_writes_atomically_named_file():
    d = fixture([row(company="A", stage="surfaced", surfaced_date="2026-09-10")])
    out = os.path.join(d, "out")
    assert bd.main(["--out", out, "--today", "2026-09-19", "--strict"]) == 0
    assert os.listdir(out) == [bd.OUT_NAME], "no temp file left behind for the Shelf to import"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} passed")
