-- 晚到的公告补录：区分同文原件与整体复印的复印件，并保留补录批次以便幂等回查。
ALTER TABLE announcement_examples
    ADD COLUMN IF NOT EXISTS record_kind text NOT NULL DEFAULT 'original'
        CHECK (record_kind IN ('original', 'copy')),
    ADD COLUMN IF NOT EXISTS batch_ref text,
    ADD COLUMN IF NOT EXISTS source_reference text
        REFERENCES announcement_examples(reference),
    ADD COLUMN IF NOT EXISTS copy_index integer
        CHECK (copy_index IS NULL OR copy_index >= 1);

-- 同一补录批次内，一份原件的第 N 份复印件唯一；重试导入不会重复计入。
ALTER TABLE announcement_examples
    ADD CONSTRAINT announcement_copy_identity
    UNIQUE (batch_ref, source_reference, copy_index);

CREATE INDEX IF NOT EXISTS announcement_examples_kind_idx
    ON announcement_examples(record_kind);
CREATE INDEX IF NOT EXISTS announcement_examples_batch_idx
    ON announcement_examples(batch_ref);
CREATE INDEX IF NOT EXISTS announcement_examples_source_idx
    ON announcement_examples(source_reference);
CREATE INDEX IF NOT EXISTS announcement_examples_same_text_idx
    ON announcement_examples(hall, dispatch_text);
CREATE INDEX IF NOT EXISTS announcement_examples_text_idx
    ON announcement_examples(dispatch_text);

CREATE TABLE IF NOT EXISTS announcement_batches (
    batch_ref text PRIMARY KEY,
    event text NOT NULL REFERENCES banquet_events(code),
    copy_sets integer NOT NULL DEFAULT 0 CHECK (copy_sets >= 0),
    source_count integer NOT NULL DEFAULT 0 CHECK (source_count >= 0),
    copy_count integer NOT NULL DEFAULT 0 CHECK (copy_count >= 0),
    note text,
    received_by text NOT NULL REFERENCES users(username),
    received_at timestamptz NOT NULL DEFAULT now()
);
