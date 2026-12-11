-- Departments stay in the teams table. Existing IDs, memberships, managers,
-- announcements, and history are unchanged. Demo data already has one active
-- manager per department, so this migration does not delete or rewrite rows.

ALTER TABLE audit_log ADD COLUMN subject_id uuid;
ALTER TABLE audit_log ADD COLUMN department_id uuid;
ALTER TABLE audit_log ADD COLUMN detail text;

ALTER TABLE announcements ADD COLUMN client_key text;
CREATE UNIQUE INDEX announcements_client_key_unique
    ON announcements (created_by, client_key)
    WHERE client_key IS NOT NULL;

CREATE TABLE access_grants (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL,
    action text NOT NULL,
    effect text NOT NULL,
    source text NOT NULL,
    department_id uuid,
    can_delegate boolean NOT NULL DEFAULT false,
    granted_by uuid NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    revoked_by uuid,
    CONSTRAINT access_grants_employee_fk FOREIGN KEY (employee_id) REFERENCES employees (id),
    CONSTRAINT access_grants_department_fk FOREIGN KEY (department_id) REFERENCES teams (id),
    CONSTRAINT access_grants_granted_by_fk FOREIGN KEY (granted_by) REFERENCES employees (id),
    CONSTRAINT access_grants_revoked_by_fk FOREIGN KEY (revoked_by) REFERENCES employees (id),
    CONSTRAINT access_grants_effect_check CHECK (effect IN ('allow', 'deny')),
    CONSTRAINT access_grants_source_check CHECK (source IN ('ceo', 'manager')),
    CONSTRAINT access_grants_delegate_check CHECK (
        can_delegate = false OR (source = 'ceo' AND effect = 'allow')
    ),
    CONSTRAINT access_grants_manager_check CHECK (
        source <> 'manager' OR (effect = 'allow' AND department_id IS NOT NULL AND can_delegate = false)
    )
);

CREATE UNIQUE INDEX access_grants_ceo_unique
    ON access_grants (employee_id, action)
    WHERE active AND source = 'ceo';

CREATE UNIQUE INDEX access_grants_manager_unique
    ON access_grants (employee_id, action, department_id)
    WHERE active AND source = 'manager';

CREATE INDEX access_grants_employee_idx ON access_grants (employee_id) WHERE active;
