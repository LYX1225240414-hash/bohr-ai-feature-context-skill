#!/usr/bin/env python3
"""Initialise one case: locate the docx and candidate list, extract paragraphs,
match every candidate to its paragraph/offsets, and write a judgments skeleton.

Usage:
  python3 init_case.py --input /input --out-dir /app/work

Outputs in --out-dir:
  doc.json                 paragraphs + highlighted spans (from extract_docx)
  doc_dump.txt             readable paragraph dump with paragraph numbers
  candidates.auto.json     candidate list matched to paragraphs/offsets
  judgments.template.json  skeleton to fill in (one entry per candidate)
  scope_hint.txt           raw author scope / locked requirements found in inputs

Pure standard library; deterministic; no network, no clock, no randomness.
"""
import argparse
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import extract_docx as ex  # noqa: E402

ID_TOKEN = re.compile(r'^[A-Za-z]{1,4}\d{0,3}[-–—]\d{1,3}$')
ID_ANY = re.compile(r'([A-Za-z]{1,4}\d{0,3}[-–—]\d{1,3})')
ID_KEYS = ("candidate_id", "candidateId", "cid", "id", "编号", "候选编号", "候选ID")
TEXT_KEYS = ("anchor_text", "anchorText", "anchor", "text", "quote", "sentence",
             "span", "expression", "表达", "句子", "片段", "原文", "候选文本", "内容")
CAND_NAME_HINTS = ("candidate", "候选", "flag", "清单", "list")
SCOPE_NAME_HINTS = ("scope", "lock", "range", "requirement", "范围", "锁定", "要求", "编辑")
SCOPE_KEYS = ("scope", "edit_scope", "locked", "locked_text", "locked_requirements",
              "requirements", "constraints", "author_scope", "edit_range", "编辑范围")


def read_text(path, limit=2 * 1024 * 1024):
    with open(path, "rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def clean_anchor(s):
    s = (s or "").strip()
    for a, b in (("\"", "\""), ("'", "'"), ("“", "”"), ("‘", "’"), ("`", "`")):
        if len(s) >= 2 and s.startswith(a) and s.endswith(b):
            s = s[1:-1].strip()
    return s


def parse_candidates_json(obj, fname):
    out = []

    def walk(o):
        if isinstance(o, dict):
            cid = None
            for k in ID_KEYS:
                v = o.get(k)
                if isinstance(v, str) and ID_TOKEN.match(v.strip()):
                    cid = v.strip()
                    break
            if cid:
                txt = ""
                for k in TEXT_KEYS:
                    v = o.get(k)
                    if isinstance(v, str) and v.strip():
                        txt = v.strip()
                        break
                out.append({"candidate_id": cid, "anchor_text": clean_anchor(txt), "source_file": fname})
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            m = ID_ANY.search(o)
            if m and len(o) <= 600:
                cid = m.group(1)
                rest = o[m.end():].strip(" \t:：-–—|,，、)）]】")
                if len(rest) >= 2 and not rest.startswith(("至", "到", "~", "—")):
                    out.append({"candidate_id": cid, "anchor_text": clean_anchor(rest[:400]), "source_file": fname})

    walk(obj)
    return out


def parse_candidates_csv(text, fname, delim):
    out = []
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    except Exception:
        return out
    if not rows:
        return out
    id_col = txt_col = None
    header = [c.strip().lower() for c in rows[0]]
    for i, c in enumerate(header):
        if id_col is None and any(k in c for k in ("id", "编号", "candidate", "候选")):
            id_col = i
        if txt_col is None and any(k in c for k in ("text", "anchor", "quote", "句", "表达", "片段", "内容", "原文")):
            txt_col = i
    start = 0
    if id_col is not None:
        start = 1
    else:
        id_col = 0
    for row in rows[start:]:
        if not row or id_col >= len(row):
            continue
        cell = row[id_col].strip()
        if ID_TOKEN.match(cell):
            txt = row[txt_col].strip() if (txt_col is not None and txt_col < len(row)) else ""
            out.append({"candidate_id": cell, "anchor_text": clean_anchor(txt), "source_file": fname})
    return out


def parse_candidates_text(text, fname):
    out = []
    line_re = re.compile(r'^\s*(?:[-*•>|]\s*)?(?:\[|\()?\s*([A-Za-z]{1,4}\d{0,3}[-–—]\d{1,3})\s*(?:\]|\))?\s*(?:[:：\-–—|,，、]|\s)\s*(.+)$')
    for line in text.splitlines():
        m = line_re.match(line)
        if not m:
            continue
        cid, rest = m.group(1), m.group(2).strip()
        if len(rest) < 2 or rest.startswith(("至", "到", "~", "—")):
            continue
        out.append({"candidate_id": cid, "anchor_text": clean_anchor(rest[:400]), "source_file": fname})
    return out


def collect_candidates(input_dir, skip_paths):
    files = []
    for base, dirs, names in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
        for fn in names:
            p = os.path.join(base, fn)
            if os.path.abspath(p) in skip_paths:
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".json", ".csv", ".tsv", ".txt", ".md"):
                files.append(p)
    prio = {".json": 0, ".csv": 1, ".tsv": 1, ".md": 2, ".txt": 3}
    files.sort(key=lambda p: (prio.get(os.path.splitext(p)[1].lower(), 9), os.path.basename(p).lower()))
    entries = []
    for p in files:
        fn = os.path.basename(p)
        low = fn.lower()
        if any(k in low for k in SCOPE_NAME_HINTS):
            continue
        ext = os.path.splitext(fn)[1].lower()
        raw = read_text(p)
        if raw is None or not raw.strip():
            continue
        got = []
        if ext == ".json":
            try:
                got = parse_candidates_json(json.loads(raw), fn)
            except Exception:
                got = []
        elif ext in (".csv", ".tsv"):
            got = parse_candidates_csv(raw, fn, "," if ext == ".csv" else "\t")
        else:
            if any(k in low for k in CAND_NAME_HINTS):
                got = parse_candidates_text(raw, fn)
        if got:
            entries.extend(got)
    # dedupe: prefer first non-empty anchor, keep input order
    result = []
    seen = {}
    for e in entries:
        cid = e["candidate_id"]
        if cid in seen:
            old = seen[cid]
            if not old.get("anchor_text") and e.get("anchor_text"):
                old["anchor_text"] = e["anchor_text"]
            continue
        rec = dict(e)
        seen[cid] = rec
        result.append(rec)
    return result, [os.path.basename(p) for p in files]


