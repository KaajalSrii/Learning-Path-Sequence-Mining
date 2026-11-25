"""
Tests for the clarification round: (2) course length must decide L2, never the
start-gap bound alone; (4) scheduled end vs formal withdrawal date vs actual
completion; (5) structural limit on chain length.

ALL FIXTURES ARE TINY, INVENTED, HAND-VERIFIED EXAMPLES - NOT OULAD DATA and NOT
research evidence.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research_engine" / "audit"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oulad_audit as A  # noqa: E402
from test_oulad_audit_review import write_fixture  # noqa: E402


def set_lengths(tmp, mapping):
    """Overwrite courses.csv lengths per (module, presentation) and reload."""
    c = pd.read_csv(tmp / "courses.csv")
    for (m, p), v in mapping.items():
        c.loc[(c.code_module == m) & (c.code_presentation == p),
              "module_presentation_length"] = v
    c.to_csv(tmp / "courses.csv", index=False)
    return A.load_raw(tmp)


def one_pair(tmp, p_from, p_to, length_from, lead=10.0, res="Pass", unreg=None):
    info = [(1, "AAA", p_from, res, 0), (1, "BBB", p_to, "Pass", 0)]
    over = {(1, "AAA", p_from): (-10.0, unreg), (1, "BBB", p_to): (-lead, None)}
    d = write_fixture(tmp, info, reg_over=over)
    d = set_lengths(tmp, {("AAA", p_from): length_from})
    _, _, t = A.run_audit(d, 1)
    return t


# ------------------------------------------------ (1)/(2) formula and length
def test_min_gap_formula_for_each_transition_type():
    k = A.presentation_key
    g = lambda a, b: k(b) - k(a)  # noqa: E731
    assert A.min_start_gap_days(g("2013B", "2013J")) == 90      # B->J
    assert A.min_start_gap_days(g("2013J", "2014B")) == 90      # J->B
    assert A.min_start_gap_days(g("2013B", "2014B")) == 335     # B->B
    assert A.min_start_gap_days(g("2013J", "2014J")) == 335     # J->J
    assert A.min_start_gap_days(g("2013B", "2014J")) == 425     # B->J next year (3 steps)


def test_course_length_decides_level_not_the_bound_alone(tmp_path):
    # same transition (2013J -> 2014B, gap 90): ONLY the length differs
    long_ = one_pair(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path,
                     "2013J", "2014B", 269)
    short = one_pair(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path,
                     "2013J", "2014B", 60)
    assert long_["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L1")
    assert short["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L3")
    # same transition (2013B -> 2014B, gap 335): length 340 > 335 blocks L2
    (tmp_path / "c").mkdir()
    blocked = one_pair(tmp_path / "c", "2013B", "2014B", 340)
    assert blocked["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L1")


def test_length_of_EARLIER_presentation_is_the_one_used(tmp_path):
    info = [(1, "AAA", "2013B", "Pass", 0), (1, "BBB", "2014B", "Pass", 0)]
    write_fixture(tmp_path, info)
    d = set_lengths(tmp_path, {("AAA", "2013B"): 340, ("BBB", "2014B"): 100})
    audit, _, _ = A.run_audit(d, 1)
    assert audit["8a_learners_with_strict_sequential_pair"] == 0   # earlier is 340
    d = set_lengths(tmp_path, {("AAA", "2013B"): 100, ("BBB", "2014B"): 340})
    audit, _, _ = A.run_audit(d, 1)
    assert audit["8a_learners_with_strict_sequential_pair"] == 1   # earlier is 100


def test_length_vs_bound_table(tmp_path):
    info = [(1, "AAA", "2013B", "Pass", 0), (1, "BBB", "2014B", "Pass", 0)]
    write_fixture(tmp_path, info)
    d = set_lengths(tmp_path, {("AAA", "2013B"): 60, ("BBB", "2014B"): 269})
    audit, _, t = A.run_audit(d, 1)
    tab = t["length_vs_start_gap_bound"].set_index("key_gap")
    assert tab.loc[1, "module_presentations_with_length_below_bound"] == 1   # 60 < 90
    assert tab.loc[2, "module_presentations_with_length_below_bound"] == 2   # 60 and 269 < 335
    assert tab.loc[2, "module_presentations_total"] == 2
    assert audit["min_module_presentation_length_days"] == 60
    assert len(t["course_lengths"]) == 2


# ------------------------------- (3) assumption sensitivity is a real parameter
def test_boundary_values_of_the_two_step_assumption(tmp_path):
    # length exactly equal to the bound must NOT pass (strict inequality)
    t = one_pair(tmp_path, "2013B", "2014B", 335)
    assert t["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L1")
    (tmp_path / "d").mkdir()
    # length 334 < 335 -> L2 holds; but with a 10-day lead 335-10=325 is NOT > 334 -> not L3
    t = one_pair(tmp_path / "d", "2013B", "2014B", 334)
    assert t["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L2")
    (tmp_path / "e").mkdir()
    # registering on the start day itself (lead 0): 335-0=335 > 334 -> L3
    t = one_pair(tmp_path / "e", "2013B", "2014B", 334, lead=0.0)
    assert t["chronology_evidence_levels"].iloc[0]["evidence_level"].startswith("L3")


# --------------------- (4) scheduled end vs withdrawal date vs completion date
def test_end_basis_is_recorded_and_never_a_completion_date(tmp_path):
    info = [(1, "AAA", "2013B", "Withdrawn", 0), (1, "BBB", "2014B", "Pass", 0),
            (2, "AAA", "2013B", "Pass", 0), (2, "BBB", "2014B", "Pass", 0),
            (3, "AAA", "2013B", "Withdrawn", 0), (3, "BBB", "2014B", "Pass", 0),
            (4, "AAA", "2013B", "Pass", 0), (4, "BBB", "2014B", "Pass", 0)]
    over = {
        (1, "AAA", "2013B"): (-10.0, 120.0), (1, "BBB", "2014B"): (-200.0, None),
        (2, "AAA", "2013B"): (-10.0, None), (2, "BBB", "2014B"): (-200.0, None),
        (3, "AAA", "2013B"): (-10.0, np.nan), (3, "BBB", "2014B"): (-10.0, None),
        (4, "AAA", "2013B"): (-10.0, 30.0), (4, "BBB", "2014B"): (-10.0, None),
    }
    d = write_fixture(tmp_path, info, reg_over=over)
    audit, q, t = A.run_audit(d, 1)
    b = t["level_by_end_basis_and_outcome"]
    row = lambda lvl, basis, out: b[(b.level == lvl) & (b.from_end_basis == basis)  # noqa: E731
                                    & (b.from_outcome == out)]
    # learner 1: withdrew day 120; 335-200=135 > 120 -> L3 via FORMAL WITHDRAWAL DATE
    assert int(row(3, "formal_withdrawal_date", "withdrawn").module_pairs.sum()) == 1
    # learner 2: Pass, 335-200=135 NOT > scheduled 269 -> only L2, scheduled end basis
    assert int(row(2, "scheduled_end", "completed").module_pairs.sum()) == 1
    # learner 3: Withdrawn, date missing -> falls back to scheduled end (269); 325>269
    assert int(row(3, "scheduled_end_withdrawal_date_missing", "withdrawn")
               .module_pairs.sum()) == 1
    # learner 4: Pass with a stray unregistration date -> NOT used as an end/completion
    assert q["non_withdrawn_with_unregistration_date"] == 1
    assert int(row(3, "scheduled_end", "completed").module_pairs.sum()) == 1
    assert audit["8e_learners_with_pair_registered_after_prior_end_L3"] == 3  # 1,3,4
    assert (b.from_end_basis != "actual_completion_date").all()


# ------------------------------------------------- (5) structural chain limit
def test_longest_all_strict_chain_is_structural():
    k = A.presentation_key
    four = [k(c) for c in ("2013B", "2013J", "2014B", "2014J")]
    assert A.max_possible_chain_length(four) == 2         # 0->2 or 0->3 or 1->3 only
    assert A.max_possible_chain_length([4026, 4028, 4030]) == 3
    assert A.max_possible_chain_length([]) == 0


def test_four_period_window_cannot_produce_three_step_strict_chains(tmp_path):
    info = [(1, "AAA", "2013B", "Pass", 0), (1, "BBB", "2013J", "Pass", 0),
            (1, "CCC", "2014B", "Pass", 0), (1, "DDD", "2014J", "Pass", 0)]
    d = write_fixture(tmp_path, info)
    audit, _, t = A.run_audit(d, 1)
    assert audit["distinct_presentation_start_periods"] == 4
    assert audit["max_possible_chain_length_all_steps_L2plus"] == 2
    assert len(t["strict_3chains"]) == 0
    assert audit["4_learners_3plus_distinct_modules"] == 1   # still counted descriptively
