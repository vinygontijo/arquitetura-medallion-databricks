-- A conservative replay set for two snapshots of the same append-only histories.
-- A run can move between clusters, so both its old and new footprints matter.
WITH changed_windows AS (
    SELECT o.cluster, o.start_s, o.end_s
    FROM old_runs o
    LEFT JOIN runs n ON n.run_id = o.run_id
    WHERE n.run_id IS NULL OR n.revision <> o.revision
    UNION
    SELECT n.cluster, n.start_s, n.end_s
    FROM runs n
    LEFT JOIN old_runs o ON o.run_id = n.run_id
    WHERE o.run_id IS NULL OR n.revision <> o.revision
),
affected AS (
    SELECT b.line_id
    FROM bills b
    LEFT JOIN old_bills o ON o.line_id = b.line_id
    WHERE o.line_id IS NULL OR o.revision <> b.revision
    UNION
    SELECT b.line_id
    FROM bills b
    JOIN changed_windows w ON w.cluster = b.cluster
                          AND w.start_s < b.end_s
                          AND w.end_s > b.start_s
)
SELECT line_id FROM affected ORDER BY line_id
