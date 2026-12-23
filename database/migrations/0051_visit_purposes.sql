-- Optional choices. No enrollment or changes to publication for existing stores.
CREATE TABLE visit_purposes (
    name text PRIMARY KEY,
    display_order smallint NOT NULL UNIQUE
);
INSERT INTO visit_purposes(name, display_order) VALUES
    ('데이트', 1), ('혼밥', 2), ('회식', 3),
    ('가족 외식', 4), ('간단한 식사', 5), ('친구 모임', 6);

CREATE TABLE account_visit_purposes (
    account_id uuid NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    purpose text NOT NULL REFERENCES visit_purposes(name),
    PRIMARY KEY (account_id, purpose)
);
CREATE TABLE store_visit_purposes (
    store_id uuid NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    purpose text NOT NULL REFERENCES visit_purposes(name),
    PRIMARY KEY (store_id, purpose)
);
CREATE INDEX store_visit_purposes_lookup ON store_visit_purposes(purpose, store_id);
