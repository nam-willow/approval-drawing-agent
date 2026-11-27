-- 승인원서 도면 추출 앱 DB 스키마 (PostgreSQL 16 기준)
-- 적용: docker exec -i postgres psql -U postgres -d postgres < db/schema.sql
-- IF NOT EXISTS 를 붙여 두어 이미 만든 DB에 다시 적용해도 기존 테이블과 데이터는 그대로다.

-- 1) 도면 샘플 (합성 도면 50장)
CREATE TABLE IF NOT EXISTS samples (
  sample_id    TEXT PRIMARY KEY,                 -- draw_t1_01
  layout_type  TEXT CHECK (layout_type IN ('T1','T2','T3','T4','T5')),  -- 유형별 정확도 분석용
  drawing_key  TEXT NOT NULL,                    -- S3 키 또는 파일 경로 (바이너리는 DB에 넣지 않음)
  page_count   INT  NOT NULL DEFAULT 1,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2) 추출 실행 (같은 샘플을 여러 번 돌릴 수 있음: _run2 규칙에 대응)
CREATE TABLE IF NOT EXISTS extraction_runs (
  run_id       BIGSERIAL PRIMARY KEY,
  sample_id    TEXT NOT NULL REFERENCES samples(sample_id),
  run_no       INT  NOT NULL DEFAULT 1,
  model        TEXT NOT NULL,                    -- claude-opus-5-5, 저장된 결과는 saved:extracted_v2
  status       TEXT NOT NULL CHECK (status IN ('완료','보류','실패')),
  hold_reason  TEXT,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (sample_id, run_no)
);

-- 3) 추출된 행 (7개 항목). 값은 원본 그대로 TEXT로 저장, 비교 시 정규화
CREATE TABLE IF NOT EXISTS extracted_rows (
  run_id               BIGINT REFERENCES extraction_runs(run_id) ON DELETE CASCADE,
  row_no               INT,
  item                 TEXT,
  lsl                  TEXT,
  usl                  TEXT,
  typ                  TEXT,
  instrument_measuring TEXT,
  remark               TEXT,
  guarantee            TEXT,                     -- NULL = 읽지 못한 칸
  PRIMARY KEY (run_id, row_no)
);

-- 4) 불확실 칸 (에이전트 보고의 불확실_항목)
CREATE TABLE IF NOT EXISTS uncertain_cells (
  run_id      BIGINT REFERENCES extraction_runs(run_id) ON DELETE CASCADE,
  row_no      INT,
  field_name  TEXT,
  reason      TEXT NOT NULL,
  PRIMARY KEY (run_id, row_no, field_name)
);

-- 5) 기준값 (CSV/XLSX/JSON 어느 쪽에서 왔든 여기에 적재)
CREATE TABLE IF NOT EXISTS reference_rows (
  sample_id            TEXT REFERENCES samples(sample_id),
  ref_version          INT  NOT NULL DEFAULT 1,
  source_file          TEXT NOT NULL,
  row_no               INT,
  item                 TEXT,
  lsl                  TEXT,
  usl                  TEXT,
  typ                  TEXT,
  instrument_measuring TEXT,
  remark               TEXT,
  guarantee            TEXT,
  PRIMARY KEY (sample_id, ref_version, row_no)
);

-- 6) 비교 실행 (5단계 결과 한 건)
--    ref_version = 0 : 화면에서 올린 기준값 파일로 비교함 (reference_rows 에 없는 기준값)
--    ref_version >= 1: reference_rows 의 그 버전으로 비교함
--    "전체 비교" 목록은 저장하지 않는다. 전체 result.json 은 webapp_runs/ 폴더와 내려받기 파일에 있다.
CREATE TABLE IF NOT EXISTS comparisons (
  comparison_id       BIGSERIAL PRIMARY KEY,
  run_id              BIGINT REFERENCES extraction_runs(run_id),
  sample_id           TEXT NOT NULL,
  ref_version         INT  NOT NULL,
  script_version      TEXT NOT NULL,             -- v3
  policy_version      TEXT NOT NULL,             -- v2
  processing_status   TEXT NOT NULL CHECK (processing_status IN ('완료','보류')),
  verification_status TEXT NOT NULL DEFAULT '미검증'
                      CHECK (verification_status IN ('미검증','통과','실패')),
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 7) 불일치와 보류 (검수자가 보는 목록)
CREATE TABLE IF NOT EXISTS findings (
  finding_id       BIGSERIAL PRIMARY KEY,
  comparison_id    BIGINT REFERENCES comparisons(comparison_id) ON DELETE CASCADE,
  kind             TEXT NOT NULL CHECK (kind IN ('값불일치','보류')),
  row_no           INT,
  field_name       TEXT,
  extracted_value  TEXT,
  reference_value  TEXT,
  hold_code        TEXT,                          -- REQUIRED_MISSING, ROW_ORDER 등
  detail           TEXT,
  resume_condition TEXT
);

-- 8) 사람의 판정 (정정, 원인 분류 = 정확도 측정의 근거). 앱은 이 테이블에 쓰지 않는다.
CREATE TABLE IF NOT EXISTS reviews (
  review_id       BIGSERIAL PRIMARY KEY,
  finding_id      BIGINT REFERENCES findings(finding_id) ON DELETE CASCADE,
  reviewer        TEXT NOT NULL,
  decision        TEXT NOT NULL CHECK (decision IN ('확인','정정','보류')),
  corrected_value TEXT,
  cause           TEXT NOT NULL DEFAULT '미분류' CHECK (cause IN ('전처리','추가학습','미분류')),
  reviewed_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 이름은 처음 CREATE INDEX ON ... 으로 만들 때 PostgreSQL 이 붙인 이름과 같다.
CREATE INDEX IF NOT EXISTS extraction_runs_sample_id_idx ON extraction_runs(sample_id);
CREATE INDEX IF NOT EXISTS findings_comparison_id_idx ON findings(comparison_id);
