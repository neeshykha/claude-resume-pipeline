"""Unit-check harvest_ats.board_has_title, the name-collision guard. No network.

Added 2026-11-26. A LinkedIn card spelled a role "Leadership, Strategy, and
Operations" while the employer's own board spelled the same role "Leadership,
Strategy, & Operations". The title normalizer dropped "&" as punctuation and
kept "and", so neither string contained the other, and the employer's real
board was written off as another company's. Now "&" reads as "and" on both
sides.

What is pinned here:
  - "&" on one side and "and" on the other match, in both directions;
  - the cases the guard always handled still behave the same way: a suffix
    LinkedIn trims, case and punctuation, an empty card title, a different role;
  - board titles that arrive as (title, location) pairs still match.

Every title below is made up.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harvest_ats as H

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


@case
def an_ampersand_on_the_board_matches_and_on_the_card():
    board = ["Planning, Design, & Delivery - Member Care, Logistics, & Tooling"]
    card = "Planning, Design, and Delivery - Member Care, Logistics, & Tooling"
    return H.board_has_title(board, card), ""


@case
def and_on_the_board_matches_an_ampersand_on_the_card():
    board = ["Member Care and Field Operations Lead"]
    card = "Member Care & Field Operations Lead"
    return H.board_has_title(board, card), ""


@case
def an_ampersand_with_no_spaces_matches_too():
    board = ["Head of R&D Support"]
    card = "Head of R and D Support"
    return H.board_has_title(board, card), ""


@case
def a_suffix_linkedin_trims_still_matches():
    board = ["Member Care Operations Manager (Remote)"]
    card = "Member Care Operations Manager"
    return H.board_has_title(board, card), ""


@case
def case_and_punctuation_still_do_not_matter():
    board = ["member-care OPERATIONS manager"]
    card = "Member Care Operations Manager"
    return H.board_has_title(board, card), ""


@case
def an_empty_card_title_is_never_a_collision():
    return H.board_has_title(["Anything At All"], ""), ""


@case
def a_different_role_is_still_a_miss():
    board = ["Senior Data Engineer", "Account Executive"]
    card = "Member Care Operations Manager"
    return not H.board_has_title(board, card), ""


@case
def and_inside_a_word_is_not_rewritten():
    # "Brand" and "Command" carry the letters "and"; only the symbol "&" is
    # rewritten, so these stay distinct from titles that merely share them.
    board = ["Brand Command Lead"]
    card = "Br & Comm Lead"
    return not H.board_has_title(board, card), ""


@case
def title_location_pairs_from_a_probe_still_match():
    board = [("Planning & Delivery Lead", "Remote - US")]
    card = "Planning and Delivery Lead"
    return H.board_has_title(board, card), ""


def main():
    passed = 0
    for fn in CASES:
        ok, detail = fn()
        print(f"  [{'ok ' if ok else 'FAIL'}] {fn.__name__}"
              + (f"   {detail}" if not ok or detail else ""))
        passed += bool(ok)
    print(f"  {passed}/{len(CASES)} passed")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
