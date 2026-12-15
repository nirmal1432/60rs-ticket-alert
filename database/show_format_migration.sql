BEGIN;

-- Add format without changing existing show IDs.
-- Existing records will receive UNKNOWN.
ALTER TABLE shows
ADD COLUMN IF NOT EXISTS format VARCHAR(100)
NOT NULL DEFAULT 'UNKNOWN';

-- Remove the old uniqueness rule.
ALTER TABLE shows
DROP CONSTRAINT IF EXISTS unique_show_slot;

-- New uniqueness rule includes format.
CREATE UNIQUE INDEX IF NOT EXISTS unique_show_slot_with_format
ON shows (
    theatre_id,
    movie_id,
    show_date,
    show_time,
    ticket_tier,
    format
);

COMMIT;
