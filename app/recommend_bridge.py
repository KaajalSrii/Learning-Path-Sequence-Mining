"""Connects a student's completed modules to the research engine's recommendation logic.
The student's history is only a QUERY; nothing from the platform is ever written back to research data."""
from __future__ import annotations

from research_engine.recommend import popularity_fallback, recommend_next


def recommendations_for(store, ctx: dict, completed: set, enrolled: set) -> dict:
    patterns = store.patterns(ctx["level"])
    rec = recommend_next(patterns, completed, exclude=enrolled, min_support=ctx.get("min_support") or 10,
                         baseline_pc=ctx.get("baseline_pc"))
    if not completed and rec["status"] != "ok":
        rec["message"] = ("You have not completed a module on this platform yet, so nothing can be personalised. "
                          "The general historical pathways below are the same for every learner.")
        rec["status"] = "no_history"
    rec["fallback"] = (popularity_fallback(store.popularity(), exclude=enrolled)
                       if rec["status"] != "ok" and len(store.popularity()) else [])
    return rec
