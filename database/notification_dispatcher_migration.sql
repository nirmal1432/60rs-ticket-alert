ALTER TABLE notifications
ADD COLUMN IF NOT EXISTS delivery_status VARCHAR(20) NOT NULL DEFAULT 'queued';

ALTER TABLE notifications
ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;

ALTER TABLE notifications
ADD COLUMN IF NOT EXISTS last_error TEXT;

ALTER TABLE notifications
ADD COLUMN IF NOT EXISTS sending_at TIMESTAMPTZ;

UPDATE notifications
SET delivery_status = 'sent'
WHERE sent_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_notifications_dispatch
ON notifications (delivery_status, created_at)
WHERE sent_at IS NULL;
