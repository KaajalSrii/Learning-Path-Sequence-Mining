"""
OULAD dataset feasibility audit  (Phase 1, revision 2)
======================================================
Project : Learning Path Sequence Mining for Capacity Building

PURPOSE
    Decide, from the REAL OULAD CSV files, whether cross-module learning
    sequences can be mined. Every number in the report is computed from the
    files you point it at. Nothing is hard-coded research output.

USAGE
    python oulad_audit.py --data-dir data/raw/oulad --out-dir outputs/audit
    optional: --min-support-count 10  --two-step-days 335  --one-step-days 90

INPUT (read-only, never modified)
    studentInfo.csv, studentRegistration.csv, courses.csv

WHAT OULAD DOCUMENTS (official documentation, verified)
    * code_presentation = year + "B" (starts February) or "J" (starts October).
    * date_registration / date_unregistration = days RELATIVE TO THE START OF
      THAT SAME presentation (e.g. -30 = registered 30 days before start).
    * Exact calendar start dates are NOT published (anonymisation).
    * date_unregistration is empty for students who did not unregister.
    * Pass/Fail/Distinction carry no completion date; only the scheduled
      module_presentation_length (courses.csv) is known.

CHRONOLOGY: THREE DIFFERENT THINGS THAT MUST NOT BE CONFUSED
    (a) Presentation START ORDER       -> known (presentation codes).
    (b) Learner REGISTRATION ORDER     -> only comparable INSIDE one
        presentation (shared origin). ACROSS presentations the exact order
        cannot be reconstructed, because each offset has a different,
        undisclosed origin. We do not invent calendar dates.
    (c) COMPLETION BEFORE NEXT ENROLMENT -> not recorded. It can only be
        bounded conservatively from month-level facts (B=Feb, J=Oct).

    Conservative lower bound for the gap between two presentation starts
    that are `key_gap` half-year steps apart (key = year*2 + 0 for B / 1 for J):
        min_gap_days = TWO_STEP * (key_gap // 2) + ONE_STEP * (key_gap % 2)
        TWO_STEP = 335 : same month one year later, worst case Feb 28 -> Feb 1
        ONE_STEP = 90  : Oct 31 -> Feb 1 is the shortest single step
    These come from month-level information only; they are ASSUMPTIONS and
    are exposed as CLI parameters plus a sensitivity table.

    EVIDENCE LEVELS for two DIFFERENT modules of one learner
    (earlier = A, later = B, using each module's FIRST observed presentation):
      L0 concurrent         same presentation. Not a sequence. Registration
                            order inside the presentation is reported only
                            descriptively (registration order != study order).
      L1 ordered_adjacent   start order known, but A's scheduled run could
                            still overlap B's start. NOT a sequence.
      L2 strict_sequential  min_gap_days > A's scheduled length: A is
                            scheduled to end before B starts.
      L3 registered_after   L2 AND the learner's registration for B
                            (lead = max(0, -date_registration_B)) falls after
                            A's END:   min_gap_days - lead_B > end_A.
                            "END" is one of THREE different things, recorded
                            in end_basis and never merged silently:
                              formal_withdrawal_date  A is Withdrawn and
                                  date_unregistration is present. This is the
                                  formal exit date, NOT the last activity.
                              scheduled_end           A is Pass/Distinction/
                                  Fail (or unknown): end = module_presentation_
                                  length from courses.csv. This is the
                                  SCHEDULED end, NOT an actual completion date.
                              scheduled_end_withdrawal_date_missing
                                  Withdrawn but no date: falls back to the
                                  later scheduled end (conservative).
                            ACTUAL completion dates (exam, result release) are
                            not in OULAD and are never used. L3 therefore says
                            "registered for B after A's scheduled end / formal
                            exit", NOT "after A was completed" and NOT "after
                            the result of A was known".
    Missing lengths or registration dates NEVER upgrade a pair.

REPEATED ATTEMPTS: OUTCOME RULE (documented choice)
    A learner-module is ONE step in the sequence (its first observed
    presentation). Repeats never create extra steps.
    STEP OUTCOME = FIRST-ATTEMPT OUTCOME. Reasons: the step and its outcome
    belong to the same event; a later attempt may happen AFTER other modules
    were taken, so using it would leak future information into the position.
    Last-attempt outcome and "ever completed" are still stored and reported
    (transition + distribution tables) so the difference is visible.
    Learners whose first observed row has num_of_prev_attempts > 0 are
    reported (their true first attempt predates the data).

DUPLICATES: NO SILENT CHOICES
    Duplicate learner-module-presentation keys are analysed BEFORE dropping.
    Exact duplicates are removed and counted. Keys whose rows DISAGREE are
    reported in the conflict tables. If the disagreement is in an outcome or
    registration field the whole learner is QUARANTINED (excluded from
    measurements 3-12) rather than choosing a record arbitrarily.

OUTCOMES: Pass/Distinction = completed, Withdrawn = withdrawn, Fail = failed,
    missing/other = unknown (NEVER treated as dropout).
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

COMPLETED = {"Pass", "Distinction"}
WITHDRAWN = {"Withdrawn"}
FAILED = {"Fail"}
KNOWN = COMPLETED | WITHDRAWN | FAILED

KEYS = ["id_student", "code_module", "code_presentation"]
# Columns whose disagreement makes a duplicate key unusable for sequences.
RELEVANT_COLS = {"final_result", "num_of_prev_attempts",
                 "date_registration", "date_unregistration"}

TWO_STEP_DAYS = 335
ONE_STEP_DAYS = 90
SENSITIVITY_TWO_STEP = (300, 335, 365)


# --------------------------------------------------------------------------
# Loading and validation
# --------------------------------------------------------------------------
def load_raw(data_dir: Path) -> dict[str, pd.DataFrame]:
    needed = ["studentInfo.csv", "studentRegistration.csv", "courses.csv"]
    missing = [f for f in needed if not (data_dir / f).exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing {missing} in {data_dir}. Download OULAD from "
            "https://analyse.kmi.open.ac.uk/open_dataset and unzip the CSVs there."
        )
    return {
        "info": pd.read_csv(data_dir / "studentInfo.csv"),
        "reg": pd.read_csv(data_dir / "studentRegistration.csv"),
        "courses": pd.read_csv(data_dir / "courses.csv"),
    }


def presentation_key(code: str) -> int:
    """'2013J' -> 2013*2+1 ; '2014B' -> 2014*2+0. Order only, not a date."""
    code = str(code).strip()
    return int(code[:4]) * 2 + (1 if code[4:].upper() == "J" else 0)


def validate_schema(d: dict[str, pd.DataFrame]) -> list[str]:
    expected = {
        "info": {"code_module", "code_presentation", "id_student", "final_result",
                 "num_of_prev_attempts"},
        "reg": {"code_module", "code_presentation", "id_student",
                "date_registration", "date_unregistration"},
        "courses": {"code_module", "code_presentation", "module_presentation_length"},
    }
    problems = []
    for name, cols in expected.items():
        gap = cols - set(d[name].columns)
        if gap:
            problems.append(f"{name}: missing columns {sorted(gap)}")
    return problems


# --------------------------------------------------------------------------
# Chronology evidence levels
# --------------------------------------------------------------------------
def min_start_gap_days(key_gap, two=TWO_STEP_DAYS, one=ONE_STEP_DAYS):
    return two * (key_gap // 2) + one * (key_gap % 2)


def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def step_level(key_gap, from_len, from_end, to_lead,
               two=TWO_STEP_DAYS, one=ONE_STEP_DAYS) -> int:
    """Scalar version of the evidence level (0..3) for ONE ordered step."""
    if key_gap <= 0:
        return 0
    gap = min_start_gap_days(key_gap, two, one)
    if _nan(from_len) or not gap > from_len:
        return 1
    if _nan(from_end) or _nan(to_lead) or not gap - to_lead > from_end:
        return 2
    return 3


def apply_levels(pairs: pd.DataFrame, two=TWO_STEP_DAYS, one=ONE_STEP_DAYS):
    """Vectorised evidence levels for the raw pair table."""
    p = pairs.copy()
    if p.empty:
        for c in ["min_start_gap_days", "level", "relation"]:
            p[c] = []
        return p
    gap = p["key_gap"].to_numpy()
    mg = two * (gap // 2) + one * (gap % 2)
    sep = (gap >= 1) & (mg > p["from_len"].to_numpy(dtype=float))
    reg_ok = sep & ((mg - p["to_lead"].to_numpy(dtype=float))
                    > p["from_end"].to_numpy(dtype=float))
    level = np.where(gap == 0, 0, np.where(reg_ok, 3, np.where(sep, 2, 1)))
    p["min_start_gap_days"] = mg
    p["level"] = level
    p["relation"] = np.select([level == 0, level >= 2],
                              ["concurrent", "strict_sequential"],
                              default="ordered_adjacent")
    return p


def max_possible_chain_length(keys, min_key_gap: int = 2) -> int:
    """Longest chain of distinct presentation start keys whose consecutive gaps are
    all >= min_key_gap. Pure structure of the calendar: no learner data needed."""
    ks = sorted(set(int(k) for k in keys))
    best = []
    for i, k in enumerate(ks):
        best.append(1 + max([best[j] for j in range(i) if k - ks[j] >= min_key_gap],
                            default=0))
    return max(best, default=0)


# --------------------------------------------------------------------------
# Duplicate analysis (BEFORE any dropping)
# --------------------------------------------------------------------------
def analyse_duplicates(df: pd.DataFrame, name: str):
    """Return (summary, conflict_table). Never drops anything itself."""
    value_cols = [c for c in df.columns if c not in KEYS]
    dup = df[df.duplicated(KEYS, keep=False)]
    summary = {
        f"{name}_rows": int(len(df)),
        f"{name}_duplicate_keys": int(df.duplicated(KEYS).sum()),
        f"{name}_exact_duplicate_rows": int(df.duplicated().sum()),
        f"{name}_keys_with_multiple_rows": int(len(dup.drop_duplicates(KEYS))),
    }
    rows = []
    for key, g in dup.groupby(KEYS, dropna=False, sort=False):
        bad = [c for c in value_cols if g[c].nunique(dropna=False) > 1]
        if not bad:
            continue
        rec = dict(zip(KEYS, key))
        rec["n_rows"] = len(g)
        rec["conflicting_columns"] = ";".join(bad)
        rec["relevant_conflict"] = bool(set(bad) & RELEVANT_COLS)
        for c in bad:
            rec[f"values_{c}"] = " | ".join(map(str, g[c].tolist()))
        rows.append(rec)
    conf = (pd.DataFrame(rows) if rows else
            pd.DataFrame(columns=KEYS + ["n_rows", "conflicting_columns",
                                         "relevant_conflict"]))
    summary[f"{name}_conflicting_keys"] = int(len(conf))
    summary[f"{name}_relevant_conflicting_keys"] = (
        int(conf["relevant_conflict"].sum()) if len(conf) else 0)
    return summary, conf


# --------------------------------------------------------------------------
# Enrolment table (one row per learner x module x presentation)
# --------------------------------------------------------------------------
def build_enrolments_full(d: dict[str, pd.DataFrame]):
    info, reg, courses = d["info"].copy(), d["reg"].copy(), d["courses"].copy()
    q: dict = {}
    s1, c_info = analyse_duplicates(info, "info")
    s2, c_reg = analyse_duplicates(reg, "reg")
    q.update(s1)
    q.update(s2)
    q["courses_duplicate_keys"] = int(
        courses.duplicated(["code_module", "code_presentation"]).sum())

    conflicts = pd.concat([c_info.assign(source="studentInfo"),
                           c_reg.assign(source="studentRegistration")],
                          ignore_index=True)
    relevant = conflicts[conflicts["relevant_conflict"] == True] if len(conflicts) \
        else conflicts                                           # noqa: E712
    quarantined_ids = set(relevant["id_student"]) if len(relevant) else set()

    info = info.drop_duplicates(KEYS, keep="first")   # AFTER analysis; conflicts
    reg = reg.drop_duplicates(KEYS, keep="first")     # are quarantined, not trusted
    courses = courses.drop_duplicates(["code_module", "code_presentation"])

    merged = info.merge(reg[KEYS + ["date_registration", "date_unregistration"]],
                        on=KEYS, how="outer", indicator=True)
    q["in_info_only"] = int((merged["_merge"] == "left_only").sum())
    q["in_registration_only"] = int((merged["_merge"] == "right_only").sum())
    merged = merged.drop(columns="_merge")

    merged["date_registration"] = pd.to_numeric(merged["date_registration"], errors="coerce")
    merged["date_unregistration"] = pd.to_numeric(merged["date_unregistration"], errors="coerce")

    merged = merged.merge(
        courses[["code_module", "code_presentation", "module_presentation_length"]],
        on=["code_module", "code_presentation"], how="left")
    merged = merged.rename(columns={"module_presentation_length": "pres_length"})
    q["enrolments_without_course_length"] = int(merged["pres_length"].isna().sum())

    q["missing_final_result"] = int(merged["final_result"].isna().sum())
    q["unrecognised_final_result"] = int(
        (~merged["final_result"].isna() & ~merged["final_result"].isin(KNOWN)).sum())
    q["missing_date_registration"] = int(merged["date_registration"].isna().sum())
    wd = merged["final_result"].isin(WITHDRAWN)
    q["withdrawn_without_unregistration_date"] = int(
        (wd & merged["date_unregistration"].isna()).sum())
    q["non_withdrawn_with_unregistration_date"] = int(
        (~wd & merged["date_unregistration"].notna()).sum())

    merged["pkey"] = merged["code_presentation"].map(presentation_key)
    merged["outcome_class"] = np.select(
        [merged["final_result"].isin(COMPLETED),
         merged["final_result"].isin(WITHDRAWN),
         merged["final_result"].isin(FAILED)],
        ["completed", "withdrawn", "failed"], default="unknown")
    # scheduled end (days after own start); a withdrawn learner's own exit if known
    merged["end_offset"] = np.where(
        wd & merged["date_unregistration"].notna(),
        merged["date_unregistration"], merged["pres_length"])
    merged["end_basis"] = np.select(
        [wd & merged["date_unregistration"].notna(),
         wd & merged["pres_length"].notna(),
         merged["pres_length"].notna()],
        ["formal_withdrawal_date", "scheduled_end_withdrawal_date_missing",
         "scheduled_end"], default="unknown")
    merged["lead"] = np.maximum(0, -merged["date_registration"])   # NaN stays NaN
    merged["quarantined"] = merged["id_student"].isin(quarantined_ids)

    q["quarantined_learners"] = len(quarantined_ids)
    q["quarantined_enrolments"] = int(merged["quarantined"].sum())
    q["conflicting_keys_total"] = int(len(conflicts))
    return merged, q, {"duplicate_conflicts": conflicts}


def build_enrolments(d):
    """Backward-compatible wrapper: (enrolments, quality)."""
    enr, q, _ = build_enrolments_full(d)
    return enr, q


# --------------------------------------------------------------------------
# Learner x module structure (repeats collapsed to ONE step)
# --------------------------------------------------------------------------
def learner_histories(enr: pd.DataFrame) -> pd.DataFrame:
    """One row per learner x module = FIRST observed presentation (outcome rule)."""
    gk = ["id_student", "code_module"]
    enr = enr.sort_values(gk + ["pkey"])
    # drop_duplicates keeps one WHOLE row; groupby().first() would pick the first
    # non-null per column and could mix values from different attempts.
    first = enr.drop_duplicates(gk, keep="first").copy()
    last = (enr.drop_duplicates(gk, keep="last")[gk + ["final_result", "outcome_class",
                                                      "pkey"]]
            .rename(columns={"final_result": "last_final_result",
                             "outcome_class": "last_outcome_class",
                             "pkey": "last_pkey"}))
    n_pres = enr.groupby(gk).size().rename("n_presentations").reset_index()
    any_c = (enr.assign(_c=enr["outcome_class"].eq("completed"))
             .groupby(gk)["_c"].max().rename("any_completed").reset_index())
    out = (first.merge(n_pres, on=gk).merge(last, on=gk).merge(any_c, on=gk))
    out["first_final_result"] = out["final_result"].fillna("MISSING")
    out["last_final_result"] = out["last_final_result"].fillna("MISSING")
    return out


def classify_pairs_raw(first: pd.DataFrame) -> pd.DataFrame:
    """Every unordered pair of distinct modules of one learner (raw fields only)."""
    cnt = first["id_student"].map(first["id_student"].value_counts())
    multi = first[cnt >= 2].sort_values(["id_student", "pkey", "code_module"])
    rows = []
    for sid, g in multi.groupby("id_student", sort=False):
        recs = list(g.itertuples(index=False))
        for a, b in itertools.combinations(recs, 2):
            gap = int(b.pkey - a.pkey)
            reg_cmp = ""
            if gap == 0:
                if pd.isna(a.date_registration) or pd.isna(b.date_registration):
                    reg_cmp = "unknown"
                elif a.date_registration == b.date_registration:
                    reg_cmp = "same_day"
                else:
                    reg_cmp = "different_day"
            rows.append((sid, a.code_module, b.code_module, gap, a.pkey, b.pkey,
                         a.pres_length, a.end_offset, b.lead,
                         a.outcome_class, b.outcome_class, reg_cmp, a.end_basis))
    cols = ["id_student", "from_module", "to_module", "key_gap", "from_pkey",
            "to_pkey", "from_len", "from_end", "to_lead", "from_outcome",
            "to_outcome", "concurrent_registration_order", "from_end_basis"]
    return pd.DataFrame(rows, columns=cols)


def chains(first: pd.DataFrame, length: int, min_level: int,
           two=TWO_STEP_DAYS, one=ONE_STEP_DAYS) -> Counter:
    """Ordered module chains where EVERY consecutive step has level >= min_level."""
    counts: Counter = Counter()
    cnt = first["id_student"].map(first["id_student"].value_counts())
    multi = first[cnt >= length].sort_values(["id_student", "pkey", "code_module"])
    for _, g in multi.groupby("id_student", sort=False):
        recs = list(g.itertuples(index=False))
        seen = set()
        for idx in itertools.combinations(range(len(recs)), length):
            ok = True
            for i, j in zip(idx, idx[1:]):
                a, b = recs[i], recs[j]
                lv = step_level(int(b.pkey - a.pkey), a.pres_length, a.end_offset,
                                b.lead, two, one)
                if lv < min_level:
                    ok = False
                    break
            if ok:
                seen.add(tuple(recs[i].code_module for i in idx))
        counts.update(seen)                  # a learner supports a chain once
    return counts


# --------------------------------------------------------------------------
# Repeated-attempt analysis
# --------------------------------------------------------------------------
def repeat_tables(enr: pd.DataFrame, first: pd.DataFrame):
    gk = ["id_student", "code_module"]
    rep = first[first["n_presentations"] >= 2]
    transitions = (rep.groupby(["first_final_result", "last_final_result"])
                   .size().reset_index(name="learner_modules")
                   .sort_values("learner_modules", ascending=False))

    e = enr.sort_values(gk + ["pkey"]).copy()
    e["attempt_no"] = e.groupby(gk).cumcount() + 1
    n = e.groupby(gk)["attempt_no"].transform("max")
    r = e[n >= 2].copy()
    r["attempt_group"] = np.where(r["attempt_no"] == 1, "first_attempt",
                                  "later_attempts")
    if len(r):
        dist = (pd.crosstab(r["outcome_class"], r["attempt_group"])
                .reindex(columns=["first_attempt", "later_attempts"], fill_value=0)
                .reset_index())
    else:
        dist = pd.DataFrame(columns=["outcome_class", "first_attempt",
                                     "later_attempts"])

    # first observed row already says "I had earlier attempts" -> left-censored
    censored = first[first["num_of_prev_attempts"] > 0]
    # a repeat of module X with a DIFFERENT module started strictly in between
    m = rep[gk + ["pkey", "last_pkey"]].merge(
        enr[["id_student", "code_module", "pkey"]], on="id_student",
        suffixes=("", "_o"))
    m = m[(m["code_module"] != m["code_module_o"]) & (m["pkey_o"] > m["pkey"])
          & (m["pkey_o"] < m["last_pkey"])]
    interleaved = m[gk].drop_duplicates()
    stats = {
        "7d_learner_modules_first_observed_row_has_prev_attempts_gt0": int(len(censored)),
        "7e_learner_modules_repeat_interleaved_with_other_module": int(len(interleaved)),
        "7f_repeat_learner_modules_total": int(len(rep)),
        "7g_repeat_learner_modules_first_ne_last_outcome": int(
            (rep["first_final_result"] != rep["last_final_result"]).sum()),
        "7h_repeat_learner_modules_first_not_completed_later_completed": int(
            ((rep["outcome_class"] != "completed") & rep["any_completed"]).sum()),
    }
    return transitions, dist, stats


# --------------------------------------------------------------------------
# The mandatory audit measurements
# --------------------------------------------------------------------------
def run_audit(d, min_support_count: int, two_step_days: int = TWO_STEP_DAYS,
              one_step_days: int = ONE_STEP_DAYS):
    enr_all, quality, extra = build_enrolments_full(d)
    enr = enr_all[~enr_all["quarantined"]].copy()      # analysable subset
    first = learner_histories(enr)
    raw_pairs = classify_pairs_raw(first)
    pairs = apply_levels(raw_pairs, two_step_days, one_step_days)

    per_learner_mods = first.groupby("id_student")["code_module"].nunique()
    per_learner_pres = enr.groupby("id_student")["code_presentation"].nunique()
    n_pres_per_mod = first.groupby("id_student")["n_presentations"].max()

    def ids(mask):
        return set(pairs.loc[mask, "id_student"]) if len(pairs) else set()

    strict_ids = ids(pairs.get("level", pd.Series(dtype=int)) >= 2)
    l3_ids = ids(pairs.get("level", pd.Series(dtype=int)) == 3)
    adj_ids = ids(pairs.get("level", pd.Series(dtype=int)) == 1)
    conc_ids = ids(pairs.get("level", pd.Series(dtype=int)) == 0)
    ordered_ids = ids(pairs.get("level", pd.Series(dtype=int)) >= 1)
    multi_ids = set(per_learner_mods[per_learner_mods >= 2].index)

    completed_ids = set(enr.loc[enr.outcome_class == "completed", "id_student"])
    withdrawn_ids = set(enr.loc[enr.outcome_class == "withdrawn", "id_student"])
    lengths = d["courses"]["module_presentation_length"]
    max_len = int(lengths.max()) if len(lengths) else None

    trans, dist, rstats = repeat_tables(enr, first)

    s2 = pairs[pairs["level"] >= 2] if len(pairs) else pairs
    unknown_lead = int(s2["to_lead"].isna().sum()) if len(s2) else 0

    audit = {
        "1_total_enrolment_records": int(len(enr_all)),
        "2_total_unique_learners": int(enr_all["id_student"].nunique()),
        "2b_quarantined_learners_excluded_below": quality["quarantined_learners"],
        "3_learners_2plus_distinct_modules": int((per_learner_mods >= 2).sum()),
        "4_learners_3plus_distinct_modules": int((per_learner_mods >= 3).sum()),
        "5_learners_4plus_distinct_modules": int((per_learner_mods >= 4).sum()),
        "6_learners_multiple_presentations": int((per_learner_pres >= 2).sum()),
        "7a_learners_with_repeat_attempt_same_module": int((n_pres_per_mod >= 2).sum()),
        "7b_repeat_enrolment_rows_beyond_first": int(
            (first["n_presentations"] - 1).sum()),
        "7c_rows_with_num_of_prev_attempts_gt0": int(
            (enr["num_of_prev_attempts"] > 0).sum()),
        **rstats,
        "8a_learners_with_strict_sequential_pair": len(strict_ids),
        "8b_learners_with_only_ambiguous_adjacent_order": len(adj_ids - strict_ids),
        "8c_learners_with_concurrent_pair": len(conc_ids),
        "8d_multi_module_learners_with_only_concurrent_pairs": len(
            multi_ids - strict_ids - adj_ids),
        "8e_learners_with_pair_registered_after_prior_end_L3": len(l3_ids),
        "8f_strict_pairs_with_unknown_registration_lead": unknown_lead,
        "8g_learners_with_any_start_ordered_pair_L1plus": len(ordered_ids),
        "9_learners_with_a_completed_module": len(completed_ids),
        "10_learners_with_a_withdrawn_module": len(withdrawn_ids),
        "11_eligible_histories_strict_and_known_outcomes": int(
            len(_eligible_strict_known(pairs))),
        "max_module_presentation_length_days": max_len,
        "min_module_presentation_length_days": (int(lengths.min()) if len(lengths)
                                                 else None),
        "distinct_presentation_start_periods": int(enr_all["pkey"].nunique()),
        "max_possible_chain_length_all_steps_L2plus": max_possible_chain_length(
            enr_all["pkey"]),
        "assumption_two_step_days_lower_bound": two_step_days,
        "assumption_one_step_days_lower_bound": one_step_days,
    }
    audit["strict_gap_assumption_holds"] = bool(
        max_len is not None and max_len < two_step_days)

    pair_counts = _pair_table(pairs, min_support_count, len(strict_ids))
    c3 = chains(first, 3, 2, two_step_days, one_step_days)
    c3b = chains(first, 3, 3, two_step_days, one_step_days)
    chain3 = (pd.DataFrame([(" -> ".join(k), v, c3b.get(k, 0)) for k, v in c3.items()],
                           columns=["chain", "learners", "learners_level3"])
              .sort_values("learners", ascending=False)
              if c3 else pd.DataFrame(columns=["chain", "learners", "learners_level3"]))
    audit["12a_strict_ordered_pairs_with_support>=min"] = int(
        (pair_counts["learners"] >= min_support_count).sum()) if len(pair_counts) else 0
    audit["12b_strict_3chains_with_support>=min"] = int(
        (chain3["learners"] >= min_support_count).sum()) if len(chain3) else 0
    audit["12c_level3_ordered_pairs_with_support>=min"] = int(
        (pair_counts["learners_level3"] >= min_support_count).sum()
    ) if len(pair_counts) else 0
    audit["12d_level3_3chains_with_support>=min"] = int(
        (chain3["learners_level3"] >= min_support_count).sum()) if len(chain3) else 0
    audit["min_support_count_used"] = min_support_count

    sens = []
    for t in SENSITIVITY_TWO_STEP:
        p = apply_levels(raw_pairs, t, one_step_days)
        sens.append((t, p.loc[p["level"] >= 2, "id_student"].nunique() if len(p) else 0,
                     p.loc[p["level"] == 3, "id_student"].nunique() if len(p) else 0))
    sens = pd.DataFrame(sens, columns=["two_step_days_lower_bound",
                                       "learners_level2", "learners_level3"])

    conc = (pairs[pairs["level"] == 0]["concurrent_registration_order"]
            .value_counts().rename_axis("registration_day_comparison")
            .reset_index(name="concurrent_pairs") if len(pairs)
            else pd.DataFrame(columns=["registration_day_comparison",
                                       "concurrent_pairs"]))
    level_counts = (pairs["level"].map({0: "L0 concurrent", 1: "L1 ordered, not separated",
                                        2: "L2 strict (scheduled end before next start)",
                                        3: "L3 registered after prior end"})
                    .value_counts().rename_axis("evidence_level")
                    .reset_index(name="module_pairs") if len(pairs)
                    else pd.DataFrame(columns=["evidence_level", "module_pairs"]))
    offs = (enr.groupby("code_presentation")["date_registration"]
            .agg(["count", "min", "median", "max"]).reset_index()
            .rename(columns={"count": "n_with_date"}))
    offs["n_missing"] = enr.groupby("code_presentation")["date_registration"] \
        .apply(lambda s: int(s.isna().sum())).to_numpy()

    cl = (d["courses"].drop_duplicates(["code_module", "code_presentation"])
          [["code_module", "code_presentation", "module_presentation_length"]]
          .sort_values(["code_module", "code_presentation"]))
    lens = cl["module_presentation_length"].to_numpy(dtype=float)
    bound_rows = []
    for g in range(1, 5):
        mg = min_start_gap_days(g, two_step_days, one_step_days)
        bound_rows.append((g, mg, int((lens < mg).sum()), int(len(lens))))
    bound_tab = pd.DataFrame(bound_rows, columns=[
        "key_gap", "min_start_gap_days_used",
        "module_presentations_with_length_below_bound", "module_presentations_total"])
    sp = pairs[pairs["level"] >= 2] if len(pairs) else pairs
    if len(sp):
        basis_tab = (sp.groupby(["level", "from_end_basis", "from_outcome"])
                     .agg(module_pairs=("id_student", "size"),
                          learners=("id_student", "nunique")).reset_index())
    else:
        basis_tab = pd.DataFrame(columns=["level", "from_end_basis", "from_outcome",
                                          "module_pairs", "learners"])

    tables = {
        "course_lengths": cl,
        "length_vs_start_gap_bound": bound_tab,
        "level_by_end_basis_and_outcome": basis_tab,
        "modules_per_learner": per_learner_mods.value_counts().sort_index()
        .rename_axis("distinct_modules").reset_index(name="learners"),
        "outcome_distribution": enr["final_result"].fillna("MISSING").value_counts()
        .rename_axis("final_result").reset_index(name="enrolments"),
        "relationship_counts": pairs["relation"].value_counts()
        .rename_axis("relation").reset_index(name="module_pairs")
        if len(pairs) else pd.DataFrame(columns=["relation", "module_pairs"]),
        "chronology_evidence_levels": level_counts,
        "concurrent_registration_order": conc,
        "sensitivity_start_gap_assumption": sens,
        "registration_offsets_by_presentation": offs,
        "strict_ordered_pairs": pair_counts,
        "strict_3chains": chain3,
        "repeat_attempt_outcome_transitions": trans,
        "repeat_first_vs_later_distribution": dist,
        "duplicate_conflicts": extra["duplicate_conflicts"],
        "per_presentation_enrolments": enr.groupby(["code_module", "code_presentation"])
        .size().reset_index(name="enrolments"),
    }
    return audit, quality, tables


def _eligible_strict_known(pairs):
    """Learners with >=1 strict pair whose two modules both have KNOWN outcomes."""
    if pairs.empty:
        return []
    p = pairs[(pairs["level"] >= 2)
              & (pairs["from_outcome"] != "unknown") & (pairs["to_outcome"] != "unknown")]
    return p["id_student"].unique()


def _pair_table(pairs, min_support_count, n_strict_learners):
    cols = ["from_module", "to_module", "learners", "learners_level3",
            "support_of_strict_learners", "meets_min_support"]
    s = pairs[pairs["level"] >= 2] if len(pairs) else pairs
    if s.empty:
        return pd.DataFrame(columns=cols)
    t = s.groupby(["from_module", "to_module"])["id_student"].nunique() \
        .reset_index(name="learners")
    t3 = (s[s["level"] == 3].groupby(["from_module", "to_module"])["id_student"]
          .nunique().reset_index(name="learners_level3"))
    t = t.merge(t3, on=["from_module", "to_module"], how="left").fillna(
        {"learners_level3": 0})
    t["learners_level3"] = t["learners_level3"].astype(int)
    t = t.sort_values("learners", ascending=False)
    t["support_of_strict_learners"] = (t["learners"] / max(n_strict_learners, 1)).round(4)
    t["meets_min_support"] = t["learners"] >= min_support_count
    return t[cols]


# --------------------------------------------------------------------------
# Verdict: a HEURISTIC INDICATOR, never an automatic rejection
# --------------------------------------------------------------------------
def verdict(audit: dict, min_strict_learners: int = 500, min_pairs: int = 3) -> dict:
    n = audit["8a_learners_with_strict_sequential_pair"]
    p = audit["12a_strict_ordered_pairs_with_support>=min"]
    reasons = []
    if not audit["strict_gap_assumption_holds"]:
        reasons.append("Longest presentation is not shorter than the assumed "
                       "two-step lower bound: the Level-2 rule is NOT safe.")
    if n < min_strict_learners:
        reasons.append(f"Only {n} learners have a strict (L2) sequential pair "
                       f"(heuristic indicator {min_strict_learners}).")
    if p < min_pairs:
        reasons.append(f"Only {p} ordered module pairs reach the minimum support "
                       f"(heuristic indicator {min_pairs}).")
    # NOTE: the label strings are kept for compatibility with the existing tests;
    # they describe heuristic flags only.
    status = "LIMITED_OR_FAILED" if reasons else "FEASIBLE_FOR_PHASE_2"
    return {"status": status, "reasons": reasons,
            "automatic_rejection": False,
            "decision_authority": "human review of the evidence below",
            "note": "These thresholds are heuristic indicators, not statistical "
                    "standards and not automatic rejection rules. The label only "
                    "says whether any indicator was raised. Read the evidence "
                    "tables and limitations, then decide. Never manufacture "
                    "sequences or infer dropout labels to pass the audit."}


def evidence_text(audit, quality, tables) -> list[str]:
    a = audit
    L = [
        "### What the data actually supports",
        f"- Learners analysed: {a['2_total_unique_learners'] - a['2b_quarantined_learners_excluded_below']} "
        f"of {a['2_total_unique_learners']} ({a['2b_quarantined_learners_excluded_below']} "
        "quarantined for conflicting duplicate records).",
        f"- Learners with 2+ distinct modules: {a['3_learners_2plus_distinct_modules']}; "
        f"with a start-ordered pair (L1+): {a['8g_learners_with_any_start_ordered_pair_L1plus']}; "
        f"strict L2: {a['8a_learners_with_strict_sequential_pair']}; "
        f"registered-after-prior-end L3: {a['8e_learners_with_pair_registered_after_prior_end_L3']}.",
        f"- Concurrent-only multi-module learners: "
        f"{a['8d_multi_module_learners_with_only_concurrent_pairs']} (not sequences).",
        f"- Repeat attempts: {a['7a_learners_with_repeat_attempt_same_module']} learners; "
        f"first outcome differs from last in {a['7g_repeat_learner_modules_first_ne_last_outcome']} "
        f"of {a['7f_repeat_learner_modules_total']} repeated learner-modules.",
        "",
        "### Limitations (always apply, whatever the numbers)",
        "- Exact calendar start dates are undisclosed. Registration order across "
        "different presentations CANNOT be reconstructed; only presentation start "
        "order is known.",
        "- Within one presentation, date_registration is comparable, but registration "
        "order is not study order for concurrent modules.",
        "- Completion dates are not recorded for Pass/Fail/Distinction. Levels L2/L3 "
        "are conservative INFERENCES from scheduled length and month-level start "
        f"facts (assumed lower bounds: {a['assumption_two_step_days_lower_bound']} "
        f"days per two steps, {a['assumption_one_step_days_lower_bound']} per single "
        "step). See the sensitivity table.",
        "- Only seven modules exist, so the catalogue of possible sequences is small "
        "by construction.",
        "- A step's outcome is the FIRST-attempt outcome; later attempts are reported "
        "separately and do not create new steps.",
        "- Missing outcomes are 'unknown', never dropout. Fail is not Withdrawn.",
        "- L3 compares registration for the later module with the earlier module's "
        "SCHEDULED end (Pass/Fail/Distinction) or FORMAL withdrawal date "
        "(Withdrawn). Actual completion dates and result-release dates are not in "
        "OULAD, so L3 does not show the earlier result was known at registration. "
        "See level_by_end_basis_and_outcome.",
        f"- Only {a['distinct_presentation_start_periods']} presentation start "
        f"periods exist. The longest chain in which EVERY step is L2+ can have at "
        f"most {a['max_possible_chain_length_all_steps_L2plus']} modules, so longer "
        "all-strict sequences cannot exist by construction.",
        "- L3 only exists for learners who enrolled in a later module (survivorship); "
        "learners whose first attempt predates the data window are left-censored.",
        "- A claim of 'registered for B after A's scheduled end / exit' is supported "
        "only at L3; L2 supports 'scheduled to follow'. Phase 2 must state which "
        "level it uses.",
    ]
    return L


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def df_to_md(df: pd.DataFrame) -> str:
    """Tiny markdown table writer (avoids the optional 'tabulate' dependency)."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in row) + " |"
              for row in df.itertuples(index=False)]
    return "\n".join(lines)


