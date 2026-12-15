#!/usr/bin/env python3
"""Extract paragraphs and highlighted spans from a .docx with the Python standard library.

Usage:
  python3 extract_docx.py --docx /input/C01.docx --out /app/work/doc.json --dump /app/work/doc_dump.txt
  python3 extract_docx.py --input /input --out /app/work/doc.json --dump /app/work/doc_dump.txt

Pure standard library (zipfile + xml.etree). No network, no clock, no randomness.
"""
import argparse
import json
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"


def _run_text(run):
    parts = []
    for ch in run:
        if ch.tag == W + "t":
            parts.append(ch.text or "")
        elif ch.tag == W + "tab":
            parts.append("\t")
        elif ch.tag == W + "br":
            parts.append("\n")
        elif ch.tag == W + "noBreakHyphen":
            parts.append("-")
    return "".join(parts)


def _run_color(run):
    rpr = run.find(W + "rPr")
    if rpr is None:
        return None
    hl = rpr.find(W + "highlight")
    if hl is not None:
        val = hl.get(W + "val")
        return val if val else "highlight"
    shd = rpr.find(W + "shd")
    if shd is not None:
        fill = shd.get(W + "fill")
        if fill and fill.lower() not in ("auto", "ffffff", "none"):
            return "shd:" + fill
    return None


def _style(p):
    ppr = p.find(W + "pPr")
    if ppr is None:
        return "", False
    st = ppr.find(W + "pStyle")
    style = st.get(W + "val") or "" if st is not None else ""
    numbered = ppr.find(W + "numPr") is not None
    return style, numbered


def extract_docx(path):
    if not os.path.isfile(path):
        raise FileNotFoundError("docx not found: %s" % path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if "word/document.xml" not in names:
            raise ValueError("not a valid docx (missing word/document.xml): %s" % path)
        xml_bytes = z.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(W + "body")
    if body is None:
        body = root
    paragraphs = []
    for p in body.iter(W + "p"):
        buf = []
        pos = 0
        spans = []

        def visit(el):
            nonlocal pos
            if el.tag == W + "r":
                txt = _run_text(el)
                if txt:
                    start = pos
                    pos += len(txt)
                    buf.append(txt)
                    color = _run_color(el)
                    if color and color.lower() != "none":
                        spans.append({
                            "text": txt,
                            "start": start,
                            "end": pos,
                            "color": color,
                        })
                return
            for child in el:
                visit(child)

        visit(p)
        text = "".join(buf)
        style, numbered = _style(p)
        paragraphs.append({
            "index": len(paragraphs) + 1,
            "style": style,
            "numbered": numbered,
            "text": text,
            "highlighted_spans": spans,
        })
    doc = {
        "docx": os.path.basename(path),
        "docx_path": path.replace("\\", "/"),
        "paragraph_count": len(paragraphs),
        "highlight_count": sum(len(p["highlighted_spans"]) for p in paragraphs),
        "text_chars": sum(len(p["text"]) for p in paragraphs),
        "paragraphs": paragraphs,
    }
    return doc


def format_dump(doc):
    lines = [
        "# docx: %s" % doc.get("docx"),
        "# paragraphs: %d  highlights: %d  chars: %d" % (
            doc.get("paragraph_count", 0), doc.get("highlight_count", 0), doc.get("text_chars", 0)),
        "",
    ]
    for p in doc.get("paragraphs", []):
        tags = []
        if p.get("style"):
            tags.append("style=" + p["style"])
        if p.get("numbered"):
            tags.append("numbered")
        lines.append("[P%03d] %s" % (p["index"], " ".join(tags)))
        for h in p.get("highlighted_spans", []):
            lines.append("  highlight[%d:%d] %s" % (h["start"], h["end"], h["text"]))
        lines.append(p["text"])
        lines.append("")
    return "\n".join(lines)


def find_docx(input_dir):
    found = []
    for base, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
        for fn in files:
            if fn.lower().endswith(".docx") and not fn.startswith("~$"):
                found.append(os.path.join(base, fn))
    found.sort()
    if not found:
        return None, []
    preferred = [f for f in found if any(k in f.replace("\\", "/").lower() for k in ("原稿", "manuscript", "source", "case", "input"))]
    return (preferred[0] if preferred else found[0]), found


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--docx", help="path to the .docx file")
    ap.add_argument("--input", help="directory to search for the first .docx")
    ap.add_argument("--out", default="doc.json", help="output JSON path")
    ap.add_argument("--dump", default="doc_dump.txt", help="output readable dump path")
    args = ap.parse_args()
    path = args.docx
    if not path:
        if not args.input:
            print("ERROR: give --docx or --input", file=sys.stderr)
            return 2
        path, all_docx = find_docx(args.input)
        if not path:
            print("ERROR: no .docx found under %s" % args.input, file=sys.stderr)
            return 2
    try:
        doc = extract_docx(path)
    except Exception as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(args.dump, "w", encoding="utf-8", newline="\n") as f:
        f.write(format_dump(doc) + "\n")
    print(json.dumps({
        "docx": doc["docx"],
        "paragraphs": doc["paragraph_count"],
        "highlights": doc["highlight_count"],
        "text_chars": doc["text_chars"],
        "doc_json": args.out,
        "dump": args.dump,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
