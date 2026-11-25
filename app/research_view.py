"""View-models over the research outputs. Every role page builds on this one source."""
from __future__ import annotations

from app import charts
from app.research_store import ResearchStore, records

LEVEL_LABELS = {
    2: "L2 - scheduled to follow: the earlier module was scheduled to end before the later one started",
    3: "L3 - registered after: the learner registered for the later module after the earlier module's "
       "scheduled end or formal withdrawal date",
}
METRIC_HELP = [
    ("Historical learners (support)", "How many past learners followed the sequence, and what share of the eligible learners that is. Few learners means weak evidence."),
    ("Confidence", "Of the learners who followed the sequence, the share who completed the final module (Pass or Distinction)."),
    ("Completion lift", "Confidence divided by the average completion rate in the same group. Above 1 means completion was more common than average."),
    ("Withdrawal association", "The share who withdrew from the final module after the sequence, and how that compares with the average. Fail is counted separately."),
    ("Conservative score", "Lift calculated from the lower end of the 95% confidence interval. Rankings use it so that small samples do not rise to the top."),
]


def pct(x, nd=0):
    return "n/a" if x is None else f"{100 * float(x):.{nd}f}%"


def num(x, nd=2):
    return "n/a" if x is None else f"{float(x):.{nd}f}"


def row_view(r: dict) -> dict:
    lo, hi = r.get("completion_ci_low"), r.get("completion_ci_high")
    return {**r,
            "support_pct": pct(r.get("support_rel"), 1), "conf": pct(r.get("confidence_completion")),
            "lift": num(r.get("lift_completion")), "ci": f"{pct(lo)} to {pct(hi)}" if lo is not None else "n/a",
            "wd": pct(r.get("withdrawal_rate")), "wd_lift": num(r.get("withdrawal_lift")),
            "fail": pct(r.get("failure_rate")), "q": num(r.get("q_completion"), 3),
            "conf_pc": pct(r.get("confidence_completion_prefix_completed")),
            "lift_pc": num(r.get("lift_completion_prefix_completed")),
            "lift_mod": num(r.get("lift_vs_module_baseline")), "score": num(r.get("rank_score"))}


def build(store: ResearchStore, level_arg=None) -> dict:
    if not store.available():
        return {"available": False}
    level = store.resolve_level(level_arg)
    ranked = records(store.ranked(level))
    pat = store.patterns(level)
    pairs = pat[pat["length"] >= 2] if len(pat) else pat
    insufficient = records(pairs[~pairs["frequent"]].sort_values("support_count", ascending=False)) if len(pairs) else []
    pop = records(store.popularity())
    summ, lsum = store.summary(), store.level_summary(level)
    base = (lsum.get("baseline") or {}).get("p_completed")
    top = ranked[:8]
    ch = {
        "popularity": charts.hbar([(r["code_module"], r["n_learners"]) for r in pop],
                                  "Learners enrolled per module (all OULAD learners)", color=charts.ROYAL),
        "support_conf": charts.grouped_hbar([r["pattern"] for r in top],
                                            {"Support (share of eligible learners)": [r["support_rel"] for r in top],
                                             "Confidence (completed)": [r["confidence_completion"] for r in top]},
                                            "Support and confidence of top sequences") if top else charts.empty_chart("No sequence reaches the minimum support at this level."),
        "lift": charts.hbar([(r["pattern"], r["lift_completion"]) for r in top], "Completion lift (1.0 = average)",
                            fmt="{:.2f}", ref=1.0, ref_label="average", color=charts.TEAL),
        "withdrawal": charts.hbar([(r["pattern"], r["withdrawal_rate"] * 100) for r in top if r["withdrawal_rate"] is not None],
                                  "Withdrawal rate after the sequence (%)", fmt="{:.0f}%", color=charts.AMBER, max_value=100),
        "flow": charts.flow([{"from": r["prefix"], "to": r["last_module"], "learners": r["support_count"],
                              "confidence": r["confidence_completion"]} for r in ranked if r["length"] == 2],
                            "Historical pathways between modules", baseline=base),
    }
    dist = store.cluster_distribution()
    prof = store.cluster_profiles()
    if len(dist) and len(prof):
        lab = dict(zip(prof["cluster"], prof["label"]))
        ch["clusters"] = charts.hbar([(f"Cluster {int(r['cluster'])}: {lab.get(r['cluster'], '')}", int(r["learners"]))
                                      for r in records(dist)], "Learners per cluster", color=charts.NAVY, width=760)
    else:
        ch["clusters"] = charts.empty_chart("No clustering output available.")
    val = store.cluster_validity()
    if len(val):
        ks, chosen = val["k"].tolist(), int(val[val["chosen"]]["k"].iloc[0]) if val["chosen"].any() else None
        ch["silhouette"] = charts.line_chart(ks, val["silhouette"].tolist(), "Silhouette (higher is better)", chosen)
        ch["dbi"] = charts.line_chart(ks, val["davies_bouldin"].tolist(), "Davies-Bouldin (lower is better)", chosen, color=charts.TEAL)
        ch["wcss"] = charts.line_chart(ks, val["wcss"].tolist(), "WCSS (elbow)", chosen, color=charts.NAVY)
    return {"available": True, "level": level, "levels": store.levels_available(),
            "level_label": LEVEL_LABELS[level], "level_labels": LEVEL_LABELS,
            "primary": store.primary_level(), "summary": summ, "level_summary": lsum, "baseline": base,
            "baseline_pc": store.baseline_pc(level),
            "ranked": [row_view(r) for r in ranked],
            "insufficient": [row_view(r) for r in insufficient],
            "withdrawal": [row_view(r) for r in records(store.withdrawal_ranked(level))],
            "popularity": pop, "compare": records(store.compare(level)),
            "evaluation": records(store.evaluation(level)),
            "association": [r for r in records(store.association()) if r.get("meets_min_support")][:10],
            "clusters": records(prof), "cluster_dist": records(dist), "validity": records(val),
            "charts": ch, "metric_help": METRIC_HELP, "limitations": summ.get("limitations", []),
            "min_support": (store.manifest().get("config") or {}).get("min_support_count"),
            "generated": store.manifest().get("generated_utc")}


def facts_for_chat(store: ResearchStore) -> str:
    if not store.available():
        return "Research outputs have not been generated yet."
    s = store.summary()
    d = s.get("dataset", {})
    lv = store.level_summary(store.primary_level())
    return (f"OULAD has {d.get('enrolment_records')} enrolment records, {d.get('unique_learners')} learners and "
            f"{d.get('modules')} modules. At the primary chronology level {lv.get('n_frequent_pairs')} module pairs meet "
            f"the minimum support. Top ranked pattern: {lv.get('top_ranked_pattern')}.")
