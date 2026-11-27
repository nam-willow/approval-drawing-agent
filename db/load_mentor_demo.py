"""mentor_demo 합성 도면 50장과 기준값 CSV를 PostgreSQL에 넣는다.

넣는 테이블
  - samples        : mentor_demo/drawings/T1~T5 의 도면 50장
  - reference_rows : mentor_demo/reference/csv/<sample_id>.csv 의 행 (ref_version=1)

규칙
  - 값은 CSV 글자 그대로 TEXT로 넣는다 ("2.0", 앞뒤 공백 포함). 정규화는 비교 단계에서 한다.
  - 빈 칸은 NULL로 넣는다 (비교 단계에서 REFERENCE_EMPTY로 보류됨).
  - 같은 키가 이미 있으면 기존 행을 유지하고 건너뛴다 (ON CONFLICT DO NOTHING).
  - 전체를 한 트랜잭션으로 넣는다. 중간에 오류가 나면 아무것도 저장되지 않는다.
  - 넣기 전에 CSV를 모두 검사하고, 문제가 있으면 DB에 연결하지 않고 멈춘다.

실행 (프로젝트 루트에서)
  pip install psycopg2-binary python-dotenv
  copy db\\.env.example db\\.env      (값 채우기)
  python db/load_mentor_demo.py --dry-run   (DB 연결 없이 읽기/검사만)
  python db/load_mentor_demo.py             (실제 저장)
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = PROJECT_ROOT / "mentor_demo"
DRAWINGS_DIR = DEMO_DIR / "drawings"
REFERENCE_CSV_DIR = DEMO_DIR / "reference" / "csv"
ENV_FILE = Path(__file__).resolve().parent / ".env"

LAYOUT_TYPES = ["T1", "T2", "T3", "T4", "T5"]
REF_VERSION = 1

# CSV 열 이름 → reference_rows 열 이름
CSV_COLUMNS = {
    "sample_id": "sample_id",
    "row_no": "row_no",
    "item": "item",
    "lsl": "lsl",
    "usl": "usl",
    "typ": "typ",
    "Instrument Measuring": "instrument_measuring",
    "remark": "remark",
    "guarantee": "guarantee",
}
VALUE_FIELDS = ["item", "lsl", "usl", "typ", "instrument_measuring", "remark", "guarantee"]

REQUIRED_ENV = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"]


def rel(path: Path) -> str:
    """프로젝트 루트 기준 상대경로 (슬래시 구분). 나중에 S3 키로 바꿀 자리."""
    return path.relative_to(PROJECT_ROOT).as_posix()


# ---------------------------------------------------------------- 읽기

def collect_samples() -> list[dict]:
    """drawings/T1~T5 에서 도면 목록을 만든다.

    T1, T2, T4: <sample_id>.png 한 장 → drawing_key = png 경로, page_count = 1
    T3, T5    : <sample_id>.pdf + _p1.png, _p2.png → drawing_key = pdf 경로, page_count = PNG 장수
    """
    samples = []
    for layout in LAYOUT_TYPES:
        folder = DRAWINGS_DIR / layout
        if not folder.is_dir():
            raise SystemExit(f"[오류] 도면 폴더가 없습니다: {rel(folder)}")

        ids = set()
        for f in folder.iterdir():
            m = re.fullmatch(r"(draw_t\d_\d+)(?:_p\d+)?\.(png|pdf)", f.name)
            if m:
                ids.add(m.group(1))

        for sid in sorted(ids):
            pdf = folder / f"{sid}.pdf"
            single_png = folder / f"{sid}.png"
            page_pngs = sorted(folder.glob(f"{sid}_p*.png"))
            if pdf.exists():
                key, pages = pdf, max(len(page_pngs), 1)
            elif single_png.exists():
                key, pages = single_png, 1
            else:
                raise SystemExit(f"[오류] {sid}: PDF도 단일 PNG도 없습니다 ({rel(folder)})")
            samples.append({
                "sample_id": sid,
                "layout_type": layout,
                "drawing_key": rel(key),
                "page_count": pages,
            })
    return samples


def read_reference_csv(path: Path) -> list[dict]:
    """기준값 CSV 한 개를 읽는다. 값은 문자열 그대로, 빈 칸만 None."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("UTF-8, CP949 어느 쪽으로도 읽을 수 없습니다")

    reader = csv.DictReader(text.splitlines())
    header = reader.fieldnames or []
    missing = [c for c in CSV_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"열이 없습니다: {missing}")

    rows = []
    for line_no, rec in enumerate(reader, start=2):
        row = {}
        for csv_col, db_col in CSV_COLUMNS.items():
            v = rec.get(csv_col)
            row[db_col] = None if v is None or v == "" else v  # 공백 포함 값은 그대로 둔다
        try:
            row["row_no"] = int(row["row_no"])
        except (TypeError, ValueError):
            raise ValueError(f"{line_no}번째 줄 row_no 가 정수가 아닙니다: {rec.get('row_no')!r}")
        row["_line"] = line_no
        rows.append(row)
    return rows


