#!/usr/bin/env python3
"""
승인원서 추출 결과 비교 v2 (스크립트 v2, 정책 v1)

v1 대비 변경 (정책과 비교 로직은 그대로):
  - 기준값 읽기를 read_reference_values() 한 함수로 분리했다.
    파일 형식(JSON, CSV, XLSX)만 바뀌고, 반환 형식은 같다.
  - 기준값 파일 형식 추가: CSV, XLSX (DB 연결 없음).
  - 결과에 "스크립트_버전" 필드를 추가했다.

정책 (DECISIONS):
  P1-b 숫자와 비숫자가 섞이면 값 불일치
  P2-b 숫자 문자열("5.2", "2")은 숫자로 바꾼 뒤 값 비교 (타입 불일치는 별도 기록)
  P3-b int와 float를 구분하지 않음 (5와 5.0은 타입 일치로 봄)
  P4-b 문자열은 앞뒤 공백만 제거 (대소문자는 그대로)
  P5-a 행 순서로 매칭, 단 item이 다르면 보류

기준값 파일 형식
  1) JSON: answer_key 형식. {"samples": {"<sample_name>": {"table": [행 목록, 각 행에 _types 포함]}}}
  2) CSV / XLSX: 한 행이 기준값 한 행.
     열: sample_id, row_no, item, lsl, usl, typ, Instrument Measuring, remark, guarantee,
         item__type, lsl__type, usl__type, typ__type, Instrument Measuring__type, remark__type, guarantee__type
     *__type 열에는 str, int, float 중 하나를 쓴다. 비어 있으면 TYPE_UNDECLARED로 보류.
     CSV는 UTF-8 (BOM 허용) 또는 CP949로 읽는다.

상태: 초안, 미검수. 합성 자료 기준. 성능이나 시간 절감을 주장하지 않는다.
검증_상태는 이 스크립트가 "미검증"으로만 쓴다. 통과 판정은 사람이 한다.

사용법:
  python3 compare_approval_v2.py --sample <추출결과.json> --reference <기준값.json|csv|xlsx> \
      --sample-name <sample_normal|sample_confusion|sample_missing> --out <결과.json>
  (--answer-key 는 --reference 와 같은 뜻의 이전 이름으로 남겨 둔다)
"""
import argparse
import csv
import json
import os
import re
import sys

SCRIPT_VERSION = "v2"
POLICY_VERSION = "v1"
REQUIRED_KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
VALID_TYPES = {"str", "int", "float"}
NUMERIC_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
STRICT_NUMERIC_TYPE = False  # P3-b
OWNER = "정우님"
RESUME = "빠진 값 또는 기준 확정 후 2단계부터 재실행 (처음 결과는 덮어쓰지 않음)"


# ---------------------------------------------------------------------------
# 기준값 읽기 (이 함수만 바꾸면 통로가 바뀐다. 비교와 판정 로직은 건드리지 않는다)
# ---------------------------------------------------------------------------
def read_reference_values(path, sample_name):
    """기준값 행 목록과 읽기 단계 보류 목록을 반환한다.

    반환: (rows, holds)
      rows: [{"item": ..., ..., "_types": {key: "str"|"int"|"float"}}, ...]  행 순서대로
      holds: 읽기 단계 보류 목록 (READ_FAIL, NO_ANSWER, REFERENCE_EMPTY 등)
    """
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
        table = data.get("table")  # 단일 샘플 형식 (sample_id 무시)
    if not isinstance(table, list):
        return [], [hold(sample_name, None, None, "READ_FAIL", "기준값의 table이 목록이 아님")]
    holds = []
    for j, row in enumerate(table, 1):
        if "_types" not in row:
            holds.append(hold(sample_name, j, None, "TYPE_UNDECLARED", "기준값에 _types 없음"))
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
    import openpyxl  # 필요 시 pip install openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(header, r)) for r in rows[1:]]


def _coerce(val, declared_type):
    """기준 타입이 int/float이면 숫자 문자열을 숫자로 바꿔 JSON 기준과 같은 모양으로 맞춘다. 값은 바뀌지 않는다."""
    if isinstance(val, str):
        val = val.strip()
        if declared_type in ('int', 'float') and NUMERIC_RE.match(val):
            return float(val) if '.' in val else int(val)
    return val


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
        out = {}
        declared = {}
        for key in REQUIRED_KEYS:
            val = r.get(key)
            if _is_blank(val):
                holds.append(hold(sample_name, row_no, key, "REFERENCE_EMPTY", f"기준값 {row_no}행 '{key}' 비어 있음"))
            t = r.get(f"{key}__type")
            t = str(t).strip() if t is not None else ""
            if t in VALID_TYPES:
                declared[key] = t  # 비어 있거나 잘못된 값이면 넣지 않음 -> check_structure가 TYPE_UNDECLARED로 보류
            out[key] = _coerce(val, declared.get(key))
        out["_types"] = declared
        rows.append(out)
    return rows, holds


