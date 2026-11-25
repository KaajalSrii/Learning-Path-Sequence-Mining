"""
Research-engine tests (Phase 2).  ALL FIXTURES ARE TINY, INVENTED AND HAND-VERIFIED.
They prove the maths and the rules; they are NOT OULAD data and NOT research results.

Hand-calculated fixture (level L2, min_support_count = 5):
  learners 1-10 : A(2013B) -> B(2014B).  B outcomes: 1-6 completed, 7-8 withdrawn, 9-10 failed
                  A outcomes: 1-8 completed, 9 failed, 10 withdrawn.  learner 5 registered 300 days early
  learners 11-15: A(2013B, completed) -> C(2014B).  C: 11 completed, 12-14 withdrawn, 15 failed
  16: A and B in 2013B (concurrent)   17: A -> B with UNKNOWN B outcome   18: A(2013B) -> B(2013J) adjacent
  N_elig = 15, N_inst = 15; instances: completed 7, withdrawn 5, failed 3
  A->B: n=10, conf 6/10, lift (6/10)/(7/15) = 9/7, withdrawal 2/10 (lift 0.6), failure 2/10 (lift 1)
        prefix-completed: n=8, 6 completed -> 0.75, baseline 7/13 -> lift 0.75*13/7
        module baseline for B = 8/12 -> lift_vs_module = 0.6/(2/3) = 0.9
  A->C: n=5, conf 1/5, lift 3/7, withdrawal 3/5
  At L3 learner 5 drops out (335-300 < 269): A->B n=9, completed 5.
"""
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_engine import prefixspan  # noqa: E402
from research_engine.association import concurrent_pair_rules  # noqa: E402
from research_engine.audit import oulad_audit as A  # noqa: E402
from research_engine.clustering import build_learner_features, run_clustering  # noqa: E402
from research_engine.config import ResearchConfig  # noqa: E402
from research_engine.metrics import bh_qvalues, fisher_p, safe_ratio, wilson_interval  # noqa: E402
from research_engine.pipeline import run_pipeline  # noqa: E402
from research_engine.popularity import popularity_ranking  # noqa: E402
from research_engine.recommend import popularity_fallback, recommend_next  # noqa: E402
from research_engine.sequences import analyse_level  # noqa: E402

CFG = ResearchConfig(min_support_count=5, cv_folds=3)


def mkfirst(rows):
    """rows: (sid, module, presentation, outcome, lead)."""
    recs = []
    for sid, mod, pres, out, lead in rows:
        recs.append(dict(id_student=sid, code_module=mod, code_presentation=pres,
                         pkey=A.presentation_key(pres), outcome_class=out,
                         final_result={"completed": "Pass", "withdrawn": "Withdrawn",
                                       "failed": "Fail"}.get(out), pres_length=269.0,
                         end_offset=269.0, lead=lead, date_registration=-lead,
                         end_basis="scheduled_end", num_of_prev_attempts=0))
    return pd.DataFrame(recs)


def fixture_rows():
    R = []
    a_out = {**{i: "completed" for i in range(1, 9)}, 9: "failed", 10: "withdrawn"}
    b_out = {**{i: "completed" for i in range(1, 7)}, 7: "withdrawn", 8: "withdrawn", 9: "failed", 10: "failed"}
    for i in range(1, 11):
        R += [(i, "A", "2013B", a_out[i], 10.0), (i, "B", "2014B", b_out[i], 300.0 if i == 5 else 10.0)]
    c_out = {11: "completed", 12: "withdrawn", 13: "withdrawn", 14: "withdrawn", 15: "failed"}
    for i in range(11, 16):
        R += [(i, "A", "2013B", "completed", 10.0), (i, "C", "2014B", c_out[i], 10.0)]
    R += [(16, "A", "2013B", "completed", 10.0), (16, "B", "2013B", "completed", 10.0)]
    R += [(17, "A", "2013B", "completed", 10.0), (17, "B", "2014B", "unknown", 10.0)]
    R += [(18, "A", "2013B", "completed", 10.0), (18, "B", "2013J", "completed", 10.0)]
    return R