def collect_reference(samples: list[dict]) -> tuple[list[dict], list[str]]:
    """CSV 전체를 읽고 검사한다. (넣을 행, 오류 목록)"""
    sample_ids = {s["sample_id"] for s in samples}
    all_rows, errors = [], []

    csv_files = sorted(REFERENCE_CSV_DIR.glob("*.csv"))
    if not csv_files:
        errors.append(f"기준값 CSV가 없습니다: {rel(REFERENCE_CSV_DIR)}")

    for path in csv_files:
        name_id = path.stem
        try:
            rows = read_reference_csv(path)
        except ValueError as e:
            errors.append(f"{path.name}: {e}")
            continue

        if name_id not in sample_ids:
            errors.append(f"{path.name}: drawings 폴더에 {name_id} 도면이 없습니다")
        if not rows:
            errors.append(f"{path.name}: 데이터 행이 없습니다")

        seen = set()
        for r in rows:
            if r["sample_id"] != name_id:
                errors.append(f"{path.name} {r['_line']}번째 줄: sample_id {r['sample_id']!r} 가 파일 이름과 다릅니다")
            if r["row_no"] in seen:
                errors.append(f"{path.name}: row_no {r['row_no']} 가 중복됩니다")
            seen.add(r["row_no"])
            r["source_file"] = rel(path)
            all_rows.append(r)

    csv_ids = {p.stem for p in csv_files}
    for sid in sorted(sample_ids - csv_ids):
        errors.append(f"{sid}: 기준값 CSV가 없습니다")
    return all_rows, errors


# ---------------------------------------------------------------- 저장

def connect():
    try:
        import psycopg2
    except ImportError:
        raise SystemExit("[오류] psycopg2 가 없습니다. 먼저 실행: pip install psycopg2-binary")
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE)
    except ImportError as e:
        print(f"[오류] dotenv 가 없습니다: {e}")
        pass  # 환경변수를 직접 설정했다면 dotenv 없이도 된다

    missing = [k for k in REQUIRED_ENV if not os.getenv(k)]
    if missing:
        raise SystemExit(
            f"[오류] DB 접속 정보가 비어 있습니다: {', '.join(missing)}\n"
            f"       {rel(ENV_FILE)} 에 값을 채우세요 (예시: db/.env.example)"
        )
    params = dict(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )
    if os.getenv("DB_SSLMODE"):
        params["sslmode"] = os.getenv("DB_SSLMODE")
    return psycopg2.connect(**params)


SQL_SAMPLE = """
INSERT INTO samples (sample_id, layout_type, drawing_key, page_count)
VALUES (%(sample_id)s, %(layout_type)s, %(drawing_key)s, %(page_count)s)
ON CONFLICT (sample_id) DO NOTHING
RETURNING sample_id
"""

SQL_REFERENCE = """
INSERT INTO reference_rows
  (sample_id, ref_version, source_file, row_no,
   item, lsl, usl, typ, instrument_measuring, remark, guarantee)
VALUES
  (%(sample_id)s, %(ref_version)s, %(source_file)s, %(row_no)s,
   %(item)s, %(lsl)s, %(usl)s, %(typ)s, %(instrument_measuring)s, %(remark)s, %(guarantee)s)
ON CONFLICT (sample_id, ref_version, row_no) DO NOTHING
RETURNING sample_id
"""


def insert_all(conn, samples: list[dict], ref_rows: list[dict]) -> dict:
    counts = {"samples_new": 0, "samples_skip": 0, "ref_new": 0, "ref_skip": 0}
    with conn:  # 정상 종료 시 commit, 예외 시 rollback
        with conn.cursor() as cur:
            for s in samples:
                cur.execute(SQL_SAMPLE, s)
                counts["samples_new" if cur.fetchone() else "samples_skip"] += 1
            for r in ref_rows:
                cur.execute(SQL_REFERENCE, {**r, "ref_version": REF_VERSION})
                counts["ref_new" if cur.fetchone() else "ref_skip"] += 1
    return counts


# ---------------------------------------------------------------- 실행

def main() -> int:
    ap = argparse.ArgumentParser(description="mentor_demo 도면과 기준값을 DB에 넣는다")
    ap.add_argument("--dry-run", action="store_true", help="DB에 연결하지 않고 읽기와 검사만 한다")
    args = ap.parse_args()

    samples = collect_samples()
    ref_rows, errors = collect_reference(samples)

    by_layout = {t: sum(1 for s in samples if s["layout_type"] == t) for t in LAYOUT_TYPES}
    empty_cells = [
        f"{r['sample_id']} {r['row_no']}행 {f}"
        for r in ref_rows for f in VALUE_FIELDS if r[f] is None
    ]
    print(f"도면(samples)        : {len(samples)}장  {by_layout}")
    print(f"기준값(reference_rows): {len(ref_rows)}행  (CSV {len({r['sample_id'] for r in ref_rows})}개)")
    print(f"빈 칸 → NULL         : {len(empty_cells)}칸  {empty_cells}")

    if errors:
        print("\n[중단] 검사에서 문제가 있어 DB에 넣지 않았습니다:")
        for e in errors:
            print("  -", e)
        return 1

    if args.dry_run:
        print("\n--dry-run: 검사 통과. DB에는 연결하지 않았습니다.")
        return 0

    conn = connect()
    try:
        c = insert_all(conn, samples, ref_rows)
    finally:
        conn.close()
    print(f"\n저장 완료 (한 트랜잭션)")
    print(f"  samples        : 새로 {c['samples_new']}건, 이미 있어 건너뜀 {c['samples_skip']}건")
    print(f"  reference_rows : 새로 {c['ref_new']}건, 이미 있어 건너뜀 {c['ref_skip']}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
