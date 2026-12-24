-- Inputs are the selected revisions. Times are UTC epoch seconds.
-- One row per line, constant-occupancy interval and beneficiary.
WITH clipped AS (
    SELECT b.line_id, r.team, r.weight,
           CASE WHEN r.start_s > b.start_s THEN r.start_s ELSE b.start_s END AS start_s,
           CASE WHEN r.end_s   < b.end_s   THEN r.end_s   ELSE b.end_s   END AS end_s
    FROM bills b
    JOIN runs r ON r.cluster = b.cluster
               AND r.start_s < b.end_s
               AND r.end_s > b.start_s
),
boundaries AS (
    -- UNION removes simultaneous changes. Include both ends even on idle clusters.
    SELECT line_id, start_s AS t FROM bills
    UNION
    SELECT line_id, end_s FROM bills
    UNION
    SELECT line_id, start_s FROM clipped
    UNION
    SELECT line_id, end_s FROM clipped
),
slices AS (
    SELECT line_id, t AS start_s,
           LEAD(t) OVER (PARTITION BY line_id ORDER BY t) AS end_s
    FROM boundaries
)
SELECT s.line_id, s.start_s, s.end_s,
       COALESCE(c.team, 'idle') AS team,
       COALESCE(SUM(c.weight), 1) AS weight
FROM slices s
LEFT JOIN clipped c ON c.line_id = s.line_id
                   AND c.start_s <= s.start_s
                   AND c.end_s > s.start_s
WHERE s.end_s IS NOT NULL
GROUP BY s.line_id, s.start_s, s.end_s, c.team
ORDER BY s.line_id, s.start_s, COALESCE(c.team, 'idle')
