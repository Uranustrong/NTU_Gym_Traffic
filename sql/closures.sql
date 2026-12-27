-- Closures and data outages: the rows. The tables are in 002_views.sql.
--
-- This file is the whole truth. Applying it makes both tables equal to the
-- lists below: rows are added, corrected, and removed when they are no longer
-- listed. So editing a start date or a venue is safe, and a row written by hand
-- in the database disappears the next time this runs.
--
-- Git holds the only copy, which also settles the backup question: backup.yml
-- dumps only public.occupancy, and the restore drill rebuilds these from here.
--
-- Applied two ways:
--   closures.yml, on every push to main that changes this file, as
--     gym_closures (007), which can reach these two tables and nothing else;
--   tools/apply_migrations.sh, as migration 006 (a symlink to this file).
--
-- Add a closure for BOTH venues when the notice closes the building. Ranges are
-- half-open, [starts_at, ends_at). `reason` is printed on the public page.
-- Names are not schema-qualified because the view tests load this file into a
-- throwaway schema.

WITH wanted (venue, starts_at, ends_at, reason, source) AS (
    VALUES
        -- 2026-06-19, 端午節. Unlike every other row here this one has no notice
        -- behind it -- the centre's news list starts at 2025-01-07 and carries
        -- nothing about holiday closures -- so `source` is NULL rather than a link
        -- to a government calendar, which would be a claim about public offices
        -- and not about this building. What it rests on instead is the reading:
        -- both venues reported 0 for all 192 open-hour samples, while
        -- source_updated_at held 192 distinct values climbing to 21:55 and the
        -- comfortable/capacity columns stayed populated. The page was live and
        -- describing an empty building; a fetch failure looks nothing like that.
        --
        -- One day, not a holiday rule. Generalising from a single observation is
        -- the mistake maintenance_venues in 002 already refuses by naming its two
        -- venues instead of matching every venue. Later holidays each get their
        -- own rows below.
        ('健身中心',
         TIMESTAMPTZ '2026-06-19 00:00:00+08',
         TIMESTAMPTZ '2026-06-20 00:00:00+08',
         'Public holiday',
         NULL),
        ('室內游泳池',
         TIMESTAMPTZ '2026-06-19 00:00:00+08',
         TIMESTAMPTZ '2026-06-20 00:00:00+08',
         'Public holiday',
         NULL),
        ('健身中心',
         TIMESTAMPTZ '2026-08-17 00:00:00+08',
         -- K=157 said "until 20 September"; K=160 (2026-09-19) then pushed the
         -- reopening to Tuesday 29 September because the work was unfinished.
         -- The readings agree: zero for every open hour through the 28th.
         --
         -- What they do NOT agree with is the next week. The counter kept reading
         -- 0 until 2026-10-05 15:00, but K=162 (2026-10-02) says that was the
         -- people-counting system failing while the gym was open. That is bad
         -- data, not a closure, so it does not belong in this table.
         TIMESTAMPTZ '2026-09-29 00:00:00+08',
         'Renovation',
         'https://rent.pe.ntu.edu.tw/news/?K=157'),
        -- Holiday closures from the monthly 營業公告, whose body is a single image
        -- (the notice text itself is empty). Both venues each time: the notices
        -- close the whole building, and the readings are zero for both.
        --
        -- 健身中心's rows on 09-25 and 09-28 sit inside the renovation above. They
        -- are recorded anyway, because they are facts about the building, and
        -- closureBands() already folds a nested closure into the enclosing one.
        ('健身中心',   TIMESTAMPTZ '2026-09-25 00:00:00+08', TIMESTAMPTZ '2026-09-26 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=158'),
        ('室內游泳池', TIMESTAMPTZ '2026-09-25 00:00:00+08', TIMESTAMPTZ '2026-09-26 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=158'),
        ('健身中心',   TIMESTAMPTZ '2026-09-28 00:00:00+08', TIMESTAMPTZ '2026-09-29 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=158'),
        ('室內游泳池', TIMESTAMPTZ '2026-09-28 00:00:00+08', TIMESTAMPTZ '2026-09-29 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=158'),
        ('健身中心',   TIMESTAMPTZ '2026-10-09 00:00:00+08', TIMESTAMPTZ '2026-10-11 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=159'),
        ('室內游泳池', TIMESTAMPTZ '2026-10-09 00:00:00+08', TIMESTAMPTZ '2026-10-11 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=159'),
        -- Typhoon days. K=163 (2026-10-22) closes the building on both; the
        -- readings are zero all day for both venues.
        ('健身中心',   TIMESTAMPTZ '2026-10-23 00:00:00+08', TIMESTAMPTZ '2026-10-25 00:00:00+08',
         'Typhoon', 'https://rent.pe.ntu.edu.tw/news/?K=163'),
        ('室內游泳池', TIMESTAMPTZ '2026-10-23 00:00:00+08', TIMESTAMPTZ '2026-10-25 00:00:00+08',
         'Typhoon', 'https://rent.pe.ntu.edu.tw/news/?K=163'),
        -- 10-26 is also the fourth Monday, whose generated closure ends at 17:00.
        -- The holiday covers the whole day.
        ('健身中心',   TIMESTAMPTZ '2026-10-25 00:00:00+08', TIMESTAMPTZ '2026-10-27 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=159'),
        ('室內游泳池', TIMESTAMPTZ '2026-10-25 00:00:00+08', TIMESTAMPTZ '2026-10-27 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=159'),
        -- The monthly maintenance closure moved a week early twice, because the
        -- fourth Monday was a public holiday both times (09-28 Teachers' Day,
        -- 10-26 Restoration Day). No notice says so; the readings do. On both
        -- days both venues read 0-5 until 17:00 and then jumped (10-19: 健身中心
        -- 0 -> 135, 室內游泳池 3 -> 53), the same shape as the 2026-05-25 fourth
        -- Monday. 健身中心 on 09-21 is inside the renovation anyway, but is
        -- recorded for the same reason as the holiday rows above.
        --
        -- One oddity is left unexplained: 健身中心 read 63-64 during 10:00-11:59
        -- on 10-19 and 0 on either side. Most likely staff or a booked class; it
        -- is inside the closure and filtered with the rest of the morning.
        ('健身中心',   TIMESTAMPTZ '2026-09-21 00:00:00+08', TIMESTAMPTZ '2026-09-21 17:00:00+08',
         'Monthly maintenance', NULL),
        ('室內游泳池', TIMESTAMPTZ '2026-09-21 00:00:00+08', TIMESTAMPTZ '2026-09-21 17:00:00+08',
         'Monthly maintenance', NULL),
        ('健身中心',   TIMESTAMPTZ '2026-10-19 00:00:00+08', TIMESTAMPTZ '2026-10-19 17:00:00+08',
         'Monthly maintenance', NULL),
        ('室內游泳池', TIMESTAMPTZ '2026-10-19 00:00:00+08', TIMESTAMPTZ '2026-10-19 17:00:00+08',
         'Monthly maintenance', NULL),
        -- Announced ahead of time, so the live card shows it on the day.
        ('健身中心',   TIMESTAMPTZ '2026-11-28 00:00:00+08', TIMESTAMPTZ '2026-11-29 00:00:00+08',
         'Election day', 'https://rent.pe.ntu.edu.tw/news/?K=164'),
        ('室內游泳池', TIMESTAMPTZ '2026-11-28 00:00:00+08', TIMESTAMPTZ '2026-11-29 00:00:00+08',
         'Election day', 'https://rent.pe.ntu.edu.tw/news/?K=164'),
        -- 2026-12-25, 行憲紀念日. Both venues read 0 for every open hour.
        ('健身中心',   TIMESTAMPTZ '2026-12-25 00:00:00+08', TIMESTAMPTZ '2026-12-26 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=169'),
        ('室內游泳池', TIMESTAMPTZ '2026-12-25 00:00:00+08', TIMESTAMPTZ '2026-12-26 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=169'),
        -- 2027-01-01, 元旦. Announced ahead of time.
        ('健身中心',   TIMESTAMPTZ '2027-01-01 00:00:00+08', TIMESTAMPTZ '2027-01-02 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=171'),
        ('室內游泳池', TIMESTAMPTZ '2027-01-01 00:00:00+08', TIMESTAMPTZ '2027-01-02 00:00:00+08',
         'Public holiday', 'https://rent.pe.ntu.edu.tw/news/?K=171')
), removed AS (
    DELETE FROM closures t
    WHERE NOT EXISTS (SELECT 1 FROM wanted w
                      WHERE w.venue = t.venue AND w.starts_at = t.starts_at)
)
INSERT INTO closures (venue, starts_at, ends_at, reason, source)
SELECT venue, starts_at, ends_at, reason, source FROM wanted
ON CONFLICT (venue, starts_at) DO UPDATE
    SET ends_at = EXCLUDED.ends_at,
        reason  = EXCLUDED.reason,
        source  = EXCLUDED.source;

