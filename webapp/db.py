"""DB 연결 (PostgreSQL). 웹 앱의 기준값 조회, 도면 경로 조회, 실행 결과 저장을 맡는다.

- 접속 주소는 환경 변수 DATABASE_URL 에서만 읽는다. 비밀번호를 코드에 두지 않는다.
  로컬에서는 db/.env 또는 프로젝트 루트 .env 에 DATABASE_URL 을 적으면 읽는다 (둘 다 .gitignore 대상).
- 비교 규칙(compare_approval_v3.py)은 바꾸지 않는다. DB 기준값으로 지금과 같은 형식의 임시 CSV를 만들어
  같은 cmp.run 에 넘긴다.
- reviews(사람의 판정)는 쓰지 않는다. 검증_상태는 비교 스크립트가 쓴 "미검증" 그대로 저장한다.
"""
from __future__ import annotations

import csv
import functools
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "approval_v2"))

import compare_approval_v3 as cmp  # noqa: E402  (5단계 규칙, 그대로 사용)

# 기준값 CSV 열 (reference/*.csv 와 같은 순서와 이름)
CSV_HEADER = ["sample_id", "row_no", "item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
# 앱의 항목 이름 → DB 열 이름
FIELD_TO_COL = {"item": "item", "lsl": "lsl", "usl": "usl", "typ": "typ",
                "Instrument Measuring": "instrument_measuring", "remark": "remark", "guarantee": "guarantee"}
UPLOADED_REF_VERSION = 0  # 화면에서 올린 기준값 파일로 비교함 (schema.sql 주석 참고)
SAVED_MODEL = "saved:extracted_v2"  # 저장된 추출 결과를 쓴 실행 (API 호출 없음)


class DbConfigError(RuntimeError):
    """DATABASE_URL 이 없거나 형식이 맞지 않을 때."""


# ---------------------------------------------------------------- 연결

def _load_env_files():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    for p in (ROOT / "db" / ".env", ROOT / ".env"):
        if p.exists():
            load_dotenv(p, override=False)  # 이미 설정된 환경 변수가 우선


def database_url() -> str:
    _load_env_files()
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        raise DbConfigError(
            "환경 변수 DATABASE_URL 이 없습니다. db/.env 에 다음 형식으로 한 줄 추가하세요: "
            "DATABASE_URL=postgresql://<사용자>:<비밀번호>@<호스트>:5432/<DB 이름>")
    if not url.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
        raise DbConfigError("DATABASE_URL 은 postgresql:// 로 시작해야 합니다.")
    return url


def is_configured() -> bool:
    try:
        database_url()
        return True
    except DbConfigError:
        return False


@functools.lru_cache(maxsize=1)
def engine():
    from sqlalchemy import create_engine
    url = database_url()
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]  # psycopg 3 드라이버
    return create_engine(url, pool_pre_ping=True)


def _text(sql):
    from sqlalchemy import text
    return text(sql)


# ---------------------------------------------------------------- 조회

def list_samples() -> list[dict]:
    """샘플 목록과 기준값 행 수 (가장 높은 ref_version 기준)."""
    sql = _text("""
        SELECT s.sample_id, s.layout_type, s.drawing_key, s.page_count,
               COALESCE(r.n, 0) AS ref_rows, r.ref_version
        FROM samples s
        LEFT JOIN LATERAL (
            SELECT ref_version, count(*) AS n FROM reference_rows
            WHERE sample_id = s.sample_id
            GROUP BY ref_version ORDER BY ref_version DESC LIMIT 1
        ) r ON true
        ORDER BY s.sample_id
    """)
    with engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(sql)]


def get_sample(sample_id: str) -> dict | None:
    sql = _text("SELECT sample_id, layout_type, drawing_key, page_count FROM samples WHERE sample_id = :sid")
    with engine().connect() as conn:
        row = conn.execute(sql, {"sid": sample_id}).first()
    return dict(row._mapping) if row else None


