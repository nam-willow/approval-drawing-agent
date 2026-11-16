"""
승인원서 도면 확인 웹 앱 (Streamlit)

흐름: 도면과 기준값 업로드 → 4단계 추출 (Claude API, approval-extractor 지침) → 5단계 비교 (compare_approval_v3.py) → 결과 확인
- 판정, 정정, 원인 분류는 사람이 한다. 이 앱은 결과를 보여주고 파일로 남기기만 한다.
- 합성 도면만 사용한다 (실제 승인원서와 도면은 올리지 않는다).

실행: streamlit run webapp/app.py
"""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "approval_v2"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_approval_v3 as cmp  # noqa: E402  (5단계 규칙, 그대로 사용)
import extractor  # noqa: E402

RUNS_DIR = ROOT / "webapp_runs"
DEMO_EXTRACT_DIR = ROOT / "extracted_v2"
DEMO_DRAWINGS = ROOT / "approval_v2" / "synthetic_drawings"
DEMO_REFERENCE = ROOT / "approval_v2" / "reference" / "reference_drawings.csv"

st.set_page_config(page_title="승인원서 도면 확인", layout="wide")


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------
def show_value(v):
    return "(null)" if v is None else str(v)


def rows_for_display(rows, keys):
    return [{k: show_value(r.get(k)) for k in keys} for r in rows]


def get_api_key():
    try:
        if "ANTHROPIC_API_KEY" in st.secrets:
            return st.secrets["ANTHROPIC_API_KEY"]
    except Exception:  # secrets 파일이 없으면 넘어간다
        pass
    return os.environ.get("ANTHROPIC_API_KEY")


