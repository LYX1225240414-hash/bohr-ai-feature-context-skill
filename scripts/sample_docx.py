#!/usr/bin/env python3
"""Build a minimal valid .docx from a markup text file (for reproducible sample tests).

Markup format: one paragraph per non-empty line; text inside the markers
U+27E6 / U+27E7 (double square brackets) becomes a yellow-highlighted run.

Usage:
  python3 sample_docx.py --markup doc_markup.txt --out sample.docx

Pure standard library (zipfile). The generated .docx is a test input only and is
never stored inside the submitted skill bundle.
"""
import argparse
import os
import sys
import zipfile
from xml.sax.saxutils import escape

HL_OPEN = "\u27e6"
HL_CLOSE = "\u27e7"

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

DOC_HEAD = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body>"""

DOC_TAIL = """<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>
</w:body></w:document>"""


def parse_markup(text):
    paragraphs = []
    for line in text.splitlines():
        line = line.rstrip("\r")
        if not line.strip():
            continue
        runs = []
        buf = []
        highlighted = False

        def flush():
            if buf:
                runs.append(("".join(buf), highlighted))
                buf.clear()

        i = 0
        while i < len(line):
            ch = line[i]
            if ch == HL_OPEN:
                flush()
                highlighted = True
            elif ch == HL_CLOSE:
                flush()
                highlighted = False
            else:
                buf.append(ch)
            i += 1
        flush()
        paragraphs.append(runs)
    return paragraphs


def build_docx(markup_text, out_path):
    paragraphs = parse_markup(markup_text)
    body = []
    for runs in paragraphs:
        parts = ["<w:p>"]
        for txt, hl in runs:
            rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
            parts.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, escape(txt)))
        parts.append("</w:p>")
        body.append("".join(parts))
    document = DOC_HEAD + "".join(body) + DOC_TAIL
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", document)
    return len(paragraphs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--markup", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(args.markup, encoding="utf-8") as f:
        text = f.read()
    n = build_docx(text, args.out)
    print("docx written: %s paragraphs=%d" % (args.out, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
