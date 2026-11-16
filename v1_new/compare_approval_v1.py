#!/usr/bin/env python3
"""
승인원서 추출 결과 비교 v1 (정책 버전 v1)

정책 (DECISIONS):
  P1-b 숫자와 비숫자가 섞이면 값 불일치
  P2-b 숫자 문자열("5.2", "2")은 숫자로 바꾼 뒤 값 비교 (타입 불일치는 별도 기록)
  P3-b int와 float를 구분하지 않음 (5와 5.0은 타입 일치로 봄)
  P4-b 문자열은 앞뒤 공백만 제거 (대소문자는 그대로)
  P5-a 행 순서로 매칭, 단 item이 다르면 보류

상태: 초안, 미검수. 합성 자료 기준. 성능이나 시간 절감을 주장하지 않는다.
검증_상태는 이 스크립트가 "미검증"으로만 쓴다. 통과 판정은 사람이 한다.

사용법:
  python3 compare_approval_v1.py --sample <샘플.json> --answer-key <answer_key_v1.json> \
      --sample-name <sample_normal|sample_confusion|sample_missing> --out <결과.json>
"""
import argparse
import json
import re
import sys

POLICY_VERSION = "v1"
REQUIRED_KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
NUMERIC_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
STRICT_NUMERIC_TYPE = False  # P3-b
OWNER = "정우님"
RESUME = "빠진 값 또는 기준 확정 후 2단계부터 재실행 (처음 결과는 덮어쓰지 않음)"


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

    # E: 정답 표에 기준 타입이 모두 선언되어 있어야 한다. 값에서 추정하지 않는다.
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


def run(sample_path, answer_path, sample_name):
    with open(sample_path, encoding="utf-8") as f:
        sample = json.load(f)
    with open(answer_path, encoding="utf-8") as f:
        answer = json.load(f)
    if sample_name not in answer.get("samples", {}):
        holds = [hold(sample_name, None, None, "NO_ANSWER", "정답 표에 샘플명 없음")]
        return result_dict(sample_name, sample, "보류", holds, [], [], [])

    answer_rows = answer["samples"][sample_name]["table"]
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
    p = argparse.ArgumentParser(description="승인원서 추출 결과 비교 v1")
    p.add_argument("--sample", required=True)
    p.add_argument("--answer-key", required=True)
    p.add_argument("--sample-name", required=True)
    p.add_argument("--out")
    a = p.parse_args()
    result = run(a.sample, a.answer_key, a.sample_name)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"저장: {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
