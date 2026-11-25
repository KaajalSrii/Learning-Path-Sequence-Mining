"""
Learner-level clustering and cluster validity  (Unit V) + feature engineering (Unit II)
=======================================================================================
Unit of clustering: one LEARNER (identifiers are never used as numbers and never scaled).
Features (only those that exist in the data are used):
  n_enrolments, n_distinct_modules, max_prev_attempts      history size / repeats
  completion_rate, withdrawal_rate                          first-known-outcome mix
                                                            (Fail rate = 1 - both, so omitted: redundant)
  mean_registration_lead_days                               how early the learner registers
  mean_studied_credits                                      workload (studentInfo)
  n_assessments_submitted, mean_assessment_score,
  has_assessment_score                                      performance (studentAssessment, optional)
  log_total_clicks                                          engagement (studentVle, optional flag)
Preprocessing: learners with no known outcome are excluded (reported); missing numeric
values -> median imputation (counted); StandardScaler; K-Means with n_init=10.
Model selection: k in [k_min, k_max]; WCSS (inertia), silhouette, Davies-Bouldin and
Calinski-Harabasz are all reported; k = highest silhouette (ties -> smaller k).
Stability: mean Adjusted Rand Index between the chosen solution and re-fits with other seeds.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import (adjusted_rand_score, calinski_harabasz_score,
                             davies_bouldin_score, silhouette_score)
from sklearn.preprocessing import StandardScaler

from research_engine.config import ResearchConfig

OUTCOMES = ["completed", "withdrawn", "failed"]


def build_learner_features(enr: pd.DataFrame, assessments: pd.DataFrame | None = None,
                           clicks: pd.Series | None = None):
    """Return (features_df indexed by id_student, report dict)."""
    report = {"learners_total": int(enr["id_student"].nunique())}
    g = enr.groupby("id_student")
    f = pd.DataFrame({"n_enrolments": g.size(),
                      "n_distinct_modules": g["code_module"].nunique(),
                      "max_prev_attempts": g["num_of_prev_attempts"].max(),
                      "mean_registration_lead_days": g["lead"].mean()})
    if "studied_credits" in enr.columns:
        f["mean_studied_credits"] = g["studied_credits"].mean()
    known = enr[enr["outcome_class"].isin(OUTCOMES)]
    ct = (pd.crosstab(known["id_student"], known["outcome_class"])
          .reindex(columns=OUTCOMES, fill_value=0))
    n_known = ct.sum(axis=1)
    f = f.join(pd.DataFrame({"n_known": n_known,
                             "completion_rate": ct["completed"] / n_known,
                             "withdrawal_rate": ct["withdrawn"] / n_known}))
    report["learners_without_known_outcome_excluded"] = int(f["n_known"].isna().sum() +
                                                           (f["n_known"] == 0).sum())
    f = f[f["n_known"].fillna(0) > 0].drop(columns="n_known")
    if assessments is not None and len(assessments):
        assessments = assessments.copy()
        assessments["score"] = pd.to_numeric(assessments["score"], errors="coerce")
        a = assessments.groupby("id_student")["score"].agg(["count", "mean"])
        f["n_assessments_submitted"] = a["count"].reindex(f.index).fillna(0)
        f["mean_assessment_score"] = a["mean"].reindex(f.index)
        f["has_assessment_score"] = f["mean_assessment_score"].notna().astype(int)
    if clicks is not None and len(clicks):
        f["log_total_clicks"] = np.log1p(clicks.reindex(f.index).fillna(0))
    miss = f.isna().sum()
    report["missing_values_imputed_with_median"] = {c: int(v) for c, v in miss.items() if v}
    f = f.fillna(f.median(numeric_only=True))
    const = [c for c in f.columns if f[c].nunique() <= 1]
    report["constant_features_dropped"] = const
    f = f.drop(columns=const)
    report["features_used"] = list(f.columns)
    report["learners_clustered"] = int(len(f))
    return f, report


def _label(profile_row: pd.Series, glob: pd.Series, std: pd.Series) -> tuple[str, str]:
    rates = {"completed": profile_row.get("completion_rate", np.nan),
             "withdrawn": profile_row.get("withdrawal_rate", np.nan)}
    rates["failed"] = max(0.0, 1 - np.nansum(list(rates.values())))
    dom = max(rates, key=lambda k: (rates[k], k))
    z = ((profile_row - glob) / std.replace(0, np.nan)).dropna()
    z = z[~z.index.isin(["size", "share"])]
    top = z.reindex(z.abs().sort_values(ascending=False).index)[:3]
    parts = [f"{'higher' if v > 0 else 'lower'} {k.replace('_', ' ')} than average" for k, v in top.items()]
    return f"{dom}-dominant learners", "; ".join(parts) if parts else "close to the overall average"


def run_clustering(features: pd.DataFrame, cfg: ResearchConfig) -> dict:
    n = len(features)
    empty = {"validity": pd.DataFrame(), "profiles": pd.DataFrame(), "assignments": pd.Series(dtype=int),
             "chosen_k": None, "stability_ari": None, "note": "insufficient data for clustering"}
    if n < max(10, cfg.cluster_k_min + 2) or features.shape[1] == 0:
        return empty
    X = StandardScaler().fit_transform(features.to_numpy(dtype=float))
    k_max = min(cfg.cluster_k_max, n - 1)
    rows, models = [], {}
    for k in range(cfg.cluster_k_min, k_max + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=cfg.random_state).fit(X)
        lab = km.labels_
        if len(set(lab)) < 2:
            continue
        ss = min(cfg.silhouette_sample, n)
        rows.append({"k": k, "wcss": float(km.inertia_),
                     "silhouette": float(silhouette_score(X, lab, sample_size=ss,
                                                          random_state=cfg.random_state)),
                     "davies_bouldin": float(davies_bouldin_score(X, lab)),
                     "calinski_harabasz": float(calinski_harabasz_score(X, lab)),
                     "min_cluster_size": int(np.bincount(lab).min())})
        models[k] = km
    if not rows:
        return empty
    val = pd.DataFrame(rows)
    best = int(val.sort_values(["silhouette", "k"], ascending=[False, True]).iloc[0]["k"])
    val["chosen"] = val["k"] == best
    lab = models[best].labels_
    aris = [adjusted_rand_score(lab, KMeans(n_clusters=best, n_init=10, random_state=cfg.random_state + 1 + s)
                                .fit(X).labels_) for s in range(cfg.cluster_stability_seeds)]
    feat = features.copy()
    feat["cluster"] = lab
    prof = feat.groupby("cluster").mean()
    prof["size"] = feat.groupby("cluster").size()
    prof["share"] = prof["size"] / n
    glob, std = features.mean(), features.std(ddof=0)
    names = [_label(prof.loc[c, features.columns], glob, std) for c in prof.index]
    prof.insert(0, "label", [x[0] for x in names])
    prof.insert(1, "interpretation", [x[1] for x in names])
    prof = prof.reset_index()
    return {"validity": val, "profiles": prof,
            "assignments": pd.Series(lab, index=features.index, name="cluster"),
            "chosen_k": best, "stability_ari": float(np.mean(aris)), "note": ""}
