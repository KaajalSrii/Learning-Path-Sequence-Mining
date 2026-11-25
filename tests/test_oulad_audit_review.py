"""
Review-driven tests for the Phase 1 audit (conflicting duplicates, registration
chronology, ambiguous ordering, repeated attempts).

ALL FIXTURES HERE ARE TINY, INVENTED, HAND-VERIFIED EXAMPLES. They exist only to
prove the counting rules and are NOT OULAD data and NOT research evidence.
The original six tests live in test_oulad_audit.py and are untouched.
Run:  python -m pytest tests -q     (from lps_project/)
"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research_engine" / "audit"))
import oulad_audit as A  # noqa: E402


def write_fixture(tmp, info_rows, reg_over=None, extra_reg=None, length=269,
                  drop_courses=()):
    """info_rows: (sid, module, pres, result, prev_attempts[, gender])."""
    reg_over = reg_over or {}
    recs = []
    for r in info_rows:
        sid, mod, pres, res, prev = r[:5]
        recs.append(dict(id_student=sid, code_module=mod, code_presentation=pres,
                         final_result=res, num_of_prev_attempts=prev,
                         gender=r[5] if len(r) > 5 else "F"))
    info = pd.DataFrame(recs)
    reg_rows, seen = [], set()
    for r in recs:
        key = (r["id_student"], r["code_module"], r["code_presentation"])
        if key in seen:
            continue
        seen.add(key)
        dreg, dunreg = reg_over.get(
            key, (-10.0, 50.0 if r["final_result"] == "Withdrawn" else None))
        reg_rows.append((*key, dreg, dunreg))
    reg_rows += list(extra_reg or [])
    reg = pd.DataFrame(reg_rows, columns=["id_student", "code_module",
                                          "code_presentation", "date_registration",
                                          "date_unregistration"])
    cr = info[["code_module", "code_presentation"]].drop_duplicates()
    cr = cr[~cr.apply(tuple, axis=1).isin(set(drop_courses))].copy()
    cr["module_presentation_length"] = length
    info.to_csv(tmp / "studentInfo.csv", index=False)
    reg.to_csv(tmp / "studentRegistration.csv", index=False)
    cr.to_csv(tmp / "courses.csv", index=False)
    return A.load_raw(tmp)


# ---------------------------------------------------------------- duplicates
def test_conflicting_duplicates_reported_and_quarantined(tmp_path):
    info = [
        (1, "AAA", "2013B", "Pass", 0), (1, "CCC", "2014B", "Pass", 0),   # clean
        (2, "AAA", "2013B", "Pass", 0), (2, "AAA", "2013B", "Fail", 0),   # OUTCOME conflict
        (2, "CCC", "2014B", "Pass", 0),
        (3, "BBB", "2013B", "Pass", 0), (3, "BBB", "2013B", "Pass", 0),   # exact duplicate
        (4, "AAA", "2013B", "Pass", 0, "F"), (4, "AAA", "2013B", "Pass", 0, "M"),  # gender only
        (4, "CCC", "2014B", "Pass", 0),
        (5, "AAA", "2013B", "Pass", 0), (5, "CCC", "2014B", "Pass", 0),   # reg conflict below
    ]
    d = write_fixture(tmp_path, info, extra_reg=[(5, "AAA", "2013B", -20.0, None)])
    audit, q, t = A.run_audit(d, 1)

    assert q["info_duplicate_keys"] == 3            # learners 2, 3, 4
    assert q["info_exact_duplicate_rows"] == 1      # learner 3 only
    assert q["info_conflicting_keys"] == 2          # learners 2 and 4
    assert q["info_relevant_conflicting_keys"] == 1  # only learner 2 (outcome)
    assert q["reg_conflicting_keys"] == 1 and q["reg_relevant_conflicting_keys"] == 1
    assert q["quarantined_learners"] == 2           # learners 2 and 5
    assert audit["1_total_enrolment_records"] == 9
    assert audit["2_total_unique_learners"] == 5

    c = t["duplicate_conflicts"].set_index("id_student")
    assert c.loc[2, "conflicting_columns"] == "final_result"
    assert c.loc[2, "values_final_result"] == "Pass | Fail"   # both values shown
    assert bool(c.loc[2, "relevant_conflict"]) is True
    assert c.loc[4, "conflicting_columns"] == "gender"
    assert bool(c.loc[4, "relevant_conflict"]) is False        # reported, not quarantined
    assert c.loc[5, "source"] == "studentRegistration"
    assert 3 not in c.index                                    # exact dup is no conflict

    # quarantined learners (2, 5) must NOT feed the pair counts; 1 and 4 do.
    p = t["strict_ordered_pairs"].set_index(["from_module", "to_module"])["learners"]
    assert p[("AAA", "CCC")] == 2


# ------------------------------------------------------ registration chronology
def test_registration_chronology_levels(tmp_path):
    info = []
    for sid in (1, 2, 3, 4):
        res = "Withdrawn" if sid == 4 else "Pass"
        info += [(sid, "AAA", "2013B", res, 0), (sid, "BBB", "2014B", "Pass", 0)]
    info += [(5, "AAA", "2013J", "Pass", 0), (5, "BBB", "2013J", "Pass", 0),
             (6, "AAA", "2013J", "Pass", 0), (6, "BBB", "2013J", "Pass", 0)]
    over = {
        (1, "BBB", "2014B"): (-300.0, None),   # registered very early -> L2 only
        (3, "BBB", "2014B"): (np.nan, None),   # unknown registration -> L2 only
        (4, "AAA", "2013B"): (-10.0, 30.0),    # left A on day 30
        (4, "BBB", "2014B"): (-300.0, None),   # 335-300=35 > 30 -> L3
        (5, "AAA", "2013J"): (-50.0, None), (5, "BBB", "2013J"): (-5.0, None),
        (6, "AAA", "2013J"): (-10.0, None), (6, "BBB", "2013J"): (-10.0, None),
    }
    d = write_fixture(tmp_path, info, reg_over=over)
    audit, q, t = A.run_audit(d, 1)

    assert audit["8a_learners_with_strict_sequential_pair"] == 4        # 1,2,3,4
    assert audit["8e_learners_with_pair_registered_after_prior_end_L3"] == 2  # 2,4
    assert audit["8f_strict_pairs_with_unknown_registration_lead"] == 1       # 3
    assert audit["8c_learners_with_concurrent_pair"] == 2               # 5,6
    lv = t["chronology_evidence_levels"].set_index("evidence_level")["module_pairs"]
    assert lv["L0 concurrent"] == 2
    assert lv["L2 strict (scheduled end before next start)"] == 2       # 1,3
    assert lv["L3 registered after prior end"] == 2                     # 2,4
    conc = t["concurrent_registration_order"].set_index(
        "registration_day_comparison")["concurrent_pairs"]
    assert conc["different_day"] == 1 and conc["same_day"] == 1
    p = t["strict_ordered_pairs"].iloc[0]
    assert (p.from_module, p.to_module, p.learners, p.learners_level3) == ("AAA", "BBB", 4, 2)
    assert len(t["registration_offsets_by_presentation"]) == 3          # 2013B/J, 2014B


def test_scalar_and_vectorised_levels_agree():
    combos = list(itertools.product(range(0, 5), [np.nan, 200.0, 269.0, 340.0],
                                    [np.nan, 30.0, 269.0, 340.0],
                                    [np.nan, 0.0, 10.0, 300.0]))
    df = pd.DataFrame(combos, columns=["key_gap", "from_len", "from_end", "to_lead"])
    vec = A.apply_levels(df)["level"].tolist()
    sca = [A.step_level(int(g), l, e, ld) for g, l, e, ld in combos]
    assert vec == sca


# ------------------------------------------------------------ ambiguous order
def test_adjacent_and_tied_orders_are_not_sequences(tmp_path):
    info = [
        (1, "AAA", "2013B", "Pass", 0), (1, "BBB", "2013J", "Pass", 0),   # B->J adjacent
        (2, "AAA", "2013J", "Pass", 0), (2, "BBB", "2014B", "Pass", 0),   # J->B adjacent
        (3, "AAA", "2013B", "Pass", 0), (3, "BBB", "2013J", "Pass", 0),
        (3, "CCC", "2014B", "Pass", 0),                                   # only AAA->CCC strict
        (4, "AAA", "2013J", "Pass", 0), (4, "BBB", "2013J", "Pass", 0),
        (4, "CCC", "2013J", "Pass", 0),                                   # all concurrent
    ]
    d = write_fixture(tmp_path, info)
    audit, q, t = A.run_audit(d, 1)
    assert audit["8g_learners_with_any_start_ordered_pair_L1plus"] == 3   # 1,2,3
    assert audit["8a_learners_with_strict_sequential_pair"] == 1          # 3
    assert audit["8b_learners_with_only_ambiguous_adjacent_order"] == 2   # 1,2
    assert audit["8c_learners_with_concurrent_pair"] == 1                 # 4
    p = t["strict_ordered_pairs"]
    assert list(zip(p.from_module, p.to_module, p.learners)) == [("AAA", "CCC", 1)]
    assert len(t["strict_3chains"]) == 0     # a chain needs EVERY step strict


def test_missing_course_length_never_upgrades_a_pair(tmp_path):
    info = [(5, "DDD", "2013B", "Pass", 0), (5, "BBB", "2014B", "Pass", 0)]
    d = write_fixture(tmp_path, info, drop_courses=[("DDD", "2013B")])
    audit, q, t = A.run_audit(d, 1)
    assert q["enrolments_without_course_length"] == 1
    assert audit["8a_learners_with_strict_sequential_pair"] == 0
    assert audit["8b_learners_with_only_ambiguous_adjacent_order"] == 1


def test_assumption_parameter_changes_classification(tmp_path):
    info = [(1, "AAA", "2013B", "Pass", 0), (1, "BBB", "2014B", "Pass", 0)]
    d = write_fixture(tmp_path, info, length=320)
    default, _, _ = A.run_audit(d, 1)                       # 335 > 320 -> L2
    tight, _, t = A.run_audit(d, 1, two_step_days=300)      # 300 < 320 -> L1
    assert default["8a_learners_with_strict_sequential_pair"] == 1
    assert default["strict_gap_assumption_holds"] is True
    assert tight["8a_learners_with_strict_sequential_pair"] == 0
    assert tight["strict_gap_assumption_holds"] is False
    s = t["sensitivity_start_gap_assumption"].set_index("two_step_days_lower_bound")
    assert s.loc[300, "learners_level2"] == 0 and s.loc[335, "learners_level2"] == 1


# ------------------------------------------------------------ repeated attempts
def _repeat_fixture(tmp_path):
    info = [
        (1, "AAA", "2013B", "Fail", 0), (1, "AAA", "2014B", "Pass", 1),
        (2, "AAA", "2013B", "Withdrawn", 0), (2, "AAA", "2013J", "Withdrawn", 1),
        (3, "AAA", "2014B", "Pass", 2),
        (4, "AAA", "2013B", "Fail", 0), (4, "BBB", "2013J", "Pass", 0),
        (4, "AAA", "2014B", "Pass", 1),
    ]
    return write_fixture(tmp_path, info)


def test_repeat_attempts_counted_and_compared(tmp_path):
    d = _repeat_fixture(tmp_path)
    audit, q, t = A.run_audit(d, 1)
    assert audit["7a_learners_with_repeat_attempt_same_module"] == 3          # 1,2,4
    assert audit["7b_repeat_enrolment_rows_beyond_first"] == 3
    assert audit["7c_rows_with_num_of_prev_attempts_gt0"] == 4
    assert audit["7d_learner_modules_first_observed_row_has_prev_attempts_gt0"] == 1  # L3
    assert audit["7e_learner_modules_repeat_interleaved_with_other_module"] == 1      # L4
    assert audit["7f_repeat_learner_modules_total"] == 3
    assert audit["7g_repeat_learner_modules_first_ne_last_outcome"] == 2      # L1, L4
    assert audit["7h_repeat_learner_modules_first_not_completed_later_completed"] == 2

    tr = t["repeat_attempt_outcome_transitions"].set_index(
        ["first_final_result", "last_final_result"])["learner_modules"]
    assert tr[("Fail", "Pass")] == 2 and tr[("Withdrawn", "Withdrawn")] == 1

    ds = t["repeat_first_vs_later_distribution"].set_index("outcome_class")
    assert ds.loc["failed", "first_attempt"] == 2
    assert ds.loc["withdrawn", "first_attempt"] == 1
    assert ds.loc["completed", "later_attempts"] == 2
    assert ds.loc["withdrawn", "later_attempts"] == 1


def test_repeat_never_becomes_a_separate_step_and_rule_is_first_attempt(tmp_path):
    d = _repeat_fixture(tmp_path)
    enr, _ = A.build_enrolments(d)
    first = A.learner_histories(enr)
    r = first[(first.id_student == 1) & (first.code_module == "AAA")].iloc[0]
    assert r["outcome_class"] == "failed"              # documented rule: FIRST attempt
    assert r["last_outcome_class"] == "completed"      # later outcome kept, reported
    assert bool(r["any_completed"]) is True
    assert len(first[first.id_student == 1]) == 1      # one step despite two attempts
    raw = A.classify_pairs_raw(first)
    assert (raw["from_module"] != raw["to_module"]).all()   # no AAA -> AAA step
    audit, _, _ = A.run_audit(d, 1)
    assert audit["3_learners_2plus_distinct_modules"] == 1  # only learner 4
    assert audit["8a_learners_with_strict_sequential_pair"] == 0


# ---------------------------------------------------------------- verdict
def test_verdict_is_an_indicator_not_automatic_rejection(tmp_path):
    d = _repeat_fixture(tmp_path)
    audit, q, t = A.run_audit(d, 1)
    v = A.verdict(audit)
    assert v["automatic_rejection"] is False
    assert "human" in v["decision_authority"]
    assert any("heuristic" in r.lower() for r in v["reasons"])
    out = tmp_path / "out"
    A.write_outputs(audit, q, t, v, out)
    text = (out / "audit_report.md").read_text()
    assert "Evidence and limitations" in text and "not an automatic decision" in text
    assert "CANNOT be reconstructed" in text
