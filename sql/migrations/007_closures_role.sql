-- 007: gym_closures, the role closures.yml uses to apply sql/closures.sql.
--
-- It can change closures and data_outages and nothing else: no access to
-- occupancy, no DDL. A leaked password can mislabel days on the public page and
-- skew the averages; re-applying the file undoes both, and no reading is lost.
-- That is what makes it acceptable to keep in GitHub, unlike the owner's.
--
-- DELETE is granted, unlike gym_writer, because the file is the whole truth and
-- a corrected start date has to remove the old row.
--
-- Password from the environment, for the reason given in 003.

\getenv gym_closures_password GYM_CLOSURES_PASSWORD

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gym_closures') THEN
        CREATE ROLE gym_closures LOGIN;
    END IF;
END $$;

ALTER ROLE gym_closures PASSWORD :'gym_closures_password';

GRANT USAGE ON SCHEMA public TO gym_closures;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON public.closures, public.data_outages TO gym_closures;

-- Both tables have RLS on (002), so the grants alone admit nobody.
DROP POLICY IF EXISTS gym_closures_all ON public.closures;
CREATE POLICY gym_closures_all ON public.closures
    FOR ALL TO gym_closures USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS gym_closures_all ON public.data_outages;
CREATE POLICY gym_closures_all ON public.data_outages
    FOR ALL TO gym_closures USING (true) WITH CHECK (true);
