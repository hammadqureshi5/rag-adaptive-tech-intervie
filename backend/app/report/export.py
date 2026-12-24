"""PDF and CSV exports of a finished interview. Formats stored numbers; computes none."""
from __future__ import annotations

import csv
import io
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from app.models.schemas import AnswerRecord, Report

VERDICTS = {"confirmed": "Confirmed", "overstated": "Overstated", "understated": "Understated",
            "not_claimed": "Not claimed", "insufficient_evidence": "Not enough evidence"}
SOURCES = {"bank": "Bank", "generated": "Generated", "bank_fallback": "Bank (fallback)"}
UNCALIBRATED = ("Scores are uncalibrated: they show raw text similarity and have not been matched "
                "to the scale human experts use.")


def _cell(value) -> object:
    """Stop spreadsheets from running candidate text as a formula."""
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return "" if value is None else round(value, 4) if isinstance(value, float) else value


def _csv(header: list[str], rows: list[list]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")  # the BOM makes Excel read UTF-8


def skills_csv(report: Report) -> bytes:
    return _csv(
        ["interview_id", "skill", "status", "requirement", "weight", "questions", "mean_score", "evidence_estimate",
         "p0", "p_final", "final_tier", "claimed_level", "demonstrated_level", "verdict"],
        [[report.session_id, s.display, s.status, s.requirement, s.weight, s.questions, s.mean_score,
          s.evidence_estimate, s.p0, s.p_final, s.final_tier, s.claimed_level, s.demonstrated_level, s.verdict]
         for s in report.skills])


def answers_csv(report: Report, answers: list[AnswerRecord]) -> bytes:
    return _csv(
        ["interview_id", "number", "question_id", "skill", "tier", "source", "question", "answer", "raw_score", "score",
         "calibrated", "key_points_covered", "key_points", "p_before", "p_after", "tier_after", "elapsed_s", "late"],
        [[report.session_id, n, a.question.id, a.question.skill, a.question.tier, a.question.source, a.question.text,
          a.answer, a.result.raw, a.result.score, a.result.calibrated, sum(k.covered for k in a.result.key_points),
          len(a.result.key_points), a.p_before, a.p_after, a.tier_after, a.elapsed_s, a.late]
         for n, a in enumerate(answers, start=1)])


@lru_cache
def _fonts() -> tuple[str, str]:
    """A Unicode font from the system if there is one (Helvetica covers Western European text only)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for folder, regular, bold in ((Path("C:/Windows/Fonts"), "arial.ttf", "arialbd.ttf"),
                                  (Path("/usr/share/fonts/truetype/dejavu"), "DejaVuSans.ttf", "DejaVuSans-Bold.ttf")):
        if (folder / regular).exists() and (folder / bold).exists():
            pdfmetrics.registerFont(TTFont("Body", folder / regular))
            pdfmetrics.registerFont(TTFont("Body-Bold", folder / bold))
            return "Body", "Body-Bold"
    return "Helvetica", "Helvetica-Bold"


def report_pdf(report: Report, answers: list[AnswerRecord], label: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _fonts()
    green, grey, line = colors.HexColor("#235c4e"), colors.HexColor("#56615c"), colors.HexColor("#d8d7cd")
    body = ParagraphStyle("body", fontName=regular, fontSize=9.5, leading=13.5, splitLongWords=1)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=11, textColor=grey)
    head = ParagraphStyle("head", parent=body, fontName=bold, fontSize=8, leading=11)
    title = ParagraphStyle("title", parent=body, fontName=bold, fontSize=18, leading=23)
    h2 = ParagraphStyle("h2", parent=body, fontName=bold, fontSize=12.5, leading=17, spaceBefore=14, spaceAfter=5)
    question = ParagraphStyle("question", parent=body, fontName=bold, spaceBefore=11, spaceAfter=3, keepWithNext=1)

    def p(text: object, style=body) -> Paragraph:
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)

    names = {s.key: s.display for s in report.skills}
    number = lambda v: "-" if v is None else f"{v:.2f}"
    other_label, other = (("Fit from the answers only", report.fit_score_evidence_only) if report.fit_estimate == "p_t"
                          else ("Fit including the CV-based start", report.fit_score_p_t))
    fit = "-" if report.fit_score is None else f"{report.fit_score:.0f} / 100"
    story = [p(report.title, title), p(f"{label}   |   {report.seniority} level   |   {len(answers)} questions answered", small),
             Spacer(1, 5 * mm), p(f"Job fit: {fit}", ParagraphStyle("fit", parent=title, textColor=green)),
             p(f"Covers {report.jd_weight_coverage:.0%} of the job's weighted skills. "
               f"{other_label}: {'-' if other is None else f'{other:.0f}'} / 100.", small)]
    if not report.calibrated:
        story.append(p(UNCALIBRATED, small))
    rows = [[p(t, head) for t in ("Skill", "Need", "Questions", "Answers only", "P (final)", "Claimed", "Shown", "Verdict")]]
    rows += [[p(s.display), p(s.requirement), p(s.questions), p(number(s.evidence_estimate)), p(number(s.p_final)),
              p(s.claimed_level or "-"), p(s.demonstrated_level or "-"), p(VERDICTS[s.verdict])]
             for s in report.skills if s.weight > 0 or s.questions]
    table = Table(rows, colWidths=[w * mm for w in (32, 19, 19, 18, 17, 24, 24, 27)], repeatRows=1)
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    story += [p("Skills", h2), table, p("Feedback", h2), p(report.feedback.summary)]
    for item in report.feedback.items:
        story += [Spacer(1, 2 * mm), p(item.skill, ParagraphStyle("skill", parent=body, fontName=bold)), p(item.feedback)]
    story.append(p("Transcript", h2))
    for n, a in enumerate(answers, start=1):
        story += [p(f"{n}. {a.question.text}", question),
                  p(f"{names[a.question.skill]}   |   tier {a.question.tier}   |   {SOURCES[a.question.source]}   |   "
                    f"score {a.result.score:.2f}{'   |   late' if a.late else ''}", small),
                  Spacer(1, 1.5 * mm), p(a.answer.strip() or "(no answer)"), Spacer(1, 1.5 * mm)]
        story += [p(f"{'Covered' if k.covered else 'Missed'} ({k.similarity:.2f}): {k.text}", small)
                  for k in a.result.key_points]

    def footer(canvas, doc) -> None:
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(grey)
        canvas.drawString(18 * mm, 10 * mm, f"{label}. Automated scoring; for review by a person.")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=16 * mm,
                      bottomMargin=18 * mm, title=f"{report.title}: {label}",
                      author="Adaptive interview system").build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
