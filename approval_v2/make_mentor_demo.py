#!/usr/bin/env python3
"""
멘토 시연용 예시 파일 생성 (합성 도면 50장 + 기준값 파일)

웹 앱은 도면에서 값을 새로 추출하고, 올린 기준값 파일과 비교한다.
그래서 "값이 다른 경우"를 보여주려면 기준값 파일 쪽에 일부러 다른 값을 넣는다.
도면을 정확히 읽었다면, 기준값을 바꾼 칸이 바로 "값 불일치"로 나와야 한다.

기준값 상태 (유형마다 10장)
  정상       3장: 도면과 같은 값            → 완료, 값 불일치 0
  표기 차이  1장: 1.0 → "1", 13 → "13.0", 앞뒤 공백 → 완료, 값 불일치 0 (정책 v2: 값이 같으면 일치)
  값 다름    4장: 1~3칸을 다른 값으로 바꿈  → 완료, 값 불일치 = 바꾼 칸 수
  보류       2장: 행 순서 바뀜(ROW_ORDER), 행 빠짐(ROW_COUNT), 빈 칸(REFERENCE_EMPTY), 샘플명 다름(NO_ANSWER) 중 하나

기대 결과는 "AI가 도면을 정확히 읽었다"는 가정이다. AI가 잘못 읽으면 그 칸이 추가로 불일치가 된다.

사용법: python approval_v2/make_mentor_demo.py [--out mentor_demo] [--seed 20261117]
"""
import argparse
import csv
import json
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "approval_v2"))
import compare_approval_v3 as cmp  # noqa: E402

KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
NUM_KEYS = ["lsl", "usl", "typ"]
TEXT_SWAP = {
    "Instrument Measuring": ["버니어캘리퍼스", "마이크로미터", "게이지 핀", "하이트 게이지", "3차원 측정기",
                             "다이얼 게이지", "투영기", "경도계", "나사 게이지", "표면 거칠기 측정기"],
    "guarantee": ["출하 기준 충족", "기준 내 보증", "보증 기간 12개월", "보증 기간 24개월", "납품 후 6개월 보증",
                  "치수 보증", "공정 능력 Cpk 1.33 이상"],
    "remark": ["재측정 불필요", "외관 검사 병행", "샘플링 검사", "전수 검사", "초품 검사 필수", "도금 후 측정"],
}
HOLD_KINDS = ["ROW_ORDER", "ROW_COUNT", "REFERENCE_EMPTY", "NO_ANSWER"]


def fmt(v):
    if v is None:
        return ""
    return repr(v) if isinstance(v, float) else str(v)


def change_number(rng, v):
    """숫자를 그럴듯하게 다른 숫자로 바꾼다 (자리 바뀜, 소수점 이동, 끝자리 변경)."""
    s = fmt(v)
    kind = rng.choice(["digits", "decimal", "last"])
    if kind == "digits" and len(s.replace(".", "")) >= 2:
        chars = [c for c in s]
        idx = [i for i, c in enumerate(chars) if c.isdigit()]
        i, j = idx[-2], idx[-1]
        if chars[i] != chars[j]:
            chars[i], chars[j] = chars[j], chars[i]
            out = "".join(chars)
            return float(out) if "." in out else int(out)
    if kind == "decimal" and isinstance(v, (int, float)) and v != 0:
        return round(v * 10, 2) if isinstance(v, float) else v * 10
    new = round(float(v) + rng.choice([0.1, 0.2, 0.5, 1]), 2)
    return int(new) if isinstance(v, int) and new == int(new) else new


def change_text(rng, key, v):
    if key == "remark" and isinstance(v, int):
        return rng.choice(TEXT_SWAP["remark"])  # 숫자 칸에 글자 → 값 불일치 (P1)
    pool = [x for x in TEXT_SWAP.get(key, []) if x != v]
    if pool and rng.random() < 0.7:
        return rng.choice(pool)
    s = str(v)
    return s.replace(" ", "", 1) if " " in s else s + " A"  # 띄어쓰기나 글자 하나 차이


