CREATE TABLE teams (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    manager_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT teams_name_unique UNIQUE (name)
);

CREATE TABLE employees (
    id uuid PRIMARY KEY,
    auth_user_id uuid,
    team_id uuid,
    name text NOT NULL,
    email text NOT NULL,
    phone text NOT NULL DEFAULT '',
    role text NOT NULL,
    joining_date date NOT NULL,
    shift text NOT NULL,
    status text NOT NULL DEFAULT 'Active',
    photo_file_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT employees_email_unique UNIQUE (email),
    CONSTRAINT employees_auth_user_unique UNIQUE (auth_user_id),
    CONSTRAINT employees_role_check CHECK (role IN ('CEO', 'Manager', 'User')),
    CONSTRAINT employees_shift_check CHECK (shift IN ('Morning', 'Evening', 'Night')),
    CONSTRAINT employees_status_check CHECK (status IN ('Active', 'Inactive')),
    CONSTRAINT employees_role_team_check CHECK (
        (role = 'CEO' AND team_id IS NULL)
        OR (role IN ('Manager', 'User') AND team_id IS NOT NULL)
    )
);

ALTER TABLE teams
    ADD CONSTRAINT teams_manager_fk
    FOREIGN KEY (manager_id) REFERENCES employees (id)
    DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE employees
    ADD CONSTRAINT employees_team_fk
    FOREIGN KEY (team_id) REFERENCES teams (id)
    DEFERRABLE INITIALLY DEFERRED;

CREATE UNIQUE INDEX one_active_manager_per_team
    ON employees (team_id)
    WHERE role = 'Manager' AND status = 'Active';

CREATE TABLE files (
    id uuid PRIMARY KEY,
    object_key text NOT NULL,
    original_name text NOT NULL,
    content_type text NOT NULL,
    size_bytes integer NOT NULL,
    kind text NOT NULL,
    uploaded_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT files_object_key_unique UNIQUE (object_key),
    CONSTRAINT files_kind_check CHECK (kind IN ('photo', 'cv')),
    CONSTRAINT files_size_check CHECK (size_bytes > 0),
    CONSTRAINT files_uploaded_by_fk FOREIGN KEY (uploaded_by) REFERENCES employees (id)
);

ALTER TABLE employees
    ADD CONSTRAINT employees_photo_fk
    FOREIGN KEY (photo_file_id) REFERENCES files (id);

CREATE TABLE company_settings (
    id smallint PRIMARY KEY DEFAULT 1,
    morning_start time NOT NULL DEFAULT '09:00',
    morning_end time NOT NULL DEFAULT '17:00',
    evening_start time NOT NULL DEFAULT '14:00',
    evening_end time NOT NULL DEFAULT '22:00',
    night_start time NOT NULL DEFAULT '21:00',
    night_end time NOT NULL DEFAULT '05:00',
    grace_minutes integer NOT NULL DEFAULT 15,
    half_day_hours numeric(4,2) NOT NULL DEFAULT 4.00,
    weekly_offs smallint[] NOT NULL DEFAULT ARRAY[6, 7]::smallint[],
    leave_counts_as_present boolean NOT NULL DEFAULT false,
    timezone text NOT NULL DEFAULT 'Asia/Karachi',
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT company_settings_singleton CHECK (id = 1),
    CONSTRAINT company_settings_grace_check CHECK (grace_minutes BETWEEN 0 AND 120),
    CONSTRAINT company_settings_half_day_check CHECK (half_day_hours > 0 AND half_day_hours <= 12)
);

COMMENT ON TABLE company_settings IS
    'Demo defaults: morning 09:00-17:00, evening 14:00-22:00, night 21:00-05:00, 15 minute grace, half day under 4 hours, Saturday and Sunday off, approved leave excluded from the attendance percentage.';

INSERT INTO company_settings (id) VALUES (1);

CREATE TABLE holidays (
    id uuid PRIMARY KEY,
    holiday_date date NOT NULL,
    name text NOT NULL,
    CONSTRAINT holidays_date_unique UNIQUE (holiday_date)
);

CREATE TABLE attendance (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL,
    shift_date date NOT NULL,
    shift text NOT NULL,
    check_in_at timestamptz,
    check_out_at timestamptz,
    status text NOT NULL,
    corrected_by uuid,
    corrected_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT attendance_employee_shift_unique UNIQUE (employee_id, shift_date),
    CONSTRAINT attendance_employee_fk FOREIGN KEY (employee_id) REFERENCES employees (id),
    CONSTRAINT attendance_corrected_by_fk FOREIGN KEY (corrected_by) REFERENCES employees (id),
    CONSTRAINT attendance_shift_check CHECK (shift IN ('Morning', 'Evening', 'Night')),
    CONSTRAINT attendance_status_check CHECK (status IN ('Present', 'Absent', 'Late', 'Half Day', 'On Leave')),
    CONSTRAINT attendance_times_check CHECK (check_out_at IS NULL OR check_in_at IS NULL OR check_out_at > check_in_at)
);

CREATE INDEX attendance_shift_date_idx ON attendance (shift_date);
CREATE INDEX attendance_employee_idx ON attendance (employee_id, shift_date DESC);

