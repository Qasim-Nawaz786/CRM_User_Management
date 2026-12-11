-- Stable public profile address. The employee id remains the key for every
-- relationship. A later name edit does not rewrite this column.
ALTER TABLE employees ADD COLUMN slug text;

WITH prepared AS (
    SELECT
        id,
        created_at,
        CASE
            WHEN base = '' OR base ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                THEN 'employee'
            ELSE base
        END AS base
    FROM (
        SELECT
            id,
            created_at,
            btrim(left(btrim(regexp_replace(lower(name), '[^a-z0-9]+', '-', 'g'), '-'), 80), '-') AS base
        FROM employees
    ) AS raw
),
ranked AS (
    SELECT id, base, row_number() OVER (PARTITION BY base ORDER BY created_at, id) AS n
    FROM prepared
)
UPDATE employees AS e
SET slug = CASE WHEN ranked.n = 1 THEN ranked.base ELSE ranked.base || '-' || ranked.n::text END
FROM ranked
WHERE e.id = ranked.id;

ALTER TABLE employees ALTER COLUMN slug SET NOT NULL;

ALTER TABLE employees ADD CONSTRAINT employees_slug_unique UNIQUE (slug);

ALTER TABLE employees ADD CONSTRAINT employees_slug_format CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND char_length(slug) <= 120
);