-- The venue was open but its counter was wrong. History skips these; the page
-- never calls them closed.
WITH wanted (venue, starts_at, ends_at, reason, source) AS (
    VALUES
        -- The gym reopened after the renovation on 09-29. The counter then read 0
        -- for every open hour until 2026-10-05 15:32, and K=162 (10-02) confirms
        -- the people-counting system had failed. It resumed at about a fifth of
        -- a normal Monday: 16:00 peaked at 21 and 18:00 at 31, where a normal
        -- Monday reads around 135. That is consistent with a counter restarted
        -- from zero while people were already inside. So the rest of 10-05 is
        -- excluded as well, and the outage ends at midnight. 10-06 scores
        -- normally.
        ('健身中心',
         TIMESTAMPTZ '2026-09-29 00:00:00+08',
         TIMESTAMPTZ '2026-10-06 00:00:00+08',
         'People counter failure',
         'https://rent.pe.ntu.edu.tw/news/?K=162'),
        -- Both counts stood still, 健身中心 at 36 and 室內游泳池 at 13, from the
        -- first reading through the new VPN path (12-08 14:15) to 12-14 10:05,
        -- nights and a weekend included. The batches passed the 15-minute source
        -- freshness check, so the page's clock was moving and only its numbers
        -- were not. The start is 09:00, when the source stopped answering us:
        -- nothing was collected between then and 14:15. No notice is known.
        ('健身中心',
         TIMESTAMPTZ '2026-12-08 09:00:00+08',
         TIMESTAMPTZ '2026-12-14 10:10:00+08',
         'Counts frozen at source',
         NULL),
        ('室內游泳池',
         TIMESTAMPTZ '2026-12-08 09:00:00+08',
         TIMESTAMPTZ '2026-12-14 10:10:00+08',
         'Counts frozen at source',
         NULL)
), removed AS (
    DELETE FROM data_outages t
    WHERE NOT EXISTS (SELECT 1 FROM wanted w
                      WHERE w.venue = t.venue AND w.starts_at = t.starts_at)
)
INSERT INTO data_outages (venue, starts_at, ends_at, reason, source)
SELECT venue, starts_at, ends_at, reason, source FROM wanted
ON CONFLICT (venue, starts_at) DO UPDATE
    SET ends_at = EXCLUDED.ends_at,
        reason  = EXCLUDED.reason,
        source  = EXCLUDED.source;
