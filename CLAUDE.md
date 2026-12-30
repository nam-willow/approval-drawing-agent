# CLAUDE.md: 승인원서 도면 추출과 기준값 비교 (v2)

상태 (2026-12-30): 합성 도면 50장, 521행 기준 행 정확도 99.42% (README.md, 정우님이 모든 파일을 직접 확인). 저장된 웹 앱 실행은 48장 (RUN_RECORD_v2.md R8). 검증_상태는 미검증. 실제 도면 정확도는 주장하지 않으며, 시간 절감은 추정치로만 씀 (실행 시간 평균 10초는 정우님 실측).
기준 문서: approval_v2/WORKFLOW_수정본_v2.md (워크플로우 v2, 정책 v2), PRD.md (수정 초안 6, 검토 필요 항목 있음)
이전 문서: approval_v1/WORKFLOW_수정본.md (v1, 참고용. 기준으로 쓰지 않음)
변경: v1 (JSON 복사 + 정답 표 비교) → v2 (도면에서 VLM 추출 + 기준값 비교). 기준값은 파일이 기본이고, 웹 앱은 PostgreSQL도 쓸 수 있음 (2026-11-27 추가).

## WHY / 목적
- 핵심 가치: VLM으로 도면에서 뽑은 값과 기준값을 비교해서, 값이 다르면 사람이 확인하도록 알려준다. 타입 차이(1234와 "1234")는 알리지 않는다 (정책 v2).
- 기준값은 파일(JSON, CSV, XLSX) 또는 DB(reference_rows, 웹 앱)에서 읽는다. 어디서 오든 비교와 알림 로직은 같다 (compare_approval_v3.py).
- 목표: 검수자가 불일치 목록만 보게 해서 확인 시간을 줄인다. 이 절감은 측정하기 전까지 추정치라고 밝히고 쓴다.

## 역할 구성
- approval-extractor (.claude/agents/approval-extractor.md): 정우님이 만드는 Sub Agent. 워크플로우 4단계 담당. 도면 이미지(PDF는 페이지별 PNG)에서 7개 항목 값을 읽어 extracted_v2 JSON을 만든다. 기준값을 읽지 않고, 비교하지 않는다.
- 메인 에이전트 = Claude Code (이 대화): 새 역할이 아니라 approval-extractor를 호출하는 쪽이다. 정우님 지시를 받아 approval-extractor를 부르고, 정우님이 지시하면 비교 스크립트(5단계 규칙)를 실행하고, 결과를 보고한다. 추출을 직접 하지 않는다.
- approval_v2/compare_approval_v3.py: 추출 JSON과 기준값을 정책 v2대로 비교한다 (값만 판정, 타입은 참고). 에이전트가 하지 않는다. v2 스크립트(정책 v1)는 이전 결과 재현용으로만 남긴다.
- 사람 (정우님): 기준값 확정, 보류 처리, 불일치 확인, 검증 상태 판정.
- 결정 (2026-11-16, 정우님): approval-extractor를 Sub Agent로 쓴다. 이유: 에이전트를 직접 만들어 보는 것이 이 프로젝트의 목표이고, 추출 단계가 기준값을 보지 않도록 기억을 분리하기 위해서다.

## 실행
- 정우님이 "추출 실행"과 대상 sample_id, 도면 경로, 기준값 파일 경로를 지정하기 전에는 실행하지 않는다.
- 비교만 실행할 때: `python approval_v2/compare_approval_v3.py --sample <extracted_v2/sample.json> --reference <기준값 파일> --sample-name <sample_id> --out <결과.json>`
- --out 파일이 이미 있으면 스크립트가 멈춘다. 재실행 결과는 새 이름으로 저장한다.
- 웹 앱 (webapp/, 2026-11-16 추가): 같은 4단계·5단계를 브라우저에서 실행한다. 4단계는 Claude API(claude-opus-5-5)가 approval-extractor.md 지침을 그대로 읽어 수행하고, 5단계는 compare_approval_v3.py를 그대로 쓴다. 새 역할이나 에이전트가 아니라 같은 역할의 다른 실행 경로다. 실제 추출 모드(직접 올리기, DB에서 샘플 선택)는 API 비용이 들므로 정우님 지시 없이 실행하지 않는다.
- DB 연동 (webapp/db.py, 2026-11-27 추가, 선택): DATABASE_URL이 있으면 도면 경로와 기준값을 DB에서 읽고 실행 결과를 DB에도 저장한다. 비교 규칙은 바꾸지 않는다. 사람의 판정(reviews 테이블)은 앱이 쓰지 않는다.

