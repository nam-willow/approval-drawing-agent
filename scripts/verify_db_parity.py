"""파일 방식과 DB 방식의 비교 결과(result.json)가 같은지 확인한다.

- 파일 방식: mentor_demo/reference/csv/<sample_id>.csv 를 그대로 cmp.run 에 넘긴다 (웹 앱 run_compare 와 같은 순서).
- DB 방식  : reference_rows 에서 같은 sample_id 를 조회해 만든 임시 CSV를 cmp.run 에 넘긴다 (webapp/db.py 그대로 사용).
- 두 결과를 키 단위로 비교해 차이를 목록으로 출력한다. 차이가 하나라도 있으면 종료 코드 1.

묶음
  A. 실제 추출 결과: extracted_v2/*.json (지금은 draw_t1_01 한 건)
  B. 50장 전부: 추출 입력으로 기준값 CSV 자체를 쓴 대체 입력. 정확도 측정이 아니라 두 경로가 같은지만 본다.

Claude API를 호출하지 않고, DB에는 조회만 한다 (쓰지 않음).
실행: python scripts/verify_db_parity.py   (DATABASE_URL 필요: db/.env)
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "webapp"))
sys.path.insert(0, str(ROOT / "approval_v2"))

import compare_approval_v3 as cmp  # noqa: E402
import db as dbmod  # noqa: E402

REF_DIR = ROOT / "mentor_demo" / "reference" / "csv"
EXTRACTED_DIR = ROOT / "extracted_v2"


def run_file(extracted: dict, ref_path: Path, sample_id: str) -> dict:
    """웹 앱 run_compare 와 같은 방식: 추출 JSON과 업로드한 기준값 파일을 임시 폴더에 써서 cmp.run."""
    with tempfile.TemporaryDirectory() as tmp:
        sample_path = Path(tmp) / "extracted.json"
        sample_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
        copied = Path(tmp) / ref_path.name
        copied.write_bytes(ref_path.read_bytes())
        return cmp.run(str(sample_path), str(copied), sample_id)


def run_db(extracted: dict, sample_id: str):
    """웹 앱 run_compare_db 와 같은 방식."""
    with tempfile.TemporaryDirectory() as tmp:
        sample_path = Path(tmp) / "extracted.json"
        sample_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
        return dbmod.compare_with_db_reference(str(sample_path), sample_id)


def diff(a, b, path="") -> list[str]:
    """두 JSON 값의 차이를 '경로: 파일 값 / DB 값' 목록으로."""
    if type(a) is not type(b):
        return [f"{path or '(root)'}: 파일 {a!r} / DB {b!r}"]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: {'파일에만 있음' if k in a else 'DB에만 있음'}")
            else:
                out += diff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list):
        out = [f"{path}: 길이 파일 {len(a)} / DB {len(b)}"] if len(a) != len(b) else []
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [f"{path}: 파일 {a!r} / DB {b!r}"]


def extraction_from_csv(path: Path, sample_id: str) -> dict:
    """묶음 B용 대체 추출 입력: 기준값 CSV의 글자를 그대로 추출값으로 쓴다 (빈 칸은 null)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["row_no"]))
    table = [{k: (r[k] if r[k] != "" else None) for k in cmp.REQUIRED_KEYS} for r in rows]
    return {"sample_id": sample_id, "table": table, "불확실_항목": [], "보류_사유": None}


def check(label: str, extracted: dict, sample_id: str) -> list[str]:
    ref_path = REF_DIR / f"{sample_id}.csv"
    if not ref_path.exists():
        return [f"{sample_id}: 파일 기준값 {ref_path.relative_to(ROOT)} 없음"]
    file_result = run_file(extracted, ref_path, sample_id)
    db_result, ref_version = run_db(extracted, sample_id)
    if db_result is None:
        return [f"{sample_id}: DB reference_rows 에 기준값 없음"]
    problems = [f"{sample_id} {p}" for p in diff(file_result, db_result)]
    sm = file_result["summary"]
    codes = sorted({h["사유_코드"] for h in file_result["보류 목록"]})
    mark = "같음" if not problems else f"다름 {len(problems)}곳"
    print(f"  [{label}] {sample_id:<12} ref_version {ref_version} · {file_result['처리_상태']} · "
          f"값 불일치 {sm['값 불일치']} · 보류 {sm['보류 건수']}{' ' + ','.join(codes) if codes else ''} → {mark}")
    return problems


def main() -> int:
    try:
        dbmod.database_url()
    except dbmod.DbConfigError as e:
        print(f"[중단] {e}")
        return 2

    problems, count = [], 0
    print("A. 실제 추출 결과 (extracted_v2)")
    for path in sorted(EXTRACTED_DIR.glob("*.json")):
        sid = path.stem
        problems += check("A", json.loads(path.read_text(encoding="utf-8")), sid)
        count += 1

    print("\nB. 50장 전부 (대체 추출 입력)")
    for path in sorted(REF_DIR.glob("*.csv")):
        problems += check("B", extraction_from_csv(path, path.stem), path.stem)
        count += 1

    print(f"\n비교한 쌍: {count}개 · 차이: {len(problems)}곳")
    for p in problems:
        print("  -", p)
    print("검증_상태: 미검증 (이 스크립트는 두 경로의 결과가 같은지만 본다. 추출 정확도와는 관계없다)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
