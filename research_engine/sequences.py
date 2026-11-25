"""
Outcome-conditioned sequential pattern analysis  (Unit VI)
==========================================================
DEFINITIONS (every denominator is explicit)

Unit of analysis  one LEARNER-MODULE record = the learner's FIRST observed presentation
                  of a module (repeats never create steps; outcome = first-attempt
                  outcome, see oulad_audit.py).

Step instance     an ordered pair (A -> B) of DIFFERENT modules of one learner whose
                  chronology evidence level is >= the analysed level (L2 or L3) AND
                  whose two outcomes are both known. Concurrent / adjacent pairs and
                  unknown outcomes are excluded (counted, never guessed).

Eligible learners learners with >= 1 step instance.   N_elig
Instances         all step instances.                 N_inst   (baseline population)

For a pattern P (A->B, or longer if the data ever allows):
  support_count   distinct eligible learners whose history contains P
  support_rel     support_count / N_elig
  outcome         first-attempt outcome of the LAST module of P
  confidence      completed / support_count           (known outcomes only)
  lift            confidence / (completed instances / N_inst)  [global baseline]
  withdrawal_rate withdrawn / support_count,  withdrawal_lift likewise
  failure_rate    failed / support_count  (Fail is NOT Withdrawn)
  *_prefix_completed  the same measures restricted to learners who COMPLETED the
                  prefix module (what a student who has finished A asks); baseline =
                  all instances whose first module was completed.
  lift_vs_module_baseline  confidence / completion rate of the same final module among
                  ALL analysable learners (separates 'B is easy' from 'A->B helps').
  p / q           Fisher exact test of pattern vs all other instances, Benjamini-
                  Hochberg corrected across tested patterns.
  rank_score      Wilson lower bound of confidence / global baseline: a conservative
                  lift that penalises small samples. Rankings use this.

These are ASSOCIATIONS in historical data, never causal effects.
"""
from __future__ import annotations

import pandas as pd

from research_engine.audit import oulad_audit as A
from research_engine.config import ResearchConfig
from research_engine.metrics import bh_qvalues, fisher_p, safe_ratio, wilson_interval
from research_engine.prefixspan import mine

COLS = [
    "pattern", "length", "prefix", "last_module", "support_count", "support_rel",
    "frequent", "n_known", "completed", "withdrawn", "failed",
    "confidence_completion", "lift_completion", "completion_ci_low", "completion_ci_high",
    "withdrawal_rate", "withdrawal_lift", "withdrawal_ci_low", "failure_rate", "failure_lift",
    "p_completion", "q_completion", "p_withdrawal", "q_withdrawal",
    "n_prefix_completed", "prefix_completed_completed", "prefix_completed_withdrawn",
    "prefix_completed_failed", "confidence_completion_prefix_completed",
    "lift_completion_prefix_completed", "pc_ci_low", "withdrawal_rate_prefix_completed",
    "withdrawal_lift_prefix_completed",
    "module_baseline_completion", "lift_vs_module_baseline",
    "rank_score", "rank_score_prefix_completed", "rank", "rank_withdrawal",
    "recommendation_eligible", "evidence_note",
]


def _counts(outcomes) -> dict:
    return {"completed": sum(o == "completed" for o in outcomes),
            "withdrawn": sum(o == "withdrawn" for o in outcomes),
            "failed": sum(o == "failed" for o in outcomes)}


def analysable_steps(first: pd.DataFrame, level: int, cfg: ResearchConfig):
    """Return (steps, n_excluded_unknown_outcome)."""
    raw = A.classify_pairs_raw(first)
    pairs = A.apply_levels(raw, cfg.two_step_days, cfg.one_step_days)
    if pairs.empty:
        return pairs, 0
    s = pairs[pairs["level"] >= level]
    known = (s["from_outcome"] != "unknown") & (s["to_outcome"] != "unknown")
    return s[known].copy(), int((~known).sum())


def module_baselines(first: pd.DataFrame) -> dict:
    k = first[first["outcome_class"] != "unknown"]
    out = {}
    for m, g in k.groupby("code_module"):
        out[m] = safe_ratio(int((g["outcome_class"] == "completed").sum()), len(g))
    return out