def close(a, b, tol=1e-9):
    return a is not None and abs(a - b) < tol


# ------------------------------------------------------------------ algorithm
def test_prefixspan_matches_bruteforce_on_random_databases():
    for seed in range(25):
        rng = random.Random(seed)
        db = {}
        for lid in range(rng.randint(8, 25)):
            n = rng.randint(1, 5)
            mods = rng.sample("ABCDEFG", n)
            succ = {i: [j for j in range(n) if j != i and rng.random() < 0.4] for i in range(n)}
            db[lid] = (mods, succ)
        for ms in (1, 2, 4):
            got = {p: len(pr) for p, pr in prefixspan.mine(db, ms, 4)}
            assert got == prefixspan.brute_force(db, ms, 4), (seed, ms)


def test_prefixspan_never_chains_a_step_that_is_not_allowed():
    db = {1: (["A", "B", "C"], {0: [1]}), 2: (["A", "B", "C"], {0: [1]})}   # B->C NOT allowed
    pats = {p for p, _ in prefixspan.mine(db, 1, 4)}
    assert ("A", "B") in pats and ("B", "C") not in pats and ("A", "B", "C") not in pats


# ------------------------------------------------------------------ statistics
def test_metric_helpers():
    assert safe_ratio(1, 0) is None and safe_ratio(None, 3) is None and safe_ratio(1, 4) == 0.25
    assert wilson_interval(0, 0) == (None, None)
    k, n, z = 6, 10, 1.96
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    lo, hi = wilson_interval(k, n)
    assert close(lo, centre - half) and close(hi, centre + half) and 0 <= lo < p < hi <= 1
    q = bh_qvalues([0.01, 0.04, 0.03, None])
    assert [round(x, 6) for x in q[:3]] == [0.03, 0.04, 0.04] and q[3] is None
    assert fisher_p(0, 0, 3, 4) is None


# ------------------------------------------------------------------ hand-verified metrics
def test_sequence_metrics_hand_verified_level2():
    res = analyse_level(mkfirst(fixture_rows()), 2, CFG)
    assert res["n_eligible_learners"] == 15 and res["n_instances"] == 15
    assert res["n_excluded_unknown_outcome"] == 1                       # learner 17
    b = res["baseline"]
    assert close(b["p_completed"], 7 / 15) and close(b["p_withdrawn"], 5 / 15) and close(b["p_failed"], 3 / 15)
    P = res["patterns"].set_index("pattern")
    assert {"A", "B", "C", "A -> B", "A -> C"} == set(P.index)          # concurrent/adjacent never chained
    assert P.loc["A", "support_count"] == 15 and P.loc["B", "support_count"] == 10
    ab = P.loc["A -> B"]
    assert ab.support_count == 10 and close(ab.support_rel, 10 / 15)
    assert (ab.completed, ab.withdrawn, ab.failed) == (6, 2, 2)
    assert close(ab.confidence_completion, 0.6) and close(ab.lift_completion, 9 / 7)
    assert close(ab.withdrawal_rate, 0.2) and close(ab.withdrawal_lift, 0.6)
    assert close(ab.failure_rate, 0.2) and close(ab.failure_lift, 1.0)
    assert ab.n_prefix_completed == 8 and close(ab.confidence_completion_prefix_completed, 0.75)
    assert close(ab.lift_completion_prefix_completed, 0.75 * 13 / 7)
    assert close(ab.module_baseline_completion, 8 / 12) and close(ab.lift_vs_module_baseline, 0.9)
    lo, _ = wilson_interval(6, 10)
    assert close(ab.rank_score, lo / (7 / 15))
    assert close(ab.p_completion, fisher_p(6, 4, 1, 4))
    ac = P.loc["A -> C"]
    assert ac.support_count == 5 and close(ac.lift_completion, 3 / 7) and close(ac.withdrawal_rate, 0.6)
    assert bool(ab.recommendation_eligible) and bool(ac.recommendation_eligible)
    r = res["ranked"]
    assert list(r["pattern"]) == ["A -> B", "A -> C"] and list(r["rank"]) == [1, 2]


