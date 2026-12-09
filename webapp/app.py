"""
승인원서 도면 확인 웹 앱 (Streamlit) - 프로토타입(portfolio_prototype_upload.html) 화면 구성

흐름: 1. 입력 (도면, 기준값) → 2. 실행 (추출하기: 4단계 Claude API 추출 → 5단계 규칙 비교) → 3. 결과 (원본 도면과 추출값 나란히)
- API 키는 운영자(서버)의 키만 쓴다. 사용자는 키를 입력하지 않는다 (Streamlit Secrets 또는 환경 변수 ANTHROPIC_API_KEY).
- 판정, 정정, 원인 분류는 사람이 한다. 이 앱은 결과를 보여주고 내려받게만 한다.
- 합성 도면만 사용한다 (실제 승인원서와 도면은 올리지 않는다).

실행: streamlit run webapp/app.py
"""
import base64
import datetime as dt
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "approval_v2"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_approval_v3 as cmp  # noqa: E402  (5단계 규칙, 그대로 사용)
import db as dbmod  # noqa: E402  (DATABASE_URL 이 있을 때만 씀)
import extractor  # noqa: E402

RUNS_DIR = ROOT / "webapp_runs"
SAMPLE_ID = "draw_t1_01"
SAMPLE_EXTRACT = ROOT / "extracted_v2" / f"{SAMPLE_ID}.json"
SAMPLE_DRAWING = ROOT / "approval_v2" / "synthetic_drawings" / "T1" / f"{SAMPLE_ID}.png"
SAMPLE_REFERENCE = ROOT / "approval_v2" / "reference" / "reference_drawings.csv"
KEYS = extractor.REQUIRED_KEYS
HEADERS = {"item": "Item", "lsl": "LSL", "usl": "USL", "typ": "TYP", "Instrument Measuring": "Instrument Measuring",
           "remark": "Remark", "guarantee": "Guarantee"}
KEEP_NOTICE = "서버에 남는 기록은 임시입니다 (배포 서버가 다시 시작되면 사라짐). 결과는 JSON으로 내려받아 보관하세요."

st.set_page_config(page_title="승인원서 도면 추출", layout="wide", initial_sidebar_state="collapsed")

