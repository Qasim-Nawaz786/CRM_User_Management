-- Self-hosted passwords, sessions, and single-use invite/reset tokens.
-- Employee ids, memberships, salary, grants, and audit rows are not rewritten.
-- auth_user_id was only a Supabase subject. This project has no Supabase users.

CREATE TABLE password_credentials (
    employee_id uuid PRIMARY KEY REFERENCES employees (id) ON DELETE CASCADE,
    password_hash text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT password_hash_argon2 CHECK (password_hash LIKE '$argon2id$%')
);

CREATE TABLE sessions (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE CASCADE,
    token_hash text NOT NULL,
    csrf_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CONSTRAINT sessions_token_hash_unique UNIQUE (token_hash),
    CONSTRAINT sessions_expiry_check CHECK (expires_at > created_at)
);

CREATE INDEX sessions_employee_open_idx ON sessions (employee_id) WHERE revoked_at IS NULL;

CREATE TABLE auth_tokens (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE CASCADE,
    email text NOT NULL,
    purpose text NOT NULL,
    token_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT auth_tokens_hash_unique UNIQUE (token_hash),
    CONSTRAINT auth_tokens_purpose_check CHECK (purpose IN ('invite', 'reset')),
    CONSTRAINT auth_tokens_expiry_check CHECK (expires_at > created_at)
);

CREATE INDEX auth_tokens_open_idx ON auth_tokens (employee_id, purpose) WHERE used_at IS NULL;

CREATE TABLE auth_attempts (
    bucket text NOT NULL,
    attempted_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX auth_attempts_bucket_idx ON auth_attempts (bucket, attempted_at);

ALTER TABLE employees DROP CONSTRAINT employees_auth_user_unique;
ALTER TABLE employees DROP COLUMN auth_user_id;
