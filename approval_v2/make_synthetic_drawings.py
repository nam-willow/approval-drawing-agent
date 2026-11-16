#!/usr/bin/env python3
"""
합성 승인원서 도면 생성기 (레이아웃 유형 5개 x 10장 = 50장)

상태: 초안, 미검수. 합성 자료만 만든다. 실제 승인원서와 무관하다 (PRD 12번).
도면과 정답은 같은 값에서 만든다. 그래서 도면마다 정답을 알고 있고, 정확도를 셀 수 있다.

레이아웃 유형 (PRD 6번 표)
  T1: 한 페이지, 한 셀에 한 줄                                   -> PNG
  T2: 한 페이지, item 열이 넓고 열 간격이 넓음, 한 셀에 여러 줄     -> PNG
  T3: 표가 두 번째 장에 있음 (첫 장은 표지와 개정 이력)            -> PDF 2쪽
  T4: 표 아래에 설명문과 카피라이트 같은 줄글이 있음                -> PNG
  T5: 행이 많아 표가 두 장으로 나뉨 (두 번째 장에 머리글 반복)      -> PDF 2쪽

정답 규칙
  - 여러 줄 셀(T2)은 줄을 공백 한 칸으로 이어 붙인 값을 정답으로 쓴다.
  - 숫자 칸은 도면에 보이는 그대로가 정답이다 (14.0은 float 14.0, 13은 int 13).
  - 타입 열(*__type)은 생성한 값의 타입을 그대로 기록한다 (비교 스크립트 v2가 타입 열을 요구해서 넣는다).

출력
  synthetic_drawings/T1..T5/<sample_id>.png|pdf   도면 (값 없음. approval-extractor가 읽는 파일)
  synthetic_drawings/T3,T5/<sample_id>_p1.png, _p2.png  PDF의 페이지별 이미지 (PDF를 렌더링할 수 없는 환경용)
  synthetic_drawings/manifest.csv                 도면 목록 (값 없음)
  reference/reference_drawings.csv, .xlsx         정답 (approval-extractor 읽기 금지)
  reference/answer_key_drawings.json              정답 JSON (answer_key 형식, 읽기 금지)

사용법
  python make_synthetic_drawings.py [--seed 20261116] [--per-type 10] [--out-dir .]
  같은 seed면 같은 도면과 정답이 나온다. 기존 파일이 있으면 덮어쓰지 않고 멈춘다 (--force로 덮어씀).
"""
import argparse
import csv
import json
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFont

GENERATOR_VERSION = "v1"
W, H = 1240, 1754            # A4, 150 dpi
MARGIN = 50
FONT_PATH = r"C:\Windows\Fonts\malgun.ttf"
FONT_BOLD_PATH = r"C:\Windows\Fonts\malgunbd.ttf"
REQUIRED_KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
HEADERS = ["No", "Item", "LSL", "USL", "TYP", "Instrument Measuring", "Remark", "Guarantee"]

MATERIALS = ["스테인리스", "알루미늄", "플라스틱", "황동", "탄소강", "아연도금", "티타늄", "고무", "세라믹", "구리"]
PARTS = ["브라켓", "커버", "캡", "샤프트", "하우징", "와셔", "스페이서", "핀", "가스켓", "플레이트",
         "볼트", "너트", "슬리브", "클립"]
INSTRUMENTS = ["버니어캘리퍼스", "마이크로미터", "게이지 핀", "하이트 게이지", "3차원 측정기",
               "다이얼 게이지", "투영기", "경도계", "나사 게이지", "표면 거칠기 측정기"]
REMARK_TEXT = ["재측정 불필요", "외관 검사 병행", "샘플링 검사", "전수 검사", "초품 검사 필수", "도금 후 측정"]
GUARANTEE = ["출하 기준 충족", "기준 내 보증", "보증 기간 12개월", "보증 기간 24개월",
             "납품 후 6개월 보증", "치수 보증", "공정 능력 Cpk 1.33 이상"]
ITEM_SUFFIX_T2 = ["(표면 처리 후)", "(조립 상태)", "(열처리 후)", "(도장 전)", "(가공 완료)"]
GUARANTEE_SUFFIX_T2 = ["(출하일 기준)", "(고객 승인 후)", "(로트별)", "(입고 검사 포함)"]