def analyse_level(first: pd.DataFrame, level: int, cfg: ResearchConfig,
                  min_support: int | None = None) -> dict:
    min_support = cfg.min_support_count if min_support is None else int(min_support)
    steps, n_unknown = analysable_steps(first, level, cfg)
    empty = {"level": level, "n_eligible_learners": 0, "n_instances": 0,
             "n_excluded_unknown_outcome": n_unknown, "baseline": {},
             "patterns": pd.DataFrame(columns=COLS), "ranked": pd.DataFrame(columns=COLS),
             "steps": steps}
    if steps.empty:
        return empty

    elig = set(steps["id_student"])
    sub = (first[first["id_student"].isin(elig) & (first["outcome_class"] != "unknown")]
           .sort_values(["id_student", "pkey", "code_module"]))
    db, outs = {}, {}
    step_by = {sid: g for sid, g in steps.groupby("id_student", sort=False)}
    for sid, g in sub.groupby("id_student", sort=False):
        mods, oc = g["code_module"].tolist(), g["outcome_class"].tolist()
        idx = {m: i for i, m in enumerate(mods)}
        succ: dict = {}
        for r in step_by[sid].itertuples(index=False):
            succ.setdefault(idx[r.from_module], []).append(idx[r.to_module])
        db[sid], outs[sid] = (mods, succ), oc

    n_elig, n_inst = len(elig), len(steps)
    tot = _counts(steps["to_outcome"])
    base = {"p_completed": safe_ratio(tot["completed"], n_inst),
            "p_withdrawn": safe_ratio(tot["withdrawn"], n_inst),
            "p_failed": safe_ratio(tot["failed"], n_inst)}
    pc_steps = steps[steps["from_outcome"] == "completed"]
    tot_pc = _counts(pc_steps["to_outcome"])
    base_pc = {"n": len(pc_steps),
               "p_completed": safe_ratio(tot_pc["completed"], len(pc_steps)),
               "p_withdrawn": safe_ratio(tot_pc["withdrawn"], len(pc_steps)),
               "p_failed": safe_ratio(tot_pc["failed"], len(pc_steps))}
    mod_base = module_baselines(first)
    z = cfg.wilson_z

    rows = []
    for pattern, proj in mine(db, min_support=1, max_len=cfg.max_pattern_len):
        r = {c: None for c in COLS}
        n = len(proj)
        r.update(pattern=" -> ".join(pattern), length=len(pattern),
                 prefix=" -> ".join(pattern[:-1]) or None, last_module=pattern[-1],
                 support_count=n, support_rel=safe_ratio(n, n_elig),
                 frequent=n >= min_support, recommendation_eligible=False)
        if len(pattern) >= 2:
            last = [outs[l][p[-1]] for l, p in proj.items()]
            prev = [outs[l][p[-2]] for l, p in proj.items()]
            c = _counts(last)
            lo, hi = wilson_interval(c["completed"], n, z)
            wlo, _ = wilson_interval(c["withdrawn"], n, z)
            conf, wr, fr = (c["completed"] / n, c["withdrawn"] / n, c["failed"] / n)
            r.update(n_known=n, completed=c["completed"], withdrawn=c["withdrawn"],
                     failed=c["failed"], confidence_completion=conf,
                     lift_completion=safe_ratio(conf, base["p_completed"]),
                     completion_ci_low=lo, completion_ci_high=hi,
                     withdrawal_rate=wr, withdrawal_lift=safe_ratio(wr, base["p_withdrawn"]),
                     withdrawal_ci_low=wlo, failure_rate=fr,
                     failure_lift=safe_ratio(fr, base["p_failed"]),
                     rank_score=safe_ratio(lo, base["p_completed"]))
            rest_n = n_inst - n
            r["p_completion"] = fisher_p(c["completed"], n - c["completed"],
                                         tot["completed"] - c["completed"],
                                         rest_n - (tot["completed"] - c["completed"]))
            r["p_withdrawal"] = fisher_p(c["withdrawn"], n - c["withdrawn"],
                                         tot["withdrawn"] - c["withdrawn"],
                                         rest_n - (tot["withdrawn"] - c["withdrawn"]))
            pcl = [lo_ for lo_, pv in zip(last, prev) if pv == "completed"]
            npc = len(pcl)
            cpc = _counts(pcl)
            r.update(n_prefix_completed=npc, prefix_completed_completed=cpc["completed"],
                     prefix_completed_withdrawn=cpc["withdrawn"],
                     prefix_completed_failed=cpc["failed"])
            if npc:
                cc = cpc["completed"] / npc
                plo, _ = wilson_interval(cpc["completed"], npc, z)
                r.update(confidence_completion_prefix_completed=cc,
                         lift_completion_prefix_completed=safe_ratio(cc, base_pc["p_completed"]),
                         pc_ci_low=plo,
                         withdrawal_rate_prefix_completed=cpc["withdrawn"] / npc,
                         withdrawal_lift_prefix_completed=safe_ratio(cpc["withdrawn"] / npc,
                                                                     base_pc["p_withdrawn"]),
                         rank_score_prefix_completed=safe_ratio(plo, base_pc["p_completed"]))
            mb = mod_base.get(pattern[-1])
            r.update(module_baseline_completion=mb, lift_vs_module_baseline=safe_ratio(conf, mb),
                     recommendation_eligible=bool(npc >= min_support and n >= min_support))
            r["evidence_note"] = ("sufficient support" if n >= min_support else
                                  f"insufficient: only {n} learners (< {min_support})")
        else:
            r["evidence_note"] = "single module (support only)"
        rows.append(r)

    df = pd.DataFrame(rows, columns=COLS)
    m2 = df["length"] >= 2
    qc = bh_qvalues(df.loc[m2, "p_completion"].tolist())
    qw = bh_qvalues(df.loc[m2, "p_withdrawal"].tolist())
    df.loc[m2, "q_completion"] = qc
    df.loc[m2, "q_withdrawal"] = qw

    ok = m2 & df["frequent"].astype(bool)
    rk = (df[ok & df["rank_score"].notna()]
          .sort_values(["rank_score", "support_count", "pattern"], ascending=[False, False, True]))
    df.loc[rk.index, "rank"] = range(1, len(rk) + 1)
    base_w = base["p_withdrawn"]
    rw = df[ok & df["withdrawal_ci_low"].notna()].copy()
    if base_w:
        rw["_s"] = rw["withdrawal_ci_low"] / base_w
        rw = rw.sort_values(["_s", "support_count", "pattern"], ascending=[False, False, True])
        df.loc[rw.index, "rank_withdrawal"] = range(1, len(rw) + 1)
    df = df.sort_values(["length", "support_count", "pattern"],
                        ascending=[True, False, True]).reset_index(drop=True)
    ranked = df[df["rank"].notna()].sort_values("rank").reset_index(drop=True)
    return {"level": level, "n_eligible_learners": n_elig, "n_instances": n_inst,
            "n_excluded_unknown_outcome": n_unknown,
            "baseline": {**base, "prefix_completed": base_pc, "counts": tot},
            "patterns": df, "ranked": ranked, "steps": steps}
