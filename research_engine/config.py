"""Single place for every research-engine parameter (documented in README_RESEARCH.md)."""
from __future__ import annotations

from dataclasses import asdict, dataclass

ENGINE_VERSION = "1.0.0"


@dataclass
class ResearchConfig:
    # --- sequence mining ---------------------------------------------------
    min_support_count: int = 10        # absolute number of learners (same as Phase 1)
    max_pattern_len: int = 4           # PrefixSpan depth (OULAD structurally allows 2)
    levels: tuple = (2, 3)             # chronology evidence levels analysed
    primary_level: int = 3             # level the dashboard shows by default
    # --- chronology assumptions (see oulad_audit.py docstring) ---------------
    two_step_days: int = 335
    one_step_days: int = 90
    # --- statistics ----------------------------------------------------------
    wilson_z: float = 1.96             # 95 % Wilson interval
    # --- clustering ----------------------------------------------------------
    cluster_k_min: int = 2
    cluster_k_max: int = 8
    cluster_stability_seeds: int = 5
    silhouette_sample: int = 5000
    random_state: int = 42
    # --- evaluation ----------------------------------------------------------
    cv_folds: int = 5
    include_vle: bool = False          # studentVle.csv is ~450 MB; off by default

    def to_dict(self) -> dict:
        d = asdict(self)
        d["levels"] = list(self.levels)
        return d
