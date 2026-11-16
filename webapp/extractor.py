"""
도면 값 추출 (워크플로우 4단계) - Claude API 버전

Claude Code Sub Agent(approval-extractor)의 지침 파일을 그대로 system 프롬프트로 쓴다.
지침의 원본은 .claude/agents/approval-extractor.md 하나다. 이 파일은 지침을 복사하지 않고 읽어 온다.
웹 앱에는 Read/Write 도구가 없으므로 그 차이만 API_NOTE로 덧붙인다.

- 기준값은 받지 않는다 (추출 단계가 기준값을 보면 비교 의미가 없어진다).
- 응답은 JSON 스키마(structured outputs)로 받는다.
- 모델: claude-opus-5-5. 거절(refusal) 시 서버 측 대체 모델로 다시 시도한다 (fallbacks="default").
"""
import base64
import json
from pathlib import Path

import anthropic

MODEL = "claude-opus-5-5"
EFFORT = "high"
REQUIRED_KEYS = ["item", "lsl", "usl", "typ", "Instrument Measuring", "remark", "guarantee"]
AGENT_PATH = Path(__file__).resolve().parent.parent / ".claude" / "agents" / "approval-extractor.md"
NOTICE = "VLM으로 도면에서 읽은 값이다. 정확도는 정답이 있는 도면 세트로 측정하기 전까지 검증되지 않았다."

API_NOTE = """
## 웹 앱(Claude API)에서 실행할 때의 추가 규칙
- 이 환경에는 Read, Write 도구가 없다. 사용자 메시지에 첨부된 이미지 또는 PDF가 도면 전부이고, 첨부 순서가 페이지 순서다.
- PDF가 첨부되면 그 페이지를 직접 읽는다 (페이지별 PNG 규칙은 Claude Code 환경용이다).
- 결과 파일을 쓰지 않는다. 위 "출력 형식"의 JSON 하나로만 응답한다. 채팅 보고는 하지 않는다.
- 보류 조건에 해당하면 table과 불확실_항목을 빈 목록으로 두고 "보류_사유"에 사유를 적는다. 해당하지 않으면 "보류_사유"는 null이다.
- 숫자만 있는 칸은 JSON 숫자로, 글자가 섞인 칸은 문자열로 적는다. 읽지 못한 칸은 null이다.
"""

_VALUE = {"anyOf": [{"type": "number"}, {"type": "string"}, {"type": "null"}]}
SCHEMA = {
    "type": "object",
    "properties": {
        "sample_id": {"type": "string"},
        "table": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {k: _VALUE for k in REQUIRED_KEYS},
                "required": REQUIRED_KEYS,
                "additionalProperties": False,
            },
        },
        "불확실_항목": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "행": {"type": "integer"},
                    "항목": {"type": "string"},
                    "이유": {"type": "string"},
                },
                "required": ["행", "항목", "이유"],
                "additionalProperties": False,
            },
        },
        "보류_사유": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "주의": {"type": "string"},
    },
    "required": ["sample_id", "table", "불확실_항목", "보류_사유", "주의"],
    "additionalProperties": False,
}

MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


class ExtractionError(Exception):
    """추출을 끝내지 못했을 때 (거절, 길이 초과, 형식 오류). 값을 추측해서 채우지 않는다."""


def load_system_prompt():
    text = AGENT_PATH.read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]  # 앞쪽 설정 블록(name, tools)은 API에 필요 없다
    text = text.replace("정우님", "검수 담당자")  # 외부 API로 개인 이름을 보내지 않는다
    return text.strip() + "\n" + API_NOTE


def build_content(files, sample_id):
    """files: [(파일 이름, bytes)] 페이지 순서대로. 이미지와 PDF를 섞지 않는다."""
    blocks = []
    for name, data in files:
        ext = Path(name).suffix.lower()
        media = MEDIA_TYPES.get(ext)
        if media is None:
            raise ExtractionError(f"지원하지 않는 도면 형식: {name} (PNG, JPG, PDF만 가능)")
        b64 = base64.standard_b64encode(data).decode("utf-8")
        kind = "document" if media == "application/pdf" else "image"
        blocks.append({"type": kind, "source": {"type": "base64", "media_type": media, "data": b64}})
    page_list = ", ".join(n for n, _ in files)
    blocks.append({
        "type": "text",
        "text": f"추출 실행.\n- sample_id: {sample_id}\n- 도면 (첨부 순서 = 페이지 순서): {page_list}\n"
                "지침대로 검사 기준표의 7개 항목을 추출해 JSON으로만 답하세요.",
    })
    return blocks


def extract(files, sample_id, api_key=None):
    """도면을 Claude API로 읽어 (추출 JSON, 실행 정보)를 돌려준다."""
    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
        system=load_system_prompt(),
        messages=[{"role": "user", "content": build_content(files, sample_id)}],
    )

    if response.stop_reason == "refusal":
        category = getattr(response.stop_details, "category", None) if response.stop_details else None
        raise ExtractionError(f"모델이 요청을 거절했습니다 (category: {category}).")
    if response.stop_reason == "max_tokens":
        raise ExtractionError("응답이 길이 제한에 걸려 잘렸습니다. 다시 실행하거나 페이지를 나눠 주세요.")

    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise ExtractionError("응답에 JSON 텍스트가 없습니다.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ExtractionError(f"응답 JSON을 읽을 수 없습니다: {e}") from e

    data["sample_id"] = sample_id  # 지침: 지정받은 sample_id를 그대로 쓴다
    data["주의"] = NOTICE
    meta = {
        "model": response.model,
        "request_id": getattr(response, "_request_id", None),
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "effort": EFFORT,
    }
    return data, meta


def summarize(data):
    """추출 결과의 행 수, null 칸 수, 불확실 항목 수."""
    rows = data.get("table") or []
    nulls = sum(1 for r in rows for k in REQUIRED_KEYS if r.get(k) is None)
    return {"행 수": len(rows), "null 칸 수": nulls, "불확실 항목 수": len(data.get("불확실_항목") or [])}