def sample_exists(sample_id: str) -> bool:
    return get_sample(sample_id) is not None


# ---------------------------------------------------------------- 도면 파일
# drawing_key 는 지금 프로젝트 기준 상대경로다. S3로 옮기면 이 두 함수만 바꾼다.

def read_drawing(drawing_key: str) -> tuple[str, bytes]:
    """추출에 보낼 도면 파일 (이름, bytes). T3, T5는 PDF."""
    path = (ROOT / drawing_key).resolve()
    if ROOT not in path.parents:
        raise ValueError(f"drawing_key 가 프로젝트 밖을 가리킵니다: {drawing_key}")
    if not path.is_file():
        raise FileNotFoundError(f"도면 파일이 없습니다: {drawing_key}")
    return path.name, path.read_bytes()


def read_display_pages(drawing_key: str) -> list[tuple[str, bytes]]:
    """화면에 보여줄 이미지. PDF면 같은 폴더의 <이름>_p1.png, _p2.png ... (없으면 빈 목록)."""
    path = (ROOT / drawing_key).resolve()
    if path.suffix.lower() != ".pdf":
        return [read_drawing(drawing_key)]
    pages = sorted(path.parent.glob(f"{path.stem}_p*.png"),
                   key=lambda p: int(p.stem.rsplit("_p", 1)[1]) if p.stem.rsplit("_p", 1)[1].isdigit() else 0)
    return [(p.name, p.read_bytes()) for p in pages]


# ---------------------------------------------------------------- 기준값 → 임시 CSV → 비교

def make_reference_csv(sample_id: str, dest_dir) -> tuple[Path, int] | None:
    """reference_rows 에서 가장 높은 ref_version 의 행을 지금 CSV와 같은 형식으로 쓴다.
    파일 이름은 원래 source_file 이름과 같게 한다 (결과의 기준값_파일 값이 같아지도록).
    반환: (CSV 경로, ref_version). 기준값이 없으면 None."""
    sql = _text("""
        SELECT ref_version, source_file, row_no, item, lsl, usl, typ,
               instrument_measuring, remark, guarantee
        FROM reference_rows
        WHERE sample_id = :sid
          AND ref_version = (SELECT max(ref_version) FROM reference_rows WHERE sample_id = :sid)
        ORDER BY row_no
    """)
    with engine().connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(sql, {"sid": sample_id})]
    if not rows:
        return None
    name = Path(rows[0]["source_file"]).stem + ".csv"
    path = Path(dest_dir) / name
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for r in rows:
            w.writerow([sample_id, r["row_no"]] +
                       ["" if r[FIELD_TO_COL[k]] is None else r[FIELD_TO_COL[k]] for k in cmp.REQUIRED_KEYS])
    return path, rows[0]["ref_version"]


def compare_with_db_reference(sample_path: str, sample_id: str) -> tuple[dict | None, int | None]:
    """추출 JSON 파일과 DB 기준값을 cmp.run 으로 비교한다. 기준값이 없으면 (None, None)."""
    with tempfile.TemporaryDirectory() as tmp:
        made = make_reference_csv(sample_id, tmp)
        if made is None:
            return None, None
        ref_path, ref_version = made
        return cmp.run(str(sample_path), str(ref_path), sample_id), ref_version


# ---------------------------------------------------------------- 실행 결과 저장

def _s(v):
    return None if v is None else str(v)


