# 승인원서 도면 추출 에이전트와 기준값 비교

AI가 승인원서 도면에서 검사 기준표를 읽고, 규칙이 기준값과 비교해 **사람이 확인할 칸만 골라 주는** 프로젝트입니다.

[웹 앱](https://approval-drawing-agent.streamlit.app/) · [워크플로우](approval_v2/WORKFLOW_수정본_v2.md) · [실행 기록](approval_v2/RUN_RECORD_v2.md) · [결정 기록](CLAUDE.md)

---

## 왜 만들었나

승인원서에서 추출한 값이 맞는지 확인하려면 담당자가 원문과 DB를 나란히 열고 눈으로 대조해야 했습니다. 대부분은 값이 맞는데도 모든 칸을 봐야 했고, 값이 다르면 추출이 틀렸는지 기준값이 틀렸는지 다시 찾아야 했습니다.

추출 오류는 값보다 도면의 레이아웃에 따라 생겼습니다. 값이 달라도 레이아웃이 같으면 잘 읽었고, 값이 같아도 레이아웃이 다르면 잘못 읽는 일이 있었습니다.

그래서 여러 레이아웃의 도면을 읽고, 확인이 필요한 칸만 사람에게 알려주는 흐름을 직접 만들어 보기로 했습니다.

## 어떻게 설계했나

```
도면 → AI 추출 → 규칙 비교 → 확인할 칸 표시 → 사람이 판정
                    ↑
             기준값 (파일 또는 DB)
```

| 담당 | 하는 일 |
|---|---|
| **AI** ([approval-extractor](.claude/agents/approval-extractor.md)) | 도면에서 7개 항목(`item`, `lsl`, `usl`, `typ`, `Instrument Measuring`, `remark`, `guarantee`)을 읽음. 애매한 칸은 불확실 목록에 적음 |
| **규칙** ([compare_approval_v3.py](approval_v2/compare_approval_v3.py)) | 기준값과 칸마다 비교. 행 수나 순서가 다르거나 빈 칸이 있으면 보류 |
| **사람** | 다르거나 불확실한 칸을 도면과 대조해 판정 |

| 설계 결정 | 이유 |
|---|---|
| AI에게 기준값을 보여주지 않음 | 답을 보고 읽으면 비교하는 의미가 없음 |
| 비교는 AI가 아닌 스크립트로 처리 | 같은 입력이면 항상 같은 결과가 나와야 함 |
| 1234와 "1234", 6.0과 6은 같은 값으로 처리 | 표기 차이까지 알리면 실제 오류를 찾기 어려움 |
| 레이아웃 5종으로 합성 도면 50장 제작 | 실제 도면은 쓸 수 없고, 정답을 알아야 정확도를 확인할 수 있음 |

## 어떤 결과가 나왔나

레이아웃 5종의 합성 도면 50장, 521행을 직접 모두 확인한 결과, **행 정확도는 99.42%** 입니다.

| 유형 | 도면 | 행 | 놓친 행 | 정확도 |
|---|---|---|---|---|
| T1 | 10 | 58 | 0 | 100.00% |
| T2 | 10 | 54 | 2 | 96.30% |
| T3 | 10 | 58 | 0 | 100.00% |
| T4 | 10 | 46 | 1 | 97.83% |
| T5 | 10 | 305 | 0 | 100.00% |
| **전체** | **50** | **521** | **3** | **99.42%** |

- 정확도 = (전체 행 - 놓친 행) ÷ 전체 행. 놓친 행은 값을 다르게 추출하고도 보류로 잡지 못한 행입니다.
- 놓친 3행은 6.0과 6처럼 표기가 다르게 추출된 경우입니다. 지금 비교 규칙은 둘을 같은 값으로 보기 때문에 알리지 않습니다.

## 어떤 효과가 있나

- **확인할 범위가 줄어듭니다.** 기준값과 다른 값은 빨간색, 불확실한 값은 노란색으로 표시해 그 칸부터 보면 됩니다.
- **한 화면에서 원인을 판단할 수 있습니다.** 원본 도면, 추출값, 기준값과 불확실한 이유를 함께 보여줍니다.
- **확인 시간이 줄어들 것으로 추정합니다.** 50건 중 2건이 불일치일 때 204분에서 14.3분으로 약 93% 줄어듭니다.

### 확인 시간 추정 (50건 기준)

| 50건 중 불일치 | 수작업 | 에이전트 사용 | 단축률 |
|---|---|---|---|
| 0건 | 150분 | 8.3분 | 94.4% |
| **2건** | **204분** | **14.3분** | **93.0%** |
| 5건 | 285분 | 23.3분 | 91.8% |

- 수작업: 정상 문서 3분, 불일치 문서 30분으로 계산했습니다 (경험에 따른 값).
- 에이전트 사용: 문서마다 실행 10초(직접 실행해 잰 평균), 불일치 문서마다 확인 3분으로 계산했습니다.
- 전체 시간은 위 값으로 계산한 추정치입니다. 불확실 칸과 보류 문서를 확인하는 시간은 넣지 않았습니다.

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

### 키와 접속 정보
화면에서 **샘플 불러오기**만 볼 때는 아무 키도 필요 없습니다. 쓰려는 기능에 맞는 값만 넣으세요.

| 하려는 일 | 필요한 값 | 넣는 곳 |
|---|---|---|
| 웹 앱에서 도면을 새로 추출 | `ANTHROPIC_API_KEY` | `.streamlit/secrets.toml` |
| 웹 앱에서 DB 샘플 사용, 결과 저장 | `DATABASE_URL` | `db/.env` |
| 시연 자료를 DB에 넣기 | `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` (SSL이 필요하면 `DB_SSLMODE`) | `db/.env` |

`.streamlit/secrets.toml` (새로 만들기)
```toml
ANTHROPIC_API_KEY = "<Anthropic Console에서 발급한 키>"
```

`db/.env` (`db/.env.example`을 복사해 값 채우기)
```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=postgres
DB_USER=postgres
DB_PASSWORD=<비밀번호>
DATABASE_URL=postgresql://postgres:<비밀번호>@localhost:5432/postgres
```

- `DATABASE_URL`에는 `DB_*`와 같은 DB를 적습니다. 비밀번호에 `@`, `/`, `#` 같은 문자가 있으면 URL 인코딩합니다 (예: `@` → `%40`).
- Streamlit Community Cloud에서는 파일 대신 앱 설정의 **Secrets**에 `ANTHROPIC_API_KEY`를 넣습니다.
- 두 파일은 `.gitignore`에 있어 Git에 올라가지 않습니다. 키와 비밀번호를 코드나 문서에 적지 마세요.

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
mkdir results_v3   # 처음 한 번만
python approval_v2/compare_approval_v3.py --sample extracted_v2/draw_t1_01.json --reference approval_v2/reference/reference_drawings.csv --sample-name draw_t1_01 --out results_v3/draw_t1_01_result.json
```
- 기준값은 CSV, XLSX, JSON 중 하나를 씁니다.
- `--out` 파일이 이미 있으면 멈춥니다 (처음 결과를 덮어쓰지 않음).
- 결과의 `검증_상태`는 항상 "미검증"입니다. 판정은 사람이 합니다.

### 4. 웹 앱
브라우저에서 같은 흐름을 실행합니다. 배포 주소: https://approval-drawing-agent.streamlit.app/

```bash
streamlit run webapp/app.py
```

| 입력 방식 | 추출 | API 비용 |
|---|---|---|
| 샘플 불러오기 | 저장된 결과 사용 | 없음 |
| 직접 올리기 | Claude API가 도면을 새로 읽음 | 실행마다 발생 |
| DB에서 샘플 선택 (DB 연결 시) | Claude API가 도면을 새로 읽음 | 실행마다 발생 |

- 방문자는 키를 입력하지 않습니다. 운영자가 넣은 키로 실행합니다.
- 공개 배포 중에는 누구나 운영자 키로 추출할 수 있습니다. Console 사용 한도를 걸고 시연이 끝나면 비공개로 돌립니다.
- 실행 결과는 `webapp_runs/`에 저장되고 화면에서 JSON으로 받을 수 있습니다. 배포 서버의 기록은 임시입니다.

### 5. DB 연결 (로컬 PostgreSQL, 선택)
`DATABASE_URL`이 있으면 웹 앱이 도면 경로와 기준값을 DB에서 읽고, 실행 결과를 DB에도 저장합니다. 테이블 설명은 `db/schema.sql`에 있습니다.

```bash
# 1) 테이블 만들기 (이미 있으면 그대로 둠)
docker exec -i postgres psql -U postgres -d postgres < db/schema.sql
# 2) db/.env 채우기 (위 "키와 접속 정보" 참고)
# 3) 도면 목록과 기준값 넣기 (mentor_demo/). 적재 스크립트는 psycopg2 를 따로 씀
pip install psycopg2-binary
python db/load_mentor_demo.py
# 4) 파일 방식과 DB 방식의 비교 결과가 같은지 확인 (API 호출 없음, DB에 쓰지 않음)
python scripts/verify_db_parity.py
```

---

## 남은 일

- [ ] 6.0과 6 같은 표기 차이도 알릴지 정하고, 비교 규칙을 고치면 다시 측정
- [ ] 8단계 검증 상태 판정
- [ ] Sub Agent가 추출한 `draw_t1_01`의 5단계 비교 정식 실행
- [ ] AWS 배포 (EC2 + RDS, 진행 중)

저장된 웹 앱 실행 48장의 집계는 [실행 기록](approval_v2/RUN_RECORD_v2.md)에 있습니다. 직접 확인한 위의 50장 결과와는 따로 센 값입니다.

## 한계

- 최종 검증 판정은 아직 하지 않아 결과 파일의 검증 상태는 "미검증"입니다.
- 합성 도면은 실제 도면보다 깔끔합니다. 50장의 결과는 실제 도면 정확도의 근거가 아닙니다.
- 기준값과 추출값이 똑같이 틀리면 "일치"로 나와 잡히지 않습니다.
- Sub Agent와 웹 앱의 결과가 같은 것은 `draw_t1_01` 1장에서만 확인했습니다.
