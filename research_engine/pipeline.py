"""
End-to-end research pipeline (Phase 2).  Reads the raw OULAD CSVs (never modifies them),
reuses the Phase 1 audit logic for cleaning/chronology, and writes:
  outputs/research/   aggregated, learner-free results that the dashboards read
  data/processed/     learner-level tables (histories, steps, cluster assignments)
Every number comes from the data supplied. Nothing here is hard-coded research output.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd

from research_engine.audit import oulad_audit as A
from research_engine.association import concurrent_pair_rules
from research_engine.clustering import build_learner_features, run_clustering
from research_engine.config import ENGINE_VERSION, ResearchConfig
from research_engine.evaluation import evaluate_next_module
from research_engine.popularity import compare_with_sequences, popularity_ranking
from research_engine.sequences import analyse_level

OUTCOME_DEFINITIONS = {
    "completed": "final_result in {Pass, Distinction}",
    "withdrawn": "final_result == Withdrawn (explicit withdrawal)",
    "failed": "final_result == Fail (NOT treated as withdrawal)",
    "unknown": "missing or unrecognised final_result (NEVER treated as dropout or completion)",
}

LIMITATIONS = [
    "OULAD publishes only presentation codes (B = February, J = October), not exact calendar dates; "
    "learner registration order across different presentations cannot be reconstructed.",
    "Completion dates are not recorded for Pass/Fail/Distinction. Levels L2/L3 are conservative "
    "inferences from the scheduled presentation length and month-level start facts "
    "(335 days per two half-year steps, 90 per single step).",
    "L3 means 'registered for the later module after the earlier module's scheduled end or formal "
    "withdrawal date'; it does not show that the earlier result was known at registration.",
    "With four presentation start periods, no chain in which every step is L2+ can exceed two modules, "
    "so the mined sequences are ordered module pairs.",
    "Only seven anonymised modules exist; module codes carry no course names.",
    "Only learners who enrolled in a later module can appear in a sequence (survivorship); learners "
    "whose earlier attempts predate the data window are left-censored.",
    "A step's outcome is the FIRST-attempt outcome; repeated attempts never create extra steps.",
    "Fail is not Withdrawn; missing outcomes are unknown, never dropout.",
    "All results are associations in historical data, not causal effects.",
    "Platform activity (new enrolments, uploads, certificates) never feeds these results.",
]


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, dt.datetime)):
        return o.isoformat()
    raise TypeError(f"not JSON serialisable: {type(o)}")


def _write_json(path: Path, obj):
    path.write_text(json.dumps(obj, indent=2, default=_jsonable, allow_nan=False), encoding="utf-8")


def _write_csv(path: Path, df: pd.DataFrame):
    df.to_csv(path, index=False, encoding="utf-8")


def _clean(x):
    if isinstance(x, float) and np.isnan(x):
        return None
    return x


def _read_optional(data_dir: Path, name: str, **kw):
    p = data_dir / name
    return pd.read_csv(p, **kw) if p.exists() else None


def _vle_clicks(path: Path) -> pd.Series:
    total = pd.Series(dtype=float)
    for ch in pd.read_csv(path, usecols=["id_student", "sum_click"], chunksize=1_000_000):
        total = total.add(ch.groupby("id_student")["sum_click"].sum(), fill_value=0)
    return total


def run_pipeline(data_dir, out_dir, processed_dir, cfg: ResearchConfig | None = None,
                 audit_summary: Path | None = None) -> dict:
    cfg = cfg or ResearchConfig()
    data_dir, out_dir, processed_dir = Path(data_dir), Path(out_dir), Path(processed_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    d = A.load_raw(data_dir)
    problems = A.validate_schema(d)
    if problems:
        raise SystemExit("Schema problems: " + "; ".join(problems))
    raw_files = [data_dir / n for n in ("studentInfo.csv", "studentRegistration.csv", "courses.csv")]
    assess = _read_optional(data_dir, "studentAssessment.csv")
    inputs = {p.name: _sha256(p) for p in raw_files}
    if assess is not None:
        inputs["studentAssessment.csv"] = _sha256(data_dir / "studentAssessment.csv")
    clicks = None
    if cfg.include_vle and (data_dir / "studentVle.csv").exists():
        clicks = _vle_clicks(data_dir / "studentVle.csv")
        inputs["studentVle.csv"] = _sha256(data_dir / "studentVle.csv")

    # ---------------- Unit II: preprocessing ----------------
    enr_all, quality, extra = A.build_enrolments_full(d)
    enr = enr_all[~enr_all["quarantined"]].copy()
    first = A.learner_histories(enr)
    prep = {
        "rows": {"studentInfo": int(len(d["info"])), "studentRegistration": int(len(d["reg"])),
                 "courses": int(len(d["courses"])), "enrolments_after_dedup": int(len(enr_all))},
        "missing_values_raw": {"studentInfo": {c: int(v) for c, v in d["info"].isna().sum().items() if v},
                               "studentRegistration": {c: int(v) for c, v in d["reg"].isna().sum().items() if v}},
        "data_quality": quality,
        "outcome_counts": {str(k): int(v) for k, v in enr_all["final_result"].fillna("MISSING").value_counts().items()},
        "withdrawn_without_unregistration_date": quality["withdrawn_without_unregistration_date"],
        "withdrawn_without_date_treatment": "kept as Withdrawn; end falls back to the scheduled end "
                                            "(end_basis=scheduled_end_withdrawal_date_missing); NO date invented",
        "fail_with_unregistration_date": int(((enr_all["outcome_class"] == "failed") &
                                              enr_all["date_unregistration"].notna()).sum()),
        "fail_with_date_treatment": "remain Fail; the date is ignored and never used as an end",
        "treatments": [
            "exact duplicate keys removed; keys with conflicting outcome/registration quarantined (learner excluded)",
            "repeated attempts collapsed to one step per learner-module (first observed presentation)",
            "date_registration missing -> not used as evidence (L3 impossible); median imputation only for clustering",
            "identifiers (id_student, code_module) are never scaled or used as numeric features",
            "numeric clustering features scaled with StandardScaler",
        ],
    }
    _write_json(out_dir / "preprocessing_report.json", prep)
    _write_json(out_dir / "outcome_definitions.json", OUTCOME_DEFINITIONS)
    _write_csv(out_dir / "duplicate_conflicts.csv", extra["duplicate_conflicts"])

    # ---------------- catalogue ----------------
    cl = d["courses"].drop_duplicates(["code_module", "code_presentation"])
    cat = (cl.groupby("code_module").agg(n_presentations=("code_presentation", "nunique"),
                                        presentations=("code_presentation", lambda s: " ".join(sorted(s))),
                                        min_length_days=("module_presentation_length", "min"),
                                        max_length_days=("module_presentation_length", "max")).reset_index())
    _write_csv(out_dir / "module_catalogue.csv", cat)
    _write_csv(out_dir / "presentations.csv", cl.sort_values(["code_module", "code_presentation"]))

    # ---------------- popularity baseline ----------------
    pop = popularity_ranking(enr)
    _write_csv(out_dir / "popularity_baseline.csv", pop)

    # ---------------- Unit VI: sequences per level ----------------
    levels_summary, results = {}, {}
    hist_cols = ["id_student", "code_module", "code_presentation", "pkey", "outcome_class",
                 "final_result", "n_presentations", "first_final_result", "last_final_result",
                 "any_completed", "pres_length", "end_offset", "end_basis", "lead"]
    _write_csv(processed_dir / "learner_histories.csv", first[[c for c in hist_cols if c in first.columns]])
    for lv in cfg.levels:
        res = analyse_level(first, lv, cfg)
        results[lv] = res
        _write_csv(out_dir / f"sequences_L{lv}.csv", res["patterns"])
        _write_csv(out_dir / f"ranked_sequences_L{lv}.csv", res["ranked"])
        _write_csv(processed_dir / f"analysable_steps_L{lv}.csv", res["steps"])
        cmp_ = compare_with_sequences(pop, res["patterns"])
        _write_csv(out_dir / f"popularity_vs_sequences_L{lv}.csv", cmp_)
        ev = evaluate_next_module(first, lv, cfg)
        _write_csv(out_dir / f"evaluation_next_module_L{lv}.csv", ev)
        p = res["patterns"]
        n2 = int(((p["length"] >= 2) & p["frequent"].astype(bool)).sum()) if len(p) else 0
        n3 = int(((p["length"] >= 3) & p["frequent"].astype(bool)).sum()) if len(p) else 0
        top = res["ranked"].iloc[0]["pattern"] if len(res["ranked"]) else None
        levels_summary[f"L{lv}"] = {
            "n_eligible_learners": res["n_eligible_learners"], "n_instances": res["n_instances"],
            "n_excluded_unknown_outcome_pairs": res["n_excluded_unknown_outcome"],
            "n_frequent_pairs": n2, "n_frequent_length3_plus": n3,
            "min_support_count": cfg.min_support_count, "top_ranked_pattern": top,
            "baseline": res["baseline"]}

    # ---------------- association (concurrent) ----------------
    _write_csv(out_dir / "association_concurrent_pairs.csv", concurrent_pair_rules(enr, cfg.min_support_count))

    # ---------------- Unit V: clustering ----------------
    feats, frep = build_learner_features(enr, assess, clicks)
    cres = run_clustering(feats, cfg)
    _write_csv(out_dir / "cluster_validity.csv", cres["validity"])
    _write_csv(out_dir / "cluster_profiles.csv", cres["profiles"])
    if len(cres["assignments"]):
        dist = cres["assignments"].value_counts().sort_index().rename_axis("cluster").reset_index(name="learners")
        dist["share"] = dist["learners"] / dist["learners"].sum()
        _write_csv(out_dir / "cluster_distribution.csv", dist)
        cres["assignments"].rename_axis("id_student").reset_index().to_csv(
            processed_dir / "cluster_assignments.csv", index=False)
    else:
        _write_csv(out_dir / "cluster_distribution.csv", pd.DataFrame(columns=["cluster", "learners", "share"]))
    feats.reset_index().to_csv(processed_dir / "learner_features.csv", index=False)
    clustering = {"chosen_k": cres["chosen_k"], "stability_ari": cres["stability_ari"],
                  "note": cres["note"], "feature_report": frep}
    if len(cres["validity"]):
        row = cres["validity"][cres["validity"]["chosen"]].iloc[0]
        clustering.update({k: float(row[k]) for k in ("silhouette", "davies_bouldin",
                                                       "calinski_harabasz", "wcss")})

    # ---------------- reconciliation with Phase 1 audit ----------------
    recon = {"audit_summary_found": False}
    if audit_summary and Path(audit_summary).exists():
        a = json.loads(Path(audit_summary).read_text(encoding="utf-8"))["audit"]
        mine = {"1_total_enrolment_records": int(len(enr_all)),
                "2_total_unique_learners": int(enr_all["id_student"].nunique()),
                "11_eligible_histories_strict_and_known_outcomes":
                    levels_summary.get("L2", {}).get("n_eligible_learners")}
        recon = {"audit_summary_found": True,
                 "checks": {k: {"audit": a.get(k), "engine": v, "match": a.get(k) == v}
                            for k, v in mine.items()}}
        recon["all_match"] = all(c["match"] for c in recon["checks"].values())

    summary = {
        "engine_version": ENGINE_VERSION,
        "dataset": {"name": "Open University Learning Analytics Dataset (OULAD)",
                    "enrolment_records": int(len(enr_all)),
                    "unique_learners": int(enr_all["id_student"].nunique()),
                    "modules": int(enr_all["code_module"].nunique()),
                    "presentation_start_periods": int(enr_all["pkey"].nunique()),
                    "quarantined_learners": quality["quarantined_learners"]},
        "primary_level": cfg.primary_level, "levels": levels_summary,
        "popularity_top": pop.head(3)[["code_module", "n_learners"]].to_dict("records"),
        "clustering": clustering,
        "limitations": LIMITATIONS,
        "causality_statement": "All findings are associations in historical data, not causal effects.",
    }
    _write_json(out_dir / "research_summary.json", summary)
    manifest = {"engine_version": ENGINE_VERSION,
                "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
                "config": cfg.to_dict(), "inputs_sha256": inputs, "reconciliation_with_audit": recon,
                "outputs": sorted(p.name for p in out_dir.iterdir() if p.name != "manifest.json")}
    _write_json(out_dir / "manifest.json", manifest)
    return {"summary": summary, "manifest": manifest, "results": results, "clusters": cres}
