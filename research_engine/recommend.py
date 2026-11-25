"""
Recommendation logic over the mined patterns (pure functions, no platform data).
A student who has COMPLETED module(s) C is shown module B when a frequent pattern
A -> B (A in C) exists whose prefix-completed stratum has >= min_support learners.
Ranking = conservative completion lift of that stratum (Wilson lower bound / baseline).
If nothing qualifies the answer says so; the popularity baseline is returned
SEPARATELY and always labelled as not-a-sequence recommendation.
"""
from __future__ import annotations

import pandas as pd


def _pct(x):
    return "n/a" if x is None or pd.isna(x) else f"{100 * float(x):.0f}%"


def _num(x, nd=2):
    return "n/a" if x is None or pd.isna(x) else f"{float(x):.{nd}f}"


def explain(r: dict) -> str:
    return (f"Among {int(r['n_prefix_completed'])} historical learners who completed {r['prefix']} "
            f"and later registered for {r['last_module']}, {_pct(r['confidence_completion_prefix_completed'])} "
            f"completed {r['last_module']} ({_num(r['lift_completion_prefix_completed'])}x the "
            f"{_pct(r.get('baseline_completion_prefix_completed'))} average for learners who completed their "
            f"first module); {_pct(r['withdrawal_rate_prefix_completed'])} withdrew. This is an association "
            f"seen in historical OULAD data, not a guarantee or a cause.")


def recommend_next(patterns: pd.DataFrame, completed, exclude=(), min_support: int = 10,
                   top_n: int = 3, baseline_pc=None) -> dict:
    completed, exclude = set(completed), set(exclude) | set(completed)
    if patterns is None or len(patterns) == 0:
        return {"recommendations": [], "status": "no_research_output",
                "message": "No mined sequences are available. Run the research engine first."}
    p2 = patterns[patterns["length"] >= 2]
    starts = p2[p2["prefix"].isin(completed)]
    if starts.empty:
        return {"recommendations": [], "status": "insufficient_evidence",
                "message": "No historical sequence starts with the module(s) you completed."}
    ok = starts[starts["recommendation_eligible"].astype(bool) & ~starts["last_module"].isin(exclude)
                & (starts["n_prefix_completed"] >= min_support)]
    if ok.empty:
        return {"recommendations": [], "status": "insufficient_evidence",
                "message": "Historical sequences exist but have too few learners who completed the "
                           "first module to support a recommendation."}
    ok = ok.sort_values(["rank_score_prefix_completed", "support_count"], ascending=False)
    best = ok.drop_duplicates("last_module").head(top_n)
    recs = []
    for _, r in best.iterrows():
        d = r.to_dict()
        d["baseline_completion_prefix_completed"] = baseline_pc
        recs.append({"module": d["last_module"], "based_on": d["pattern"],
                     "historical_learners": int(d["support_count"]),
                     "learners_completed_prefix": int(d["n_prefix_completed"]),
                     "confidence": d["confidence_completion_prefix_completed"],
                     "lift": d["lift_completion_prefix_completed"],
                     "withdrawal_rate": d["withdrawal_rate_prefix_completed"],
                     "ci_low": d["pc_ci_low"], "explanation": explain(d)})
    return {"recommendations": recs, "status": "ok", "message": ""}


def popularity_fallback(pop: pd.DataFrame, exclude=(), top_n: int = 3) -> list[dict]:
    rows = pop[~pop["code_module"].isin(set(exclude))].head(top_n)
    return [{"module": r.code_module, "popularity_rank": int(r.popularity_rank),
             "learners": int(r.n_learners),
             "label": "Popularity baseline - NOT a sequence-based recommendation"}
            for r in rows.itertuples()]
