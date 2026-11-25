"""
READ-ONLY access to the research engine's outputs (outputs/research/*).
There is deliberately no write method: platform activity can never alter research results.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

BOOL_COLS = ("frequent", "recommendation_eligible", "meets_min_support", "chosen")


def records(df: pd.DataFrame) -> list[dict]:
    if df is None or len(df) == 0:
        return []
    return df.astype(object).where(df.notna(), None).to_dict("records")


class ResearchStore:
    def __init__(self, directory):
        self.dir = Path(directory)
        self._cache: dict = {}

    # -- low level ---------------------------------------------------------
    def _path(self, name):
        return self.dir / name

    def _csv(self, name) -> pd.DataFrame:
        p = self._path(name)
        if not p.exists():
            return pd.DataFrame()
        key = (name, p.stat().st_mtime_ns)
        if key not in self._cache:
            try:
                df = pd.read_csv(p)
            except pd.errors.EmptyDataError:
                df = pd.DataFrame()
            for c in BOOL_COLS:
                if c in df.columns:
                    df[c] = df[c].map(lambda v: str(v).strip().lower() == "true")
            self._cache[key] = df
        return self._cache[key]

    def _json(self, name) -> dict:
        p = self._path(name)
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    # -- status ------------------------------------------------------------
    def available(self) -> bool:
        return bool(self.summary()) and bool(self.levels_available())

    def levels_available(self) -> list[int]:
        return [lv for lv in (2, 3) if self._path(f"sequences_L{lv}.csv").exists()]

    def summary(self):
        return self._json("research_summary.json")

    def manifest(self):
        return self._json("manifest.json")

    def preprocessing(self):
        return self._json("preprocessing_report.json")

    def primary_level(self) -> int:
        lv = self.summary().get("primary_level", 3)
        return lv if lv in self.levels_available() else (self.levels_available() or [3])[-1]

    def resolve_level(self, requested) -> int:
        try:
            lv = int(requested)
        except (TypeError, ValueError):
            return self.primary_level()
        return lv if lv in self.levels_available() else self.primary_level()

    # -- tables ------------------------------------------------------------
    def patterns(self, level): return self._csv(f"sequences_L{level}.csv")
    def ranked(self, level): return self._csv(f"ranked_sequences_L{level}.csv")
    def popularity(self): return self._csv("popularity_baseline.csv")
    def compare(self, level): return self._csv(f"popularity_vs_sequences_L{level}.csv")
    def evaluation(self, level): return self._csv(f"evaluation_next_module_L{level}.csv")
    def cluster_profiles(self): return self._csv("cluster_profiles.csv")
    def cluster_validity(self): return self._csv("cluster_validity.csv")
    def cluster_distribution(self): return self._csv("cluster_distribution.csv")
    def catalogue(self): return self._csv("module_catalogue.csv")
    def association(self): return self._csv("association_concurrent_pairs.csv")

    def withdrawal_ranked(self, level) -> pd.DataFrame:
        p = self.patterns(level)
        if p.empty or "rank_withdrawal" not in p.columns:
            return pd.DataFrame()
        return p[p["rank_withdrawal"].notna() & p["frequent"]].sort_values("rank_withdrawal")

    def level_summary(self, level) -> dict:
        return self.summary().get("levels", {}).get(f"L{level}", {})

    def baseline_pc(self, level):
        return (self.level_summary(level).get("baseline", {}).get("prefix_completed", {}) or {}).get("p_completed")

    def output_listing(self):
        rows = []
        if self.dir.exists():
            for p in sorted(self.dir.iterdir()):
                n = None
                if p.suffix == ".csv":
                    try:
                        n = max(sum(1 for _ in open(p, "rb")) - 1, 0)
                    except OSError:
                        n = None
                rows.append({"name": p.name, "size_kb": round(p.stat().st_size / 1024, 1), "rows": n})
        return rows
