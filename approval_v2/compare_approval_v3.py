#!/usr/bin/env python3
"""
승인원서 추출 결과 비교 v3 (스크립트 v3, 정책 v2)

v2 대비 변경 (결정 2026-11-16, 정우님):
  - 타입은 확인 대상이 아니다. 숫자로 바꾸든 문자열로 바꾸든 값이 같으면 "일치"다.
    (1234와 "1234"는 일치, 1234와 "가나다라"는 값 불일치)
  - "타입 불일치 목록"을 없앴다. 전체 비교에는 타입을 참고용으로만 남긴다 (판정 없음).
  - 기준 타입(_types, *__type 열)은 없어도 된다. TYPE_UNDECLARED 보류를 하지 않는다.
  - 결과에 "비교_기준" 라벨을 넣는다: 기준값 자체는 검증되지 않았다.
  - 기준값 읽기, 구조 검사, 보류 규칙, 값 비교 규칙(P1, P2, P4, P5)은 v2와 같다.

정책 v2
  P1-b 숫자와 비숫자가 섞이면 값 불일치
  P2   숫자 문자열("5.2", "1234")은 숫자로 바꾼 뒤 값 비교. 타입 차이는 기록하지 않음 (v1의 P2-b에서 변경)
  P3   타입 판정 없음 (v1의 P3-b는 타입 판정이 없어져 해당 없음)
  P4-b 문자열은 앞뒤 공백만 제거 (대소문자는 그대로)
  P5-a 행 순서로 매칭, 단 item이 다르면 보류

상태: 초안, 미검수. 합성 자료 기준. 성능이나 시간 절감을 주장하지 않는다.
검증_상태는 이 스크립트가 "미검증"으로만 쓴다. 통과 판정은 사람이 한다.

사용법:
  python compare_approval_v3.py --sample <추출결과.json> --reference <기준값.json|csv|xlsx> \
      --sample-name <sample_id> --out <결과.json>
"""
import argparse
import csv
import json
import os
import re
import sys

SCRIPT_VERSION = "v3"
POLICY_VERSION = "v2"
REQUIRED_KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
NUMERIC_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
OWNER = "정우님"
RESUME = "빠진 값 또는 기준 확정 후 3단계부터 재실행 (처음 결과는 덮어쓰지 않음)"
REFERENCE_LABEL = "기준값 파일 (기준값 자체는 검증되지 않음)"


