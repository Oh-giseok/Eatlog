-- M02 / C05: decorative elements belong to the same version as table placements.
-- NULL identifies versions written before server-side decoration was available.
ALTER TABLE floor_plan_versions
    ADD COLUMN elements jsonb,
    ADD CONSTRAINT floor_plan_versions_elements_array_ck
        CHECK (elements IS NULL OR jsonb_typeof(elements) = 'array');
