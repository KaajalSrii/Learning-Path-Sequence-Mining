"""
Unit test for the audit logic using a TINY HAND-MADE FIXTURE (7 invented
learners). It exists ONLY to prove the counting rules work. It is NOT OULAD
and must never be used as research data.

Expected values below were worked out by hand (see comments).
Run:  pytest tests/test_oulad_audit.py -q      (from lps_project/)
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research_engine" / "audit"))
import oulad_audit as A  # noqa: E402

# (student, module, presentation, result, prev_attempts)
ROWS = [
    (1, "AAA", "2013B", "Pass", 0), (1, "CCC", "2014B", "Withdrawn", 0),  # strict pair
    (2, "AAA", "2013J", "Pass", 0), (2, "BBB", "2013J", "Fail", 0),       # concurrent
    (3, "AAA", "2013B", "Fail", 0), (3, "AAA", "2014B", "Pass", 1),       # repeat attempt
    (4, "BBB", "2013B", "Pass", 0), (4, "CCC", "2013J", "Pass", 0),       # adjacent (gap 1)
    (5, "AAA", "2013B", "Pass", 0), (5, "BBB", "2014B", "Pass", 0),
    (5, "CCC", "2014J", "Distinction", 0),   # AAA>BBB strict, AAA>CCC strict, BBB>CCC adjacent
    (6, "AAA", "2013B", "Pass", 0), (6, "BBB", "2014B", "Pass", 0),
    (6, "CCC", "2015B", None, 0),            # full strict 3-chain, last outcome MISSING
    (7, "AAA", "2013B", "Withdrawn", 0),
]


def make_dir(tmp_path):
    info = pd.DataFrame(ROWS, columns=["id_student", "code_module", "code_presentation",
                                       "final_result", "num_of_prev_attempts"])
    reg = info[["id_student", "code_module", "code_presentation"]].copy()
    reg["date_registration"] = -10.0
    reg["date_unregistration"] = [None if r != "Withdrawn" else 50.0
                                  for r in info["final_result"]]
    courses = info[["code_module", "code_presentation"]].drop_duplicates().copy()
    courses["module_presentation_length"] = 269
    info.to_csv(tmp_path / "studentInfo.csv", index=False)
    reg.to_csv(tmp_path / "studentRegistration.csv", index=False)
    courses.to_csv(tmp_path / "courses.csv", index=False)
    return tmp_path


def test_presentation_key_order():
    keys = [A.presentation_key(c) for c in ["2013B", "2013J", "2014B", "2014J"]]
    assert keys == sorted(keys) and keys[1] - keys[0] == 1 and keys[2] - keys[0] == 2


def test_audit_counts(tmp_path):
    d = A.load_raw(make_dir(tmp_path))
    audit, quality, tables = A.run_audit(d, min_support_count=2)
    assert audit["1_total_enrolment_records"] == 15
    assert audit["2_total_unique_learners"] == 7
    assert audit["3_learners_2plus_distinct_modules"] == 5      # 1,2,4,5,6
    assert audit["4_learners_3plus_distinct_modules"] == 2      # 5,6
    assert audit["5_learners_4plus_distinct_modules"] == 0
    assert audit["6_learners_multiple_presentations"] == 5      # 1,3,4,5,6
    assert audit["7a_learners_with_repeat_attempt_same_module"] == 1   # learner 3
    assert audit["8a_learners_with_strict_sequential_pair"] == 3       # 1,5,6
    assert audit["8b_learners_with_only_ambiguous_adjacent_order"] == 1  # learner 4
    assert audit["8c_learners_with_concurrent_pair"] == 1              # learner 2
    assert audit["8d_multi_module_learners_with_only_concurrent_pairs"] == 1
    assert audit["9_learners_with_a_completed_module"] == 6
    assert audit["10_learners_with_a_withdrawn_module"] == 2           # 1,7
    assert audit["11_eligible_histories_strict_and_known_outcomes"] == 3
    assert audit["strict_gap_assumption_holds"] is True
    assert quality["missing_final_result"] == 1       # missing is NOT dropout


def test_pairs_and_chains(tmp_path):
    d = A.load_raw(make_dir(tmp_path))
    audit, _, tables = A.run_audit(d, min_support_count=2)
    p = tables["strict_ordered_pairs"].set_index(["from_module", "to_module"])["learners"]
    assert p[("AAA", "BBB")] == 2 and p[("AAA", "CCC")] == 3 and p[("BBB", "CCC")] == 1
    assert ("BBB", "AAA") not in p.index              # order is never reversed
    assert audit["12a_strict_ordered_pairs_with_support>=min"] == 2
    c3 = tables["strict_3chains"].set_index("chain")["learners"]
    assert c3["AAA -> BBB -> CCC"] == 1               # only learner 6 (5 has adjacent step)


def test_missing_outcome_not_dropout(tmp_path):
    d = A.load_raw(make_dir(tmp_path))
    enr, _ = A.build_enrolments(d)
    row = enr[(enr.id_student == 6) & (enr.code_module == "CCC")].iloc[0]
    assert row["outcome_class"] == "unknown"


def test_repeat_attempt_keeps_first_row(tmp_path):
    d = A.load_raw(make_dir(tmp_path))
    enr, _ = A.build_enrolments(d)
    first = A.learner_histories(enr)
    r = first[(first.id_student == 3)].iloc[0]
    assert r["code_presentation"] == "2013B" and r["final_result"] == "Fail"
    assert r["n_presentations"] == 2


def test_verdict_flags_small_data(tmp_path):
    d = A.load_raw(make_dir(tmp_path))
    audit, _, _ = A.run_audit(d, 2)
    assert A.verdict(audit)["status"] == "LIMITED_OR_FAILED"
