"""Generate the project presentation (PowerPoint) from the REAL research outputs.
   python tools/make_presentation.py --research-dir outputs/research --out submission/Project_Presentation.pptx"""
from __future__ import annotations

import argparse
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from tools._common import OBJECTIVES, PROBLEM, TITLE, headline, load, make_charts, num, pct

C = {k: RGBColor.from_string(v) for k, v in dict(navy="0B2545", royal="1E4FD6", teal="0F9A8E", amber="D99A06",
                                                  ivory="FBF8F0", slate="5B6B82", white="FFFFFF", ink="1B2A41", soft="E8ECF2").items()}
W, H = Inches(13.333), Inches(7.5)


def bg(slide, color):
    f = slide.background.fill; f.solid(); f.fore_color.rgb = color


def tb(slide, x, y, w, h, text, size=16, bold=False, color=None, font="Calibri", align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    s = slide.shapes.add_textbox(x, y, w, h); tf = s.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    lines = text if isinstance(text, list) else [text]
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align; p.space_after = Pt(6)
        r = p.add_run(); r.text = ln; r.font.size = Pt(size); r.font.bold = bold; r.font.name = font
        r.font.color.rgb = color or C["ink"]
    return s


def box(slide, x, y, w, h, fill, text="", size=14, color=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, bold=False):
    s = slide.shapes.add_shape(shape, x, y, w, h); s.fill.solid(); s.fill.fore_color.rgb = fill; s.line.fill.background()
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.08
    tf = s.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0.12)
    if text:
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER; r = p.add_run(); r.text = text
        r.font.size = Pt(size); r.font.bold = bold; r.font.name = "Calibri"; r.font.color.rgb = color or C["white"]
    return s


def title(slide, text, sub=None):
    tb(slide, Inches(0.7), Inches(0.45), Inches(12), Inches(0.9), text, 30, True, C["navy"], "Georgia")
    if sub:
        tb(slide, Inches(0.7), Inches(1.25), Inches(12), Inches(0.5), sub, 16, False, C["slate"])


def footer(slide, n):
    tb(slide, Inches(12.2), Inches(7.0), Inches(0.9), Inches(0.35), str(n), 11, False, C["slate"], align=PP_ALIGN.RIGHT)


def table(slide, x, y, w, header, rows, col_w, size=11, row_h=0.36):
    shp = slide.shapes.add_table(len(rows) + 1, len(header), x, y, w, Inches(row_h * (len(rows) + 1)))
    t = shp.table
    for i, cw in enumerate(col_w):
        t.columns[i].width = Emu(int(w * cw / sum(col_w)))
    for ri, row in enumerate([header] + rows):
        for ci, v in enumerate(row):
            c = t.cell(ri, ci); c.text = ""; p = c.text_frame.paragraphs[0]; r = p.add_run(); r.text = str(v)
            r.font.size = Pt(size); r.font.name = "Calibri"; r.font.bold = ri == 0
            r.font.color.rgb = C["white"] if ri == 0 else C["ink"]
            c.fill.solid(); c.fill.fore_color.rgb = C["navy"] if ri == 0 else (C["white"] if ri % 2 else C["soft"])
            c.margin_top = c.margin_bottom = Inches(0.03)
    return t