def collect_scope_hint(input_dir, case_obj, skip_paths):
    chunks = []
    if isinstance(case_obj, dict):
        for k in SCOPE_KEYS:
            if k in case_obj and case_obj[k] not in (None, "", [], {}):
                val = case_obj[k]
                s = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
                chunks.append("## from case json key: %s\n%s" % (k, s[:4000]))
    for base, dirs, names in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
        for fn in sorted(names):
            p = os.path.join(base, fn)
            if os.path.abspath(p) in skip_paths:
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".md", ".txt", ".json"):
                continue
            low = fn.lower()
            if any(k in low for k in SCOPE_NAME_HINTS) or "common" in low:
                raw = read_text(p, limit=200000)
                if raw and raw.strip():
                    chunks.append("## file: %s\n%s" % (fn, raw.strip()[:4000]))
    return "\n\n".join(chunks)


def match_candidates(entries, doc):
    paragraphs = doc.get("paragraphs", [])
    all_spans = []
    for p in paragraphs:
        for h in p["highlighted_spans"]:
            all_spans.append({"paragraph_index": p["index"], "start": h["start"], "end": h["end"],
                              "text": h["text"]})
    matched = []
    for i, e in enumerate(entries):
        cid = e["candidate_id"]
        anchor = e.get("anchor_text") or ""
        rec = {"candidate_id": cid, "anchor_text": anchor, "paragraph_index": None,
               "start": None, "end": None, "highlighted": False,
               "match_count": 0, "matched_by": "unmatched"}
        if anchor:
            hits = []
            for p in paragraphs:
                txt = p["text"]
                pos = txt.find(anchor)
                while pos != -1:
                    hit = {"paragraph_index": p["index"], "start": pos, "end": pos + len(anchor)}
                    hit["highlighted"] = any(
                        h["start"] < hit["end"] and hit["start"] < h["end"] for h in p["highlighted_spans"])
                    hits.append(hit)
                    pos = txt.find(anchor, pos + 1)
            rec["match_count"] = len(hits)
            if hits:
                hits_sorted = sorted(hits, key=lambda h: (0 if h["highlighted"] else 1, h["paragraph_index"], h["start"]))
                best = hits_sorted[0]
                rec.update({"paragraph_index": best["paragraph_index"], "start": best["start"],
                            "end": best["end"], "highlighted": best["highlighted"], "matched_by": "anchor_text"})
                matched.append(rec)
                continue
            span_hits = [s for s in all_spans if s["text"] == anchor]
            if span_hits:
                s = span_hits[0]
                rec.update({"paragraph_index": s["paragraph_index"], "start": s["start"], "end": s["end"],
                            "highlighted": True, "match_count": len(span_hits), "matched_by": "highlight_text"})
                matched.append(rec)
                continue
        if not anchor and entries and len(entries) == len(all_spans):
            s = all_spans[i]
            rec.update({"anchor_text": s["text"], "paragraph_index": s["paragraph_index"], "start": s["start"],
                        "end": s["end"], "highlighted": True, "match_count": 1, "matched_by": "highlight_order"})
            matched.append(rec)
            continue
        matched.append(rec)
    return matched


