BEGIN;

-- Add delivery date to the event record
ALTER TABLE events.events
ADD COLUMN delivery_date DATE;

-- Add delivery date to pull sheet snapshots
ALTER TABLE events.pull_sheets
ADD COLUMN delivery_date DATE;

COMMIT;