# ---------------------------------------------------------------------------
# 기준값 읽기
# ---------------------------------------------------------------------------
def read_reference_values(path, sample_name):
    """반환: (rows, holds). rows는 행 순서대로 {item, ..., guarantee, _types(있으면)}."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".json":
            return _rows_from_json(path, sample_name)
        if ext == ".csv":
            return _rows_from_records(_read_csv(path), sample_name)
        if ext == ".xlsx":
            return _rows_from_records(_read_xlsx(path), sample_name)
        raise ValueError(f"지원하지 않는 기준값 형식: {ext}")
    except Exception as e:  # 읽을 수 없으면 보류. 추측해서 채우지 않는다.
        return [], [hold(sample_name, None, None, "READ_FAIL", f"기준값 파일 읽기 실패: {e}")]


def _rows_from_json(path, sample_name):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "samples" in data:
        if sample_name not in data["samples"]:
            return [], [hold(sample_name, None, None, "NO_ANSWER", "기준값 파일에 샘플명 없음")]
        table = data["samples"][sample_name].get("table")
    else:
        table = data.get("table")
    if not isinstance(table, list):
        return [], [hold(sample_name, None, None, "READ_FAIL", "기준값의 table이 목록이 아님")]
    holds = []
    for j, row in enumerate(table, 1):
        for key in REQUIRED_KEYS:
            if _is_blank(row.get(key)):
                holds.append(hold(sample_name, j, key, "REFERENCE_EMPTY", f"기준값 {j}행 '{key}' 비어 있음"))
    return table, holds


def _read_csv(path):
    for enc in ("utf-8-sig", "cp949"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return list(csv.DictReader(f))
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 인코딩을 판별할 수 없음 (UTF-8 또는 CP949 필요)")


def _read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(header, r)) for r in rows[1:]]


def _is_blank(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def _rows_from_records(records, sample_name):
    holds = []
    picked = [r for r in records if str(r.get("sample_id") or "").strip() == sample_name]
    if not picked:
        return [], [hold(sample_name, None, None, "NO_ANSWER", "기준값 파일에 샘플명 없음")]
    picked.sort(key=lambda r: int(float(r.get("row_no") or 0)))
    rows = []
    for r in picked:
        row_no = int(float(r.get("row_no") or 0))
        out, declared = {}, {}
        for key in REQUIRED_KEYS:
            val = r.get(key)
            if _is_blank(val):
                holds.append(hold(sample_name, row_no, key, "REFERENCE_EMPTY", f"기준값 {row_no}행 '{key}' 비어 있음"))
            out[key] = val.strip() if isinstance(val, str) else val
            t = r.get(f"{key}__type")
            if t is not None and str(t).strip():
                declared[key] = str(t).strip()  # 참고용. 판정에 쓰지 않는다.
        out["_types"] = declared
        rows.append(out)
    return rows, holds


# ---------------------------------------------------------------------------
# 비교 로직
# ---------------------------------------------------------------------------
def normalize(v):  # P4-b
    return v.strip() if isinstance(v, str) else v


def type_name(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    return type(v).__name__


def to_number(v):  # P2
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and NUMERIC_RE.match(v.strip()):
        return float(v.strip())
    return None


def compare_value(expected, extracted):
    e, x = normalize(expected), normalize(extracted)
    en, xn = to_number(e), to_number(x)
    if en is not None and xn is not None:
        return "일치" if en == xn else "불일치"
    if isinstance(e, str) and isinstance(x, str):
        return "일치" if e == x else "불일치"
    return "불일치"  # P1-b


def hold(sample_id, row, item, code, reason):
    return {"샘플_ID": sample_id, "행": row, "항목": item, "사유_코드": code,
            "사유": reason, "담당": OWNER, "재개_조건": RESUME}


def check_structure(sample, answer_rows, sample_name):
    holds = []
    sid = sample.get("sample_id")
    if sid != sample_name:
        holds.append(hold(sample_name, None, None, "ID_MISMATCH",
                          f"입력 sample_id '{sid}' 와 실행 인자 '{sample_name}' 불일치"))
    rows = sample.get("table")
    if not isinstance(rows, list):
        holds.append(hold(sample_name, None, None, "STRUCTURE", "table 키 없음 또는 목록 아님"))
        return holds, None
    if len(rows) != len(answer_rows):
        holds.append(hold(sample_name, None, None, "ROW_COUNT",
                          f"행 수 추출 {len(rows)}, 기준 {len(answer_rows)}"))
    for i, row in enumerate(rows, 1):
        for key in REQUIRED_KEYS:
            if key not in row:
                holds.append(hold(sample_name, i, key, "REQUIRED_MISSING", f"{i}행 항목 '{key}' 없음"))
            elif _is_blank(row[key]):
                holds.append(hold(sample_name, i, key, "EMPTY_VALUE", f"{i}행 항목 '{key}' 빈 값"))
    for i, (ext, exp) in enumerate(zip(rows, answer_rows), 1):  # P5-a
        if "item" in ext and normalize(ext["item"]) != normalize(exp["item"]):
            holds.append(hold(sample_name, i, "item", "ROW_ORDER",
                              f"{i}행 item '{ext['item']}' 이 기준 '{exp['item']}' 과 다름"))
    return holds, rows


def result_dict(sample_name, sample, reference_path, processing, holds, value_mm, details):
    return {
        "스크립트_버전": SCRIPT_VERSION,
        "정책_버전": POLICY_VERSION,
        "처리_상태": processing,
        "검증_상태": "미검증",
        "비교_기준": REFERENCE_LABEL,
        "기준값_파일": os.path.basename(reference_path),
        "샘플_ID": sample_name,
        "입력_sample_id": sample.get("sample_id"),
        "summary": {
            "비교 항목 수": len(details),
            "값 불일치": len(value_mm),
            "보류 건수": len(holds),
        },
        "보류 목록": holds,
        "값 불일치 목록": value_mm,
        "전체 비교": details,
        "주의": "합성 자료 기준 작동 확인용. 타입은 참고용이며 판정하지 않는다 (정책 v2). "
                "검증_상태는 사람이 기대 결과와 대조한 뒤에만 바꾼다. 성능 판정 아님.",
    }


def run(sample_path, reference_path, sample_name):
    with open(sample_path, encoding="utf-8") as f:
        sample = json.load(f)
    answer_rows, ref_holds = read_reference_values(reference_path, sample_name)
    if ref_holds:
        return result_dict(sample_name, sample, reference_path, "보류", ref_holds, [], [])
    holds, rows = check_structure(sample, answer_rows, sample_name)
    if holds or rows is None:
        return result_dict(sample_name, sample, reference_path, "보류", holds, [], [])

    details, value_mm = [], []
    for i, (ext, exp) in enumerate(zip(rows, answer_rows), 1):
        declared = exp.get("_types", {}) or {}
        for key in REQUIRED_KEYS:
            exp_val, ext_val = exp[key], ext[key]
            entry = {"행": i, "항목": key, "기준 값": exp_val, "추출 값": ext_val,
                     "값 판정": compare_value(exp_val, ext_val),
                     "타입_참고": {"기준": declared.get(key), "추출": type_name(ext_val)}}
            details.append(entry)
            if entry["값 판정"] == "불일치":
                value_mm.append(entry)
    return result_dict(sample_name, sample, reference_path, "완료", [], value_mm, details)


def main():
    p = argparse.ArgumentParser(description="승인원서 추출 결과 비교 v3 (정책 v2)")
    p.add_argument("--sample", required=True, help="추출 결과 JSON (sample_id, table)")
    p.add_argument("--reference", "--answer-key", dest="reference", required=True,
                   help="기준값 파일: JSON, CSV, XLSX")
    p.add_argument("--sample-name", required=True)
    p.add_argument("--out")
    a = p.parse_args()
    if a.out and os.path.exists(a.out):
        sys.exit(f"이미 있음: {a.out} (처음 결과는 덮어쓰지 않음. 새 이름으로 저장)")
    result = run(a.sample, a.reference, a.sample_name)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"저장: {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
