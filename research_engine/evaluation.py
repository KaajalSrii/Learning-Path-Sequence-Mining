"""
Offline comparison of sequence mining against the popularity baseline.
Task: given the earlier module A of a held-out learner, which module does the learner
actually take next (B)?  Learner-level K-fold: patterns and popularity are learned ONLY
from training learners; test learners' records never touch training. A method that
makes no recommendation counts as a miss in the 'all' rows and is excluded in 'covered'.
Hit@k = actual next module appears in the top-k recommendations.
This measures predictive agreement with history, NOT completion benefit.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from research_engine.config import ResearchConfig
from research_engine.popularity import popularity_ranking
from research_engine.sequences import analyse_level, analysable_steps

COLS = ["method", "n_test_instances", "n_with_recommendation", "coverage",
        "hit_at_1", "hit_at_3", "note"]


def _hits(recs, truth):
    return (1 if recs[:1] == [truth] else 0, 1 if truth in recs[:3] else 0)


def evaluate_next_module(first: pd.DataFrame, level: int, cfg: ResearchConfig) -> pd.DataFrame:
    steps, _ = analysable_steps(first, level, cfg)
    ids = sorted(steps["id_student"].unique()) if len(steps) else []
    if len(ids) < cfg.cv_folds * 2:
        return pd.DataFrame([{"method": "n/a", "n_test_instances": int(len(steps)),
                              "n_with_recommendation": 0, "coverage": None, "hit_at_1": None,
                              "hit_at_3": None,
                              "note": f"insufficient eligible learners ({len(ids)}) for {cfg.cv_folds}-fold evaluation"}],
                            columns=COLS)
    rng = np.random.default_rng(cfg.random_state)
    fold = dict(zip(rng.permutation(ids), np.arange(len(ids)) % cfg.cv_folds))
    steps = steps.assign(_fold=steps["id_student"].map(fold))
    min_sup = max(2, math.ceil(cfg.min_support_count * (cfg.cv_folds - 1) / cfg.cv_folds))
    acc = {k: {"n": 0, "rec": 0, "h1": 0, "h3": 0} for k in
           ["popularity", "sequence_by_support", "sequence_by_completion_score", "popularity_on_covered"]}
    for f in range(cfg.cv_folds):
        test = steps[steps["_fold"] == f]
        train_first = first[~first["id_student"].isin(set(test["id_student"]))]
        pop = popularity_ranking(train_first)["code_module"].tolist()
        res = analyse_level(train_first, level, cfg, min_support=min_sup)
        p = res["patterns"]
        p2 = p[(p["length"] >= 2) & (p["frequent"].astype(bool))] if len(p) else p
        for r in test.itertuples(index=False):
            truth = r.to_module
            pop_recs = [m for m in pop if m != r.from_module]
            h = _hits(pop_recs, truth)
            acc["popularity"]["n"] += 1
            acc["popularity"]["rec"] += int(bool(pop_recs))
            acc["popularity"]["h1"] += h[0]; acc["popularity"]["h3"] += h[1]
            cand = p2[p2["prefix"] == r.from_module] if len(p2) else p2
            for key, col in (("sequence_by_support", "support_count"),
                             ("sequence_by_completion_score", "rank_score")):
                recs = (cand.sort_values([col, "pattern"], ascending=[False, True])["last_module"].tolist()
                        if len(cand) else [])
                s = acc[key]; s["n"] += 1; s["rec"] += int(bool(recs))
                hh = _hits(recs, truth); s["h1"] += hh[0]; s["h3"] += hh[1]
            if len(cand):
                s = acc["popularity_on_covered"]; s["n"] += 1; s["rec"] += 1
                s["h1"] += h[0]; s["h3"] += h[1]
    rows = []
    notes = {"popularity": "mandatory baseline: most popular modules (excluding the earlier module)",
             "sequence_by_support": "most frequent historical successor of the earlier module",
             "sequence_by_completion_score": "successor ranked by conservative completion lift",
             "popularity_on_covered": "popularity, restricted to instances the sequence method covers"}
    for k, s in acc.items():
        n = s["n"]
        rows.append({"method": k, "n_test_instances": n, "n_with_recommendation": s["rec"],
                     "coverage": (s["rec"] / n) if n else None,
                     "hit_at_1": (s["h1"] / n) if n else None,
                     "hit_at_3": (s["h3"] / n) if n else None, "note": notes[k]})
    return pd.DataFrame(rows, columns=COLS)
