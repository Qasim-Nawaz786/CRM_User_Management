-- A user can leave a department without losing the account or history.
-- Managers still belong to exactly one department. The CEO stays unassigned.
ALTER TABLE employees DROP CONSTRAINT employees_role_team_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_team_check CHECK (
    (role = 'CEO' AND team_id IS NULL)
    OR (role = 'Manager' AND team_id IS NOT NULL)
    OR role = 'User'
);
