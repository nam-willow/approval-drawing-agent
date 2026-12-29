# 변경 목록: 비교 스크립트 v2 → v3 (정책 v1 → v2)

결정: 2026-11-16, 정우님. "1234와 '1234'를 잡는 것이 목적이 아니다. 숫자든 문자열이든 값이 같으면 일치다."

| ID | v2 (정책 v1) | v3 (정책 v2) |
|---|---|---|
| V3-1 | 값 일치여도 타입이 다르면 "타입 불일치 목록"에 올림 | 타입 불일치 목록 없음. 전체 비교에 "타입_참고"로만 남김 |
| V3-2 | 기준 타입(_types, *__type)이 없으면 TYPE_UNDECLARED 보류 | 기준 타입은 선택. 없어도 보류하지 않음 |
| V3-3 | 결과에 기준값 라벨 없음 | "비교_기준": "기준값 파일 (기준값 자체는 검증되지 않음)", "기준값_파일" 추가 |
| V3-4 | JSON 기준값의 빈 칸은 검사하지 않음 (CSV/XLSX만 REFERENCE_EMPTY) | JSON 기준값도 빈 칸이면 REFERENCE_EMPTY 보류 |
| V3-5 | --out 파일이 있으면 덮어씀 | --out 파일이 있으면 멈춤 (처음 결과 보존) |
| 그대로 | P1-b 숫자/문자 혼합은 값 불일치, P2 숫자 문자열은 숫자로 비교, P4-b 앞뒤 공백만 제거, P5-a 행 순서 매칭, 나머지 보류 코드 | 같음 |

## 작동 확인 (2026-11-16, 성능 판정 아님)
- 합성 도면 정답 50건을 추출값으로 넣고 JSON, CSV, XLSX 기준값과 비교: 150회 모두 완료, 값 불일치 0
- 타입 열이 없는 CSV: v2는 TYPE_UNDECLARED 보류, v3는 완료
- 값 사례: 1234 대 "1234" 일치, 13 대 13.0 일치, 0 대 "0" 일치, 5.2 대 "가나다라" 불일치, 앞뒤 공백 차이 일치, 대소문자 차이 불일치
- v1 정상 샘플(sample_normal): v2와 v3의 값 판정이 모두 같음
- 실패 경로: 없는 파일 READ_FAIL, 없는 샘플명 NO_ANSWER

## 함께 바뀐 파일 (2026-11-16)
- .claude/agents/approval-extractor.md v2 → v2.1: 여러 장 도면은 페이지별 PNG를 순서대로 읽음, 여러 줄 셀은 공백 한 칸으로 이어 붙임, 개정 이력 표와 줄글은 추출 제외, manifest.csv와 생성 스크립트 읽기 금지, 다음 담당 compare_approval_v3.py

## 문서 반영
- WORKFLOW_수정본_v2.md의 정책 표와 사유 코드 표에도 정책 v2를 반영했다 (V2-9).

## 워크플로우 변경 기록 (v1 → v2, WORKFLOW_수정본_v2.md에서 옮김)

| ID | 변경 전 (v1) | 변경 후 (v2) | 파일 |
|---|---|---|---|
| V2-1 | 입력: 합성 JSON 복사 | 입력: 도면 이미지/PDF, VLM 추출 | agents/approval-extractor.md v1 → v2 |
| V2-2 | 기준값: answer_key JSON만 | 기준값: JSON, CSV, XLSX (read_reference_values 함수로 분리) | compare_approval_v1.py → compare_approval_v2.py |
| V2-3 | 비교 로직 | 변경 없음 (정책 v1, 값/타입 판정, 보류 규칙 그대로) | compare_approval_v2.py |
| V2-4 | 사유 코드 8개 | READ_FAIL, REFERENCE_EMPTY 추가 | 본 문서, CLAUDE.md v2 |
| V2-5 | 결과에 스크립트 버전 없음 | "스크립트_버전": v2 추가 | compare_approval_v2.py |
| V2-6 | DB 연결 가정 없음, 파일 입력 미정 | 기준값 파일 형식 정의 | CLAUDE.md v2 |
| V2-7 | 샘플 JSON에 "구조화 입력이라 추출 미검증" 주의 | VLM 추출 미검증 주의로 변경, 불확실 항목 목록 추가 | agents/approval-extractor.md v2 |
| V2-8 | 정답 표 1개 파일 | 같은 내용을 CSV, XLSX로 내보냄 | reference/ 폴더 (신규) |
| V2-9 (2026-11-16) | 정책 v1: 값과 타입 판정, 타입 열 없으면 보류 | 정책 v2: 값만 판정, 타입은 참고, 기준값 라벨 추가 | compare_approval_v3.py, CHANGES_v3.md, 본 문서 |
| V2-10 (2026-11-16) | 입력 PNG, JPG, PDF | PDF는 페이지별 PNG로 읽음 (poppler 없음) | 본 문서, CLAUDE.md, approval-extractor.md |
| V2-11 (2026-11-16) | 4단계 규칙: 7개 항목 읽기, null과 불확실 목록 | 4단계 추출 규칙 추가 (표 선택, 여러 장 표, 여러 줄 셀, 표 밖 줄글 제외) | 본 문서, approval-extractor.md v2.1 |
| V2-13 (2026-11-16) | 6단계 보조 에이전트(approval-review-prep) 추가 검토 | 철회. 6단계는 정우님 담당 그대로. 이유: 그 에이전트가 불일치 칸을 도면에서 다시 읽어 추출이 두 번 일어남 (정우님은 추출을 한 번만 하기로 결정) | 정의 파일 삭제, 본 문서와 CLAUDE.md 원래대로 |
| V2-12 (2026-11-16) | 합성 도면 없음 | 합성 도면 50장 (유형 5개 × 10장)과 정답 파일 | make_synthetic_drawings.py, synthetic_drawings/, reference/ |
| V2-14 (2026-11-16) | 실행 경로: Claude Code만 | 웹 앱 추가 (같은 지침과 비교 스크립트), Streamlit Community Cloud 배포 | webapp/app.py, webapp/extractor.py |
| V2-15 (2026-11-27) | 기준값: 파일만 | PostgreSQL 기준값과 실행 결과 저장 추가 (선택) | webapp/db.py, db/, scripts/verify_db_parity.py, mentor_demo/ |
| V2-16 (2026-12-30) | 실행 현황: 추출 전 | 48장 추출과 검수 결과 반영, 결정된 확인 질문 정리 | 본 문서, workflow_v2.html, portfolio_v2.html |
| V2-17 (2026-12-30) | 워크플로우 문서에 결정, 변경 기록, 작동 확인이 함께 있음 | 겹치는 내용을 지우고 변경 기록을 이 문서로 옮김 | WORKFLOW_수정본_v2.md, README.md |
