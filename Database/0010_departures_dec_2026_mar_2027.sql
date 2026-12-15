-- Sample departures for the winter 2026-27 catalog, in Vietnam local dates.
-- Stagger tours across the week with starts three and four days apart.
WITH RECURSIVE calendar(day, day_index) AS (
    VALUES ('2026-12-16', 0)
    UNION ALL
    SELECT date(day, '+1 day'), day_index + 1
    FROM calendar
    WHERE day < '2027-03-15'
),
active_tours AS (
    SELECT id, row_number() OVER (ORDER BY id) - 1 AS tour_index
    FROM tours
    WHERE hidden = 0
)
INSERT INTO departures (tour_id, day, capacity)
SELECT t.id, c.day, 20 + 4 * ((t.tour_index + c.day_index) % 5)
FROM active_tours AS t
CROSS JOIN calendar AS c
WHERE (c.day_index + t.tour_index) % 7 IN (0, 3)
ON CONFLICT(tour_id, day) DO NOTHING;