def find_case_json(input_dir):
    for name in ("case.json", "input.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            return p
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="input directory or case.json path")
    ap.add_argument("--out-dir", default=".", help="work directory for doc.json etc.")
    ap.add_argument("--docx", help="explicit docx path (overrides auto-discovery)")
    args = ap.parse_args()
    input_path = os.path.abspath(args.input)
    if os.path.isfile(input_path):
        input_dir = os.path.dirname(input_path)
        case_json = input_path
    else:
        input_dir = input_path
        case_json = find_case_json(input_dir)
    case_obj = {}
    if case_json and os.path.isfile(case_json):
        try:
            with open(case_json, encoding="utf-8") as f:
                case_obj = json.load(f)
        except Exception:
            case_obj = {}
    case_id = None
    if isinstance(case_obj, dict):
        for k in ("case_id", "caseId", "id", "case"):
            v = case_obj.get(k)
            if isinstance(v, str) and v.strip():
                case_id = v.strip()
                break
    if not case_id:
        m = re.search(r'(C\d{1,2}|P\d{1,2})', os.path.basename(input_dir))
        if m:
            case_id = m.group(1)

    os.makedirs(args.out_dir, exist_ok=True)
    docx_path = args.docx
    all_docx = []
    if not docx_path:
        docx_path, all_docx = ex.find_docx(input_dir)
    if docx_path and os.path.isfile(docx_path):
        doc = ex.extract_docx(docx_path)
        doc["docx_candidates"] = [os.path.basename(p) for p in (all_docx or [docx_path])]
    else:
        doc = {"docx": None, "docx_path": None, "paragraph_count": 0, "highlight_count": 0,
               "text_chars": 0, "paragraphs": [], "docx_candidates": []}
    doc_out = os.path.join(args.out_dir, "doc.json")
    dump_out = os.path.join(args.out_dir, "doc_dump.txt")
    with open(doc_out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(dump_out, "w", encoding="utf-8", newline="\n") as f:
        f.write(ex.format_dump(doc) + "\n")

    skip = set()
    if docx_path:
        skip.add(os.path.abspath(docx_path))
    entries, scanned = collect_candidates(input_dir, skip)
    if case_id and entries:
        pref = [e for e in entries if e["candidate_id"].startswith(case_id + "-")]
        if pref:
            entries = pref
    matched = match_candidates(entries, doc)
    cand_out = os.path.join(args.out_dir, "candidates.auto.json")
    cand_obj = {
        "case_id": case_id,
        "docx_file": doc.get("docx"),
        "paragraphs_total": doc.get("paragraph_count", 0),
        "highlights_total": doc.get("highlight_count", 0),
        "count": len(matched),
        "matched": sum(1 for c in matched if c["paragraph_index"] is not None),
        "unmatched": [c["candidate_id"] for c in matched if c["paragraph_index"] is None],
        "source_files": sorted(set(c.get("source_file") for c in entries)),
        "scanned_files": scanned,
        "candidates": matched,
    }
    with open(cand_out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cand_obj, f, ensure_ascii=False, indent=2)
        f.write("\n")

    template = {"case_id": case_id, "uncertainties": [], "judgments": []}
    for c in matched:
        template["judgments"].append({
            "candidate_id": c["candidate_id"],
            "paragraph_index": c["paragraph_index"],
            "anchor_text": c["anchor_text"],
            "feature_type": "",
            "observed_feature": "",
            "decision": "",
            "context_function": "",
            "evidence": {
                "quote": "",
                "paragraph_index": c["paragraph_index"],
                "context_quote": "",
                "context_paragraph_index": None,
            },
            "protected_info": "",
            "handling_direction": "",
            "confidence": "",
        })
    tmpl_out = os.path.join(args.out_dir, "judgments.template.json")
    with open(tmpl_out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(template, f, ensure_ascii=False, indent=2)
        f.write("\n")

    scope_text = collect_scope_hint(input_dir, case_obj, skip)
    scope_out = os.path.join(args.out_dir, "scope_hint.txt")
    with open(scope_out, "w", encoding="utf-8", newline="\n") as f:
        f.write(scope_text + ("\n" if scope_text else ""))

    print(json.dumps({
        "case_id": case_id,
        "input_dir": input_dir,
        "docx": os.path.basename(docx_path) if docx_path else None,
        "paragraphs": doc.get("paragraph_count", 0),
        "highlights": doc.get("highlight_count", 0),
        "candidates": len(matched),
        "matched": cand_obj["matched"],
        "unmatched": cand_obj["unmatched"],
        "files": {"doc_json": doc_out, "dump": dump_out, "candidates": cand_out,
                  "template": tmpl_out, "scope_hint": scope_out},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