def test_level3_excludes_learners_who_registered_too_early():
    res = analyse_level(mkfirst(fixture_rows()), 3, CFG)
    assert res["n_eligible_learners"] == 14                              # learner 5 is L2 only
    ab = res["patterns"].set_index("pattern").loc["A -> B"]
    assert (ab.support_count, ab.completed) == (9, 5)
    assert close(res["baseline"]["p_completed"], 6 / 14)


def test_low_support_pattern_is_reported_but_not_ranked_or_recommended():
    cfg = ResearchConfig(min_support_count=8, cv_folds=3)
    res = analyse_level(mkfirst(fixture_rows()), 2, cfg)
    P = res["patterns"].set_index("pattern")
    assert not bool(P.loc["A -> C", "frequent"]) and "insufficient" in P.loc["A -> C", "evidence_note"]
    assert list(res["ranked"]["pattern"]) == ["A -> B"]
    assert not bool(P.loc["A -> C", "recommendation_eligible"])


def test_zero_denominators_and_empty_results_are_safe():
    rows = [(i, "A", "2013B", "completed", 10.0) for i in range(6)] + \
           [(i, "B", "2014B", "withdrawn", 10.0) for i in range(6)]        # nobody completes B
    res = analyse_level(mkfirst(rows), 2, CFG)
    ab = res["patterns"].set_index("pattern").loc["A -> B"]
    assert res["baseline"]["p_completed"] == 0.0
    assert ab.lift_completion is None or pd.isna(ab.lift_completion)       # 0/0 -> None, no crash
    assert close(ab.withdrawal_lift, 1.0)
    none = analyse_level(mkfirst([(1, "A", "2013B", "completed", 10.0)]), 2, CFG)
    assert none["n_eligible_learners"] == 0 and len(none["patterns"]) == 0


# ------------------------------------------------------------------ baseline / association
def test_popularity_ranking_counts_unique_learners():
    enr = pd.DataFrame({"id_student": [1, 1, 2, 3, 3, 4, 5],
                        "code_module": ["B", "B", "A", "A", "C", "A", "B"]})
    p = popularity_ranking(enr)
    assert list(p["code_module"]) == ["A", "B", "C"] and list(p["n_learners"]) == [3, 2, 1]
    assert list(p["n_enrolments"]) == [3, 3, 1] and list(p["popularity_rank"]) == [1, 2, 3]


def test_concurrent_association_rules_are_hand_verified():
    enr = pd.DataFrame({"id_student": [1, 1, 2, 2, 3, 4], "code_presentation": ["2013J"] * 6,
                        "code_module": ["A", "B", "A", "B", "A", "B"]})
    r = concurrent_pair_rules(enr, min_support_count=1).set_index(["antecedent", "consequent"])
    # baskets: {A,B},{A,B},{A},{B} -> n=4; A in 3, B in 3, both in 2
    row = r.loc[("A", "B")]
    assert row.pair_baskets == 2 and close(row.support, 0.5) and close(row.confidence, 2 / 3)
    assert close(row.lift, (2 / 3) / (3 / 4))


# ------------------------------------------------------------------ clustering (Unit V)
def test_clustering_recovers_separated_groups_and_reports_validity():
    rng = np.random.default_rng(0)
    parts = [rng.normal(c, 0.3, (60, 3)) for c in ([0, 0, 0], [6, 6, 0], [0, 6, 6])]
    f = pd.DataFrame(np.vstack(parts), columns=["x", "y", "z"], index=pd.Index(range(1000, 1180), name="id_student"))
    res = run_clustering(f, ResearchConfig(cluster_k_max=6, cluster_stability_seeds=3))
    v = res["validity"]
    assert res["chosen_k"] == 3
    assert set(["k", "wcss", "silhouette", "davies_bouldin", "calinski_harabasz"]) <= set(v.columns)
    assert v.loc[v.chosen, "silhouette"].iloc[0] > 0.6 and res["stability_ari"] > 0.95
    assert v["wcss"].is_monotonic_decreasing                                 # inertia falls as k grows
    assert sorted(res["profiles"]["size"]) == [60, 60, 60]
    assert "id_student" not in res["profiles"].columns                      # identifiers are not features


