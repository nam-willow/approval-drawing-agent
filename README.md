# 승인원서 도면 추출 에이전트와 기준값 비교

승인원서 도면에서 VLM 에이전트가 검사 기준표 값을 읽고, 규칙 스크립트가 기준값과 비교해 **값이 다른 항목만 사람이 확인하도록** 알려주는 프로젝트입니다.

> 상태 (2026-12-30): 합성 도면 50장 중 48장을 추출해 정답 파일과 비교했고, 3,220칸의 값이 모두 같았습니다. 48장은 사람이 검수했습니다.
> 남은 2장(draw_t5_09, draw_t5_10)과 8단계 검증 판정은 하지 않아 검증 상태는 "미검증"입니다.
> 합성 자료만 사용합니다. 실제 도면의 정확도와 시간 절감은 측정하지 않았고 주장하지 않습니다.

---

## 무엇을 하나

| 단계 | 담당 | 하는 일 | 결과 |
|---|---|---|---|
| 4 | **AI 에이전트** (`approval-extractor` 지침. Claude Code Sub Agent 또는 웹 앱의 Claude API) | 도면 이미지에서 7개 항목 값을 읽음. 읽기 어려운 칸은 null과 불확실 목록에 기록. 기준값은 보지 않음 | `extracted_v2/<sample_id>.json` |
| 5 | **규칙** (`compare_approval_v3.py`) | 추출값과 기준값을 비교해 값 불일치 목록과 보류 목록 작성 | 결과 JSON |
| 6~8 | **사람** | 불일치를 도면과 대조해 판정, 원인 분류, 검증 상태 판정 | 확인 기록 |

추출 항목 7개: `item`, `lsl`, `usl`, `typ`, `Instrument Measuring`, `remark`, `guarantee`

한눈에 보는 흐름은 [approval_v2/workflow_v2.html](approval_v2/workflow_v2.html), 포트폴리오는 [approval_v2/portfolio_v2.html](approval_v2/portfolio_v2.html)입니다.
전체 흐름과 보류 규칙은 [approval_v2/WORKFLOW_수정본_v2.md](approval_v2/WORKFLOW_수정본_v2.md), 운영 지침과 결정 기록은 [CLAUDE.md](CLAUDE.md)에 있습니다.

### 비교 정책 v2
- 값만 판정합니다. 숫자든 문자열이든 값이 같으면 일치입니다 (1234와 "1234", 13과 13.0은 일치).
- 숫자와 글자가 섞이면 불일치입니다 (1234와 "가나다라").
- 문자열은 앞뒤 공백만 제거하고 대소문자는 구분합니다.
- 행은 순서로 맞추고, item이 다르면 보류합니다.

---

## 폴더 구조

```
.claude/agents/approval-extractor.md   추출 에이전트 정의 (Sub Agent, v2.1)
CLAUDE.md                              Claude Code 운영 지침과 결정 기록
approval_v2/                           현재 버전
  WORKFLOW_수정본_v2.md                워크플로우 (정책 v2)
  workflow_v2.html                     워크플로우 한눈에 보기
  portfolio_v2.html                    포트폴리오 (v2)
  RUN_RECORD_v2.md                     실행 기록 (R1~R8, 판단 D1~D8)
  compare_approval_v3.py               비교 스크립트 (정책 v2)
  compare_approval_v2.py               이전 비교 스크립트 (정책 v1, 재현용)
  make_synthetic_drawings.py           합성 도면 생성기
  synthetic_drawings/T1~T5/            합성 도면 50장 (유형 5개 × 10장)
  reference/                           기준값 (정답) 파일. 에이전트 읽기 금지
  CHANGES_v2.md, CHANGES_v3.md         변경 기록
extracted_v2/                          에이전트 추출 결과
webapp/                                웹 앱 (app.py 화면, extractor.py Claude API 추출, db.py DB 조회와 저장)
db/                                    테이블 정의(schema.sql)와 시연 자료 적재(load_mentor_demo.py)
scripts/                               파일 방식과 DB 방식의 결과 대조 (verify_db_parity.py)
mentor_demo/                           시연용 도면 50장과 기준값 (일부 기준값에 오류를 넣어 둠)
v0_before/                             원본 (PRD, 최초 워크플로우, 수정 전 자료)
approval_v1/, v1_new/, results_v1/     v1 (JSON 복사 방식) 자료와 결과
```

### 합성 도면 레이아웃 유형
| 유형 | 모양 | 파일 |
|---|---|---|
| T1 | 한 페이지, 한 셀에 한 줄 | PNG |
| T2 | item 열 넓음, 셀 안 여러 줄 | PNG |
| T3 | 표가 두 번째 장 | PDF + 페이지별 PNG |
| T4 | 표 아래 줄글 (비고, 카피라이트) | PNG |
| T5 | 표가 두 장으로 나뉨 | PDF + 페이지별 PNG |