def build(data, out: Path):
    ch = make_charts(data, out.parent / "presentation_figures")
    prs = Presentation(); prs.slide_width, prs.slide_height = W, H
    blank = prs.slide_layouts[6]
    S, prim = data["summary"], data["primary"]
    d = S["dataset"]
    lv = prim if f"ranked{prim}" in data else data["levels"][-1]
    n = 0

    def new(color=None):
        nonlocal n
        n += 1; s = prs.slides.add_slide(blank); bg(s, color or C["ivory"]); return s

    s = new(C["navy"])
    tb(s, Inches(0.9), Inches(2.1), Inches(11.5), Inches(2.2), TITLE, 44, True, C["white"], "Georgia")
    tb(s, Inches(0.9), Inches(4.5), Inches(11), Inches(0.5), "B.Tech CSE (AIML), third year  |  Unit II, Unit V, Unit VI", 20, False, RGBColor.from_string("CDD8EA"))
    tb(s, Inches(0.9), Inches(5.1), Inches(11), Inches(0.5), "Inspired by SIH 2026, PS ID SIH26075: Capacity Connect, Ministry of Earth Sciences", 16, False, RGBColor.from_string("9FB1CF"))
    box(s, Inches(0.9), Inches(1.5), Inches(1.2), Inches(0.12), C["amber"], shape=MSO_SHAPE.RECTANGLE)

    s = new(); title(s, "The problem and what we set out to do")
    box(s, Inches(0.7), Inches(1.7), Inches(5.6), Inches(4.6), C["navy"], "")
    tb(s, Inches(1.0), Inches(2.0), Inches(5.0), Inches(4.0), ["\u201c" + PROBLEM + "\u201d"], 24, False, C["white"], "Georgia", anchor=MSO_ANCHOR.MIDDLE)
    for i, o in enumerate(OBJECTIVES):
        box(s, Inches(6.8), Inches(1.7 + i * 1.55), Inches(0.6), Inches(0.6), C["amber"], str(i + 1), 20, C["ink"], MSO_SHAPE.OVAL, True)
        tb(s, Inches(7.6), Inches(1.65 + i * 1.55), Inches(5.2), Inches(1.4), o, 18)
    footer(s, n)

    s = new(); title(s, "Real data: the OULAD dataset", "Open University Learning Analytics Dataset. Public and anonymised; module codes only, no course names invented.")
    for i, (big, lab) in enumerate([(f"{d['enrolment_records']:,}", "enrolment records"), (f"{d['unique_learners']:,}", "unique learners"),
                                     (str(d["modules"]), "modules"), (str(d["presentation_start_periods"]), "presentation start periods")]):
        x = Inches(0.7 + i * 3.1)
        tb(s, x, Inches(2.4), Inches(2.9), Inches(1.1), big, 44, True, C["royal"], "Georgia")
        tb(s, x, Inches(3.5), Inches(2.9), Inches(0.6), lab, 16, False, C["slate"])
    tb(s, Inches(0.7), Inches(4.7), Inches(11.8), Inches(1.9),
       ["Outcomes: Pass and Distinction = completed. Withdrawn = explicit withdrawal. Fail is separate and is not withdrawal. Missing outcomes are unknown, never dropout.",
        f"Data quality: {d['quarantined_learners']} learner(s) quarantined for conflicting duplicate records; repeated attempts never become extra steps."], 17)
    footer(s, n)

    s = new(); title(s, "The research pipeline")
    steps = [("Preprocess", "Unit II\nclean, dedupe, scale", C["navy"]), ("Chronology", "grade every module pair\nL0 to L3", C["royal"]),
             ("PrefixSpan", "Unit VI\nordered module sequences", C["teal"]), ("Outcome metrics", "support, confidence,\nlift, withdrawal", C["amber"]),
             ("Dashboard", "4 roles,\nevidence-labelled", C["navy"])]
    for i, (a, b, col) in enumerate(steps):
        x = Inches(0.6 + i * 2.5)
        box(s, x, Inches(2.3), Inches(2.2), Inches(1.0), col, a, 18, C["ink"] if col == C["amber"] else C["white"], bold=True)
        tb(s, x, Inches(3.45), Inches(2.2), Inches(1.0), b.split("\n"), 14, False, C["slate"], align=PP_ALIGN.CENTER)
        if i < 4:
            box(s, x + Inches(2.22), Inches(2.65), Inches(0.26), Inches(0.3), C["slate"], shape=MSO_SHAPE.RIGHT_ARROW)
    tb(s, Inches(0.7), Inches(5.0), Inches(12), Inches(1.5),
       ["Baseline: course popularity ordering.   Clustering and validity (Unit V) run separately on learners.",
        "The web application reads the outputs read-only, so platform activity can never change the research results."], 17)
    footer(s, n)

    s = new(); title(s, "Only defensible chronology becomes a sequence", "OULAD gives presentation codes and relative dates, not calendar dates.")
    levels = [("L0", "Concurrent: same presentation. Never ordered.", C["slate"]), ("L1", "Ordered, but the earlier module may still be running.", C["slate"]),
              ("L2", "Earlier module scheduled to end before the later one starts.", C["royal"]),
              ("L3", "L2, and the learner registered after the earlier module's scheduled end or withdrawal date.", C["teal"])]
    for i, (a, b, col) in enumerate(levels):
        y = Inches(2.0 + i * 1.1)
        box(s, Inches(0.8), y, Inches(1.0), Inches(0.85), col, a, 24, C["white"], bold=True)
        tb(s, Inches(2.0), y, Inches(10.5), Inches(0.85), b, 19, anchor=MSO_ANCHOR.MIDDLE)
    tb(s, Inches(0.8), Inches(6.45), Inches(11.8), Inches(0.5), "Only L2 and L3 steps are chained. Repeats are one step; its outcome is the first attempt.", 15, False, C["slate"])
    footer(s, n)

    s = new(); title(s, "Four measures, every denominator explicit")
    defs = [("Support", "learners following the sequence, and their share of eligible learners"), ("Confidence", "completed / learners following the sequence"),
            ("Completion lift", "confidence / average completion rate at the same level"), ("Withdrawal association", "withdrawn / learners following it, versus the average; Fail kept separate")]
    for i, (a, b) in enumerate(defs):
        x = Inches(0.7 + i * 3.1)
        box(s, x, Inches(2.0), Inches(2.9), Inches(0.8), [C["royal"], C["teal"], C["navy"], C["amber"]][i], a, 17, C["ink"] if i == 3 else C["white"], bold=True)
        tb(s, x, Inches(3.0), Inches(2.9), Inches(2.0), b, 16)
    tb(s, Inches(0.7), Inches(5.3), Inches(12), Inches(1.4), ["Safeguards: minimum support, 95% Wilson intervals, Fisher tests with Benjamini-Hochberg correction, conservative rank score.",
                                                              "Association only: no claim that a sequence causes completion."], 16, False, C["slate"])
    footer(s, n)

    s = new(); r = data[f"ranked{lv}"]
    title(s, f"Ranked sequences (level L{lv})", f"Associated with completion. {S['levels'][f'L{lv}']['n_eligible_learners']:,} eligible learners; minimum support {S['levels'][f'L{lv}']['min_support_count']}.")
    if len(r):
        table(s, Inches(0.7), Inches(1.9), Inches(11.9), ["Rank", "Sequence", "Learners", "Support", "Confidence", "Lift", "Withdrawal", "Wd. lift"],
              [[int(x.rank), x.pattern, int(x.support_count), pct(x.support_rel, 1), pct(x.confidence_completion), num(x.lift_completion), pct(x.withdrawal_rate), num(x.withdrawal_lift)] for x in r.head(8).itertuples()],
              [0.7, 2.6, 1.1, 1.1, 1.3, 0.9, 1.3, 1.0], 13, 0.45)
    else:
        tb(s, Inches(0.7), Inches(2.4), Inches(11.5), Inches(2), "No ordered sequence reached the minimum support at this level. That is itself a finding: the data limit what can be recommended.", 22)
    tb(s, Inches(0.7), Inches(6.3), Inches(12), Inches(0.5), "Lift above 1 means completion was more common than average after the sequence. Association, not cause.", 14, False, C["slate"])
    footer(s, n)

    s = new(); title(s, "Sequences versus the popularity baseline")
    if "popularity" in ch:
        s.shapes.add_picture(str(ch["popularity"]), Inches(0.5), Inches(1.6), width=Inches(6.2))
    if "lift" in ch:
        s.shapes.add_picture(str(ch["lift"]), Inches(6.7), Inches(1.6), width=Inches(6.2))
    ev = data[f"eval{lv}"]
    ln = [headline(data)[1] if len(headline(data)) > 1 else ""]
    if len(ev) and "method" in ev.columns and ev["hit_at_1"].notna().any():
        pop_ = ev[ev["method"] == "popularity"].iloc[0]; seq = ev[ev["method"] == "sequence_by_support"].iloc[0]
        ln = [f"Next-module prediction (cross-validated): popularity hit@1 {pct(pop_.hit_at_1)}; sequences hit@1 {pct(seq.hit_at_1)} with {pct(seq.coverage)} coverage."]
    tb(s, Inches(0.7), Inches(5.4), Inches(12), Inches(1.4), ln + ["Popularity says what many learners chose. It says nothing about what helped them finish."], 17)
    footer(s, n)

    s = new(); title(s, "Learner clusters (Unit V)")
    if "validity" in ch:
        s.shapes.add_picture(str(ch["validity"]), Inches(0.5), Inches(1.5), width=Inches(7.4))
    c = S.get("clustering", {})
    tb(s, Inches(8.2), Inches(1.6), Inches(4.7), Inches(2.6),
       [f"K-Means, k = {c.get('chosen_k')}", f"Silhouette {num(c.get('silhouette'), 3)}", f"Davies-Bouldin {num(c.get('davies_bouldin'), 3)}",
        f"Stability (ARI) {num(c.get('stability_ari'), 3)}"], 18)
    prof = data["profiles"]
    if len(prof):
        table(s, Inches(0.7), Inches(4.2), Inches(11.9), ["Cluster", "Label", "Learners", "What stands out"],
              [[int(x.cluster), x.label, f"{int(x.size):,}", x.interpretation] for x in prof.head(5).itertuples()], [0.8, 2.6, 1.1, 6.0], 11, 0.4)
    footer(s, n)

    s = new(); title(s, "One research source, four dashboards")
    roles = [("Student", ["Learning Path Discovery", "Next-module suggestions with evidence", "Progress, badges, certificates"], C["royal"]),
             ("Teacher", ["Content and video upload", "Assignments and grading", "Sequence Analytics"], C["teal"]),
             ("Institution", ["Members and offered modules", "Platform analytics", "Learning Path Insights"], C["navy"]),
             ("Administrator", ["Users and roles", "Research Engine Analytics", "Activity log and system"], C["amber"])]
    for i, (a, items, col) in enumerate(roles):
        x = Inches(0.6 + i * 3.1)
        box(s, x, Inches(1.9), Inches(2.9), Inches(0.7), col, a, 18, C["ink"] if col == C["amber"] else C["white"], bold=True)
        tb(s, x, Inches(2.8), Inches(2.9), Inches(2.5), items, 16)
    tb(s, Inches(0.7), Inches(5.6), Inches(12), Inches(1.2), ["Access control is enforced on the backend, not by hiding links. If evidence is too thin, the platform says so and shows the popularity ranking, clearly labelled as not a sequence recommendation."], 16, False, C["slate"])
    footer(s, n)

    s = new(); title(s, "Limitations we report openly")
    tb(s, Inches(0.7), Inches(1.7), Inches(12), Inches(5), ["\u2022 " + t for t in S.get("limitations", [])[:6]], 17)
    footer(s, n)

    s = new(C["navy"])
    tb(s, Inches(0.9), Inches(1.0), Inches(11.5), Inches(0.9), "What the data show", 34, True, C["white"], "Georgia")
    tb(s, Inches(0.9), Inches(2.1), Inches(11.5), Inches(4.2), headline(data)[:4], 19, False, RGBColor.from_string("E6ECF7"))
    tb(s, Inches(0.9), Inches(6.2), Inches(11.5), Inches(0.8), "Future work: a dataset with more modules and calendar dates would allow longer sequences and stronger chronology.", 15, False, RGBColor.from_string("9FB1CF"))
    prs.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--research-dir", default="outputs/research"); ap.add_argument("--out", default="submission/Project_Presentation.pptx")
    a = ap.parse_args()
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    build(load(a.research_dir), out)
    print("Presentation written to", out)


if __name__ == "__main__":
    main()