def test_learner_features_never_use_identifiers_and_report_imputation():
    enr = pd.DataFrame({"id_student": [1, 1, 2, 3, 4], "code_module": list("ABAAB"),
                        "outcome_class": ["completed", "withdrawn", "failed", "completed", "unknown"],
                        "num_of_prev_attempts": [0, 1, 0, 0, 0], "lead": [10, np.nan, 20, 30, 5],
                        "studied_credits": [60, 60, 120, 60, 30]})
    f, rep = build_learner_features(enr)
    assert 4 not in f.index and rep["learners_without_known_outcome_excluded"] == 1
    assert "id_student" not in f.columns and all(pd.api.types.is_numeric_dtype(t) for t in f.dtypes)
    assert close(f.loc[1, "completion_rate"], 0.5) and close(f.loc[1, "withdrawal_rate"], 0.5)
    assert rep["missing_values_imputed_with_median"] == {} or "mean_registration_lead_days" not in \
        rep["missing_values_imputed_with_median"]       # learner 1 mean ignores the NaN


# ------------------------------------------------------------------ recommendation logic
def test_recommendation_uses_completed_modules_and_labels_insufficient_evidence():
    P = analyse_level(mkfirst(fixture_rows()), 2, CFG)["patterns"]
    rec = recommend_next(P, {"A"}, min_support=5, baseline_pc=7 / 13)
    assert rec["status"] == "ok" and [r["module"] for r in rec["recommendations"]] == ["B", "C"]
    top = rec["recommendations"][0]
    assert top["based_on"] == "A -> B" and top["learners_completed_prefix"] == 8
    assert "not a guarantee" in top["explanation"] and "association" in top["explanation"]
    only_c = recommend_next(P, {"A"}, exclude={"B"}, min_support=5)
    assert [r["module"] for r in only_c["recommendations"]] == ["C"]
    none = recommend_next(P, {"B"}, min_support=5)
    assert none["status"] == "insufficient_evidence" and none["recommendations"] == []
    strict = recommend_next(P, {"A"}, min_support=9)
    assert strict["status"] == "insufficient_evidence"
    assert recommend_next(pd.DataFrame(), {"A"})["status"] == "no_research_output"


def test_popularity_fallback_is_labelled_as_not_a_sequence_recommendation():
    pop = popularity_ranking(pd.DataFrame({"id_student": [1, 2, 3, 3], "code_module": list("AABC")}))
    fb = popularity_fallback(pop, exclude={"A"}, top_n=2)
    assert [f["module"] for f in fb] == ["B", "C"] and all("NOT a sequence" in f["label"] for f in fb)


# ------------------------------------------------------------------ end-to-end pipeline
def write_oulad_shaped_fixture(d: Path):
    """Deterministic, tiny, OULAD-SHAPED fixture (invented learners)."""
    info, reg, ass = [], [], []
    sid = 1000
    for i in range(120):
        sid += 1
        m1, m2 = [("AAA", "BBB"), ("AAA", "CCC"), ("BBB", "CCC")][i % 3]
        o1 = ["Pass", "Distinction", "Fail", "Withdrawn"][i % 4]
        o2 = ["Pass", "Withdrawn", "Pass", "Fail", "Distinction"][i % 5]
        for m, p, o in ((m1, "2013B", o1), (m2, "2014B", o2)):
            info.append((sid, m, p, o, 0, 60 + 30 * (i % 3)))
            reg.append((sid, m, p, -20.0 - i % 7, 100.0 if o == "Withdrawn" else None))
            ass.append((sid, 1, 50 + (i % 40)))
    for i in range(60):                                   # single-module learners
        sid += 1
        o = ["Pass", "Fail", "Withdrawn"][i % 3]
        info.append((sid, "AAA", "2013J", o, 0, 60))
        reg.append((sid, "AAA", "2013J", -5.0, 90.0 if o == "Withdrawn" else None))
        ass.append((sid, 1, 40 + i))
    info.append((9001, "AAA", "2013B", "Withdrawn", 0, 60)); reg.append((9001, "AAA", "2013B", -3.0, None))
    info.append((9002, "AAA", "2013B", "Fail", 0, 60)); reg.append((9002, "AAA", "2013B", -3.0, 44.0))
    pd.DataFrame(info, columns=["id_student", "code_module", "code_presentation", "final_result",
                                "num_of_prev_attempts", "studied_credits"]).assign(gender="F") \
        .to_csv(d / "studentInfo.csv", index=False)
    pd.DataFrame(reg, columns=["id_student", "code_module", "code_presentation", "date_registration",
                               "date_unregistration"]).to_csv(d / "studentRegistration.csv", index=False)
    pd.DataFrame([(m, p, 250) for m in ("AAA", "BBB", "CCC") for p in ("2013B", "2013J", "2014B")],
                 columns=["code_module", "code_presentation", "module_presentation_length"]) \
        .to_csv(d / "courses.csv", index=False)
    pd.DataFrame(ass, columns=["id_student", "id_assessment", "score"]).to_csv(d / "studentAssessment.csv", index=False)


