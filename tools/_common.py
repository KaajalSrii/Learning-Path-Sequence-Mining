"""Shared loader and chart renderer for the report and presentation generators.
Every number comes from outputs/research/*; nothing here is hard-coded research output."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

NAVY, ROYAL, TEAL, AMBER, SLATE = "#0b2545", "#1e4fd6", "#0f9a8e", "#d99a06", "#5b6b82"
PROBLEM = ("Capacity building platforms offer courses in catalogue order, while the sequences that actually "
           "lead to completion are never mined.")
OBJECTIVES = [
    "Build a discovery system that mines course sequences leading to completion rather than dropout.",
    "Produce a ranked set of course sequences with support and lift toward completion.",
    "Report support, confidence, lift toward completion and dropout association.",
]
TITLE = "Learning Path Sequence Mining for Capacity Building"


def _csv(d: Path, name: str) -> pd.DataFrame:
    p = d / name
    return pd.read_csv(p) if p.exists() and p.stat().st_size > 2 else pd.DataFrame()


def load(research_dir) -> dict:
    d = Path(research_dir)
    if not (d / "research_summary.json").exists():
        raise SystemExit(f"No research outputs in {d}. Run: python -m research_engine.run_research --data-dir data/raw/oulad")
    js = lambda n: json.loads((d / n).read_text(encoding="utf-8")) if (d / n).exists() else {}   # noqa: E731
    S = js("research_summary.json")
    levels = [lv for lv in (2, 3) if (d / f"sequences_L{lv}.csv").exists()]
    out = {"dir": d, "summary": S, "manifest": js("manifest.json"), "prep": js("preprocessing_report.json"),
           "levels": levels, "primary": S.get("primary_level", 3),
           "popularity": _csv(d, "popularity_baseline.csv"), "profiles": _csv(d, "cluster_profiles.csv"),
           "validity": _csv(d, "cluster_validity.csv"), "assoc": _csv(d, "association_concurrent_pairs.csv"),
           "catalogue": _csv(d, "module_catalogue.csv")}
    for lv in levels:
        out[f"ranked{lv}"] = _csv(d, f"ranked_sequences_L{lv}.csv")
        out[f"patterns{lv}"] = _csv(d, f"sequences_L{lv}.csv")
        out[f"eval{lv}"] = _csv(d, f"evaluation_next_module_L{lv}.csv")
        out[f"compare{lv}"] = _csv(d, f"popularity_vs_sequences_L{lv}.csv")
    return out


def pct(x, nd=0):
    return "n/a" if x is None or pd.isna(x) else f"{100 * float(x):.{nd}f}%"


def num(x, nd=2):
    return "n/a" if x is None or pd.isna(x) else f"{float(x):.{nd}f}"


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=SLATE)


def make_charts(data: dict, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    pop = data["popularity"]
    if len(pop):
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        ax.barh(pop["code_module"][::-1], pop["n_learners"][::-1], color=ROYAL)
        ax.set_xlabel("Unique learners enrolled"); ax.set_title("Course popularity baseline", color=NAVY, loc="left")
        _style(ax); fig.tight_layout(); paths["popularity"] = out / "popularity.png"; fig.savefig(paths["popularity"], dpi=180); plt.close(fig)
    lv = data["primary"] if f"ranked{data['primary']}" in data else (data["levels"] or [None])[-1]
    r = data.get(f"ranked{lv}", pd.DataFrame())
    if len(r):
        top = r.head(8)[::-1]
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        ax.barh(top["pattern"], top["lift_completion"], color=[TEAL if v >= 1 else AMBER for v in top["lift_completion"]])
        ax.axvline(1, color=SLATE, ls="--", lw=1); ax.set_xlabel("Completion lift (1.0 = average)")
        ax.set_title(f"Completion lift of ranked sequences (L{lv})", color=NAVY, loc="left")
        _style(ax); fig.tight_layout(); paths["lift"] = out / "lift.png"; fig.savefig(paths["lift"], dpi=180); plt.close(fig)
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        ax.barh(top["pattern"], top["withdrawal_rate"] * 100, color=AMBER)
        ax.set_xlabel("Withdrawal rate after the sequence (%)")
        ax.set_title(f"Withdrawal association (L{lv})", color=NAVY, loc="left")
        _style(ax); fig.tight_layout(); paths["withdrawal"] = out / "withdrawal.png"; fig.savefig(paths["withdrawal"], dpi=180); plt.close(fig)
    v = data["validity"]
    if len(v):
        fig, axs = plt.subplots(1, 3, figsize=(8.4, 2.6))
        for ax, col, ttl in zip(axs, ("silhouette", "davies_bouldin", "wcss"),
                                ("Silhouette (higher better)", "Davies-Bouldin (lower better)", "WCSS (elbow)")):
            ax.plot(v["k"], v[col], marker="o", color=ROYAL)
            ch = v[v["chosen"].astype(str).str.lower() == "true"]
            if len(ch):
                ax.scatter(ch["k"], ch[col], color=AMBER, zorder=3, s=70)
            ax.set_title(ttl, fontsize=9, color=NAVY); ax.set_xlabel("k"); _style(ax)
        fig.tight_layout(); paths["validity"] = out / "validity.png"; fig.savefig(paths["validity"], dpi=180); plt.close(fig)
    dist = data["profiles"]
    if len(dist):
        fig, ax = plt.subplots(figsize=(6.4, 3.2))
        labels = [f"{int(c)}: {l}" for c, l in zip(dist["cluster"], dist["label"])]
        ax.barh(labels[::-1], dist["size"][::-1], color=NAVY); ax.set_xlabel("Learners")
        ax.set_title("Learner clusters", color=NAVY, loc="left"); _style(ax); fig.tight_layout()
        paths["clusters"] = out / "clusters.png"; fig.savefig(paths["clusters"], dpi=180); plt.close(fig)
    return paths


def headline(data: dict) -> list[str]:
    """Plain, hedged findings generated from the numbers (the student must still read and own them)."""
    S, lines = data["summary"], []
    d = S["dataset"]
    lines.append(f"The analysis used {d['enrolment_records']:,} enrolment records from {d['unique_learners']:,} learners "
                 f"across {d['modules']} modules and {d['presentation_start_periods']} presentation start periods.")
    for lv in data["levels"]:
        s = S["levels"][f"L{lv}"]
        lines.append(f"At chronology level L{lv}, {s['n_eligible_learners']:,} learners had at least one analysable step "
                     f"and {s['n_frequent_pairs']} ordered module pair(s) reached the minimum support of {s['min_support_count']} learners; "
                     f"{s['n_frequent_length3_plus']} sequence(s) of three or more modules did.")
        r = data.get(f"ranked{lv}")
        if r is not None and len(r):
            t = r.iloc[0]
            lines.append(f"The top-ranked sequence at L{lv} was {t['pattern']} ({int(t['support_count'])} learners, confidence "
                         f"{pct(t['confidence_completion'])}, lift {num(t['lift_completion'])}, withdrawal {pct(t['withdrawal_rate'])}).")
    c = S.get("clustering", {})
    if c.get("chosen_k"):
        lines.append(f"K-Means selected k = {c['chosen_k']} by silhouette ({num(c.get('silhouette'), 3)}); Davies-Bouldin "
                     f"{num(c.get('davies_bouldin'), 3)}; stability (ARI) {num(c.get('stability_ari'), 3)}.")
    lines.append("All findings are associations in historical data and do not show that a sequence causes completion.")
    return lines