# ---------------------------------------------------------------------------
# 비교 로직 (v1과 동일)
# ---------------------------------------------------------------------------
def is_empty(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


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


def to_number(v):  # P2-b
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


def types_match(declared, extracted_type):
    if not STRICT_NUMERIC_TYPE and {declared, extracted_type} <= {"int", "float"}:
        return True
    return declared == extracted_type


def hold(sample_id, row, item, code, reason):
    return {"샘플_ID": sample_id, "행": row, "항목": item, "사유_코드": code,
            "사유": reason, "담당": OWNER, "재개_조건": RESUME}


def check_structure(sample, answer_rows, sample_name):
    holds = []
    sid = sample.get("sample_id")
    if sid != sample_name:  # C
        holds.append(hold(sample_name, None, None, "ID_MISMATCH",
                          f"입력 sample_id '{sid}' 와 실행 인자 '{sample_name}' 불일치"))
    rows = sample.get("table")
    if not isinstance(rows, list):
        holds.append(hold(sample_name, None, None, "STRUCTURE", "table 키 없음 또는 목록 아님"))
        return holds, None

    # E: 기준 타입이 모두 선언되어 있어야 한다. 값에서 추정하지 않는다.
    for j, exp in enumerate(answer_rows, 1):
        declared = exp.get("_types", {})
        for key in REQUIRED_KEYS:
            if key not in declared:
                holds.append(hold(sample_name, j, key, "TYPE_UNDECLARED", "정답 표에 기준 타입 없음"))

    if len(rows) != len(answer_rows):
        holds.append(hold(sample_name, None, None, "ROW_COUNT",
                          f"행 수 샘플 {len(rows)}, 정답 {len(answer_rows)}"))

    for i, row in enumerate(rows, 1):  # 2단계 검사
        for key in REQUIRED_KEYS:
            if key not in row:
                holds.append(hold(sample_name, i, key, "REQUIRED_MISSING", f"{i}행 항목 '{key}' 없음"))
            elif is_empty(row[key]):
                holds.append(hold(sample_name, i, key, "EMPTY_VALUE", f"{i}행 항목 '{key}' 빈 값"))

    for i, (ext, exp) in enumerate(zip(rows, answer_rows), 1):  # D, P5-a
        if "item" in ext and normalize(ext["item"]) != normalize(exp["item"]):
            holds.append(hold(sample_name, i, "item", "ROW_ORDER",
                              f"{i}행 item '{ext['item']}' 이 정답 '{exp['item']}' 과 다름"))
    return holds, rows


def result_dict(sample_name, sample, processing, holds, value_mm, type_mm, details):
    return {
        "스크립트_버전": SCRIPT_VERSION,
        "정책_버전": POLICY_VERSION,
        "처리_상태": processing,
        "검증_상태": "미검증",
        "샘플_ID": sample_name,
        "입력_sample_id": sample.get("sample_id"),
        "summary": {
            "비교 항목 수": len(details),
            "값 불일치": len(value_mm),
            "타입 불일치": len(type_mm),
            "보류 건수": len(holds),
        },
        "보류 목록": holds,
        "값 불일치 목록": value_mm,
        "타입 불일치 목록": type_mm,
        "전체 비교": details,
        "주의": "합성 샘플 기준 작동 확인용. 검증_상태는 사람이 기대 결과와 대조한 뒤에만 바꾼다. 성능 판정 아님.",
    }


def run(sample_path, reference_path, sample_name):
    with open(sample_path, encoding="utf-8") as f:
        sample = json.load(f)

    answer_rows, ref_holds = read_reference_values(reference_path, sample_name)
    if ref_holds:
        return result_dict(sample_name, sample, "보류", ref_holds, [], [], [])

    holds, rows = check_structure(sample, answer_rows, sample_name)
    if holds or rows is None:
        return result_dict(sample_name, sample, "보류", holds, [], [], [])

    details, value_mm, type_mm = [], [], []
    for i, (ext, exp) in enumerate(zip(rows, answer_rows), 1):
        declared = exp.get("_types", {})
        for key in REQUIRED_KEYS:
            exp_val, ext_val = exp[key], ext[key]
            v = compare_value(exp_val, ext_val)
            ext_t = type_name(ext_val)
            ref_t = declared[key]
            t = "일치" if types_match(ref_t, ext_t) else "불일치"
            entry = {"행": i, "항목": key, "정답 값": exp_val, "추출 값": ext_val,
                     "기준 타입": ref_t, "추출 타입": ext_t, "값 판정": v, "타입 판정": t}
            details.append(entry)
            if v == "불일치":
                value_mm.append(entry)
            if t == "불일치":
                type_mm.append(entry)
    return result_dict(sample_name, sample, "완료", [], value_mm, type_mm, details)


def main():
    p = argparse.ArgumentParser(description="승인원서 추출 결과 비교 v2")
    p.add_argument("--sample", required=True, help="추출 결과 JSON (sample_id, table)")
    p.add_argument("--reference", "--answer-key", dest="reference", required=True,
                   help="기준값 파일: JSON, CSV, XLSX")
    p.add_argument("--sample-name", required=True)
    p.add_argument("--out")
    a = p.parse_args()
    result = run(a.sample, a.reference, a.sample_name)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"저장: {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
