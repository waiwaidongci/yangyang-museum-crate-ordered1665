CREATE TABLE crate_recognitions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    first_id text NOT NULL,
    second_id text NOT NULL,
    note text NOT NULL DEFAULT '',
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, first_id, second_id)
);
CREATE TABLE cutting_orders (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id),
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    state text NOT NULL DEFAULT 'issued' CHECK (state IN ('issued','cut','settled','halted')),
    capacity integer NOT NULL CHECK (capacity BETWEEN 0 AND 500),
    plan jsonb NOT NULL,
    grouping_version integer NOT NULL,
    request_key text,
    halt_reason text,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    confirmed_at timestamptz,
    halted_at timestamptz,
    settled_at timestamptz,
    resumed_at timestamptz,
    resumed_under uuid REFERENCES runs(id),
    UNIQUE (created_by, request_key)
);
CREATE INDEX recognitions_dataset ON crate_recognitions (dataset_id, id);
CREATE INDEX cutting_orders_run ON cutting_orders (run_id, state);
CREATE INDEX cutting_orders_dataset ON cutting_orders (dataset_id, state);