---

## 실행 방법

### 준비
- Python 3.11 이상
- 패키지 설치:
  ```bash
  pip install -r requirements.txt
  ```
- 에이전트 실행에는 Claude Code가 필요합니다. 이 폴더를 Claude Code로 열면 `.claude/agents/approval-extractor.md`가 Sub Agent로 잡힙니다.

### 1. 합성 도면 만들기 (이미 생성되어 있음)
```bash
python approval_v2/make_synthetic_drawings.py --seed 20261116
```
- 같은 seed면 같은 도면과 정답이 나옵니다. 기존 파일이 있으면 멈추고, 다시 만들려면 `--force`를 붙입니다.
- 한글 글꼴로 Windows의 맑은 고딕(`C:\Windows\Fonts\malgun.ttf`)을 씁니다.

### 2. 도면에서 값 추출 (Claude Code, 4단계)
Claude Code에서 sample_id와 도면 경로를 지정해 요청합니다.
```
추출 실행. sample_id: draw_t1_01
도면: approval_v2/synthetic_drawings/T1/draw_t1_01.png
```
- 여러 장 도면(T3, T5)은 페이지별 PNG(`_p1.png`, `_p2.png`)를 지정합니다. PDF 렌더링 도구가 없는 환경을 위한 규칙입니다.
- 결과: `extracted_v2/<sample_id>.json`. 같은 이름이 있으면 `_run2`로 저장합니다.

### 3. 기준값과 비교 (5단계)
```bash
python approval_v2/compare_approval_v3.py --sample extracted_v2/draw_t1_01.json --reference approval_v2/reference/reference_drawings.csv --sample-name draw_t1_01 --out results_v3/draw_t1_01_result.json
```
- 기준값은 CSV, XLSX, JSON 중 하나를 씁니다.
- `--out` 파일이 이미 있으면 멈춥니다 (처음 결과를 덮어쓰지 않음).
- 결과의 `검증_상태`는 항상 "미검증"입니다. 판정은 사람이 합니다.

### 4. 웹 앱 (업로드 → 추출 → 비교 화면)
Claude Code 없이 브라우저에서 같은 흐름을 실행하는 화면입니다 (`webapp/`).

| 파일 | 역할 |
|---|---|
| `webapp/app.py` | Streamlit 화면: 도면과 기준값 업로드 → 4단계 추출 → 5단계 비교 → 결과 표시와 JSON 저장 |
| `webapp/db.py` | `DATABASE_URL`이 있을 때 DB 샘플과 기준값 조회, 실행 결과 저장 (아래 5번) |
| `webapp/extractor.py` | 4단계 추출을 Claude API로 실행. 지침은 `.claude/agents/approval-extractor.md`를 그대로 읽어 system 프롬프트로 씀 (복사본 없음) |

```bash
streamlit run webapp/app.py
```
- 화면 구성: 1. 입력 (도면, 기준값) → 2. 실행 (추출하기: 입력 확인 → 추출 → 비교 → 결과) → 3. 결과 (원본 도면과 추출값 나란히, 불확실·불일치 칸 표시, 행 상세, 원본 확대). 별도로 만든 프로토타입 `portfolio_prototype_upload.html`(저장소에는 없음)의 구성을 따랐습니다.
- **DB에서 샘플 선택** (DB 연결 시): 고른 샘플의 도면을 Claude API로 새로 읽고 DB 기준값과 비교합니다. 실행마다 비용이 듭니다.
- **샘플 불러오기**: `extracted_v2/`에 저장된 추출 결과와 샘플 기준값으로 흐름을 보여줍니다. API를 호출하지 않아 비용이 없습니다.
- **직접 올리기**: Claude API로 도면을 새로 읽습니다. 호출마다 비용이 듭니다.
  - API 키는 **운영자 키만** 씁니다. 사용자는 키를 입력하지 않습니다. 배포 서버는 Streamlit Secrets에, 로컬은 `.streamlit/secrets.toml` 또는 환경 변수에 `ANTHROPIC_API_KEY`를 둡니다 (`secrets.toml`은 `.gitignore`로 제외).
  - 서버에 키가 없으면 직접 올리기는 막히고 샘플만 됩니다.
  - 공개 배포 중에는 누구나 운영자 키로 추출할 수 있으므로, Console 사용 한도를 걸고 시연이 끝나면 비공개로 돌립니다.
  - 모델: `claude-opus-5-5`, effort `high`, 응답은 JSON 스키마(structured outputs)로 받습니다.
  - 모델이 요청을 거절하면 서버 측 대체 모델로 다시 시도합니다 (`fallbacks="default"`).
  - PDF는 API가 직접 읽으므로 웹 앱에서는 페이지별 PNG가 없어도 됩니다.
