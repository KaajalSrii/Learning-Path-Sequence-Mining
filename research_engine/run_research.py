"""
CLI:  python -m research_engine.run_research --data-dir data/raw/oulad
Writes aggregated results to outputs/research/ and learner-level tables to data/processed/.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from research_engine.config import ResearchConfig
from research_engine.pipeline import run_pipeline


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=Path("data/raw/oulad"))
    ap.add_argument("--out-dir", type=Path, default=Path("outputs/research"))
    ap.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    ap.add_argument("--audit-summary", type=Path, default=Path("outputs/audit/audit_summary.json"))
    ap.add_argument("--min-support-count", type=int, default=10)
    ap.add_argument("--primary-level", type=int, choices=(2, 3), default=3)
    ap.add_argument("--two-step-days", type=int, default=335)
    ap.add_argument("--one-step-days", type=int, default=90)
    ap.add_argument("--include-vle", action="store_true", help="add click totals (reads the 450 MB studentVle.csv)")
    a = ap.parse_args()
    cfg = ResearchConfig(min_support_count=a.min_support_count, primary_level=a.primary_level,
                         two_step_days=a.two_step_days, one_step_days=a.one_step_days,
                         include_vle=a.include_vle)
    r = run_pipeline(a.data_dir, a.out_dir, a.processed_dir, cfg, a.audit_summary)
    s = r["summary"]
    print(f"Dataset: {s['dataset']['enrolment_records']} enrolments, {s['dataset']['unique_learners']} learners")
    for lv, v in s["levels"].items():
        print(f"{lv}: eligible learners={v['n_eligible_learners']}  frequent pairs={v['n_frequent_pairs']}  "
              f"top={v['top_ranked_pattern']}")
    c = s["clustering"]
    print(f"Clustering: k={c['chosen_k']} silhouette={c.get('silhouette')} stability ARI={c['stability_ari']}")
    rec = r["manifest"]["reconciliation_with_audit"]
    print("Reconciliation with Phase 1 audit:",
          ("ALL MATCH" if rec.get("all_match") else rec.get("checks")) if rec["audit_summary_found"]
          else "audit_summary.json not found (skipped)")
    print(f"Outputs written to {a.out_dir}")


if __name__ == "__main__":
    main()
