#!/usr/bin/env python3
"""Validate per-candidate judgments and write the eight contract artifacts.

Usage:
  python3 build_case.py --input /input --doc /app/work/doc.json \
      --candidates /app/work/candidates.auto.json \
      --judgments /app/work/judgments.json --out /app/output

Artifacts written to --out (UTF-8 text only):
  result.json  judgments.json  report.md  candidates.json
  scope.json   evidence.json   run-log.json  manifest.json

Exit codes: 0 = all checks pass (status ok);
            4 = artifacts written with status partial/failed (see issues);
            2 = usage error or --out not writable.

Pure standard library; deterministic; no network, no clock, no randomness.
"""
import argparse
import hashlib
import json
import os
import re
import sys

SCHEMA_VERSION = "1.0"
REQUIRED_TEXT = ("candidate_id", "anchor_text", "feature_type", "observed_feature",
                 "decision", "context_function", "protected_info", "handling_direction", "confidence")
FEATURE_TYPES = {"comparison", "enumeration", "emphasis", "transition", "hedging",
                 "booster", "negation", "definition", "other"}
CONFIDENCE = {"high", "medium", "low"}
DECISIONS = {"应修改", "应保留"}
ARTIFACT_NAMES = ["candidates.json", "evidence.json", "judgments.json", "report.md",
                  "result.json", "scope.json", "run-log.json", "manifest.json"]
FATAL_CODES = {"candidate_count_mismatch", "duplicate_id", "candidate_missing", "candidate_extra",
               "invalid_decision", "paragraph_not_found", "anchor_not_found",
               "quote_paragraph_mismatch", "fatal_input"}

DEFAULT_LIMIT_NOTE = "机械校验只确认字段完整、编号覆盖与引文可回源，不验证二元判断的语义正确性。"


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def json_text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def load_json(path):
    if not path or not os.path.isfile(path):
        return None, "missing file: %s" % path
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except Exception as e:
        return None, "invalid JSON in %s: %s" % (path, e)


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read(), None
    except Exception as e:
        return "", str(e)


def find_case_json(input_path):
    if os.path.isfile(input_path) and input_path.lower().endswith(".json"):
        return input_path, os.path.dirname(os.path.abspath(input_path))
    if os.path.isdir(input_path):
        for name in ("case.json", "input.json"):
            p = os.path.join(input_path, name)
            if os.path.isfile(p):
                return p, os.path.abspath(input_path)
        return None, os.path.abspath(input_path)
    return None, os.path.dirname(os.path.abspath(input_path))


def contract_fields(case_obj):
    if not isinstance(case_obj, dict):
        return []
    oc = case_obj.get("output_contract")
    if oc is None:
        return []
    names = []
    if isinstance(oc, dict):
        for k in ("required_fields", "fields", "outputs", "properties"):
            v = oc.get(k)
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, str):
                        names.append(item)
                    elif isinstance(item, dict):
                        nm = item.get("name") or item.get("field") or item.get("key")
                        if isinstance(nm, str):
                            names.append(nm)
            elif isinstance(v, dict):
                for nm in v.keys():
                    names.append(nm)
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("field")
                if isinstance(nm, str):
                    names.append(nm)
    out = []
    for n in names:
        if isinstance(n, str) and n and n not in out:
            out.append(n)
    return out


def list_input_files(input_dir):
    files = []
    if not input_dir or not os.path.isdir(input_dir):
        return files
    for base, dirs, names in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__",))
        for fn in sorted(names):
            p = os.path.join(base, fn)
            if not os.path.isfile(p) or os.path.islink(p):
                continue
            try:
                with open(p, "rb") as f:
                    raw = f.read()
            except Exception:
                continue
            rel = os.path.relpath(p, input_dir).replace("\\", "/")
            files.append({"name": rel, "bytes": len(raw), "sha256": sha256_bytes(raw)})
    files.sort(key=lambda x: x["name"])
    return files