## INPUT / 입력
### 도면 (추출 대상)
- 이미지 (PNG, JPG) 한 건. 여러 장 도면은 페이지별 PNG 묶음 (<sample_id>_p1.png, _p2.png ...) 한 건.
- PDF는 페이지별 PNG로 읽는다. 이 PC에는 PDF 렌더링 도구(poppler)가 없어 PDF를 직접 읽지 못한다.
  - 합성 도면(T3, T5)은 생성 스크립트가 페이지별 PNG를 함께 만든다.
  - 페이지별 PNG가 없는 PDF는 READ_FAIL로 보류하고, 정우님께 PNG 변환을 요청한다.
- 합성 도면만 사용한다. 실제 승인원서와 실제 도면은 사용하지 않는다 (PRD 12번).
- 합성 도면: approval_v2/synthetic_drawings/ (아래 "도면 준비" 참고).

### 기준값 (비교 기준)
- 형식 1: JSON (answer_key 형식). samples.<sample_id>.table 아래 행. 각 행의 _types는 선택 (참고용).
- 형식 2: CSV 또는 XLSX (reference/reference_all_samples.csv 예시).
  - 열: sample_id, row_no, item, lsl, usl, typ, Instrument Measuring, remark, guarantee
  - 타입 열 (선택): item__type, lsl__type, ... guarantee__type. 있으면 결과에 참고로만 남기고, 없어도 보류하지 않는다.
  - CSV는 UTF-8 또는 CP949로 저장한다.
- 정책 v2 (결정 2026-11-16, 정우님, 스크립트 v3에 반영): 타입 차이는 확인 대상이 아니다. 숫자로 바꾸든 문자열로 바꾸든 값이 같으면 일치로 본다.
  - 1234와 "1234", 13과 13.0, 0과 "0": 일치
  - 1234와 "가나다라" (숫자와 문자 혼합): 값 불일치 (P1-b 유지)
  - 문자열은 앞뒤 공백만 제거하고 대소문자는 구분한다 (P4-b 유지)
  - 행은 순서로 매칭하고 item이 다르면 보류한다 (P5-a 유지)

## TASK / 할 일
1. 정우님이 지정한 도면 한 건을 approval-extractor로 읽는다. 결과는 extracted_v2/<sample_id>.json (프로젝트 루트 기준).
   - 추출 규칙: 검사 기준표만 추출 (개정 이력, 문서 정보, 결재 칸, 표 밖 줄글 제외), 여러 장 표는 행을 순서대로 잇고 반복 머리글 제외, 여러 줄 셀은 공백 한 칸으로 연결, No 열 제외. 상세는 approval-extractor.md.
2. 추출이 보류면 결과를 보고하고 멈춘다.
3. 추출이 완료되면 compare_approval_v3.py를 실행한다. 기준값 파일은 정우님이 지정한 형식을 그대로 쓴다.
4. 결과 파일의 처리_상태, 값 불일치 목록, 보류 목록을 보고한다.5. 한 번에 한 샘플만 처리한다.

## OUTPUT / 결과물
- extracted_v2/<sample_id>.json: sample_id, table, 불확실_항목, 주의
- 결과 파일 (compare_approval_v3.py --out): 스크립트_버전 v3, 정책_버전 v2, 처리_상태, 검증_상태 (항상 "미검증"), 비교_기준 ("기준값 파일 (기준값 자체는 검증되지 않음)"), 기준값_파일, 보류 목록, 값 불일치 목록, 전체 비교 (타입은 "타입_참고"로만 기록)
- 채팅 보고: 샘플 ID, 처리_상태, 값 불일치 수, 보류 사유, 불확실 항목 수, 마지막 문장 "VLM 추출 정확도는 정답이 있는 도면 세트로 측정하기 전까지 검증되지 않았습니다."