def make_variant(rng, sid, rows, category, hold_kind):
    ref = [dict(r) for r in rows]
    ref_sid = sid
    changes = []
    expect = {"처리_상태": "완료", "값_불일치": 0, "보류_코드": ""}
    if category == "표기 차이":
        for i, r in enumerate(ref, 1):
            for k in NUM_KEYS:
                v = r[k]
                if isinstance(v, float) and v == int(v):
                    r[k] = str(int(v)); changes.append((i, k, v, r[k]))
                elif isinstance(v, int) and len(changes) < 4:
                    r[k] = f"{v}.0"; changes.append((i, k, v, r[k]))
        r = ref[0]
        r["Instrument Measuring"] = f" {r['Instrument Measuring']} "
        changes.append((1, "Instrument Measuring", rows[0]["Instrument Measuring"], r["Instrument Measuring"]))
    elif category == "값 다름":
        cells = [(i, k) for i in range(1, len(ref) + 1) for k in KEYS if k != "item"]
        picked = rng.sample(cells, rng.randint(1, 3))
        for i, k in sorted(picked):
            old = ref[i - 1][k]
            new = change_number(rng, old) if k in NUM_KEYS else change_text(rng, k, old)
            if cmp.compare_value(old, new) == "일치":
                new = f"{fmt(old)} (변경)"
            ref[i - 1][k] = new
            changes.append((i, k, old, new))
        expect["값_불일치"] = len(changes)
    elif category == "보류":
        expect.update({"처리_상태": "보류", "보류_코드": hold_kind})
        if hold_kind == "ROW_ORDER":
            ref[0], ref[1] = ref[1], ref[0]
            changes.append((1, "행 순서", "1행↔2행", "바뀜"))
        elif hold_kind == "ROW_COUNT":
            dropped = ref.pop()
            changes.append((len(rows), "행 전체", dropped["item"], "빠짐"))
        elif hold_kind == "REFERENCE_EMPTY":
            i, k = rng.randint(1, len(ref)), rng.choice(["usl", "typ", "guarantee"])
            changes.append((i, k, ref[i - 1][k], "(빈 칸)"))
            ref[i - 1][k] = None
        elif hold_kind == "NO_ANSWER":
            ref_sid = f"{sid}_rev2"
            changes.append(("-", "sample_id", sid, ref_sid))
    return ref_sid, ref, changes, expect


def write_csv(path, records):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["sample_id", "row_no"] + KEYS)
        w.writeheader()
        for rec in records:
            w.writerow({k: fmt(rec.get(k)) if k in KEYS else rec[k] for k in ["sample_id", "row_no"] + KEYS})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "mentor_demo"))
    p.add_argument("--seed", type=int, default=20261117)
    a = p.parse_args()
    out = Path(a.out)
    if out.exists():
        sys.exit(f"이미 있음: {out} (덮어쓰지 않음)")
    rng = random.Random(a.seed)
    ak = json.loads((ROOT / "approval_v2/reference/answer_key_drawings.json").read_text(encoding="utf-8"))["samples"]
    src_draw = ROOT / "approval_v2/synthetic_drawings"

    (out / "reference" / "csv").mkdir(parents=True)
    all_records, all_json, expected = [], {}, []
    for t_idx, layout in enumerate(["T1", "T2", "T3", "T4", "T5"]):
        (out / "drawings" / layout).mkdir(parents=True)
        cats = ["정상"] * 3 + ["표기 차이"] + ["값 다름"] * 4 + ["보류"] * 2
        rng.shuffle(cats)
        holds = [HOLD_KINDS[(2 * t_idx) % 4], HOLD_KINDS[(2 * t_idx + 1) % 4]]
        for k in range(1, 11):
            sid = f"draw_{layout.lower()}_{k:02d}"
            rows = [{key: r[key] for key in KEYS} for r in ak[sid]["table"]]
            cat = cats[k - 1]
            hold_kind = holds.pop(0) if cat == "보류" else ""
            ref_sid, ref, changes, expect = make_variant(rng, sid, rows, cat, hold_kind)

            files = sorted(src_draw.glob(f"{layout}/{sid}*"))
            for f in files:
                shutil.copy2(f, out / "drawings" / layout / f.name)
            upload = [f.name for f in files if f.suffix == ".png"]

            recs = [{"sample_id": ref_sid, "row_no": i} | r for i, r in enumerate(ref, 1)]
            write_csv(out / "reference" / "csv" / f"{sid}.csv", recs)
            all_records += recs
            all_json[ref_sid] = {"table": ref}
            expected.append({
                "sample_id": sid, "유형": layout,
                "올릴_도면": " + ".join(f"drawings/{layout}/{n}" for n in upload),
                "올릴_기준값": f"reference/csv/{sid}.csv",
                "기준값_상태": cat + (f" ({hold_kind})" if hold_kind else ""),
                "바꾼_내용": "; ".join(f"{i}행 {key}: {fmt(o) if not isinstance(o, str) else o} → {fmt(n) if not isinstance(n, str) else n}"
                                    for i, key, o, n in changes),
                "기대_처리_상태": expect["처리_상태"], "기대_값_불일치": expect["값_불일치"],
                "기대_보류_코드": expect["보류_코드"], "행_수": len(rows),
            })

    write_csv(out / "reference" / "reference_all.csv", all_records)
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "기준값"
    ws.append(["sample_id", "row_no"] + KEYS)
    for rec in all_records:
        ws.append([rec["sample_id"], rec["row_no"]] + [rec.get(k) for k in KEYS])
    wb.save(out / "reference" / "reference_all.xlsx")
    (out / "reference" / "reference_all.json").write_text(
        json.dumps({"samples": all_json}, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out / "expected_results.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(expected[0].keys()))
        w.writeheader(); w.writerows(expected)
    wb2 = openpyxl.Workbook(); ws2 = wb2.active; ws2.title = "기대 결과"
    ws2.append(list(expected[0].keys()))
    for e in expected:
        ws2.append(list(e.values()))
    wb2.save(out / "expected_results.xlsx")
    print(f"생성: {out} (도면 {len(expected)}건, 기준값 {len(all_records)}행)")


if __name__ == "__main__":
    main()