def write_outputs(audit, quality, tables, verd, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    (out / "audit_summary.json").write_text(json.dumps(
        {"audit": audit, "data_quality": quality, "verdict": verd},
        indent=2, default=int))
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False)

    md = ["# OULAD Feasibility Audit (auto-generated, revision 2)\n",
          "All numbers were computed from the CSV files supplied; nothing is "
          "hard-coded.\n",
          f"## Heuristic indicator: **{verd['status']}** (not an automatic decision)\n"]
    md += [f"- {r}" for r in verd["reasons"]] or ["- No heuristic indicator raised."]
    md += [f"\n_{verd['note']}_\n"]
    md += ["\n## Evidence and limitations\n"] + evidence_text(audit, quality, tables)
    md += ["\n## Measurements\n", "| Measurement | Value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in audit.items()]
    md += ["\n## Data-quality and duplicate checks\n", "| Check | Value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in quality.items()]
    for name in ["duplicate_conflicts", "modules_per_learner", "outcome_distribution",
                 "course_lengths", "length_vs_start_gap_bound",
                 "chronology_evidence_levels", "level_by_end_basis_and_outcome",
                 "relationship_counts",
                 "concurrent_registration_order", "sensitivity_start_gap_assumption",
                 "registration_offsets_by_presentation",
                 "repeat_attempt_outcome_transitions",
                 "repeat_first_vs_later_distribution",
                 "strict_ordered_pairs", "strict_3chains"]:
        md += [f"\n## {name}\n",
               df_to_md(tables[name].head(25)) if len(tables[name]) else "_empty_"]
    (out / "audit_report.md").write_text("\n".join(md))

    try:                                  # charts are optional
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        t = tables["modules_per_learner"]
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.bar(t["distinct_modules"].astype(str), t["learners"], color="#2563eb")
        ax.set_xlabel("Distinct modules per learner"); ax.set_ylabel("Learners")
        ax.set_title("Learners by number of distinct modules"); ax.set_yscale("log")
        fig.tight_layout(); fig.savefig(out / "chart_modules_per_learner.png", dpi=150)
        plt.close(fig)
        t = tables["chronology_evidence_levels"]
        if len(t):
            fig, ax = plt.subplots(figsize=(8, 4))
            ax.barh(t["evidence_level"], t["module_pairs"], color="#0d9488")
            ax.set_title("Module-pair chronology evidence levels")
            ax.set_xlabel("Learner-module pairs")
            fig.tight_layout(); fig.savefig(out / "chart_relationships.png", dpi=150)
            plt.close(fig)
    except Exception as exc:              # noqa: BLE001
        print("chart generation skipped:", exc)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=Path("outputs/audit"))
    ap.add_argument("--min-support-count", type=int, default=10)
    ap.add_argument("--two-step-days", type=int, default=TWO_STEP_DAYS)
    ap.add_argument("--one-step-days", type=int, default=ONE_STEP_DAYS)
    a = ap.parse_args()

    d = load_raw(a.data_dir)
    problems = validate_schema(d)
    if problems:
        raise SystemExit("Schema problems: " + "; ".join(problems))
    audit, quality, tables = run_audit(d, a.min_support_count, a.two_step_days,
                                       a.one_step_days)
    verd = verdict(audit)
    write_outputs(audit, quality, tables, verd, a.out_dir)
    print(json.dumps({"audit": audit, "verdict": verd}, indent=2, default=int))
    print(f"\nReport written to {a.out_dir / 'audit_report.md'}")


if __name__ == "__main__":
    main()
