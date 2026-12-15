"""Unit-check the Bash safety hook (check_bash_safety.evaluate), added 2026-12-15.

The hook denies shell shapes an unattended run can't get approved. From
2026-11-14 to 2026-12-15 it denied 74 of the daily run's calls; 19 of those
were plain greps whose `|` sat inside a double-quoted regex next to an escaped
quote (`"\"(a|b)\": "`), which the old quote strip misread. The strip now
follows the shell's quoting rules.

Both halves matter: every real chain, pipe, loop, inline python, and
substitution must still be denied, including ones a careless strip could hide
behind a quote or a backslash. Company names here are made up.
Run: .venv/bin/python pipeline/test_check_bash_safety.py
"""
import os, sys
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import check_bash_safety as hook

PASS = None

CASES = [
    # (command, expected label or PASS, why)

    # The false denials this change fixes, shaped like the ones seen live.
    ('grep -o -E "\\"(company|title|why)\\": \\"[^\\"]{0,120}\\"" pipeline/jobs/run_2026-01-02.json',
     PASS, "escaped quotes around an alternation: the most common false denial"),
    ('grep -h -E "\\"(company|title)\\"" pipeline/jobs/jd_cache/2026-01-02/batch_01.json',
     PASS, "field names in escaped quotes"),
    ('grep -l -i "status\\": \\"ran\\|leads\\": [1-9]\\|status\\": \\"ok" pipeline/jobs/run_2026-01-02.json',
     PASS, "basic-regex \\| alternation inside double quotes"),
    ('grep -i -h -o "\\"company\\": \\"\\(Quokka\\|Wombat Labs\\)\\"[^}]*\\"score\\": [0-9]*" pipeline/jobs/screened_2026-01-0*.json',
     PASS, "escaped groups and alternation"),
    ('grep -o "https://[^\\"]*\\(quokka\\|wombat\\)[^\\"]*" pipeline/jobs/jd_cache/2026-01-02/manifest.json',
     PASS, "escaped quote inside a URL pattern"),
    ('grep -n -A3 -E "\\"name\\": \\"(Quokka|Wombat|Numbat)\\"" pipeline/watchlist_companies.json',
     PASS, "watchlist lookup by name"),
    ("grep foo\\|bar pipeline/outcomes.csv", PASS, "an escaped pipe outside quotes is a literal character"),
    ("grep -c 'a;b|c' pipeline/outcomes.csv", PASS, "operators inside single quotes"),
    ('grep -E "Quokka|Wombat" pipeline/outcomes.csv', PASS, "design rule 1's own example"),

    # Commands the run issues every night that must keep passing.
    ("wc -l pipeline/daily_task_prompt.md", PASS, "one command"),
    ("ls pipeline/NEXT_RUN_NOTES.md", PASS, "one command"),
    ("git status --short", PASS, "one command"),
    ('git commit -m "pipeline: daily run 2026-01-02"', PASS, "Step 7 commit"),
    ("git commit -m \"$(cat <<'EOF'\nfix: one line\n\nCo-Authored-By: Someone <noreply@example.com>\nEOF\n)\"",
     PASS, "the heredoc commit carve-out"),
    ("git commit -m \"it's done\" -m 'Co-Authored-By: Someone'", PASS, "an apostrophe inside double quotes"),
    (".venv/bin/python pipeline/jd_screen_table.py --show \"Quokka\"", PASS, "allow-listed helper"),
    ("echo \\$(not a substitution)", PASS, "an escaped dollar is literal"),

    # Real shapes that must stay denied (the other 55 live denials, and their kin).
    ("wc -l pipeline/daily_task_prompt.md && ls pipeline/NEXT_RUN_NOTES.md 2>&1; git status --short | head",
     "&& chaining", "the nightly opening check"),
    ("cd /tmp/x && wc -l a.md", "&& chaining", "cd prefix"),
    ("ls a; ls b", "; chaining", "semicolon"),
    ("ls a || ls b", "|| chaining", "or-chain"),
    ("ls tailored/ -1 | grep -iE \"quokka|wombat\"", "pipe", "a real pipe after a quoted pattern"),
    ("ls -t pipeline/jobs/ | head -40", "pipe", "real pipe"),
    ("until test -f pipeline/jobs/ats_hits_2026-01-02.json; do sleep 15; done", "inline while/until loop", "wait loop"),
    ("for f in a b; do echo $f; done", "inline for loop", "for loop"),
    ("if [ -f x ]; then echo y; fi", "inline if conditional", "if"),
    ('.venv/bin/python -c "import json; print(1)"', "inline python (-c)", "inline python"),
    ('python3 -c "pass"', "inline python (-c)", "inline python, no-op"),
    ("arr=(a b)", "bash array assignment (arr=(...))", "array"),
    ('git commit -m "pipeline: daily run $(date +%F)"', "command substitution ($(...))", "substitution inside double quotes expands"),
    ("echo `date`", "backtick command substitution", "backticks"),
    ('echo "today is `date`"', "backtick command substitution", "backticks expand inside double quotes"),

    # Shapes a careless strip could hide. Each must still be denied.
    ('echo \\"a | b \\"', "pipe", "escaped quotes are not a span; the old regex stripped this pipe"),
    ('echo "\\\\" | wc -l', "pipe", "an escaped backslash ends the span before the pipe"),
    ('echo "it\'s" $(date) \'x\'', "command substitution ($(...))", "an apostrophe inside double quotes must not open a single-quote span"),
    ('echo "\\\\$(date)"', "command substitution ($(...))", "escaped backslash, then a real substitution"),
    ("echo 'unclosed | wc", "pipe", "an unterminated single quote hides nothing"),
    ('echo "unclosed | wc', "pipe", "an unterminated double quote hides nothing"),
    ('grep "a" file | wc -l', "pipe", "pipe after a closed span"),
    ("grep 'a' file && ls", "&& chaining", "chain after a closed span"),
    ("echo a \\&& echo b", "&& chaining", "an escaped & then a live one still runs b, so it stays denied"),

    # Redirects and quoted or escaped ampersands are not a second command.
    (".venv/bin/python pipeline/build_dashboard.py 2>&1", PASS, "2>&1 is a redirect"),
    ('grep -c "R&D" pipeline/outcomes.csv', PASS, "a quoted ampersand"),
    ("grep -c R\\&D pipeline/outcomes.csv", PASS, "an escaped ampersand"),
    ("cat >> tailored/_cover_openers.md << 'EOF'\n- 2026-01-02 Quokka & Wombat (Lead): \"An opener.\"\nEOF",
     PASS, "the run's opener-log append, with an & in its text"),
]

fails = []
for cmd, want, why in CASES:
    hit = hook.evaluate(cmd)
    got = hit[0] if hit else PASS
    ok = got == want
    print(f"  [{'ok ' if ok else 'FAIL'}] {why}: {got!r}" + ("" if ok else f" (wanted {want!r}) for {cmd!r}"))
    if not ok:
        fails.append(cmd)

print(f"{len(CASES) - len(fails)} of {len(CASES)} cases pass")
sys.exit(1 if fails else 0)