def save_run(sample_id, extracted, meta, result):
    """실행 결과를 새 폴더에 저장한다. 이전 실행은 덮어쓰지 않는다."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = RUNS_DIR / f"{stamp}_{sample_id}"
    n = 2
    while folder.exists():
        folder = RUNS_DIR / f"{stamp}_{sample_id}_run{n}"
        n += 1
    folder.mkdir(parents=True)
    (folder / "extracted.json").write_text(json.dumps(extracted, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if result is not None:
        (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return folder


def bundle_json(sample_id, extracted, meta, result):
    """보관용 묶음: 추출 결과, 비교 결과, 실행 정보를 한 파일로."""
    return json.dumps({
        "sample_id": sample_id,
        "내려받은_시각": dt.datetime.now().isoformat(timespec="seconds"),
        "실행_정보": meta,
        "추출_결과": extracted,
        "비교_결과": result,
        "주의": "검증_상태는 미검증이다. 판정과 정정은 사람이 한다.",
    }, ensure_ascii=False, indent=2)


KEEP_NOTICE = "서버에 남는 기록은 임시입니다 (배포 서버가 다시 시작되면 사라짐). 결과는 반드시 JSON으로 내려받아 보관하세요."


def run_compare(extracted, ref_name, ref_bytes, sample_id):
    with tempfile.TemporaryDirectory() as tmp:
        sample_path = Path(tmp) / "extracted.json"
        sample_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
        ref_path = Path(tmp) / Path(ref_name).name
        ref_path.write_bytes(ref_bytes)
        return cmp.run(str(sample_path), str(ref_path), sample_id)


def demo_samples():
    return sorted(p.stem for p in DEMO_EXTRACT_DIR.glob("*.json"))


def demo_drawing_files(sample_id):
    pages = sorted(DEMO_DRAWINGS.glob(f"*/{sample_id}_p*.png"))
    if not pages:
        pages = sorted(DEMO_DRAWINGS.glob(f"*/{sample_id}.png"))
    return [(p.name, p.read_bytes()) for p in pages]


# ---------------------------------------------------------------------------
# 사이드바: 실행 방식
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("실행 방식")
    mode = st.radio(
        "추출 방식",
        ["데모 (저장된 추출 결과, API 호출 없음)", "실제 추출 (Claude API)"],
        help="데모는 extracted_v2 폴더의 결과를 다시 보여줍니다. 실제 추출은 API 비용이 듭니다.",
    )
    is_demo = mode.startswith("데모")
    api_key = None
    if not is_demo:
        api_key = get_api_key()
        if api_key:
            st.success("API 키: 설정됨 (환경 변수 또는 secrets)")
        else:
            api_key = st.text_input("Anthropic API 키", type="password",
                                    help="이 세션에서만 쓰고 저장하지 않습니다.") or None
        st.caption(f"모델: {extractor.MODEL} · effort: {extractor.EFFORT}")
    st.divider()
    st.caption("워크플로우: 4단계 추출 (AI) → 5단계 비교 (규칙) → 6~8단계 판정 (사람)")
    st.caption("판정, 정정, 원인 분류는 이 앱이 하지 않습니다.")
    st.caption(KEEP_NOTICE)

st.title("승인원서 도면 확인")
st.write("도면에서 검사 기준표 값을 추출하고 기준값과 비교해, **값이 다른 항목만** 확인하도록 보여줍니다.")
st.warning("합성 도면만 올리세요. 실제 승인원서와 실제 도면은 사용하지 않습니다 (PRD 12번).")

# ---------------------------------------------------------------------------
# 1. 입력
# ---------------------------------------------------------------------------
st.header("1. 입력")
col_a, col_b = st.columns(2)

if is_demo:
    with col_a:
        samples = demo_samples()
        if not samples:
            st.error("데모용 추출 결과(extracted_v2/*.json)가 없습니다.")
            st.stop()
        sample_id = st.selectbox("sample_id (데모)", samples)
        drawing_files = demo_drawing_files(sample_id)
    with col_b:
        st.write("기준값 파일 (데모)")
        st.code(str(DEMO_REFERENCE.relative_to(ROOT)))
        ref_name, ref_bytes = DEMO_REFERENCE.name, DEMO_REFERENCE.read_bytes()
    synthetic_ok = True
else:
    with col_a:
        sample_id = st.text_input("sample_id", placeholder="예: draw_t1_01").strip()
        uploads = st.file_uploader("도면 (PNG, JPG 여러 장 또는 PDF 한 개)", type=["png", "jpg", "jpeg", "pdf"],
                                   accept_multiple_files=True)
        uploads = sorted(uploads or [], key=lambda f: f.name)  # 파일 이름 순서 = 페이지 순서 (_p1, _p2)
        drawing_files = [(f.name, f.getvalue()) for f in uploads]
    with col_b:
        ref_up = st.file_uploader("기준값 파일 (CSV, XLSX, JSON)", type=["csv", "xlsx", "json"])
        ref_name, ref_bytes = (ref_up.name, ref_up.getvalue()) if ref_up else (None, None)
        synthetic_ok = st.checkbox("올린 도면은 합성 도면입니다.")

if drawing_files:
    with st.expander(f"도면 미리보기 ({len(drawing_files)}개 파일)", expanded=True):
        cols = st.columns(min(len(drawing_files), 2))
        for i, (name, data) in enumerate(drawing_files):
            with cols[i % len(cols)]:
                if name.lower().endswith(".pdf"):
                    st.info(f"PDF: {name} (미리보기 없음)")
                else:
                    st.image(data, caption=name, width="stretch")

# ---------------------------------------------------------------------------
# 2. 4단계 추출
# ---------------------------------------------------------------------------
st.header("2. 추출 (4단계, AI)")
missing = []
if not sample_id:
    missing.append("sample_id")
if not drawing_files:
    missing.append("도면")
if not synthetic_ok:
    missing.append("합성 도면 확인")
pdfs = [n for n, _ in drawing_files if n.lower().endswith(".pdf")]
if pdfs and len(drawing_files) > 1:
    missing.append("도면 형식 (PDF는 한 개만, 이미지와 섞지 않음)")
if not is_demo and not api_key:
    missing.append("API 키")
if missing:
    st.info("필요한 입력: " + ", ".join(missing))

if st.button("추출 실행", type="primary", disabled=bool(missing)):
    st.session_state.pop("result", None)
    st.session_state.pop("saved_to", None)
    if is_demo:
        data = json.loads((DEMO_EXTRACT_DIR / f"{sample_id}.json").read_text(encoding="utf-8"))
        data.setdefault("보류_사유", None)
        meta = {"mode": "demo", "source": f"extracted_v2/{sample_id}.json"}
        st.session_state["extracted"], st.session_state["meta"] = data, meta
    else:
        with st.spinner("Claude가 도면을 읽고 있습니다..."):
            try:
                data, meta = extractor.extract(drawing_files, sample_id, api_key=api_key)
                meta.update({"mode": "api", "drawings": [n for n, _ in drawing_files]})
                st.session_state["extracted"], st.session_state["meta"] = data, meta
            except extractor.ExtractionError as e:
                st.error(f"추출 보류: {e}")
            except Exception as e:  # API 오류(인증, 네트워크 등)는 그대로 보여주고 멈춘다
                st.error(f"API 호출 실패: {type(e).__name__}: {e}")
    st.session_state["sample_id"] = sample_id

extracted = st.session_state.get("extracted")
if extracted and st.session_state.get("sample_id") == sample_id:
    s = extractor.summarize(extracted)
    if extracted.get("보류_사유"):
        st.error(f"처리_상태: 보류 · 사유: {extracted['보류_사유']} (담당: 검수 담당자)")
    else:
        st.success("처리_상태: 추출 완료")
    m1, m2, m3 = st.columns(3)
    m1.metric("행 수", s["행 수"])
    m2.metric("null 칸 수", s["null 칸 수"])
    m3.metric("불확실 항목 수", s["불확실 항목 수"])
    st.dataframe(rows_for_display(extracted.get("table") or [], extractor.REQUIRED_KEYS), width="stretch")
    if extracted.get("불확실_항목"):
        st.subheader("불확실 항목")
        st.dataframe(extracted["불확실_항목"], width="stretch")
    st.caption(extracted.get("주의", ""))
    st.download_button("추출 결과 JSON 받기", json.dumps(extracted, ensure_ascii=False, indent=2),
                       file_name=f"{sample_id}_extracted.json", mime="application/json", key="dl_extract_only")
    if not st.session_state.get("result"):
        st.caption("비교 전에도 추출 결과를 내려받아 보관할 수 있습니다.")

    # -----------------------------------------------------------------------
    # 3. 5단계 비교
    # -----------------------------------------------------------------------
    st.header("3. 비교 (5단계, 규칙)")
    if extracted.get("보류_사유"):
        st.info("추출이 보류되어 비교하지 않습니다.")
    elif not ref_bytes:
        st.info("기준값 파일을 올리면 비교할 수 있습니다.")
    elif st.button("비교 실행"):
        st.session_state["result"] = run_compare(extracted, ref_name, ref_bytes, sample_id)
        try:
            st.session_state["saved_to"] = save_run(sample_id, extracted, st.session_state.get("meta", {}),
                                                    st.session_state["result"])
        except OSError as e:  # 서버 저장이 안 되어도 화면과 내려받기는 그대로 쓴다
            st.session_state["saved_to"] = None
            st.warning(f"서버에 기록을 남기지 못했습니다 ({e}). 아래에서 JSON을 내려받아 보관하세요.")

    result = st.session_state.get("result")
    if result:
        sm = result["summary"]
        if result["처리_상태"] == "보류":
            st.error(f"처리_상태: 보류 · 보류 {sm['보류 건수']}건")
        else:
            st.success(f"처리_상태: 완료 · 값 불일치 {sm['값 불일치']}건")
        st.caption(f"검증_상태: {result['검증_상태']} · 비교_기준: {result['비교_기준']} · "
                   f"스크립트 {result['스크립트_버전']} / 정책 {result['정책_버전']}")
        c1, c2, c3 = st.columns(3)
        c1.metric("비교 항목 수", sm["비교 항목 수"])
        c2.metric("값 불일치", sm["값 불일치"])
        c3.metric("보류 건수", sm["보류 건수"])

        if result["값 불일치 목록"]:
            st.subheader("값 불일치 목록 (사람 확인 대상)")
            st.dataframe([{"행": d["행"], "항목": d["항목"], "기준 값": show_value(d["기준 값"]),
                           "추출 값": show_value(d["추출 값"])} for d in result["값 불일치 목록"]],
                         width="stretch")
        if result["보류 목록"]:
            st.subheader("보류 목록")
            st.dataframe([{k: show_value(v) for k, v in h.items()} for h in result["보류 목록"]],
                         width="stretch")
        with st.expander("전체 비교"):
            st.dataframe([{"행": d["행"], "항목": d["항목"], "기준 값": show_value(d["기준 값"]),
                           "추출 값": show_value(d["추출 값"]), "값 판정": d["값 판정"]}
                          for d in result["전체 비교"]], width="stretch")

        # -------------------------------------------------------------------
        # 4. 사람 확인과 저장
        # -------------------------------------------------------------------
        st.header("4. 사람 확인 (6~8단계)")
        st.write("값 불일치와 불확실 항목을 도면 원본과 대조해 판정해 주세요. 판정과 정정 채택은 사람이 합니다.")
        st.subheader("결과 보관 (내려받기)")
        st.warning(KEEP_NOTICE)
        st.download_button("전체 결과 묶음 JSON 받기 (보관용)",
                           bundle_json(sample_id, extracted, st.session_state.get("meta", {}), result),
                           file_name=f"{sample_id}_bundle.json", mime="application/json", type="primary",
                           key="dl_bundle")
        st.caption("묶음에는 추출 결과, 비교 결과, 실행 정보(모델, 토큰 등)가 함께 들어 있습니다.")
        d1, d2 = st.columns(2)
        d1.download_button("추출 결과만 JSON 받기", json.dumps(extracted, ensure_ascii=False, indent=2),
                           file_name=f"{sample_id}_extracted.json", mime="application/json", key="dl_extract")
        d2.download_button("비교 결과만 JSON 받기", json.dumps(result, ensure_ascii=False, indent=2),
                           file_name=f"{sample_id}_result.json", mime="application/json", key="dl_result")
        saved = st.session_state.get("saved_to")
        if saved:
            st.caption(f"서버 임시 기록: {Path(saved).relative_to(ROOT)}")