# ---------------------------------------------------------------------------
# 화면 스타일 (프로토타입 색과 구성)
# ---------------------------------------------------------------------------
st.markdown("""
<style>
  :root { --ink:#1d2433; --muted:#667085; --line:#e4e7ec; --accent:#2f5bd3; --warn:#b54708; --warn-bg:#fef0c7;
          --ok:#067647; --ok-bg:#ecfdf3; --err:#b42318; --err-bg:#fef3f2; }
  [data-testid="stSidebar"], [data-testid="collapsedControl"] { display:none; }
  .block-container { max-width:1680px; padding-top:1.5rem; }
  .app-header { background:#fff; border:1px solid var(--line); border-radius:12px; padding:22px 26px; margin-bottom:18px; }
  .app-header h1 { margin:0 0 6px; font-size:22px; color:var(--ink); padding:0; }
  .app-header p { margin:0; color:var(--muted); font-size:14px; }
  .tags { margin-top:12px; display:flex; flex-wrap:wrap; gap:8px; }
  .tag { font-size:12px; padding:3px 10px; border-radius:999px; border:1px solid var(--line); background:#fff; color:var(--muted); }
  .tag.warn { background:var(--warn-bg); border-color:#fedf89; color:var(--warn); }
  .tag.ok { background:var(--ok-bg); border-color:#abefc6; color:var(--ok); }
  .tag.err { background:var(--err-bg); border-color:#fecdca; color:var(--err); }
  .sec-title { font-size:17px; font-weight:700; margin:0 0 2px; color:var(--ink); }
  .sec-desc { margin:0 0 12px; color:var(--muted); font-size:13px; }
  .status { font-size:13px; margin-top:4px; }
  .status.ok { color:var(--ok); } .status.err { color:var(--err); } .status.idle { color:var(--muted); }
  ol.steps { margin:8px 0 0; padding:0; list-style:none; }
  ol.steps li { display:flex; gap:10px; padding:8px 0; border-bottom:1px solid var(--line); font-size:14px; }
  ol.steps li:last-child { border-bottom:none; }
  .sb { font-size:12px; padding:2px 8px; border-radius:4px; white-space:nowrap; height:fit-content; }
  .sb.done { background:var(--ok-bg); color:var(--ok); } .sb.wait { background:#f2f4f7; color:var(--muted); }
  .sb.skip { background:var(--warn-bg); color:var(--warn); } .sb.fail { background:var(--err-bg); color:var(--err); }
  .note { font-size:12px; color:var(--muted); }
  .drawing-box { border:1px solid var(--line); border-radius:8px; background:#fff; overflow:auto; max-height:460px; }
  .drawing-box img { display:block; width:100%; height:auto; }
  .drawing-box.big { max-height:none; }
  .drawing-box.zoomed img { width:200%; max-width:none; }
  .drawing-box.big.zoomed { max-height:75vh; }
  table.check { width:100%; border-collapse:collapse; font-size:13px; border:1px solid var(--line); border-radius:8px; }
  table.check th { text-align:left; color:var(--muted); font-weight:500; background:#f9fafb; padding:8px 10px;
                   border-bottom:1px solid var(--line); white-space:nowrap; }
  table.check td { padding:8px 10px; border-bottom:1px solid var(--line); vertical-align:top;
                   white-space:normal; word-break:keep-all; overflow-wrap:anywhere; }
  table.check tr.mm td { background:#fef3f2; color:var(--err); }
  table.check tr.unc td { background:#fef0c7; }
  table.check td.nowrap { white-space:nowrap; }
  .detail { margin-top:12px; border-left:3px solid var(--accent); background:#f7f8fa; padding:12px 14px; border-radius:6px; font-size:14px; }
  .detail .k { color:var(--muted); font-size:12px; }
  .detail .unc { margin-top:6px; color:var(--warn); } .detail .mm { margin-top:6px; color:var(--err); }
  .detail .plain { margin-top:6px; color:var(--muted); }
  .legend span { font-size:12px; padding:1px 8px; border-radius:4px; margin-right:6px; }
  .empty { color:var(--muted); font-size:14px; padding:24px 0; text-align:center; }
  .app-footer { color:var(--muted); font-size:12px; text-align:center; padding:8px 0 0; }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------
def plain(v):
    return "(null)" if v is None else str(v)


def esc(v):
    return html.escape("(null)" if v is None else str(v))


def _find_key(node, path=""):
    """Secrets 안에서 Anthropic 키를 찾는다. [섹션] 아래에 넣었거나 이름의 대소문자가 달라도 찾는다."""
    found_names = []
    try:
        items = list(node.items())
    except Exception:
        return None, found_names
    for name, value in items:
        full = f"{path}{name}"
        found_names.append(full)
        if hasattr(value, "items"):
            key, sub = _find_key(value, f"{full}.")
            found_names += sub
            if key:
                return key, found_names
            continue
        text = str(value).strip()
        upper = str(name).upper()
        if text.startswith("sk-ant-") or ("ANTHROPIC" in upper and "KEY" in upper and text):
            return text, found_names
    return None, found_names


def get_api_key():
    """운영자 키만 쓴다: Streamlit Secrets → 환경 변수. 사용자 입력은 받지 않는다.
    반환: (키 또는 None, 키를 못 찾았을 때 원인 설명)"""
    names = []
    try:
        key, names = _find_key(st.secrets)
        if key:
            return key, ""
    except Exception:  # secrets가 아예 없으면 넘어간다
        pass
    env = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if env:
        return env, ""
    if not names:
        return None, "Secrets가 비어 있습니다 (저장되지 않았거나 다른 앱에 넣었을 수 있음)."
    return None, ("Secrets는 있지만 Anthropic 키를 찾지 못했습니다. 저장된 항목 이름: "
                  + ", ".join(names) + ". 맨 위에 ANTHROPIC_API_KEY = \"sk-ant-...\" 형식으로 넣어 주세요.")


def guess_sample_id(names):
    if not names:
        return ""
    return re.sub(r"_p\d+$", "", Path(sorted(names)[0]).stem)


def run_compare(extracted, ref_name, ref_bytes, sample_id):
    with tempfile.TemporaryDirectory() as tmp:
        sample_path = Path(tmp) / "extracted.json"
        sample_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
        ref_path = Path(tmp) / Path(ref_name).name
        ref_path.write_bytes(ref_bytes)
        return cmp.run(str(sample_path), str(ref_path), sample_id)


def run_compare_db(extracted, sample_id):
    """DB 기준값으로 비교한다. 같은 형식의 임시 CSV를 만들어 같은 cmp.run 에 넘긴다.
    반환: (result 또는 None, ref_version 또는 None)"""
    with tempfile.TemporaryDirectory() as tmp:
        sample_path = Path(tmp) / "extracted.json"
        sample_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
        return dbmod.compare_with_db_reference(str(sample_path), sample_id)


def save_run_to_db(sample_id, extracted, meta, result, ref_version):
    """DB에도 실행 기록을 남긴다. 실패해도 화면과 로컬 기록, 내려받기는 그대로 쓴다. 반환: 화면에 보일 문장."""
    try:
        if not dbmod.sample_exists(sample_id):
            return f"DB 저장 건너뜀: samples 테이블에 {sample_id} 가 없습니다"
        saved = dbmod.save_run_db(sample_id, extracted, meta, result, ref_version)
    except Exception as e:  # 연결 끊김, 제약 조건 위반 등. 트랜잭션은 이미 되돌려졌다
        return f"DB 저장 실패 (저장된 것 없음): {type(e).__name__}: {e}"
    text = f"DB 저장: run_id {saved['run_id']} (실행 {saved['run_no']}번째)"
    if saved["comparison_id"]:
        text += f", comparison_id {saved['comparison_id']}, findings {saved['findings']}건"
    if saved["uncertain_skipped"]:
        text += f", 행 번호가 없는 불확실 항목 {saved['uncertain_skipped']}건은 저장하지 않음"
    return text


@st.cache_data(ttl=60, show_spinner=False)
def db_sample_list():
    return dbmod.list_samples()


def save_run(sample_id, extracted, meta, result):
    """실행 결과를 새 폴더에 남긴다 (이전 실행은 덮어쓰지 않음). 서버 기록은 임시다."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = RUNS_DIR / f"{stamp}_{sample_id}"
    n = 2
    while folder.exists():
        folder = RUNS_DIR / f"{stamp}_{sample_id}_run{n}"
        n += 1
    folder.mkdir(parents=True)
    for name, obj in (("extracted.json", extracted), ("meta.json", meta), ("result.json", result)):
        if obj is not None:
            (folder / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return folder


def bundle_json(sample_id, extracted, meta, result):
    return json.dumps({
        "sample_id": sample_id,
        "내려받은_시각": dt.datetime.now().isoformat(timespec="seconds"),
        "실행_정보": meta,
        "추출_결과": extracted,
        "비교_결과": result,
        "주의": "검증_상태는 미검증이다. 판정과 정정은 사람이 한다.",
    }, ensure_ascii=False, indent=2)


def drawings_html(drawings, big=False, zoom=False):
    """도면 이미지들을 HTML로. big=True 는 크게 보기 창용 (높이 제한 없음), zoom=True 는 2배."""
    parts = []
    for name, b in drawings:
        if name.lower().endswith(".pdf"):
            parts.append(f'<div class="note">PDF: {esc(name)} (미리보기 없음)</div>')
            continue
        mime = "image/png" if name.lower().endswith(".png") else "image/jpeg"
        b64 = base64.b64encode(b).decode()
        cls = "drawing-box" + (" big" if big else "") + (" zoomed" if zoom else "")
        parts.append(f'<div class="{cls}"><img alt="{esc(name)}" src="data:{mime};base64,{b64}"></div>'
                     f'<div class="note">{esc(name)}</div>')
    return "".join(parts)


@st.dialog("원본 도면", width=1400)
def show_drawing_dialog():
    """크게 보기 창. 닫기는 창 바깥을 누르거나 X 버튼."""
    zoom = st.toggle("2배로 보기 (스크롤로 이동)", key="dialog_zoom")
    st.markdown(drawings_html(st.session_state.run_drawings, big=True, zoom=zoom), unsafe_allow_html=True)


def steps_html(steps):
    items = [
        ("input", "입력 확인", "도면 형식, sample_id, 합성 도면 확인"),
        ("extract", "도면에서 값 추출 (4단계, AI)", "Claude API가 approval-extractor 지침대로 7개 항목을 읽음. 샘플은 저장된 결과 사용"),
        ("compare", "기준값 비교 (5단계, 규칙)", "compare_approval_v3.py. 값만 판정 (정책 v2)"),
        ("result", "결과 화면", "아래 3번에 원본 도면과 추출값을 나란히 표시"),
    ]
    labels = {"wait": "대기", "done": "완료", "skip": "건너뜀", "fail": "실패"}
    rows = []
    for key, title, note in items:
        s = steps.get(key, "wait")
        rows.append(f'<li><span class="sb {s}">{labels[s]}</span><div><b>{title}</b>'
                    f'<div class="note">{note}</div></div></li>')
    return '<ol class="steps">' + "".join(rows) + "</ol>"


def section(title, desc):
    st.markdown(f'<div class="sec-title">{title}</div><p class="sec-desc">{desc}</p>', unsafe_allow_html=True)


ss = st.session_state
for k, v in {"sample_loaded": False, "steps": {}, "run_msg": "", "extracted": None, "meta": None,
             "result": None, "run_drawings": [], "run_sample_id": ""}.items():
    ss.setdefault(k, v)

api_key, key_problem = get_api_key()

# DB: DATABASE_URL 이 있고 연결되면 "DB에서 샘플 선택"을 쓸 수 있다. 없으면 지금처럼 직접 올리기만 쓴다.
db_ready, db_problem, db_samples = False, "", []
if dbmod.is_configured():
    try:
        db_samples = db_sample_list()
        db_ready = True
    except Exception as e:
        db_problem = f"DB 연결 실패 ({type(e).__name__}). 직접 올리기만 사용합니다."

# ---------------------------------------------------------------------------
# 머리
# ---------------------------------------------------------------------------
key_tag = ('<span class="tag ok">API 키: 운영자 키 사용</span>' if api_key
           else '<span class="tag err">API 키 없음 (샘플만 가능)</span>')
st.markdown(f"""
<div class="app-header">
  <h1>승인원서 도면 추출: 입력 → 실행 → 결과</h1>
  <p>도면 이미지와 기준값 파일을 올린 뒤 추출하기를 누르면, Claude가 도면에서 검사 기준표 값을 읽고 규칙이 기준값과 비교합니다. 값이 다른 칸만 사람이 확인하면 됩니다.</p>
  <div class="tags">
    <span class="tag">합성 자료 전용 (실제 승인원서 업로드 금지)</span>
    <span class="tag">모델: {extractor.MODEL}</span>
    {key_tag}
    <span class="tag warn">검증 상태: 미검증</span>
  </div>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# 1. 입력
# ---------------------------------------------------------------------------
def input_from_db():
    """DB에서 샘플을 고른다. 도면은 samples.drawing_key 경로에서, 기준값은 reference_rows 에서 읽는다.
    목록 조회와 파일 읽기는 API를 쓰지 않는다. 추출은 항상 Claude가 도면을 새로 읽는다 (추출하기 1회 = API 1회).
    DB 기준값과 새 추출값을 비교해 모니터링하는 용도이므로, 저장된 예전 추출 결과는 쓰지 않는다."""
    opts = {s["sample_id"]: s for s in db_samples}
    if not opts:
        st.warning("samples 테이블이 비어 있습니다. db/load_mentor_demo.py 로 먼저 넣어 주세요.")
        return None
    c1, c2 = st.columns(2)
    sid = c1.selectbox("sample_id (DB samples)", list(opts), key="db_sample",
                       format_func=lambda x: f'{x} · {opts[x]["layout_type"] or "-"} · {opts[x]["page_count"]}쪽'
                                             f' · 기준값 {opts[x]["ref_rows"]}행')
    s = opts[sid]
    draw_problem, drawings, display = "", [], []
    try:
        drawings = [dbmod.read_drawing(s["drawing_key"])]
        display = dbmod.read_display_pages(s["drawing_key"])
    except (OSError, ValueError) as e:
        draw_problem = str(e)
    with c1:
        if drawings:
            st.markdown(f'<div class="status ok">도면: {esc(s["drawing_key"])}</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="status err">도면을 읽지 못함: {esc(draw_problem)}</div>', unsafe_allow_html=True)
    with c2:
        if s["ref_rows"]:
            st.markdown(f'<div class="status ok">기준값: DB reference_rows (ref_version {s["ref_version"]}, '
                        f'{s["ref_rows"]}행)</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="status idle">기준값: DB에 없음 (추출만 하고 비교는 건너뜀)</div>',
                        unsafe_allow_html=True)
    return {"sample_id": sid, "drawings": drawings, "display": display, "draw_problem": draw_problem,
            "has_ref": bool(s["ref_rows"])}


with st.container(border=True):
    section("1. 입력", "DB에서 샘플을 고르면 그 샘플의 도면(DB 경로)을 Claude가 새로 읽고, DB 기준값과 비교합니다. "
                     "직접 올리기를 고르면 도면과 기준값 파일을 올립니다. 직접 올리기의 샘플 버튼만 저장된 추출 결과를 씁니다 (API 호출 없음).")
    input_mode = "upload"
    if db_ready:
        picked = st.radio("입력 방식", ["DB에서 샘플 선택", "직접 올리기"], horizontal=True, key="input_mode")
        input_mode = "db" if picked.startswith("DB") else "upload"
    elif db_problem:
        st.warning(db_problem)

    db_input = None
    display_drawings = None  # None 이면 추출에 쓴 도면을 그대로 화면에 보여준다
    if input_mode == "db":
        db_input = input_from_db()
        source = "db" if db_input else None
        drawings = db_input["drawings"] if db_input else []
        display_drawings = db_input["display"] if db_input else []
        sample_id = db_input["sample_id"] if db_input else ""
        synthetic_ok = True  # samples 테이블은 합성 도면 목록이다
        ref_name, ref_bytes = None, None
        st.markdown('<div class="note" style="padding-top:8px">DB 샘플 사용 중 · 추출하기를 누르면 Claude가 도면을 새로 읽습니다 '
                    '(API 1회 호출, 운영자 키 사용)</div>', unsafe_allow_html=True)
    else:
        t1, t2 = st.columns([1, 3])
        if t1.button(f"샘플 불러오기 ({SAMPLE_ID})"):
            ss.sample_loaded = True
            ss.steps, ss.run_msg, ss.extracted, ss.result = {}, "", None, None
        up_col, ref_col = st.columns(2)
        with up_col:
            uploads = st.file_uploader("도면 이미지 (PNG, JPG 여러 장 또는 PDF 한 개)", type=["png", "jpg", "jpeg", "pdf"],
                                       accept_multiple_files=True, help="여러 장이면 파일 이름 순서가 페이지 순서입니다 (_p1, _p2).")
        with ref_col:
            ref_up = st.file_uploader("기준값 파일 (CSV, XLSX, JSON)", type=["csv", "xlsx", "json"],
                                      help="없으면 추출만 하고 비교는 건너뜁니다.")

        uploads = sorted(uploads or [], key=lambda f: f.name)
        if uploads:
            source = "upload"
            drawings = [(f.name, f.getvalue()) for f in uploads]
        elif ss.sample_loaded:
            source = "sample"
            drawings = [(SAMPLE_DRAWING.name, SAMPLE_DRAWING.read_bytes())]
        else:
            source, drawings = None, []
        if ref_up:
            ref_name, ref_bytes = ref_up.name, ref_up.getvalue()
        elif source == "sample":
            ref_name, ref_bytes = SAMPLE_REFERENCE.name, SAMPLE_REFERENCE.read_bytes()
        else:
            ref_name, ref_bytes = None, None

        with up_col:
            if drawings:
                st.markdown(f'<div class="status ok">확인: {esc(", ".join(n for n, _ in drawings))}'
                            f'{" (샘플)" if source == "sample" else ""}</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="status idle">대기 중</div>', unsafe_allow_html=True)
        with ref_col:
            if ref_name:
                st.markdown(f'<div class="status ok">확인: {esc(ref_name)}{" (샘플)" if source == "sample" and not ref_up else ""}</div>',
                            unsafe_allow_html=True)
            else:
                st.markdown('<div class="status idle">대기 중 (선택)</div>', unsafe_allow_html=True)

        if source == "upload":
            c1, c2 = st.columns(2)
            sample_id = c1.text_input("sample_id", value=guess_sample_id([n for n, _ in drawings]),
                                      help="기준값 파일의 sample_id와 같아야 비교됩니다.").strip()
            c2.write("")
            synthetic_ok = c2.checkbox("올린 도면은 합성 도면입니다 (실제 승인원서 아님).")
        else:
            sample_id = SAMPLE_ID if source == "sample" else ""
            synthetic_ok = True
        t2.markdown(f'<div class="note" style="padding-top:8px">'
                    f'{"샘플 파일 사용 중 (저장된 추출 결과)" if source == "sample" else "직접 올린 파일 사용 중" if source == "upload" else "아직 입력이 없습니다"}'
                    f'</div>', unsafe_allow_html=True)

use_saved = source == "sample"  # 저장된 추출 결과는 직접 올리기 화면의 샘플 버튼에서만 쓴다

# ---------------------------------------------------------------------------
# 2. 실행
# ---------------------------------------------------------------------------
problems = []
if not drawings:
    problems.append("도면")
if source == "upload":
    if not sample_id:
        problems.append("sample_id")
    if not synthetic_ok:
        problems.append("합성 도면 확인")
    pdfs = [n for n, _ in drawings if n.lower().endswith(".pdf")]
    if pdfs and len(drawings) > 1:
        problems.append("도면 형식 (PDF는 한 개만, 이미지와 섞지 않음)")
    if not api_key:
        problems.append("서버 API 키 (" + key_problem + ")")
if source == "db":
    if not drawings:
        problems = ["도면 파일 (" + db_input["draw_problem"] + ")"]
    elif not use_saved and not api_key:
        problems.append("서버 API 키 (" + key_problem + ")")

with st.container(border=True):
    section("2. 실행", "추출하기를 누르면 입력 확인 → 도면 추출 → 기준값 비교 → 결과 화면 순서로 진행합니다.")
    b1, b2 = st.columns([1, 3])
    run = b1.button("추출하기", type="primary", disabled=bool(problems))
    b2.markdown('<div class="note" style="padding-top:8px">'
                + ("필요한 입력: " + esc(", ".join(problems)) if problems else
                   ("저장된 추출 결과를 쓰므로 API를 호출하지 않습니다." if use_saved else "Claude API를 1회 호출합니다 (운영자 키 사용)."))
                + "</div>", unsafe_allow_html=True)

    if run:
        ss.steps = {"input": "done"}
        ss.extracted, ss.result, ss.meta = None, None, None
        ss.run_drawings = drawings if display_drawings is None else display_drawings
        ss.run_sample_id = sample_id
        msg = []
        ref_version = None  # DB 기준값으로 비교했을 때만 값이 생긴다
        if use_saved:
            data = json.loads(SAMPLE_EXTRACT.read_text(encoding="utf-8"))
            data.setdefault("보류_사유", None)
            meta = {"mode": "sample", "source": f"extracted_v2/{SAMPLE_ID}.json (저장된 Sub Agent 추출 결과)"}
        else:
            with st.spinner("Claude가 도면을 읽고 있습니다..."):
                try:
                    data, meta = extractor.extract(drawings, sample_id, api_key=api_key)
                    meta.update({"mode": "api", "drawings": [n for n, _ in drawings]})
                except extractor.ExtractionError as e:
                    data, meta = None, None
                    msg.append(f"추출 보류: {e}")
                except Exception as e:  # 인증, 잔액, 네트워크 오류는 그대로 보여주고 멈춘다
                    data, meta = None, None
                    msg.append(f"API 호출 실패: {type(e).__name__}: {e}")
        if data is None:
            ss.steps.update({"extract": "fail", "compare": "skip", "result": "skip"})
        else:
            ss.extracted, ss.meta = data, meta
            s = extractor.summarize(data)
            if data.get("보류_사유"):
                ss.steps.update({"extract": "fail", "compare": "skip"})
                msg.append(f"추출 보류: {data['보류_사유']}")
            else:
                ss.steps["extract"] = "done"
                msg.append(f"추출: {s['행 수']}행, null {s['null 칸 수']}칸, 불확실 {s['불확실 항목 수']}건")
                if source == "db":
                    try:
                        ss.result, ref_version = run_compare_db(data, sample_id)
                        if ss.result is None:
                            msg.append("DB에 이 샘플의 기준값이 없어 비교를 건너뜀")
                    except Exception as e:  # DB 조회 실패. 비교 규칙은 실행하지 않았다
                        ss.result = None
                        msg.append(f"DB 기준값 조회 실패: {type(e).__name__}: {e}")
                    if ref_version is not None:
                        meta["reference"] = f"DB reference_rows (sample_id {sample_id}, ref_version {ref_version})"
                elif ref_bytes:
                    ss.result = run_compare(data, ref_name, ref_bytes, sample_id)
                    meta["reference"] = f"파일 {Path(ref_name).name}"
                else:
                    msg.append("기준값 파일이 없어 비교를 건너뜀")
                if ss.result:
                    ss.steps["compare"] = "done" if ss.result["처리_상태"] == "완료" else "fail"
                    sm = ss.result["summary"]
                    msg.append(f"비교: {ss.result['처리_상태']}, 값 불일치 {sm['값 불일치']}건, 보류 {sm['보류 건수']}건")
                else:
                    ss.steps["compare"] = "skip"
            ss.steps["result"] = "done"
            try:
                save_run(sample_id, data, meta, ss.result)
            except OSError:
                pass  # 서버 기록이 안 되어도 화면과 내려받기는 그대로 쓴다
            if db_ready:  # 로컬 기록과 함께 DB에도 남긴다 (실패해도 화면과 내려받기는 그대로)
                msg.append(save_run_to_db(sample_id, data, meta, ss.result,
                                          ref_version if source == "db" else None))
        if meta and meta.get("mode") == "api":
            msg.append(f"토큰 입력 {meta['input_tokens']:,} / 출력 {meta['output_tokens']:,}")
        ss.run_msg = " · ".join(msg)

    st.markdown(steps_html(ss.steps), unsafe_allow_html=True)
    if ss.run_msg:
        failed = "fail" in ss.steps.values()
        (st.error if failed and ss.extracted is None else st.info)(ss.run_msg)

# ---------------------------------------------------------------------------
# 3. 결과
# ---------------------------------------------------------------------------
with st.container(border=True):
    section("3. 결과: 원본 도면과 추출값 나란히 보기",
            "노란 칸은 불확실, 빨간 칸은 기준값과 다른 칸입니다. 표 아래 \"확인할 칸 전체\"에서 모든 칸의 설명을 한 번에 볼 수 있고, 표 왼쪽 네모를 누르면 그 행만 자세히 볼 수 있습니다.")
    data = ss.extracted
    if not data or not data.get("table"):
        st.markdown('<div class="empty">추출하기를 누르면 결과가 여기에 나옵니다.</div>', unsafe_allow_html=True)
    else:
        result = ss.result
        rows = data["table"]
        unc = data.get("불확실_항목") or []
        unc_cells = {(int(u["행"]), u["항목"]): u["이유"] for u in unc}
        mm_cells = {}
        if result:
            mm_cells = {(d["행"], d["항목"]): d["기준 값"] for d in result["값 불일치 목록"]}

        left, right = st.columns([0.6, 1.7])  # 도면은 작게, 표는 넓게 (크게 보기는 창으로)
        with left:
            if st.button("원본 크게 보기", icon=":material/zoom_in:", key="open_drawing", width="stretch"):
                show_drawing_dialog()
            st.markdown(drawings_html(ss.run_drawings), unsafe_allow_html=True)
        with right:
            note = f"추출 결과 · {len(rows)}행 · 불확실 {len(unc)}건"
            if result:
                note += f" · 기준값과 다른 칸 {result['summary']['값 불일치']}건"
            st.markdown(f'<div class="note">{note}</div>', unsafe_allow_html=True)

            df = pd.DataFrame([{"행": str(i)} | {HEADERS[k]: "(null)" if r.get(k) is None else str(r.get(k)) for k in KEYS}
                               for i, r in enumerate(rows, 1)])

            def paint(frame):
                styles = pd.DataFrame("", index=frame.index, columns=frame.columns)
                for i in range(len(frame)):
                    for k in KEYS:
                        if (i + 1, k) in mm_cells:
                            styles.iloc[i, frame.columns.get_loc(HEADERS[k])] = "background-color:#fef3f2;color:#b42318"
                        elif (i + 1, k) in unc_cells:
                            styles.iloc[i, frame.columns.get_loc(HEADERS[k])] = "background-color:#fef0c7"
                return styles

            event = st.dataframe(df.style.apply(paint, axis=None), hide_index=True, width="stretch",
                                 on_select="rerun", selection_mode="single-row", key="rows_table")
            st.markdown('<div class="legend"><span style="background:#fef0c7">불확실</span>'
                        '<span style="background:#fef3f2;color:#b42318">기준값과 다름</span>'
                        '<span class="note">표 왼쪽 네모를 누르면 그 행의 설명이 아래에 나옵니다</span></div>',
                        unsafe_allow_html=True)
            sel = event.selection.rows[0] if event and event.selection.rows else 0
            r = rows[sel]
            parts = [f'<div class="k">행 {sel + 1} · 추출 값</div>',
                     f'<div>item: <b>{esc(r.get("item"))}</b> · lsl {esc(r.get("lsl"))} · usl {esc(r.get("usl"))} · '
                     f'typ {esc(r.get("typ"))}</div>',
                     f'<div>Instrument Measuring: {esc(r.get("Instrument Measuring"))} · remark: {esc(r.get("remark"))} · '
                     f'guarantee: {esc(r.get("guarantee"))}</div>']
            row_unc = [(k, why) for (i, k), why in unc_cells.items() if i == sel + 1]
            row_mm = [(k, ref) for (i, k), ref in mm_cells.items() if i == sel + 1]
            for k, why in row_unc:
                parts.append(f'<div class="unc">불확실 · {esc(k)}: {esc(why)}</div>')
            for k, ref in row_mm:
                parts.append(f'<div class="mm">기준값과 다름 · {esc(k)}: 추출 {esc(r.get(k))} / 기준 {esc(ref)}</div>')
            if not row_unc and not row_mm:
                parts.append('<div class="plain">불확실 표시 없음' + (", 기준값과 모두 일치" if result else "")
                             + ". 값의 정확도는 아직 검증되지 않았습니다.</div>")
            st.markdown('<div class="detail">' + "".join(parts) + "</div>", unsafe_allow_html=True)

        # 확인할 칸 전체: 값 불일치와 불확실을 한 표에 모아 행을 고르지 않아도 모두 보이게 한다
        check_rows = []
        for (i, k), ref in mm_cells.items():
            check_rows.append({"구분": "기준값과 다름", "행": i, "항목": k,
                               "추출 값": plain(rows[i - 1].get(k)) if i <= len(rows) else "",
                               "기준 값": plain(ref), "설명": unc_cells.get((i, k), "")})
        for (i, k), why in unc_cells.items():
            if (i, k) in mm_cells:
                continue
            check_rows.append({"구분": "불확실", "행": i, "항목": k,
                               "추출 값": plain(rows[i - 1].get(k)) if i <= len(rows) else "",
                               "기준 값": "" if not result else "일치", "설명": why})
        check_rows.sort(key=lambda x: (x["행"], 0 if x["구분"] == "기준값과 다름" else 1))
        st.markdown(f"**확인할 칸 전체** · 기준값과 다름 {len(mm_cells)}칸 · 불확실 {len(unc_cells)}칸")
        if check_rows:
            # 긴 설명이 잘리지 않도록 줄바꿈되는 HTML 표로 보여준다 (st.dataframe 칸은 한 줄로 잘림)
            cols = ["구분", "행", "항목", "추출 값", "기준 값", "설명"]
            head = "".join(f"<th>{c}</th>" for c in cols)
            body = "".join(
                f'<tr class="{"mm" if x["구분"] == "기준값과 다름" else "unc"}">'
                + "".join(f'<td class="nowrap">{esc(x[c])}</td>' if c in ("구분", "행", "항목")
                          else f"<td>{esc(x[c])}</td>" for c in cols) + "</tr>"
                for x in check_rows)
            st.markdown(f'<table class="check"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>',
                        unsafe_allow_html=True)
        else:
            st.caption("확인할 칸이 없습니다." + (" 모든 칸이 기준값과 일치했습니다." if result else ""))

        if result:
            st.divider()
            sm = result["summary"]
            st.markdown(f'**기준값 비교** · 처리_상태 {result["처리_상태"]} · 비교 {sm["비교 항목 수"]}칸 · '
                        f'값 불일치 {sm["값 불일치"]}건 · 보류 {sm["보류 건수"]}건')
            st.caption(f'검증_상태: {result["검증_상태"]} · 비교_기준: {result["비교_기준"]} · '
                       f'스크립트 {result["스크립트_버전"]} / 정책 {result["정책_버전"]}')
            if result["보류 목록"]:
                st.dataframe([{k: "" if v is None else str(v) for k, v in h.items()} for h in result["보류 목록"]],
                             width="stretch", hide_index=True)
            st.caption("값 불일치와 불확실 칸은 도면 원본과 대조해 사람이 판정합니다 (6~8단계). 이 화면은 판정하지 않습니다.")

        st.divider()
        st.markdown("**결과 보관 (내려받기)**")
        st.caption(KEEP_NOTICE)
        sid = ss.run_sample_id or "result"
        d1, d2, d3 = st.columns(3)
        d1.download_button("전체 결과 묶음 JSON 받기", bundle_json(sid, data, ss.meta, result),
                           file_name=f"{sid}_bundle.json", mime="application/json", type="primary", key="dl_bundle")
        d2.download_button("추출 결과만 받기", json.dumps(data, ensure_ascii=False, indent=2),
                           file_name=f"{sid}_extracted.json", mime="application/json", key="dl_extract")
        if result:
            d3.download_button("비교 결과만 받기", json.dumps(result, ensure_ascii=False, indent=2),
                               file_name=f"{sid}_result.json", mime="application/json", key="dl_result")

# ---------------------------------------------------------------------------
# 구현한 것 / 하지 않은 것
# ---------------------------------------------------------------------------
c_done, c_todo = st.columns(2)
with c_done.container(border=True):
    st.markdown('<div class="sec-title">구현한 것</div>', unsafe_allow_html=True)
    st.markdown("""
- DB에서 샘플 선택 (도면 경로와 기준값을 DB에서 읽음), 도면 업로드 (PNG, JPG 여러 장 또는 PDF), 샘플 불러오기
- 도면에서 7개 항목 추출 (Claude API, approval-extractor 지침 그대로)
- 기준값(DB 또는 파일)과 비교 (compare_approval_v3.py, 값만 판정)
- 원본 도면과 추출값 나란히 보기, 불확실·불일치 칸 표시, 원본 확대
- 결과 JSON 내려받기, DB 저장 (DB 연결 시), 검증 상태 "미검증" 고정
""")
with c_todo.container(border=True):
    st.markdown('<div class="sec-title">구현하지 않은 것</div>', unsafe_allow_html=True)
    st.markdown("""
- 정확도, 놓친 오류 비율 측정 (정답 세트 50장 미사용)
- 판정, 정정 채택, 원인 분류 기록 (사람이 함)
- DB에 "전체 비교" 목록 저장 (불일치와 보류만 저장. 전체는 내려받기 파일에 있음)
- 시간 절감 측정
""")

st.markdown('<div class="app-footer">자료 출처: approval_v2/synthetic_drawings, approval_v2/reference, extracted_v2. '
            '모든 자료는 합성 자료 기준입니다.</div>', unsafe_allow_html=True)
