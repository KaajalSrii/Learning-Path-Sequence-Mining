"""
Constraint-aware PrefixSpan for cross-module learning paths  (Unit VI)
=====================================================================
PrefixSpan (Pei et al., 2001) grows frequent sequential patterns by pattern-growth:
take a frequent prefix, build its *projected database* (for every learner, where the
prefix ends), count which items can extend it, and recurse on the frequent ones.

Two adaptations make it valid for this project:

1. Each learner has at most ONE record per module (repeat attempts were collapsed
   earlier), so a module-sequence has a unique embedding in a learner's history.
2. A step i -> j is allowed only if the chronology audit classified it as at least
   evidence level L (L2/L3).  Concurrent or merely 'adjacent' pairs are NEVER chained,
   so no order is invented. This acts like a gap constraint inside PrefixSpan; the
   anti-monotone property still holds (an extension cannot be more frequent than its
   prefix), so pruning is exact.  tests/ verifies it against brute-force enumeration.

Input  db[learner] = (modules, succ)
         modules : list of module codes (one per record)
         succ    : dict record_index -> list of record_index (allowed next steps)
Output list of (pattern_tuple, {learner: path_of_record_indices})
"""
from __future__ import annotations

from collections import defaultdict


def mine(db: dict, min_support: int = 1, max_len: int = 4):
    """Return every pattern supported by >= min_support distinct learners."""
    min_support = max(1, int(min_support))
    out: list = []

    proj1: dict = defaultdict(dict)
    for lid, (mods, _succ) in db.items():
        for i, m in enumerate(mods):
            proj1[m][lid] = (i,)

    def grow(prefix: tuple, proj: dict):
        out.append((prefix, proj))
        if len(prefix) >= max_len:
            return
        cand: dict = defaultdict(dict)
        for lid, path in proj.items():
            mods, succ = db[lid]
            for j in succ.get(path[-1], ()):
                cand[mods[j]].setdefault(lid, path + (j,))
        for item in sorted(cand):
            if len(cand[item]) >= min_support:
                grow(prefix + (item,), cand[item])

    for item in sorted(proj1):
        if len(proj1[item]) >= min_support:
            grow((item,), proj1[item])
    return out


def brute_force(db: dict, min_support: int = 1, max_len: int = 4) -> dict:
    """Reference implementation used only by the tests: enumerate every path."""
    counts: dict = defaultdict(set)

    def dfs(lid, mods, succ, path):
        counts[tuple(mods[i] for i in path)].add(lid)
        if len(path) >= max_len:
            return
        for j in succ.get(path[-1], ()):
            dfs(lid, mods, succ, path + (j,))

    for lid, (mods, succ) in db.items():
        for i in range(len(mods)):
            dfs(lid, mods, succ, (i,))
    return {p: len(s) for p, s in counts.items() if len(s) >= max(1, min_support)}
