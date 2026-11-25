"""Mandatory baseline: course (module) popularity ordering."""
from __future__ import annotations

import pandas as pd


def popularity_ranking(enr: pd.DataFrame) -> pd.DataFrame:
    """Rank modules by UNIQUE LEARNERS enrolled (any presentation). Ties: module code."""
    g = enr.groupby("code_module").agg(n_learners=("id_student", "nunique"),
                                       n_enrolments=("id_student", "size")).reset_index()
    total = enr["id_student"].nunique()
    g["share_of_learners"] = (g["n_learners"] / total).round(6) if total else None
    g = g.sort_values(["n_learners", "code_module"], ascending=[False, True]).reset_index(drop=True)
    g["popularity_rank"] = range(1, len(g) + 1)
    return g


def compare_with_sequences(pop: pd.DataFrame, patterns: pd.DataFrame) -> pd.DataFrame:
    """Per final module: popularity rank vs best sequence evidence leading to it."""
    p2 = patterns[(patterns["length"] >= 2) & (patterns["frequent"].astype(bool))] \
        if len(patterns) else patterns
    rows = []
    for _, r in pop.iterrows():
        m = r["code_module"]
        sub = p2[p2["last_module"] == m] if len(p2) else p2
        rows.append({
            "code_module": m, "popularity_rank": int(r["popularity_rank"]),
            "n_learners": int(r["n_learners"]),
            "n_frequent_sequences_ending_here": int(len(sub)),
            "learners_following_a_frequent_sequence": int(sub["support_count"].sum()) if len(sub) else 0,
            "best_sequence": (sub.sort_values("rank").iloc[0]["pattern"]
                              if len(sub) and sub["rank"].notna().any() else None),
            "best_sequence_rank": (int(sub["rank"].min()) if len(sub) and sub["rank"].notna().any() else None),
            "best_sequence_confidence": (float(sub.sort_values("rank").iloc[0]["confidence_completion"])
                                         if len(sub) and sub["rank"].notna().any() else None),
        })
    return pd.DataFrame(rows)