## 업무 기준
- 값을 고치거나 보정하지 않는다. 판단은 비교 스크립트와 정우님이 한다.
- 추출값을 기준값에 맞춰 바꾸지 않는다 (기준값을 읽은 뒤 추출을 다시 하지 않는다).
- 읽지 못한 칸은 null로 두고 불확실 목록에 적는다. null이 있으면 비교 단계에서 EMPTY_VALUE로 보류된다.
- 검증_상태는 "미검증"으로만 둔다. 통과 판정은 정우님이 기대 결과와 대조한 뒤에만 한다.
- 처음 결과는 덮어쓰지 않는다.

## 보류 사유 코드
ID_MISMATCH, REQUIRED_MISSING, EMPTY_VALUE, REFERENCE_EMPTY, ROW_COUNT, ROW_ORDER, STRUCTURE, NO_ANSWER, READ_FAIL
- TYPE_UNDECLARED: 정책 v2(스크립트 v3)에서 쓰지 않는다. 스크립트 v2 결과에만 나온다.
- READ_FAIL: 기준값 파일을 읽을 수 없다 (v2에서 추가). 도면 읽기 실패는 에이전트 보고에서 같은 이름으로 쓴다.
- REFERENCE_EMPTY: 기준값 칸이 비어 있다 (v2에서 추가).

## 도면 준비 (결정 2026-11-16)
- 방법: 스크립트로 그린다 (approval_v2/make_synthetic_drawings.py). 정답 표와 도면은 같은 값에서 만든다.
- 장수: PRD 레이아웃 유형 5개 × 10장 = 50장.
- 도면: approval_v2/synthetic_drawings/T1~T5 (값 없음, 에이전트가 읽어도 됨). 목록은 manifest.csv (행 수와 페이지 나뉨 위치가 있어 approval-extractor 읽기 금지. 메인 에이전트가 경로 확인용으로만 쓴다).
  - 메인 에이전트는 approval-extractor를 호출할 때 도면 경로(T3, T5는 페이지별 PNG 경로 전부)와 sample_id만 넘긴다. 행 수, 유형 설명, 기준값은 넘기지 않는다.
  - T1, T2, T4: PNG 한 장. T3, T5: PDF 2쪽 + 페이지별 PNG (<sample_id>_p1.png, _p2.png).
  - 이 PC에는 PDF 렌더링 도구(poppler)가 없어 Read로 PDF 페이지를 볼 수 없다. T3, T5는 페이지별 PNG를 읽는다.
  - 여러 줄 셀(T2)의 정답은 줄을 공백 한 칸으로 이어 붙인 값이다.
- 정답: approval_v2/reference/reference_drawings.csv, .xlsx, answer_key_drawings.json (에이전트 읽기 금지)
- 합성 도면은 실제보다 깔끔하다. 여기서 나온 정확도는 실제 도면 정확도의 근거가 아니다.

## 결정 기록 (2026-11-16, 정우님)
1. Sub Agent: 사용한다.
2. 합성 도면: 스크립트 생성, 유형 5개 × 10장.
3. 타입: 값이 같으면 일치. 타입 차이는 확인 대상 아님 (정책 v2, 스크립트 v3에 반영).
4. 도면 유형 3, 5의 원인 분류: 미분류로 두고 사람이 정한다 (PRD 7번 선택 D).
5. 목표치: 정확도 96% 이상, 놓친 오류 비율 0%. 50장을 모두 마칠 때까지 달성 여부를 주장하지 않는다 (48장 결과는 RUN_RECORD_v2.md R8).
6. 결과 파일에 "비교 기준: 기준값 파일 (기준값 자체는 검증되지 않음)" 라벨을 넣는다 (스크립트 v3에 반영, "비교_기준" 필드).
7. 배포: 로컬 실행으로 테스트한 뒤 웹 화면으로 배포한다. 현황 (2026-12-30): Streamlit Community Cloud 배포 완료, AWS(EC2 + RDS)는 진행 중.
8. 추출은 한 번만 한다 (4단계 approval-extractor). 도면을 다시 읽는 보조 에이전트(6단계 approval-review-prep 안)는 쓰지 않는다. 6단계 대조는 정우님이 한다.

## 미확정 [확인 필요]
1. 같은 방식으로 틀린 경우를 잡기 위한 사람 직접 확인 비율 (나중에 정함)
2. 결정 기록 문서(decisions 문서)를 따로 만들지 여부
