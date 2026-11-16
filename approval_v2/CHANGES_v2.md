# 변경 목록 v1 → v2

| 파일 | v1 | v2 | 변경 요약 |
|---|---|---|---|
| CLAUDE.md | v1 (JSON 복사 역할) | v2 | 역할: 도면 VLM 추출 + 기준값 비교. DB 없음. 기준값 파일 형식 정의 |
| WORKFLOW_수정본_v2.md | WORKFLOW_수정본.md (v1) | v2 | 흐름, 입력, 사유 코드 (READ_FAIL, REFERENCE_EMPTY 추가), 변경 기록 V2-1~8 |
| compare_approval_v2.py | compare_approval_v1.py | v2 | read_reference_values() 분리. JSON/CSV/XLSX 기준값 지원. 비교 로직 변경 없음 |
| agents/approval-extractor.md | v1 (JSON 복사) | v2 | 도면 이미지/PDF 읽기, null과 불확실 목록, 기준값 읽기 금지 |
| reference/reference_all_samples.csv | 없음 | 신규 | 정답 표를 CSV로 내보냄 (타입 열 포함) |
| reference/reference_all_samples.xlsx | 없음 | 신규 | 정답 표를 XLSX로 내보냄 (타입 열 포함) |

v1 파일 중 그대로 쓰는 것: synthetic/approval_*.json, synthetic/answer_key_v1.json, synthetic/expected_results_v1.json
v1 결과 (results_v1, tests_v1)는 JSON 복사 방식 결과이므로 v2 결과와 섞지 않는다.

검증: 같은 입력을 JSON, CSV, XLSX 기준값으로 넣었을 때 정상, 혼동, 누락, T5 결과가 v1과 모두 같음 (스크립트_버전만 다름).
미검증: VLM 도면 추출 (도면 이미지 없음).