CREATE TABLE leave_requests (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL,
    leave_type text NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    reason text NOT NULL,
    status text NOT NULL DEFAULT 'Pending',
    decided_by uuid,
    decided_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT leave_employee_fk FOREIGN KEY (employee_id) REFERENCES employees (id),
    CONSTRAINT leave_decided_by_fk FOREIGN KEY (decided_by) REFERENCES employees (id),
    CONSTRAINT leave_dates_check CHECK (end_date >= start_date),
    CONSTRAINT leave_status_check CHECK (status IN ('Pending', 'Approved', 'Rejected')),
    CONSTRAINT leave_decision_check CHECK (
        (status = 'Pending' AND decided_by IS NULL AND decided_at IS NULL)
        OR (status <> 'Pending' AND decided_by IS NOT NULL AND decided_at IS NOT NULL)
    )
);

CREATE INDEX leave_employee_status_idx ON leave_requests (employee_id, status);
CREATE INDEX leave_status_idx ON leave_requests (status, start_date);

CREATE TABLE candidates (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    phone text NOT NULL,
    email text NOT NULL,
    position text NOT NULL,
    team_id uuid NOT NULL,
    interview_at timestamptz,
    status text NOT NULL DEFAULT 'Scheduled',
    joining text NOT NULL DEFAULT 'Not Joined',
    remarks text NOT NULL DEFAULT '',
    cv_file_id uuid,
    created_by uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT candidates_team_fk FOREIGN KEY (team_id) REFERENCES teams (id),
    CONSTRAINT candidates_cv_fk FOREIGN KEY (cv_file_id) REFERENCES files (id),
    CONSTRAINT candidates_created_by_fk FOREIGN KEY (created_by) REFERENCES employees (id),
    CONSTRAINT candidates_status_check CHECK (status IN ('Scheduled', 'Selected', 'Rejected', 'On Hold')),
    CONSTRAINT candidates_joining_check CHECK (joining IN ('Joined', 'Not Joined'))
);

CREATE INDEX candidates_team_status_idx ON candidates (team_id, status);

CREATE TABLE tasks (
    id uuid PRIMARY KEY,
    title text NOT NULL,
    assignee_id uuid NOT NULL,
    team_id uuid NOT NULL,
    deadline date NOT NULL,
    priority text NOT NULL,
    status text NOT NULL DEFAULT 'Pending',
    created_by uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT tasks_assignee_fk FOREIGN KEY (assignee_id) REFERENCES employees (id),
    CONSTRAINT tasks_team_fk FOREIGN KEY (team_id) REFERENCES teams (id),
    CONSTRAINT tasks_created_by_fk FOREIGN KEY (created_by) REFERENCES employees (id),
    CONSTRAINT tasks_priority_check CHECK (priority IN ('Low', 'Medium', 'High')),
    CONSTRAINT tasks_status_check CHECK (status IN ('Pending', 'In Progress', 'Done'))
);

CREATE INDEX tasks_assignee_deadline_idx ON tasks (assignee_id, deadline);
CREATE INDEX tasks_team_status_deadline_idx ON tasks (team_id, status, deadline);

CREATE TABLE performance_reviews (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL,
    review_month date NOT NULL,
    rating integer,
    feedback text NOT NULL DEFAULT '',
    reviewed_by uuid,
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT performance_employee_month_unique UNIQUE (employee_id, review_month),
    CONSTRAINT performance_employee_fk FOREIGN KEY (employee_id) REFERENCES employees (id),
    CONSTRAINT performance_reviewer_fk FOREIGN KEY (reviewed_by) REFERENCES employees (id),
    CONSTRAINT performance_rating_check CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    CONSTRAINT performance_version_check CHECK (version >= 1)
);

CREATE TABLE salary_records (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL,
    payroll_month date NOT NULL,
    base_salary numeric(12,2) NOT NULL,
    bonus numeric(12,2) NOT NULL DEFAULT 0,
    advance numeric(12,2) NOT NULL DEFAULT 0,
    deduction numeric(12,2) NOT NULL DEFAULT 0,
    net_salary numeric(12,2) NOT NULL,
    version integer NOT NULL DEFAULT 1,
    updated_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT salary_employee_month_unique UNIQUE (employee_id, payroll_month),
    CONSTRAINT salary_employee_fk FOREIGN KEY (employee_id) REFERENCES employees (id),
    CONSTRAINT salary_updated_by_fk FOREIGN KEY (updated_by) REFERENCES employees (id),
    CONSTRAINT salary_amounts_check CHECK (
        base_salary >= 0 AND bonus >= 0 AND advance >= 0 AND deduction >= 0
    ),
    CONSTRAINT salary_net_check CHECK (
        net_salary = base_salary + bonus - advance - deduction
    ),
    CONSTRAINT salary_version_check CHECK (version >= 1)
);

CREATE TABLE announcements (
    id uuid PRIMARY KEY,
    title text NOT NULL,
    body text NOT NULL,
    audience text NOT NULL,
    team_id uuid,
    created_by uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT announcements_team_fk FOREIGN KEY (team_id) REFERENCES teams (id),
    CONSTRAINT announcements_created_by_fk FOREIGN KEY (created_by) REFERENCES employees (id),
    CONSTRAINT announcements_audience_check CHECK (
        (audience = 'Company' AND team_id IS NULL)
        OR (audience = 'Team' AND team_id IS NOT NULL)
    )
);

CREATE INDEX announcements_created_idx ON announcements (created_at DESC);
CREATE INDEX announcements_team_idx ON announcements (team_id, created_at DESC);

CREATE TABLE audit_log (
    id uuid PRIMARY KEY,
    actor_id uuid,
    action text NOT NULL,
    record_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT audit_actor_fk FOREIGN KEY (actor_id) REFERENCES employees (id)
);

CREATE INDEX audit_created_idx ON audit_log (created_at DESC);
CREATE INDEX employees_team_status_idx ON employees (team_id, status);
