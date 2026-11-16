#!/usr/bin/env python3
"""
승인원서 추출 결과 자동 비교 (WORKFLOW 2단계 검사 + 4단계 비교 통합)

상태: 초안, 미검수. 합성 자료 기준. 성능이나 시간 절감을 주장하지 않는다.

사용법:
  python compare_approval.py --sample synthetic/approval_normal.json \
      --answer-key synthetic/answer_key.json --sample-name sample_normal \
      [--out results/sample_normal_result.json]

가정 (실제 파일 구조를 확인한 뒤 맞출 것):
  - 샘플 JSON에는 "table" 키 아래 행 목록(dict 리스트)이 있다.
  - answer_key.json은 "samples" 아래 샘플명별로 "table" 목록을 가진다.
  - 행의 순서가 정답 표와 같다.

판정 규칙 (PRD 5번 기준):
  - 값 비교: 숫자끼리는 값으로 비교한다 (5와 5.0은 같은 값).
             문자열끼리는 그대로 비교한다 (공백, 대소문자 처리는 미정, 그대로 비교).
             문자열과 숫자가 섞이면 "판정 보류" (규칙 미정, PRD 5번 확인 필요).
  - 타입 비교: 기준 타입과 추출 타입이 다를 때만 "타입 불일치".
             int와 float는 다른 타입으로 본다 (STRICT_NUMERIC_TYPE, 확인 필요).
  - 필수 항목 누락 또는 빈 값이면 비교하지 않고 "보류"로 남긴다.
"""

import argparse
import json
import sys

REQUIRED_KEYS = [
    "item", "lsl", "usl", "typ",
    "Instrument Measuring", "remark", "guarantee",
]

# int와 float를 다른 타입으로 볼지 여부. 기대 결과표 확정 때 정우님이 정한다.
STRICT_NUMERIC_TYPE = True


def is_empty(value):
    return value is None or (isinstance(value, str) and value.strip() == "")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def type_name(value):
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    return type(value).__name__


def types_match(expected, extracted):
    exp_t, ext_t = type_name(expected), type_name(extracted)
    if not STRICT_NUMERIC_TYPE and {exp_t, ext_t} <= {"int", "float"}:
        return True
    return exp_t == ext_t


def compare_value(expected, extracted):
    """반환: '일치', '불일치', '판정 보류'"""
    if is_number(expected) and is_number(extracted):
        return "일치" if float(expected) == float(extracted) else "불일치"
    if isinstance(expected, str) and isinstance(extracted, str):
        return "일치" if expected == extracted else "불일치"
    # 문자열과 숫자가 섞인 경우: 규칙 미정
    return "판정 보류"


def check_required(row, row_no):
    """2단계 검사. 문제가 있으면 보류 사유 목록을 반환."""
    problems = []
    for key in REQUIRED_KEYS:
        if key not in row:
            problems.append(f"{row_no}행: 항목 '{key}' 없음")
        elif is_empty(row[key]):
            problems.append(f"{row_no}행: 항목 '{key}' 빈 값")
    return problems


def run(sample_path, answer_path, sample_name):
    with open(sample_path, encoding="utf-8") as f:
        sample = json.load(f)
    with open(answer_path, encoding="utf-8") as f:
        answer = json.load(f)

    if sample_name not in answer.get("samples", {}):
        return {"status": "보류", "reason": f"정답 표에 '{sample_name}' 없음"}

    answer_rows = answer["samples"][sample_name]["table"]
    sample_rows = sample.get("table", [])

    # 2단계: 검사
    holds = []
    if len(sample_rows) != len(answer_rows):
        holds.append(f"행 수 불일치: 샘플 {len(sample_rows)}, 정답 {len(answer_rows)}")
    for i, row in enumerate(sample_rows, start=1):
        holds.extend(check_required(row, i))

    if holds:
        return {"status": "보류", "sample": sample_name, "hold_reasons": holds}

    # 4단계: 항목별 비교
    details = []
    value_mismatch, type_mismatch, pending = [], [], []
    for i, (ext_row, exp_row) in enumerate(zip(sample_rows, answer_rows), start=1):
        for key in REQUIRED_KEYS:
            exp_val, ext_val = exp_row[key], ext_row[key]
            v = compare_value(exp_val, ext_val)
            t = "일치" if types_match(exp_val, ext_val) else "불일치"
            entry = {
                "행": i,
                "항목": key,
                "정답 값": exp_val,
                "추출 값": ext_val,
                "정답 타입": type_name(exp_val),
                "추출 타입": type_name(ext_val),
                "값 판정": v,
                "타입 판정": t,
            }
            details.append(entry)
            if v == "불일치":
                value_mismatch.append(entry)
            if v == "판정 보류":
                pending.append(entry)
            if t == "불일치":
                type_mismatch.append(entry)

    return {
        "status": "완료",
        "sample": sample_name,
        "summary": {
            "비교 항목 수": len(details),
            "값 불일치": len(value_mismatch),
            "타입 불일치": len(type_mismatch),
            "판정 보류": len(pending),
        },
        "값 불일치 목록": value_mismatch,
        "타입 불일치 목록": type_mismatch,
        "판정 보류 목록": pending,
        "전체 비교": details,
        "주의": "합성 샘플 기준 작동 확인용. 성능 판정 아님. 기대 결과표 확정 전이므로 작동 판정에 쓰지 않는다.",
    }


def main():
    parser = argparse.ArgumentParser(description="승인원서 추출 결과 자동 비교")
    parser.add_argument("--sample", required=True, help="샘플 JSON 경로")
    parser.add_argument("--answer-key", required=True, help="answer_key.json 경로")
    parser.add_argument("--sample-name", required=True, help="예: sample_normal")
    parser.add_argument("--out", help="결과를 저장할 JSON 경로 (없으면 화면 출력만)")
    args = parser.parse_args()

    result = run(args.sample, args.answer_key, args.sample_name)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"\n저장: {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