- 실행 결과는 `webapp_runs/<시각>_<sample_id>/`에 새 폴더로 저장됩니다 (extracted.json, result.json, meta.json). 로컬 기록이라 Git에는 올리지 않습니다.
- 판정, 정정, 원인 분류는 화면에서 하지 않습니다. 사람이 결과 JSON과 도면을 보고 합니다.

### 5. DB 연결 (로컬 PostgreSQL, 선택)
`DATABASE_URL`이 있으면 웹 앱에 **DB에서 샘플 선택**이 생깁니다. 고른 샘플의 도면은 `samples.drawing_key` 경로에서, 기준값은 `reference_rows`에서 읽고, 비교는 같은 `compare_approval_v3.py`로 합니다. 직접 올리기로 실행한 결과도 DB에 저장합니다. 실행 기록은 로컬 폴더와 함께 `extraction_runs`, `extracted_rows`, `uncertain_cells`, `comparisons`, `findings`에 저장됩니다. `DATABASE_URL`이 없으면 지금처럼 직접 올리기만 씁니다.

```bash
# 1) 테이블 만들기 (이미 있으면 그대로 둠)
docker exec -i postgres psql -U postgres -d postgres < db/schema.sql
# 2) 접속 정보: db/.env.example 을 db/.env 로 복사해 값을 채우고 한 줄 추가 (.env 는 .gitignore 대상)
#    DB_HOST 등은 적재 스크립트가, DATABASE_URL 은 웹 앱이 씀
#    DATABASE_URL=postgresql://postgres:<비밀번호>@localhost:5432/postgres
# 3) 도면 목록과 기준값 넣기 (mentor_demo/). 적재 스크립트는 psycopg2 를 따로 씀
pip install psycopg2-binary
python db/load_mentor_demo.py
# 4) 파일 방식과 DB 방식의 비교 결과가 같은지 확인 (API 호출 없음, DB에 쓰지 않음)
python scripts/verify_db_parity.py
```
- `comparisons.ref_version`이 0이면 화면에서 올린 기준값 파일로 비교한 기록입니다.
- DB에는 불일치와 보류만 저장합니다. "전체 비교"를 포함한 result.json 전체는 `webapp_runs/`와 내려받기 파일에 있습니다.
- `reviews`(사람의 판정)는 앱이 쓰지 않습니다.

---

## 현재 진행 상황

- [x] 합성 도면 50장과 정답 파일 생성
- [x] 비교 스크립트 v3 (정책 v2) 작동 확인
- [x] 에이전트 첫 실행: `draw_t1_01` 추출 완료, 사람 검수 완료
- [ ] Sub Agent가 추출한 `draw_t1_01`의 5단계 비교 정식 실행 (`results_v3/`)
- [x] 웹 앱으로 48장 추출과 비교, 사람 검수 (정답과 3,220칸 모두 같음, 실행 기록 R8)
- [ ] 남은 2장(draw_t5_09, draw_t5_10) 추출. 50장을 마친 뒤 목표(정확도 96% 이상, 놓친 오류 0%) 달성 여부 판정
- [ ] 8단계 검증 상태 판정
- [x] 웹 앱 화면 (데모 모드로 로컬 동작 확인)
- [x] 웹 앱 추출 모듈로 Claude API 실제 호출 확인 (draw_t1_01 1장, 실행 기록 R6)
- [x] Streamlit Community Cloud 배포
- [x] PostgreSQL 연동 (로컬): DB 샘플 선택, DB 기준값 비교, 실행 결과 저장
- [ ] AWS 배포 (EC2 + RDS): 진행 중

## 한계

- 48장의 결과는 합성 도면에서만 나온 것입니다. 합성 도면은 실제 도면보다 깔끔하므로 실제 도면 정확도의 근거가 아닙니다.
- 기준값이 틀리면, 같은 방식으로 틀린 추출은 "일치"로 나와 잡히지 않습니다.
- 48장은 모두 "DB에서 샘플 선택"으로 실행했습니다. 직접 올리기로 실제 추출한 기록은 `webapp_runs/`에 없습니다.
- 웹 앱의 추출은 Claude Code의 Sub Agent와 같은 지침을 쓰지만 실행 환경이 다릅니다 (파일 도구 없음, PDF 직접 읽기). 두 경로의 결과가 같은 것은 `draw_t1_01` 1장에서만 확인했습니다.
