#!/usr/bin/env python3
"""Independent verifier for the eight artifacts written by build_case.py.

Usage:
  python3 verify_outputs.py --out /app/output --docx /input/C01.docx
  python3 verify_outputs.py --out example/outputs/P01 --doc example/cases/P01/doc.json

Does NOT import any other script in this skill. Recomputes every count, hash,
offset and verbatim-evidence check from the artifacts and the source document.
Prints "problems: N" (N must be 0 for delivery); exit code 1 if N > 0.
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REQUIRED_FILES = ["result.json", "judgments.json", "report.md", "candidates.json",
                  "scope.json", "evidence.json", "run-log.json", "manifest.json"]
DECISIONS = {"应修改", "应保留"}
FEATURE_TYPES = {"comparison", "enumeration", "emphasis", "transition", "hedging",
                 "booster", "negation", "definition", "other"}
CONFIDENCE = {"high", "medium", "low"}


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def is_hex64(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def load_json(path, problems, label):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        problems.append("%s: invalid JSON (%s)" % (label, e))
        return None


def load_docx_paragraphs(path):
    with zipfile.ZipFile(path) as z:
        if "word/document.xml" not in z.namelist():
            raise ValueError("missing word/document.xml")
        xml_bytes = z.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(W + "body")
    if body is None:
        body = root
    out = {}
    for i, p in enumerate(body.iter(W + "p"), 1):
        buf = []

        def visit(el):
            if el.tag == W + "r":
                for ch in el:
                    if ch.tag == W + "t":
                        buf.append(ch.text or "")
                    elif ch.tag == W + "tab":
                        buf.append("\t")
                    elif ch.tag == W + "br":
                        buf.append("\n")
                    elif ch.tag == W + "noBreakHyphen":
                        buf.append("-")
                return
            for child in el:
                visit(child)

        visit(p)
        out[i] = "".join(buf)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--docx", default=None)
    ap.add_argument("--doc", default=None)
    args = ap.parse_args()
    out = args.out
    problems = []

    for name in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(out, name)):
            problems.append("missing artifact: %s" % name)
    if problems:
        print("\n".join(problems))
        print("problems: %d" % len(problems))
        return 1

    J = {}
    for name in REQUIRED_FILES:
        if name.endswith(".json"):
            J[name] = load_json(os.path.join(out, name), problems, name)
    if any(v is None for v in J.values()):
        print("\n".join(problems))
        print("problems: %d" % len(problems))
        return 1
    result = J["result.json"]
    judgments_doc = J["judgments.json"]
    candidates_doc = J["candidates.json"]
    scope_doc = J["scope.json"]
    evidence_doc = J["evidence.json"]
    runlog = J["run-log.json"]
    manifest = J["manifest.json"]
    with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
        report = f.read()

    for k in ("case_id", "result", "evidence", "status", "uncertainties"):
        if k not in result:
            problems.append("result.json missing outer field: %s" % k)
    status = result.get("status")
    case_id = result.get("case_id")
    if status not in ("ok", "partial", "failed"):
        problems.append("result.status invalid: %r" % status)
    for nm, obj in (("judgments.json", judgments_doc), ("candidates.json", candidates_doc),
                    ("scope.json", scope_doc), ("evidence.json", evidence_doc),
                    ("run-log.json", runlog), ("manifest.json", manifest)):
        if obj.get("case_id") != case_id:
            problems.append("case_id mismatch in %s: %r != %r" % (nm, obj.get("case_id"), case_id))

    rj = result.get("result")
    counts = result.get("counts") or {}
    if not isinstance(rj, dict):
        problems.append("result.result is not an object")
        rj = {}
    judgments = judgments_doc.get("judgments")
    if not isinstance(judgments, list):
        problems.append("judgments.json judgments is not a list")
        judgments = []
    candidates = candidates_doc.get("candidates")
    if not isinstance(candidates, list):
        problems.append("candidates.json candidates is not a list")
        candidates = []

    if rj.get("judgments") != judgments:
        problems.append("result.result.judgments differs from judgments.json")
    if counts.get("judgments") != len(judgments) or judgments_doc.get("count") != len(judgments):
        problems.append("judgment count mismatch (counts=%r, doc=%r, len=%d)" % (
            counts.get("judgments"), judgments_doc.get("count"), len(judgments)))
    if counts.get("candidates_total") != len(candidates) or candidates_doc.get("count") != len(candidates):
        problems.append("candidate count mismatch (counts=%r, doc=%r, len=%d)" % (
            counts.get("candidates_total"), candidates_doc.get("count"), len(candidates)))
    if counts.get("artifacts") != 8:
        problems.append("counts.artifacts != 8")

    cand_ids = [c.get("candidate_id") for c in candidates]
    jud_ids = [j.get("candidate_id") for j in judgments]
    if len(set(cand_ids)) != len(cand_ids):
        problems.append("duplicate candidate_id in candidates.json")
    if len(set(jud_ids)) != len(jud_ids):
        problems.append("duplicate candidate_id in judgments.json")
    if set(cand_ids) != set(jud_ids):
        problems.append("candidate ids differ: missing=%s extra=%s" % (
            sorted(set(cand_ids) - set(jud_ids)), sorted(set(jud_ids) - set(cand_ids))))
    n_rev = sum(1 for j in judgments if j.get("decision") == "应修改")
    n_keep = sum(1 for j in judgments if j.get("decision") == "应保留")
    if counts.get("decisions_revise") != n_rev or counts.get("decisions_keep") != n_keep:
        problems.append("decision counts mismatch (revise %r vs %d, keep %r vs %d)" % (
            counts.get("decisions_revise"), n_rev, counts.get("decisions_keep"), n_keep))
    rcounts = rj.get("counts") or {}
    if rcounts.get("total") != len(judgments) or rcounts.get("revise") != n_rev or rcounts.get("keep") != n_keep:
        problems.append("result.result.counts mismatch")

    ev_rows = result.get("evidence")
    if not isinstance(ev_rows, list):
        problems.append("result.evidence is not a list")
        ev_rows = []
    if counts.get("evidence_rows") != len(ev_rows) or evidence_doc.get("count") != len(ev_rows):
        problems.append("evidence row count mismatch")
    if evidence_doc.get("rows") != ev_rows or evidence_doc.get("anchors") != ev_rows:
        problems.append("evidence.json rows/anchors differ from result.evidence")
    n_dang = sum(1 for r in ev_rows if not r.get("verified"))
    if counts.get("evidence_dangling") != n_dang or evidence_doc.get("dangling") != n_dang:
        problems.append("dangling count mismatch")
    if counts.get("evidence_verified") != len(ev_rows) - n_dang:
        problems.append("evidence_verified mismatch")

    issues_count = counts.get("issues")
    if not isinstance(issues_count, int):
        problems.append("counts.issues missing")
    else:
        if status == "ok" and issues_count != 0:
            problems.append("status ok but counts.issues=%d" % issues_count)
        if status != "ok" and issues_count == 0:
            problems.append("status %s but counts.issues=0" % status)

    deliv = result.get("deliverables")
    if not isinstance(deliv, dict) or set(deliv.values()) != set(REQUIRED_FILES):
        problems.append("deliverables does not list the eight artifacts")

    paras = None
    if args.docx:
        try:
            paras = load_docx_paragraphs(args.docx)
        except Exception as e:
            problems.append("cannot read docx %s: %s" % (args.docx, e))
    elif args.doc:
        try:
            with open(args.doc, encoding="utf-8") as f:
                d = json.load(f)
            paras = {int(p["index"]): p.get("text", "") for p in d.get("paragraphs", [])}
        except Exception as e:
            problems.append("cannot read doc json %s: %s" % (args.doc, e))
    else:
        problems.append("no --docx or --doc given; verbatim evidence checks skipped")

    for j in judgments:
        cid = j.get("candidate_id")
        for f in ("anchor_text", "feature_type", "observed_feature", "decision",
                  "context_function", "protected_info", "handling_direction", "confidence"):
            v = j.get(f)
            if not isinstance(v, str) or not v.strip():
                problems.append("%s: empty field %s" % (cid, f))
        if j.get("decision") not in DECISIONS:
            problems.append("%s: invalid decision %r" % (cid, j.get("decision")))
        if j.get("feature_type") and j.get("feature_type") not in FEATURE_TYPES:
            problems.append("%s: invalid feature_type %r" % (cid, j.get("feature_type")))
        if j.get("confidence") and j.get("confidence") not in CONFIDENCE:
            problems.append("%s: invalid confidence %r" % (cid, j.get("confidence")))
        pidx = j.get("paragraph_index")
        e = j.get("evidence") or {}
        if not isinstance(e, dict):
            problems.append("%s: evidence is not an object" % cid)
            continue
        quote = e.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            problems.append("%s: empty evidence quote" % cid)
        if e.get("verified") is not True:
            problems.append("%s: evidence not verified" % cid)
        if not isinstance(e.get("start"), int) or not isinstance(e.get("end"), int):
            problems.append("%s: evidence start/end not ints" % cid)
        if e.get("paragraph_index") != pidx:
            problems.append("%s: evidence paragraph_index %r != candidate paragraph_index %r" % (
                cid, e.get("paragraph_index"), pidx))
        if paras is not None:
            if not isinstance(pidx, int) or pidx not in paras:
                problems.append("%s: paragraph_index %r not in document" % (cid, pidx))
                continue
            txt = paras[pidx]
            if not isinstance(j.get("anchor_text"), str) or j["anchor_text"] not in txt:
                problems.append("%s: anchor_text not verbatim in P%s" % (cid, pidx))
            if not isinstance(quote, str) or quote not in txt:
                problems.append("%s: evidence quote not verbatim in P%s" % (cid, pidx))
            elif isinstance(e.get("start"), int) and isinstance(e.get("end"), int):
                if txt[e["start"]:e["end"]] != quote:
                    problems.append("%s: evidence start/end slice does not equal quote" % cid)
            cq = e.get("context_quote")
            if isinstance(cq, str) and cq.strip():
                cpi = e.get("context_paragraph_index")
                if not isinstance(cpi, int) or cpi not in paras or cq not in paras[cpi]:
                    problems.append("%s: context_quote not verbatim in P%s" % (cid, cpi))

    for c in candidates:
        cid = c.get("candidate_id")
        pidx = c.get("paragraph_index")
        if paras is not None and isinstance(pidx, int) and pidx in paras:
            at = c.get("anchor_text")
            if isinstance(at, str) and at and at not in paras[pidx]:
                problems.append("%s: candidate anchor_text not verbatim in P%s" % (cid, pidx))
            if isinstance(c.get("start"), int) and isinstance(c.get("end"), int) and isinstance(at, str):
                if paras[pidx][c["start"]:c["end"]] != at:
                    problems.append("%s: candidate start/end slice != anchor_text" % cid)

    want_line = "候选总数：%d（应修改 %d / 应保留 %d）" % (len(candidates), n_rev, n_keep)
    if want_line not in report:
        problems.append("report.md missing count line: %s" % want_line)
    if "状态：%s" % status not in report:
        problems.append("report.md status line mismatch")
    if "校验问题：%d 条" % issues_count not in report if isinstance(issues_count, int) else False:
        problems.append("report.md issue count line mismatch")
    for cid in cand_ids:
        if ("| %s |" % cid) not in report:
            problems.append("report.md missing table row for %s" % cid)

    if not is_hex64(scope_doc.get("scope_hint_sha256")):
        problems.append("scope.json scope_hint_sha256 invalid")
    if not isinstance(scope_doc.get("inputs"), list):
        problems.append("scope.json inputs not a list")
    else:
        for it in scope_doc["inputs"]:
            if not isinstance(it, dict) or not isinstance(it.get("name"), str) or not is_hex64(it.get("sha256")) \
                    or not isinstance(it.get("bytes"), int):
                problems.append("scope.json malformed input entry: %r" % (it,))

    six = sorted(n for n in REQUIRED_FILES if n not in ("run-log.json", "manifest.json"))
    if runlog.get("status") != status:
        problems.append("run-log.status != result.status")
    if runlog.get("exit_code") != (0 if status == "ok" else 4):
        problems.append("run-log.exit_code inconsistent with status")
    if runlog.get("counts") != counts:
        problems.append("run-log.counts != result.counts")
    arts = runlog.get("artifacts") or []
    if sorted(a.get("name") for a in arts if isinstance(a, dict)) != six:
        problems.append("run-log.artifacts names mismatch")
    for a in arts:
        if not isinstance(a, dict):
            continue
        p = os.path.join(out, a.get("name", ""))
        if not os.path.isfile(p) or sha256_file(p) != a.get("sha256") or os.path.getsize(p) != a.get("bytes"):
            problems.append("run-log artifact hash/size mismatch: %s" % a.get("name"))

    seven = sorted(n for n in REQUIRED_FILES if n != "manifest.json")
    mfiles = manifest.get("files") or []
    if manifest.get("file_count") != 7 or sorted(f.get("name") for f in mfiles if isinstance(f, dict)) != seven:
        problems.append("manifest file list/count mismatch")
    for f in mfiles:
        if not isinstance(f, dict):
            continue
        p = os.path.join(out, f.get("name", ""))
        if not os.path.isfile(p) or sha256_file(p) != f.get("sha256") or os.path.getsize(p) != f.get("bytes"):
            problems.append("manifest hash/size mismatch: %s" % f.get("name"))

    for p in problems:
        print("PROBLEM: %s" % p)
    print("problems: %d" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