def cell(s):
    return str(s if s is not None else "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input", help="input directory or case.json")
    ap.add_argument("--doc", default="doc.json")
    ap.add_argument("--candidates", default="candidates.auto.json")
    ap.add_argument("--judgments", default="judgments.json")
    ap.add_argument("--scope-hint", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case-id", default=None)
    args = ap.parse_args()

    try:
        os.makedirs(args.out, exist_ok=True)
        probe = os.path.join(args.out, "._write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
    except Exception as e:
        print("ERROR: output directory not writable: %s" % e, file=sys.stderr)
        return 2

    issues = []
    fatal = False

    case_json_path, input_dir = find_case_json(args.input)
    case_obj, case_err = load_json(case_json_path) if case_json_path else (None, "no case/input json")
    if case_err and not case_json_path:
        case_obj = {}
    doc, err = load_json(args.doc)
    if err:
        issues.append({"code": "fatal_input", "detail": "doc: " + err})
        fatal = True
        doc = {"docx": None, "paragraphs": [], "paragraph_count": 0, "highlight_count": 0}
    cand_obj, err = load_json(args.candidates)
    if err:
        issues.append({"code": "fatal_input", "detail": "candidates: " + err})
        fatal = True
        cand_obj = {}
    jud_obj, err = load_json(args.judgments)
    if err:
        issues.append({"code": "fatal_input", "detail": "judgments: " + err})
        fatal = True
        jud_obj = {}

    paragraphs = doc.get("paragraphs") or []
    para_texts = {}
    for p in paragraphs:
        try:
            para_texts[int(p.get("index"))] = p.get("text") or ""
        except Exception:
            continue
    candidates_list = cand_obj.get("candidates") if isinstance(cand_obj, dict) else None
    if not isinstance(candidates_list, list):
        candidates_list = []
    if isinstance(jud_obj, dict):
        judgments_list = jud_obj.get("judgments")
        uncertainties = jud_obj.get("uncertainties")
    elif isinstance(jud_obj, list):
        judgments_list = jud_obj
        uncertainties = []
    else:
        judgments_list, uncertainties = None, []
    if not isinstance(judgments_list, list):
        judgments_list = []
    if not isinstance(uncertainties, list):
        uncertainties = []
    uncertainties = [str(u) for u in uncertainties]

    case_id = args.case_id
    if not case_id:
        for src in (jud_obj if isinstance(jud_obj, dict) else {}, cand_obj if isinstance(cand_obj, dict) else {},
                    case_obj if isinstance(case_obj, dict) else {}):
            for k in ("case_id", "caseId", "id", "case"):
                v = src.get(k)
                if isinstance(v, str) and v.strip():
                    case_id = v.strip()
                    break
            if case_id:
                break
    if not case_id:
        m = re.search(r'(C\d{1,2}|P\d{1,2})', os.path.basename(input_dir.rstrip("/\\")))
        case_id = m.group(1) if m else None

    if fatal:
        candidates_list = []
        judgments_list = []

    cand_ids = []
    cand_by_id = {}
    for c in candidates_list:
        cid = str(c.get("candidate_id") or "")
        if cid and cid not in cand_by_id:
            cand_by_id[cid] = c
            cand_ids.append(cid)
    if not candidates_list and not fatal:
        issues.append({"code": "candidate_count_mismatch", "detail": "candidates list is empty"})
        fatal = True

    normalized = []
    seen = set()
    ev_rows = []
    for j in judgments_list:
        if not isinstance(j, dict):
            issues.append({"code": "empty_field", "candidate_id": None, "field": "record"})
            continue
        cid = str(j.get("candidate_id") or "")
        if not cid:
            issues.append({"code": "empty_field", "candidate_id": None, "field": "candidate_id"})
            continue
        if cid in seen:
            issues.append({"code": "duplicate_id", "candidate_id": cid})
            continue
        seen.add(cid)
        if cid not in cand_by_id:
            issues.append({"code": "candidate_extra", "candidate_id": cid})

        rec = {}
        for f in REQUIRED_TEXT:
            v = j.get(f)
            rec[f] = v if isinstance(v, str) else ""
            if not rec[f].strip() and f not in ("decision",):
                issues.append({"code": "empty_field", "candidate_id": cid, "field": f})
        if rec["decision"] not in DECISIONS:
            issues.append({"code": "invalid_decision", "candidate_id": cid, "detail": rec["decision"]})
        if rec["confidence"] and rec["confidence"] not in CONFIDENCE:
            issues.append({"code": "invalid_confidence", "candidate_id": cid, "detail": rec["confidence"]})
        if rec["feature_type"] and rec["feature_type"] not in FEATURE_TYPES:
            issues.append({"code": "invalid_feature_type", "candidate_id": cid, "detail": rec["feature_type"]})

        pidx = j.get("paragraph_index")
        if isinstance(pidx, str) and pidx.isdigit():
            pidx = int(pidx)
        if not isinstance(pidx, int) or pidx not in para_texts:
            issues.append({"code": "paragraph_not_found", "candidate_id": cid, "detail": str(pidx)})
            pidx = None
        anchor = rec["anchor_text"]
        if pidx is not None and anchor and anchor not in para_texts[pidx]:
            if not fatal:
                issues.append({"code": "anchor_not_found", "candidate_id": cid})
        src_c = cand_by_id.get(cid, {})
        cstart = src_c.get("start")
        cend = src_c.get("end")
        if not isinstance(cstart, int) or not isinstance(cend, int):
            if pidx is not None and anchor and anchor in para_texts[pidx]:
                cstart = para_texts[pidx].find(anchor)
                cend = cstart + len(anchor)
            else:
                cstart = cend = None

        e = j.get("evidence") if isinstance(j.get("evidence"), dict) else {}
        quote = e.get("quote") if isinstance(e.get("quote"), str) else ""
        epi = e.get("paragraph_index")
        if isinstance(epi, str) and epi.isdigit():
            epi = int(epi)
        if epi is None:
            epi = pidx
        verified = False
        qs = qe = None
        if not quote.strip():
            issues.append({"code": "empty_field", "candidate_id": cid, "field": "evidence.quote"})
        elif not isinstance(epi, int) or epi not in para_texts:
            issues.append({"code": "paragraph_not_found", "candidate_id": cid, "detail": "evidence.paragraph_index"})
        elif pidx is not None and epi != pidx:
            issues.append({"code": "quote_paragraph_mismatch", "candidate_id": cid,
                           "detail": "evidence.paragraph_index=%s candidate.paragraph_index=%s" % (epi, pidx)})
        else:
            idx = para_texts[epi].find(quote)
            if idx < 0:
                issues.append({"code": "quote_not_found", "candidate_id": cid})
            else:
                verified = True
                qs = idx
                qe = idx + len(quote)
        cq = e.get("context_quote") if isinstance(e.get("context_quote"), str) else ""
        cpi = e.get("context_paragraph_index")
        if isinstance(cpi, str) and cpi.isdigit():
            cpi = int(cpi)
        if cq.strip():
            if isinstance(cpi, int) and cpi in para_texts and cq in para_texts[cpi]:
                pass
            else:
                found = None
                for k in sorted(para_texts.keys()):
                    if cq in para_texts[k]:
                        found = k
                        break
                if found is None:
                    issues.append({"code": "context_quote_not_found", "candidate_id": cid})
                else:
                    cpi = found
        else:
            cpi = cpi if isinstance(cpi, int) else None

        rec_norm = {
            "candidate_id": cid,
            "paragraph_index": pidx,
            "anchor_text": anchor,
            "feature_type": rec["feature_type"],
            "observed_feature": rec["observed_feature"],
            "decision": rec["decision"],
            "context_function": rec["context_function"],
            "evidence": {
                "quote": quote,
                "paragraph_index": epi,
                "start": qs,
                "end": qe,
                "verified": verified,
                "context_quote": cq,
                "context_paragraph_index": cpi,
            },
            "protected_info": rec["protected_info"],
            "handling_direction": rec["handling_direction"],
            "confidence": rec["confidence"],
        }
        normalized.append(rec_norm)
        ev_rows.append({
            "candidate_id": cid,
            "claim": rec["context_function"],
            "quote": quote,
            "paragraph_index": epi,
            "start": qs,
            "end": qe,
            "verified": verified,
        })

    for cid in cand_ids:
        if cid not in seen:
            issues.append({"code": "candidate_missing", "candidate_id": cid})
    if not fatal and normalized and len(normalized) != len(candidate_list_ids(cand_ids)):
        issues.append({"code": "candidate_count_mismatch", "detail": "%d judgments vs %d candidates" % (len(normalized), len(cand_ids))})

    # order normalized by candidate list order where possible
    order = {cid: i for i, cid in enumerate(cand_ids)}
    normalized_sorted = sorted(normalized, key=lambda r: (order.get(r["candidate_id"], 10 ** 6), r["candidate_id"]))
    normalized = normalized_sorted
    ev_by_id = {r["candidate_id"]: r for r in ev_rows}
    ev_rows = [ev_by_id[r["candidate_id"]] for r in normalized if r["candidate_id"] in ev_by_id]

    structural = any(i.get("code") in FATAL_CODES for i in issues)
    if fatal or structural:
        status = "failed"
    elif issues:
        status = "partial"
    else:
        status = "ok"

    n_total = len(candidates_list)
    n_rev = sum(1 for r in normalized if r["decision"] == "应修改")
    n_keep = sum(1 for r in normalized if r["decision"] == "应保留")
    n_dangling = sum(1 for r in ev_rows if not r.get("verified"))
    hl_total = int(doc.get("highlight_count") or 0)
    para_total = len(paragraphs)
    counts = {
        "candidates_total": n_total,
        "judgments": len(normalized),
        "decisions_revise": n_rev,
        "decisions_keep": n_keep,
        "evidence_rows": len(ev_rows),
        "evidence_verified": len(ev_rows) - n_dangling,
        "evidence_dangling": n_dangling,
        "issues": len(issues),
        "paragraphs_total": para_total,
        "highlights_total": hl_total,
        "artifacts": 8,
    }

    all_unc = list(uncertainties)
    for i in issues:
        msg = "issue:%s" % i.get("code")
        if i.get("candidate_id"):
            msg += ":%s" % i.get("candidate_id")
        if i.get("field"):
            msg += ":%s" % i.get("field")
        if i.get("detail"):
            msg += " (%s)" % i.get("detail")
        all_unc.append(msg)
    if DEFAULT_LIMIT_NOTE not in all_unc:
        all_unc.append(DEFAULT_LIMIT_NOTE)

    scope_hint = ""
    scope_path = args.scope_hint or os.path.join(os.path.dirname(os.path.abspath(args.doc)), "scope_hint.txt")
    if scope_path and os.path.isfile(scope_path):
        scope_hint, _ = read_text(scope_path)
    input_files = list_input_files(input_dir)
    scope_obj = {
        "case_id": case_id,
        "scope_hint_chars": len(scope_hint),
        "scope_hint_sha256": sha256_bytes(scope_hint.encode("utf-8")),
        "scope_excerpt": scope_hint[:1500],
        "inputs": input_files,
        "note": "完整范围与锁定要求以 scope_hint.txt 及原始输入文件为准；inputs 记录本次输入目录逐文件 sha256 以便复现。",
    }

    cand_out_obj = {
        "case_id": case_id,
        "docx_file": doc.get("docx"),
        "paragraphs_total": para_total,
        "highlights_total": hl_total,
        "count": len(candidates_list),
        "candidates": [{
            "candidate_id": str(c.get("candidate_id") or ""),
            "anchor_text": c.get("anchor_text") or "",
            "paragraph_index": c.get("paragraph_index"),
            "start": c.get("start"),
            "end": c.get("end"),
            "highlighted": bool(c.get("highlighted")),
            "matched_by": c.get("matched_by") or "",
        } for c in candidates_list],
        "unmatched": cand_obj.get("unmatched", []) if isinstance(cand_obj, dict) else [],
        "source_files": cand_obj.get("source_files", []) if isinstance(cand_obj, dict) else [],
    }

    jud_out_obj = {"case_id": case_id, "count": len(normalized), "judgments": normalized}
    ev_out_obj = {"case_id": case_id, "count": len(ev_rows),
                  "dangling": n_dangling,
                  "anchors": ev_rows,
                  "rows": ev_rows}

    # report.md
    lines = [
        "# 候选表达语境判别报告（case_id=%s）" % (case_id if case_id is not None else "null"),
        "",
        "- 候选总数：%d（应修改 %d / 应保留 %d）" % (n_total, n_rev, n_keep),
        "- 证据锚点：%d 条（已验证 %d，悬空 %d）" % (len(ev_rows), len(ev_rows) - n_dangling, n_dangling),
        "- 校验问题：%d 条" % len(issues),
        "- 状态：%s" % status,
        "- 来源：docx=%s，段落数 %d，高亮片段 %d" % (doc.get("docx") or "null", para_total, hl_total),
        "",
        "| 编号 | 段落 | 观察特征 | 判断 | 语境功能 | 可回查依据（段号与原文短引） | 处理方向 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in normalized:
        e = r["evidence"]
        ev_cell = "P%s：%s" % (e.get("paragraph_index"), e.get("quote") or "")
        if e.get("context_quote"):
            ev_cell += "；旁证 P%s：%s" % (e.get("context_paragraph_index"), e.get("context_quote"))
        lines.append("| %s | P%s | %s | %s | %s | %s | %s |" % (
            cell(r["candidate_id"]), cell(r["paragraph_index"]), cell(r["observed_feature"]),
            cell(r["decision"]), cell(r["context_function"]), cell(ev_cell), cell(r["handling_direction"])))
    lines.append("")
    lines.append("## 保护与不可丢失信息")
    lines.append("")
    for r in normalized:
        lines.append("- %s（%s）：%s" % (r["candidate_id"], r["decision"], r["protected_info"].replace("\n", " ")))
    lines.append("")
    lines.append("## 边界说明")
    lines.append("")
    lines.append("- 只判候选清单内条目，不改写原文、不输出替换稿；依据引文均可在 docx 段落中逐字回查。")
    lines.append("- 机械校验只确认字段完整、编号覆盖与引文可回源，不验证二元判断的语义正确性。")
    report = "\n".join(lines) + "\n"

    deliverables = {
        "result": "result.json", "judgments": "judgments.json", "report": "report.md",
        "candidates": "candidates.json", "scope": "scope.json", "evidence": "evidence.json",
        "run_log": "run-log.json", "manifest": "manifest.json",
    }
    cfields = contract_fields(case_obj)
    try:
        rel_dir = os.path.relpath(input_dir, os.getcwd())
        if not rel_dir.startswith(".."):
            display_dir = rel_dir.replace("\\", "/")
        else:
            display_dir = input_dir.replace("\\", "/")
    except Exception:
        display_dir = input_dir.replace("\\", "/")
    result_core = {"policy": "form_hit_not_equal_edit_problem", "judgments": normalized,
                   "counts": {"total": len(normalized), "revise": n_rev, "keep": n_keep}}
    result_obj = {
        "case_id": case_id,
        "result": result_core,
        "evidence": ev_rows,
        "status": status,
        "uncertainties": all_unc,
        "deliverables": deliverables,
        "counts": counts,
        "inputs": {
            "input_dir": display_dir,
            "input_file_count": len(input_files),
            "docx": doc.get("docx"),
            "paragraphs_total": para_total,
            "highlights_total": hl_total,
            "judgments_file": os.path.basename(args.judgments),
        },
        "reproducibility": {
            "schema_version": SCHEMA_VERSION,
            "pipeline": ["validate", "evidence_anchor", "assemble", "manifest"],
            "deterministic": True,
            "clock": False,
            "network": False,
            "random": False,
        },
        "outputs": {},
        "contract_fields": cfields,
    }
    for f in cfields:
        if f in ("result",):
            result_obj["outputs"][f] = result_core
        elif f in result_obj:
            result_obj["outputs"][f] = result_obj[f]
        elif f in result_core:
            result_obj["outputs"][f] = result_core[f]
        else:
            result_obj["outputs"][f] = None

    contents = {
        "result.json": json_text(result_obj),
        "judgments.json": json_text(jud_out_obj),
        "report.md": report,
        "candidates.json": json_text(cand_out_obj),
        "scope.json": json_text(scope_obj),
        "evidence.json": json_text(ev_out_obj),
    }
    exit_code = 0 if status == "ok" else 4

    def meta(name, text):
        b = text.encode("utf-8")
        return {"name": name, "sha256": sha256_bytes(b), "bytes": len(b)}

    first_six = sorted(contents.keys())
    run_log = {
        "case_id": case_id,
        "schema_version": SCHEMA_VERSION,
        "tool": "build_case.py",
        "status": status,
        "exit_code": exit_code,
        "python": "%d.%d" % (sys.version_info[0], sys.version_info[1]),
        "network": False,
        "clock": False,
        "random": False,
        "inputs": [
            {"role": "doc", "name": os.path.basename(args.doc), "sha256": sha256_bytes(open(args.doc, "rb").read()) if os.path.isfile(args.doc) else None},
            {"role": "candidates", "name": os.path.basename(args.candidates), "sha256": sha256_bytes(open(args.candidates, "rb").read()) if os.path.isfile(args.candidates) else None},
            {"role": "judgments", "name": os.path.basename(args.judgments), "sha256": sha256_bytes(open(args.judgments, "rb").read()) if os.path.isfile(args.judgments) else None},
            {"role": "scope_hint", "name": os.path.basename(scope_path), "sha256": sha256_bytes(scope_hint.encode("utf-8"))},
        ],
        "steps": [
            {"step": 1, "name": "validate", "rc": 0 if status == "ok" else 4},
            {"step": 2, "name": "evidence_anchor", "rc": 0 if n_dangling == 0 else 4},
            {"step": 3, "name": "assemble", "rc": 0},
            {"step": 4, "name": "manifest", "rc": 0},
        ],
        "counts": counts,
        "issues": issues,
        "artifacts": [meta(n, contents[n]) for n in first_six],
    }
    contents["run-log.json"] = json_text(run_log)
    manifest_files = [meta(n, contents[n]) for n in sorted(contents.keys())]
    manifest = {
        "case_id": case_id,
        "schema_version": SCHEMA_VERSION,
        "file_count": len(manifest_files),
        "files": manifest_files,
    }
    contents["manifest.json"] = json_text(manifest)

    for name in ["result.json", "judgments.json", "report.md", "candidates.json",
                 "scope.json", "evidence.json", "run-log.json", "manifest.json"]:
        with open(os.path.join(args.out, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(contents[name])

    print(json.dumps({
        "case_id": case_id,
        "status": status,
        "exit_code": exit_code,
        "judgments": len(normalized),
        "revise": n_rev,
        "keep": n_keep,
        "issues": len(issues),
        "outputs": 8,
    }, ensure_ascii=False))
    if issues:
        for i in issues[:20]:
            print("ISSUE %s" % json.dumps(i, ensure_ascii=False), file=sys.stderr)
    return exit_code


def candidate_list_ids(ids):
    return ids


if __name__ == "__main__":
    sys.exit(main())
