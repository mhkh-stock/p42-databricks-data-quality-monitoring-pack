#!/usr/bin/env python3
"""Render docs/method.md as docs/method.pdf (P42).

Minimal Markdown rendering: '# ' -> H1, '## ' -> H2, '- ' / numbered
lines -> bullets, indented code lines kept monospace, blank line ->
spacer. The .md is the source of truth; this script only lays it out.

Run: python3 src/build_method.py   (after docs/method.md exists)
Output: docs/method.pdf
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Paragraph, Preformatted, SimpleDocTemplate,
                                Spacer)

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "docs" / "method.md"
OUT = ROOT / "docs" / "method.pdf"

styles = getSampleStyleSheet()
H1 = styles["Heading1"]
H2 = styles["Heading2"]
BODY = styles["BodyText"]
CODE = styles["Code"]
CODE.fontSize = 8.5
CODE.leading = 11


def main():
    doc = SimpleDocTemplate(str(OUT), pagesize=A4,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            leftMargin=16 * mm, rightMargin=16 * mm,
                            title="P42 - Method (SAMPLE)",
                            author="Muhammad Hashir")
    story = []
    in_code = False
    for raw in MD.read_text().splitlines():
        line = raw.rstrip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            story.append(Preformatted(line, CODE))
            continue
        if line.startswith("# "):
            story.append(Paragraph(line[2:], H1))
        elif line.startswith("## "):
            story.append(Paragraph(line[3:], H2))
        elif line.startswith("- "):
            story.append(Paragraph("&bull; " + line[2:], BODY))
        elif line == "":
            story.append(Spacer(1, 2 * mm))
        else:
            story.append(Paragraph(line.replace("&", "&amp;")
                                   .replace("<", "&lt;"), BODY))
    doc.build(story)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