def test_pipeline_end_to_end_on_oulad_shaped_fixture(tmp_path):
    raw, out, proc = tmp_path / "raw", tmp_path / "out", tmp_path / "proc"
    raw.mkdir(); write_oulad_shaped_fixture(raw)
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in raw.iterdir()}
    audit, _, _ = A.run_audit(A.load_raw(raw), 5)
    (tmp_path / "audit").mkdir()
    (tmp_path / "audit" / "audit_summary.json").write_text(json.dumps({"audit": audit}, default=int))
    cfg = ResearchConfig(min_support_count=5, cv_folds=3, cluster_k_max=5, cluster_stability_seeds=2)
    r = run_pipeline(raw, out, proc, cfg, tmp_path / "audit" / "audit_summary.json")

    need = {"manifest.json", "research_summary.json", "preprocessing_report.json", "outcome_definitions.json",
            "popularity_baseline.csv", "sequences_L2.csv", "sequences_L3.csv", "ranked_sequences_L2.csv",
            "ranked_sequences_L3.csv", "popularity_vs_sequences_L3.csv", "evaluation_next_module_L3.csv",
            "association_concurrent_pairs.csv", "cluster_validity.csv", "cluster_profiles.csv",
            "cluster_distribution.csv", "module_catalogue.csv", "presentations.csv"}
    assert need <= {p.name for p in out.iterdir()}
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in raw.iterdir()} == before   # raw untouched
    for f in out.glob("*.json"):
        json.loads(f.read_text(encoding="utf-8"))                              # strict JSON, no NaN
    for f in out.glob("*.csv"):                                                 # no learner-level data served
        if f.name != "duplicate_conflicts.csv":
            assert "id_student" not in pd.read_csv(f).columns, f.name
    rec = r["manifest"]["reconciliation_with_audit"]
    assert rec["audit_summary_found"] and rec["all_match"], rec
    prep = r["summary"]
    pr = json.loads((out / "preprocessing_report.json").read_text())
    assert pr["withdrawn_without_unregistration_date"] == 1 and pr["fail_with_unregistration_date"] == 1
    h = pd.read_csv(proc / "learner_histories.csv").set_index("id_student")
    assert h.loc[9002, "outcome_class"] == "failed" and h.loc[9001, "outcome_class"] == "withdrawn"
    assert h.loc[9001, "end_basis"] == "scheduled_end_withdrawal_date_missing"
    assert h.loc[9002, "end_basis"] == "scheduled_end"                           # Fail keeps scheduled end
    assert prep["levels"]["L2"]["n_eligible_learners"] > 0
    assert prep["clustering"]["chosen_k"] is not None and prep["clustering"]["silhouette"] is not None
    assert "causal" in prep["causality_statement"]


def test_engine_has_no_dependency_on_platform_code():
    for f in (Path(__file__).resolve().parents[1] / "research_engine").rglob("*.py"):
        txt = f.read_text(encoding="utf-8")
        assert "import app" not in txt and "from app" not in txt, f
