-- M06/M08: one explicit walk-in seating action creates one visit on retry.
ALTER TABLE visits ADD COLUMN source_key varchar(120);
CREATE UNIQUE INDEX visits_store_entry_source_key_uq
    ON visits(store_id, entry_channel, source_key)
    WHERE source_key IS NOT NULL;