LAYOUT_DESC = {
    "T1": "한 페이지, 한 셀에 한 줄",
    "T2": "한 페이지, item 열 넓음, 한 셀에 여러 줄",
    "T3": "표가 두 번째 장에 있음",
    "T4": "표 아래 줄글(설명, 카피라이트) 있음",
    "T5": "표가 두 장으로 나뉨",
}


# ---------------------------------------------------------------------------
# 값 생성
# ---------------------------------------------------------------------------
def to_value(hundredths, decimals):
    """1/100 단위 정수를 도면에 적을 값으로 바꾼다. decimals 0이면 int, 아니면 float."""
    if decimals == 0:
        return hundredths // 100
    return round(hundredths / 100, decimals)


def make_numbers(rng):
    gran = {0: 100, 1: 10, 2: 1}
    d_t, d_l, d_u = rng.choice([0, 1, 1, 2]), rng.choice([0, 1, 1, 2]), rng.choice([0, 1, 1, 2])
    typ_h = rng.randint(50, 5000)
    typ_h = max(gran[d_t], round(typ_h / gran[d_t]) * gran[d_t])
    tol_l = max(1, int(typ_h * rng.uniform(0.05, 0.3)))
    tol_u = max(1, int(typ_h * rng.uniform(0.05, 0.3)))
    lsl_h = ((typ_h - tol_l) // gran[d_l]) * gran[d_l]
    if lsl_h >= typ_h:
        lsl_h = typ_h - gran[d_l]
    lsl_h = max(0, lsl_h)
    usl_h = -(-(typ_h + tol_u) // gran[d_u]) * gran[d_u]
    if usl_h <= typ_h:
        usl_h = typ_h + gran[d_u]
    return to_value(lsl_h, d_l), to_value(usl_h, d_u), to_value(typ_h, d_t)


def make_rows(rng, n_rows, multiline):
    """정답 행 목록과 도면 표시용 행 목록을 만든다."""
    combos = [(m, p) for m in MATERIALS for p in PARTS]
    picked = rng.sample(combos, n_rows)
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    truth, display = [], []
    for i, (mat, part) in enumerate(picked):
        item = f"{mat} {part} {letters[i % len(letters)]}"
        lsl, usl, typ = make_numbers(rng)
        inst = rng.choice(INSTRUMENTS)
        remark = rng.randint(0, 3) if rng.random() < 0.35 else rng.choice(REMARK_TEXT)
        guar = rng.choice(GUARANTEE)
        item_lines, guar_lines = [item], [guar]
        if multiline:
            if rng.random() < 0.7:
                item_lines.append(rng.choice(ITEM_SUFFIX_T2))
            if rng.random() < 0.6:
                guar_lines.append(rng.choice(GUARANTEE_SUFFIX_T2))
        row = {
            "item": " ".join(item_lines), "lsl": lsl, "usl": usl, "typ": typ,
            "Instrument Measuring": inst, "remark": remark, "guarantee": " ".join(guar_lines),
        }
        truth.append(row)
        display.append([str(i + 1), item_lines, fmt(lsl), fmt(usl), fmt(typ), inst, fmt(remark), guar_lines])
    return truth, display


def fmt(v):
    return repr(v) if isinstance(v, float) else str(v)


def type_name(v):
    return "float" if isinstance(v, float) else "int" if isinstance(v, int) else "str"


# ---------------------------------------------------------------------------
# 그리기
# ---------------------------------------------------------------------------
_font_cache = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_BOLD_PATH if bold else FONT_PATH, size)
    return _font_cache[key]


def text_w(d, s, f):
    return d.textlength(s, font=f)


def fit_font(d, s, max_w, size, bold=False, min_size=13):
    while size > min_size and text_w(d, s, font(size, bold)) > max_w:
        size -= 1
    return font(size, bold)


def new_page():
    img = Image.new("RGB", (W, H), "white")
    return img, ImageDraw.Draw(img)


def draw_footer(d, doc_no, page, total):
    f = font(16)
    d.line([(MARGIN, H - 70), (W - MARGIN, H - 70)], fill="black", width=1)
    d.text((MARGIN, H - 60), f"{doc_no}  |  합성 자료 (SYNTHETIC) - 실제 문서 아님", font=f, fill="black")
    s = f"Page {page} / {total}"
    d.text((W - MARGIN - text_w(d, s, f), H - 60), s, font=f, fill="black")


def draw_header(d, meta, full=True):
    """머리 영역을 그리고 끝난 y를 돌려준다."""
    y = MARGIN
    d.text((MARGIN, y), "부품 승인원서", font=font(40, True), fill="black")
    d.text((MARGIN, y + 52), "PART APPROVAL SHEET", font=font(20), fill="black")
    # 결재 칸
    bx, bw, bh = W - MARGIN - 3 * 110, 110, 36
    for k, label in enumerate(["작성", "검토", "승인"]):
        x = bx + k * bw
        d.rectangle([x, y, x + bw, y + bh], outline="black", width=1)
        d.rectangle([x, y + bh, x + bw, y + bh + 60], outline="black", width=1)
        f = font(17)
        d.text((x + (bw - text_w(d, label, f)) / 2, y + 8), label, font=f, fill="black")
        name = f"합성{k + 1}"
        d.text((x + (bw - text_w(d, name, f)) / 2, y + bh + 20), name, font=f, fill="black")
    y += 120
    if not full:
        d.text((MARGIN, y), f"문서번호 {meta['doc_no']}   품명 {meta['part_name']}", font=font(18), fill="black")
        return y + 40
    info = [("문서번호", meta["doc_no"], "작성일", meta["date"]),
            ("품명", meta["part_name"], "Rev.", meta["rev"]),
            ("고객사", "합성 고객사", "공급사", "합성 공급사")]
    cw = [150, 420, 150, W - 2 * MARGIN - 720]
    rh = 40
    for r, cells in enumerate(info):
        x = MARGIN
        for c, val in enumerate(cells):
            d.rectangle([x, y, x + cw[c], y + rh], outline="black", width=1)
            if c % 2 == 0:
                d.rectangle([x + 1, y + 1, x + cw[c] - 1, y + rh - 1], fill=(235, 235, 235))
            d.text((x + 10, y + 8), val, font=font(18, c % 2 == 0), fill="black")
            x += cw[c]
        y += rh
    return y + 30


def col_widths(layout):
    if layout == "T2":
        return [45, 300, 95, 95, 95, 175, 175, 160]
    return [50, 250, 100, 100, 100, 190, 160, 190]


def row_height(lines, layout):
    line_h = 26 if layout == "T2" else 28
    pad = 22 if layout == "T2" else 20
    return max(1, lines) * line_h + pad


def draw_table(d, y, rows, layout, title="검사 기준표", header=True):
    d.text((MARGIN, y), title, font=font(24, True), fill="black")
    y += 42
    widths = col_widths(layout)
    size = 17 if layout == "T2" else 18
    pad = 12 if layout == "T2" else 8
    if header:
        hh = 44
        x = MARGIN
        for w, h in zip(widths, HEADERS):
            d.rectangle([x, y, x + w, y + hh], fill=(220, 220, 220), outline="black", width=1)
            f = fit_font(d, h, w - 2 * pad, size, bold=True)
            d.text((x + (w - text_w(d, h, f)) / 2, y + 11), h, font=f, fill="black")
            x += w
        y += hh
    for cells in rows:
        lines = [c if isinstance(c, list) else [c] for c in cells]
        rh = row_height(max(len(c) for c in lines), layout)
        x = MARGIN
        for c, (w, cell_lines) in enumerate(zip(widths, lines)):
            d.rectangle([x, y, x + w, y + rh], outline="black", width=1)
            ty = y + (rh - len(cell_lines) * (26 if layout == "T2" else 28)) / 2
            for ln in cell_lines:
                f = fit_font(d, ln, w - 2 * pad, size)
                tx = x + (w - text_w(d, ln, f)) / 2 if c in (0, 2, 3, 4) else x + pad
                d.text((tx, ty), ln, font=f, fill="black")
                ty += 26 if layout == "T2" else 28
            x += w
        y += rh
    return y


def table_height(rows, layout):
    return 42 + 44 + sum(row_height(max(len(c) if isinstance(c, list) else 1 for c in r), layout) for r in rows)


def draw_paragraph(d, y, title, lines):
    d.text((MARGIN, y), title, font=font(22, True), fill="black")
    y += 36
    for ln in lines:
        d.text((MARGIN + 10, y), ln, font=font(18), fill="black")
        y += 30
    return y


# ---------------------------------------------------------------------------
# 유형별 도면
# ---------------------------------------------------------------------------
def build_pages(layout, meta, display, rng):
    pages = []
    if layout in ("T1", "T2", "T4"):
        img, d = new_page()
        y = draw_header(d, meta)
        y = draw_table(d, y, display, layout)
        if layout == "T4":
            notes = [
                "1. 측정 환경은 온도 23 ± 2 ℃, 습도 50 ± 10 % 를 기준으로 한다.",
                "2. 표에 없는 치수는 일반 공차 KS B 0412 보통급을 적용한다.",
                "3. 외관 불량(긁힘, 찍힘, 이물)은 별도 한도 견본으로 판정한다.",
                "4. 변경점이 발생하면 사전에 서면으로 통보한다.",
            ]
            y = draw_paragraph(d, y + 40, "비고 사항", notes)
            d.text((MARGIN, y + 30), "© 2026 합성 데이터 생성기. 본 문서는 실제 제품, 회사, 사람과 무관합니다.",
                   font=font(16), fill="black")
            d.text((MARGIN, y + 58), "무단 복제 및 배포를 금합니다. (합성 문구)", font=font(16), fill="black")
        draw_footer(d, meta["doc_no"], 1, 1)
        pages.append(img)
    elif layout == "T3":
        img, d = new_page()
        y = draw_header(d, meta)
        hist = [["0", "2026-01-05", "최초 작성", "합성1"],
                ["1", "2026-03-12", "공차 변경 (합성)", "합성2"],
                [meta["rev"], meta["date"], "검사 방법 보완 (합성)", "합성1"]]
        d.text((MARGIN, y), "개정 이력", font=font(24, True), fill="black")
        y += 42
        ws = [120, 220, 560, W - 2 * MARGIN - 900]
        for r, cells in enumerate([["Rev.", "일자", "내용", "작성"]] + hist):
            x = MARGIN
            for w, c in zip(ws, cells):
                d.rectangle([x, y, x + w, y + 42], outline="black", width=1,
                            fill=(220, 220, 220) if r == 0 else None)
                d.text((x + 10, y + 9), c, font=font(18, r == 0), fill="black")
                x += w
            y += 42
        y = draw_paragraph(d, y + 40, "일반 사항", [
            "1. 본 승인원서는 합성 자료이며 실제 부품과 무관하다.",
            "2. 검사 기준표는 다음 장에 수록한다.",
            "3. 승인 후 변경은 개정 이력에 기록한다.",
        ])
        draw_footer(d, meta["doc_no"], 1, 2)
        pages.append(img)
        img, d = new_page()
        y = draw_header(d, meta, full=False)
        draw_table(d, y, display, layout)
        draw_footer(d, meta["doc_no"], 2, 2)
        pages.append(img)
    elif layout == "T5":
        img, d = new_page()
        y0 = draw_header(d, meta)
        room = (H - 110) - y0 - 30
        split = len(display)
        while table_height(display[:split], layout) > room:
            split -= 1
        if split >= len(display):
            raise RuntimeError("T5 행 수가 한 장에 다 들어감. 행 수를 늘려야 함.")
        draw_table(d, y0, display[:split], layout)
        d.text((W - MARGIN - 170, H - 105), "(다음 장에 계속)", font=font(17), fill="black")
        draw_footer(d, meta["doc_no"], 1, 2)
        pages.append(img)
        img, d = new_page()
        y = draw_header(d, meta, full=False)
        draw_table(d, y, display[split:], layout, title="검사 기준표 (계속)")
        draw_footer(d, meta["doc_no"], 2, 2)
        pages.append(img)
        meta["split_after_row"] = split
    return pages


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="합성 승인원서 도면 생성")
    p.add_argument("--seed", type=int, default=20261116)
    p.add_argument("--per-type", type=int, default=10)
    p.add_argument("--out-dir", default=os.path.dirname(os.path.abspath(__file__)))
    p.add_argument("--force", action="store_true", help="기존 출력 파일을 덮어씀")
    a = p.parse_args()

    draw_dir = os.path.join(a.out_dir, "synthetic_drawings")
    ref_dir = os.path.join(a.out_dir, "reference")
    ref_csv = os.path.join(ref_dir, "reference_drawings.csv")
    if os.path.exists(ref_csv) and not a.force:
        sys.exit(f"이미 있음: {ref_csv} (처음 결과를 덮어쓰지 않음. 덮어쓰려면 --force)")
    os.makedirs(ref_dir, exist_ok=True)

    rng = random.Random(a.seed)
    manifest, ref_records, answer_key = [], [], {}
    for layout in ["T1", "T2", "T3", "T4", "T5"]:
        os.makedirs(os.path.join(draw_dir, layout), exist_ok=True)
        for k in range(1, a.per_type + 1):
            sid = f"draw_{layout.lower()}_{k:02d}"
            n_rows = rng.randint(26, 34) if layout == "T5" else rng.randint(3, 8)
            truth, display = make_rows(rng, n_rows, multiline=(layout == "T2"))
            meta = {
                "doc_no": f"SYN-{layout}-{k:03d}",
                "part_name": f"합성 부품 {layout}-{k:02d}",
                "date": f"2026-{rng.randint(4, 10):02d}-{rng.randint(1, 28):02d}",
                "rev": str(rng.randint(2, 5)),
            }
            pages = build_pages(layout, meta, display, rng)
            ext = "pdf" if len(pages) > 1 else "png"
            rel = f"synthetic_drawings/{layout}/{sid}.{ext}"
            path = os.path.join(a.out_dir, rel)
            page_images = []
            if ext == "pdf":
                pages[0].save(path, "PDF", resolution=150, save_all=True, append_images=pages[1:])
                # PDF 렌더링 도구(poppler)가 없는 환경에서도 읽을 수 있도록 페이지별 PNG를 함께 저장한다.
                for pno, pg in enumerate(pages, 1):
                    prel = f"synthetic_drawings/{layout}/{sid}_p{pno}.png"
                    pg.save(os.path.join(a.out_dir, prel), "PNG")
                    page_images.append(prel)
            else:
                pages[0].save(path, "PNG")
                page_images.append(rel)

            manifest.append({"sample_id": sid, "layout_type": layout, "layout_desc": LAYOUT_DESC[layout],
                             "file": rel, "page_images": ";".join(page_images),
                             "pages": len(pages), "row_count": n_rows,
                             "table_page": 2 if layout == "T3" else 1,
                             "split_after_row": meta.get("split_after_row", "")})
            rows_json = []
            for j, row in enumerate(truth, 1):
                types = {key: type_name(row[key]) for key in REQUIRED_KEYS}
                rec = {"sample_id": sid, "layout_type": layout, "row_no": j}
                rec.update({key: row[key] for key in REQUIRED_KEYS})
                rec.update({f"{key}__type": types[key] for key in REQUIRED_KEYS})
                ref_records.append(rec)
                rows_json.append({**row, "_types": types})
            answer_key[sid] = {"layout_type": layout, "drawing": rel, "table": rows_json}

    with open(os.path.join(draw_dir, "manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0].keys()))
        w.writeheader()
        w.writerows(manifest)

    fields = ["sample_id", "layout_type", "row_no"] + REQUIRED_KEYS + [f"{k}__type" for k in REQUIRED_KEYS]
    with open(ref_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows([{k: (fmt(v) if isinstance(v, float) else v) for k, v in r.items()} for r in ref_records])

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "reference"
    ws.append(fields)
    for r in ref_records:
        ws.append([r[k] for k in fields])
    wb.save(os.path.join(ref_dir, "reference_drawings.xlsx"))

    with open(os.path.join(ref_dir, "answer_key_drawings.json"), "w", encoding="utf-8") as f:
        json.dump({"generator_version": GENERATOR_VERSION, "seed": a.seed,
                   "주의": "합성 도면 정답. approval-extractor는 이 파일을 읽지 않는다.",
                   "samples": answer_key}, f, ensure_ascii=False, indent=2)

    print(f"도면 {len(manifest)}장, 정답 행 {len(ref_records)}개 생성 (seed {a.seed})")


if __name__ == "__main__":
    main()
