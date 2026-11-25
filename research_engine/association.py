"""
Association mining (Unit VI): CONCURRENT co-enrolment rules.
A basket = the set of modules one learner registered for in ONE presentation.
These rules describe modules studied together; they are NOT sequences and are kept
apart from the sequential results. support/confidence/lift use baskets as the unit.
"""
from __future__ import annotations

import itertools
from collections import Counter

import pandas as pd

COLS = ["antecedent", "consequent", "pair_baskets", "support", "confidence", "lift",
        "baskets_total", "meets_min_support"]


def concurrent_pair_rules(enr: pd.DataFrame, min_support_count: int = 10) -> pd.DataFrame:
    baskets = (enr.groupby(["id_student", "code_presentation"])["code_module"]
               .apply(lambda s: tuple(sorted(set(s)))))
    n = len(baskets)
    single, pair = Counter(), Counter()
    for b in baskets:
        single.update(b)
        pair.update(itertools.combinations(b, 2))
    rows = []
    for (a, b), c in pair.items():
        for x, y in ((a, b), (b, a)):
            rows.append({"antecedent": x, "consequent": y, "pair_baskets": c,
                         "support": c / n, "confidence": c / single[x],
                         "lift": (c / single[x]) / (single[y] / n),
                         "baskets_total": n, "meets_min_support": c >= min_support_count})
    df = pd.DataFrame(rows, columns=COLS)
    return df.sort_values(["lift", "pair_baskets"], ascending=False).reset_index(drop=True) if len(df) else df
