"""Generate the project report (Word) from the REAL research outputs.
   python tools/make_report.py --research-dir outputs/research --out submission/Project_Report.docx [--test-log pytest_output.txt]"""
from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from tools._common import (NAVY, OBJECTIVES, PROBLEM, TITLE, headline, load, make_charts, num, pct)

NAVY_RGB = RGBColor(0x0B, 0x25, 0x45)


def shade(cell, hex_):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hex_)
    tcPr.append(shd)


def table(doc, header, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(header)); t.style = "Table Grid"
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]; c.text = ""; run = c.paragraphs[0].add_run(h); run.bold = True; run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(255, 255, 255); shade(c, "0B2545")
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = ""; run = cells[i].paragraphs[0].add_run(str(v)); run.font.size = Pt(9)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    doc.add_paragraph()
    return t


def page_numbers(doc):
    p = doc.sections[0].footer.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    for tag, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), tag)
        else:
            el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = txt
        run._r.append(el)


def bullets(doc, items):
    for t in items:
        doc.add_paragraph(t, style="List Bullet")


def build(data, out: Path, test_log: str | None):
    charts = make_charts(data, out.parent / "report_figures")
    doc = Document()
    s = doc.sections[0]; s.left_margin = s.right_margin = Cm(2.3); s.top_margin = s.bottom_margin = Cm(2.2)
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(11)
    for name, size in (("Heading 1", 18), ("Heading 2", 14), ("Heading 3", 12)):
        h = doc.styles[name]; h.font.name = "Georgia"; h.font.size = Pt(size); h.font.color.rgb = NAVY_RGB
    page_numbers(doc)
    S, prim = data["summary"], data["primary"]
    d = S["dataset"]

    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = t.add_run(TITLE); r.font.size = Pt(28); r.font.name = "Georgia"; r.font.color.rgb = NAVY_RGB; r.bold = True
    doc.add_paragraph("B.Tech Computer Science and Engineering (Artificial Intelligence and Machine Learning), third year")
    doc.add_paragraph("Inspired by Smart India Hackathon 2026, PS ID SIH26075, Capacity Connect (Ministry of Earth Sciences)")
    doc.add_paragraph("Student name: ____________________    Roll number: ____________________    Supervisor: ____________________")
    doc.add_page_break()

    doc.add_heading("1. Problem statement and objectives", 1)
    doc.add_paragraph(f"\u201c{PROBLEM}\u201d")
    doc.add_paragraph("Objectives (as prescribed):")
    for i, o in enumerate(OBJECTIVES, 1):
        doc.add_paragraph(f"{i}. {o}")
    doc.add_paragraph("Techniques: sequential pattern mining over enrolment histories and outcome-conditioned lift. Baseline (mandatory): "
                      "course popularity ordering. Deliverable: Learning Path Dashboard. Syllabus coverage: Unit II (preprocessing, scaling, "
                      "feature engineering), Unit V (cluster validity and evaluation) and Unit VI (association and sequence mining).")

    doc.add_heading("2. Summary of findings", 1)
    bullets(doc, headline(data))

    doc.add_heading("3. Dataset", 1)
    doc.add_paragraph("The Open University Learning Analytics Dataset (OULAD) is a public, anonymised dataset of Open University students, "
                      "modules and outcomes. Module codes are anonymised, so only the codes (AAA to GGG) are used and no course names are invented.")
    table(doc, ["Measure", "Value"], [["Enrolment records", f"{d['enrolment_records']:,}"], ["Unique learners", f"{d['unique_learners']:,}"],
                                      ["Modules", d["modules"]], ["Presentation start periods", d["presentation_start_periods"]],
                                      ["Learners quarantined (conflicting duplicate records)", d["quarantined_learners"]]], [9, 5])
    doc.add_paragraph("Outcome definitions: Pass and Distinction are completion; Withdrawn is explicit withdrawal; Fail is a separate outcome and is not "
                      "treated as withdrawal; missing or unrecognised outcomes are unknown and are never treated as dropout.")

    doc.add_heading("4. Methodology", 1)
    doc.add_heading("4.1 Preprocessing and feature engineering (Unit II)", 2)
    prep = data["prep"]
    bullets(doc, prep.get("treatments", []))
    doc.add_paragraph(f"Withdrawn records without an unregistration date: {prep.get('withdrawn_without_unregistration_date')}. "
                      f"{prep.get('withdrawn_without_date_treatment', '')}. Fail records with an unregistration date: "
                      f"{prep.get('fail_with_unregistration_date')}. {prep.get('fail_with_date_treatment', '')}.")
    doc.add_heading("4.2 Chronology", 2)
    doc.add_paragraph("OULAD publishes presentation codes (B starts in February, J in October) and registration dates relative to each "
                      "presentation's own start, but not calendar dates. Registration order across presentations therefore cannot be reconstructed. "
                      "Pairs of different modules are graded: L0 concurrent (same presentation, never ordered); L1 ordered but not separated (the "
                      "earlier module may still be running); L2 the earlier module is scheduled to end before the later one starts; L3 the learner also "
                      "registered for the later module after the earlier module's scheduled end or formal withdrawal date. The inference uses lower "
                      "bounds on the start gap of 335 days per two half-year steps and 90 days per single step, derived from month-level facts only. "
                      "Repeated attempts at a module never form separate steps; the step outcome is the first-attempt outcome.")
    doc.add_heading("4.3 Sequential pattern mining and outcome-conditioned metrics (Unit VI)", 2)
    doc.add_paragraph("A constraint-aware PrefixSpan grows frequent sequences by pattern growth. A step may be chained only if the chronology grade "
                      "is at least the analysed level, so concurrent modules are never given an invented order. The implementation is verified against "
                      "brute-force enumeration in the test suite. For a pattern ending in module B, among eligible learners with known outcomes:")
    bullets(doc, ["Support = learners following the pattern (count and share of eligible learners).",
                  "Confidence = completed / learners following the pattern.",
                  "Completion lift = confidence / completion rate across all analysable steps at the same level.",
                  "Withdrawal association = withdrawn / learners following the pattern, with withdrawal lift against the average withdrawal rate; Fail is reported separately.",
                  "A prefix-completed variant restricts to learners who completed the earlier module; a module-baseline lift compares with the completion rate of the same final module.",
                  "Safeguards: a minimum support count, 95% Wilson intervals, Fisher exact tests with Benjamini-Hochberg correction, and a conservative ranking score (lift from the lower interval bound)."])
    doc.add_heading("4.4 Popularity baseline", 2)
    doc.add_paragraph("Modules are ranked by the number of unique learners enrolled. Popularity measures what many learners chose, not what led to completion, so it is the baseline against which sequence results and recommendations are compared.")
    doc.add_heading("4.5 Clustering and validity (Unit V)", 2)
    doc.add_paragraph("Learner-level features (history size, repeat attempts, completion and withdrawal rates, registration lead time, studied credits and, when available, assessment performance) are median-imputed where missing and scaled with StandardScaler. "
                      "K-Means (n_init = 10) is fitted for a range of k and evaluated with WCSS, silhouette, Davies-Bouldin and Calinski-Harabasz; k is the highest silhouette, and stability is the mean Adjusted Rand Index across seeds. Identifiers are never used as features.")

    doc.add_heading("5. Results", 1)
    doc.add_heading("5.1 Popularity baseline", 2)
    pop = data["popularity"]
    table(doc, ["Rank", "Module", "Unique learners", "Share of learners"],
          [[int(r.popularity_rank), r.code_module, f"{int(r.n_learners):,}", pct(r.share_of_learners, 1)] for r in pop.itertuples()], [2, 3, 4, 4])
    if "popularity" in charts:
        doc.add_picture(str(charts["popularity"]), width=Cm(12))
    for lv in data["levels"]:
        r = data[f"ranked{lv}"]
        doc.add_heading(f"5.{2 + data['levels'].index(lv)} Ranked sequences at chronology level L{lv}" + (" (primary)" if lv == prim else ""), 2)
        if len(r) == 0:
            doc.add_paragraph("No ordered sequence reached the minimum support at this level.")
            continue
        table(doc, ["Rank", "Sequence", "Learners", "Support", "Conf.", "Lift", "Withdrawal", "Wd. lift", "Fail", "q"],
              [[int(x.rank), x.pattern, int(x.support_count), pct(x.support_rel, 1), pct(x.confidence_completion), num(x.lift_completion),
                pct(x.withdrawal_rate), num(x.withdrawal_lift), pct(x.failure_rate), num(x.q_completion, 3)] for x in r.itertuples()],
              [1.0, 2.6, 1.5, 1.4, 1.8, 1.1, 1.8, 1.3, 1.1, 1.1])
    if "lift" in charts:
        doc.add_picture(str(charts["lift"]), width=Cm(12))
    if "withdrawal" in charts:
        doc.add_picture(str(charts["withdrawal"]), width=Cm(12))
    doc.add_heading("5.4 Sequences compared with popularity", 2)
    lv = prim if f"compare{prim}" in data else data["levels"][-1]
    cmp_ = data[f"compare{lv}"]
    table(doc, ["Module", "Popularity rank", "Learners", "Best sequence ending here", "Confidence"],
          [[r.code_module, int(r.popularity_rank), f"{int(r.n_learners):,}", r.best_sequence if isinstance(r.best_sequence, str) else "none with enough learners",
            pct(r.best_sequence_confidence)] for r in cmp_.itertuples()])
    ev = data[f"eval{lv}"]
    if len(ev):
        doc.add_paragraph(f"Offline next-module prediction (learner-level cross-validation, level L{lv}). Hit@k means the module actually taken next is in the top k. This measures agreement with history, not completion benefit.")
        table(doc, ["Method", "Test instances", "Coverage", "Hit@1", "Hit@3"],
              [[r.method, r.n_test_instances, pct(r.coverage), pct(r.hit_at_1), pct(r.hit_at_3)] for r in ev.itertuples()])
    doc.add_heading("5.5 Learner clusters and validity", 2)
    v = data["validity"]
    if len(v):
        table(doc, ["k", "WCSS", "Silhouette", "Davies-Bouldin", "Calinski-Harabasz", "Chosen"],
              [[int(r.k), f"{r.wcss:.0f}", f"{r.silhouette:.3f}", f"{r.davies_bouldin:.3f}", f"{r.calinski_harabasz:.0f}", "yes" if str(r.chosen).lower() == "true" else ""] for r in v.itertuples()])
        if "validity" in charts:
            doc.add_picture(str(charts["validity"]), width=Cm(15))
        table(doc, ["Cluster", "Label", "Learners", "What stands out"],
              [[int(r.cluster), r.label, f"{int(r.size):,}", r.interpretation] for r in data["profiles"].itertuples()], [1.6, 4, 2.2, 8])
    a = data["assoc"]
    a = a[a["meets_min_support"].astype(str).str.lower() == "true"].head(8) if len(a) else a
    doc.add_heading("5.6 Concurrent co-enrolment association rules", 2)
    doc.add_paragraph("Modules studied in the same presentation. These are not sequences and are kept separate.")
    if len(a):
        table(doc, ["Rule", "Baskets", "Support", "Confidence", "Lift"], [[f"{r.antecedent} with {r.consequent}", int(r.pair_baskets), pct(r.support, 1), pct(r.confidence), num(r.lift)] for r in a.itertuples()])
    else:
        doc.add_paragraph("No concurrent pair met the minimum support.")

    doc.add_heading("6. System design", 1)
    doc.add_paragraph("The research engine (Python, pandas, scikit-learn, SciPy) writes aggregated, learner-free outputs. A Flask web application with an SQLite database reads those outputs read-only, so platform activity can never change the research results. "
                      "Four role-based dashboards (student, teacher, institution, administrator) are enforced on the backend. The student dashboard includes Learning Path Discovery with evidence-labelled next-module suggestions and a separately labelled popularity fallback. "
                      "Security measures: salted PBKDF2 password hashing, signed sessions, CSRF tokens, rate limiting, upload validation by extension, content signature and size, content-security-policy headers, and an activity log. A floating assistant uses Gemini through the server when a key is configured and a built-in FAQ otherwise.")

    doc.add_heading("7. Testing", 1)
    doc.add_paragraph("Automated tests cover the audit logic, the research engine (hand-verified metrics, PrefixSpan against brute force, clustering validity, recommendation logic, an end-to-end pipeline run), and the application (authentication, CSRF, role-based access, uploads, ownership, certificates, research integration, chatbot, security headers). "
                      "Run: python -m pytest tests -q.")
    if test_log and Path(test_log).exists():
        doc.add_paragraph("Recorded test output:")
        p = doc.add_paragraph(Path(test_log).read_text(encoding="utf-8", errors="replace")[-3000:]); p.runs[0].font.name = "Consolas"; p.runs[0].font.size = Pt(8)
    else:
        doc.add_paragraph("Paste your own pytest output here (or rerun with --test-log).")

    doc.add_heading("8. Limitations", 1)
    bullets(doc, S.get("limitations", []))
    doc.add_heading("9. Conclusion", 1)
    doc.add_paragraph("This project mines ordered module sequences from historical OULAD enrolments, ranks them by outcome-conditioned lift with explicit denominators and safeguards, and compares them with the mandatory popularity baseline. "
                      "Because OULAD has few modules and four presentation start periods, the sequences are ordered pairs and the evidence is limited; the findings in Section 2 should be read as associations, not causes.")
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--research-dir", default="outputs/research"); ap.add_argument("--out", default="submission/Project_Report.docx")
    ap.add_argument("--test-log")
    a = ap.parse_args()
    build(load(a.research_dir), Path(a.out), a.test_log)
    print("Report written to", a.out)


if __name__ == "__main__":
    main()