def save_run_db(sample_id: str, extracted: dict, meta: dict | None, result: dict | None,
                ref_version: int | None) -> dict:
    """한 번의 실행을 한 트랜잭션으로 저장한다. 중간에 실패하면 아무것도 남지 않는다.
    반환: {"run_id", "run_no", "comparison_id", "findings", "uncertain_skipped"}"""
    meta = meta or {}
    model = meta.get("model") or (SAVED_MODEL if meta.get("mode") in ("sample", "saved") else "unknown")
    hold_reason = extracted.get("보류_사유")
    status = "보류" if hold_reason else "완료"
    out = {"run_id": None, "run_no": None, "comparison_id": None, "findings": 0, "uncertain_skipped": 0}

    with engine().begin() as conn:  # 정상 종료 시 commit, 예외 시 rollback
        # 같은 샘플을 동시에 저장해도 run_no 가 겹치지 않도록 샘플 행을 잠근다
        conn.execute(_text("SELECT 1 FROM samples WHERE sample_id = :sid FOR UPDATE"), {"sid": sample_id})
        run_no = conn.execute(_text(
            "SELECT COALESCE(max(run_no), 0) + 1 FROM extraction_runs WHERE sample_id = :sid"),
            {"sid": sample_id}).scalar_one()
        run_id = conn.execute(_text("""
            INSERT INTO extraction_runs (sample_id, run_no, model, status, hold_reason)
            VALUES (:sid, :no, :model, :status, :hold) RETURNING run_id"""),
            {"sid": sample_id, "no": run_no, "model": model, "status": status, "hold": hold_reason}).scalar_one()
        out.update(run_id=run_id, run_no=run_no)

        rows = extracted.get("table") or []
        if rows:
            conn.execute(_text("""
                INSERT INTO extracted_rows (run_id, row_no, item, lsl, usl, typ, instrument_measuring, remark, guarantee)
                VALUES (:run_id, :row_no, :item, :lsl, :usl, :typ, :instrument_measuring, :remark, :guarantee)"""),
                [{"run_id": run_id, "row_no": i} | {FIELD_TO_COL[k]: _s(r.get(k)) for k in cmp.REQUIRED_KEYS}
                 for i, r in enumerate(rows, 1)])

        unc = []
        for u in extracted.get("불확실_항목") or []:
            try:
                unc.append({"run_id": run_id, "row_no": int(u["행"]), "field": str(u["항목"]),
                            "reason": str(u.get("이유") or "")})
            except (KeyError, TypeError, ValueError):
                out["uncertain_skipped"] += 1  # 행 번호가 없는 항목은 기본키를 만들 수 없어 건너뛴다
        if unc:
            conn.execute(_text("""
                INSERT INTO uncertain_cells (run_id, row_no, field_name, reason)
                VALUES (:run_id, :row_no, :field, :reason)
                ON CONFLICT DO NOTHING"""), unc)

        if result is not None:
            comparison_id = conn.execute(_text("""
                INSERT INTO comparisons (run_id, sample_id, ref_version, script_version, policy_version,
                                         processing_status, verification_status)
                VALUES (:run_id, :sid, :ref, :sv, :pv, :ps, :vs) RETURNING comparison_id"""),
                {"run_id": run_id, "sid": sample_id,
                 "ref": UPLOADED_REF_VERSION if ref_version is None else ref_version,
                 "sv": result["스크립트_버전"], "pv": result["정책_버전"],
                 "ps": result["처리_상태"], "vs": result["검증_상태"]}).scalar_one()
            out["comparison_id"] = comparison_id

            findings = [{"cid": comparison_id, "kind": "값불일치", "row_no": d["행"], "field": d["항목"],
                         "ext": _s(d["추출 값"]), "ref": _s(d["기준 값"]), "code": None, "detail": None,
                         "resume": None} for d in result["값 불일치 목록"]]
            findings += [{"cid": comparison_id, "kind": "보류", "row_no": h["행"], "field": h["항목"],
                          "ext": None, "ref": None, "code": h["사유_코드"], "detail": h["사유"],
                          "resume": h["재개_조건"]} for h in result["보류 목록"]]
            if findings:
                conn.execute(_text("""
                    INSERT INTO findings (comparison_id, kind, row_no, field_name, extracted_value,
                                          reference_value, hold_code, detail, resume_condition)
                    VALUES (:cid, :kind, :row_no, :field, :ext, :ref, :code, :detail, :resume)"""), findings)
            out["findings"] = len(findings)
    return out
