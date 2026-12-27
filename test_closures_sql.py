"""Tests for sql/closures.sql and the role that applies it.

The database half is DESTRUCTIVE (creates and drops a database and a role) and
is guarded by dbtest_support like the others. 007 names a cluster-wide role, so
it is applied here under a per-process name rather than its real one.
"""
import os
import re
import subprocess
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from dbtest_support import (TEST_POSTGRES_URL, destructive_tests_blocked,
                            run_psql, scoped_name, with_database)

HERE = Path(__file__).parent
CLOSURES = (HERE / "sql" / "closures.sql").read_text(encoding="utf-8")
ROLE_SQL = (HERE / "sql" / "migrations" / "007_closures_role.sql").read_text(encoding="utf-8")
ROLE, DB = scoped_name("gym_closures"), scoped_name("gym_closures_db")
BLOCKED = destructive_tests_blocked()


class FileTests(unittest.TestCase):
    def test_only_known_venues(self):
        """A misspelt venue would apply cleanly and match nothing."""
        venues = set(re.findall(r"\(\s*'([^']+)',\s*TIMESTAMPTZ", CLOSURES))
        self.assertEqual(venues, {"健身中心", "室內游泳池"})

    def test_every_time_is_taipei(self):
        times = re.findall(r"TIMESTAMPTZ '([^']+)'", CLOSURES)
        self.assertTrue(times)
        self.assertEqual([t for t in times if not t.endswith("+08")], [])


@unittest.skipIf(BLOCKED, BLOCKED or "")
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run_psql(f"CREATE DATABASE {DB};")
        cls.owner = with_database(TEST_POSTGRES_URL, DB)
        subprocess.run([str(HERE / "tools" / "apply_migrations.sh"), "--skip-roles", cls.owner],
                       check=True, capture_output=True, text=True)
        with mock.patch.dict(os.environ, GYM_CLOSURES_PASSWORD="test"):
            for _ in range(2):   # idempotent
                run_psql(ROLE_SQL.replace("gym_closures", ROLE)
                         .replace(f"{ROLE}_password", "gym_closures_password"), url=cls.owner)
        parts = urllib.parse.urlsplit(cls.owner)
        host = parts.netloc.rpartition("@")[2]
        cls.role = urllib.parse.urlunsplit(parts._replace(netloc=f"{ROLE}:test@{host}"))

    @classmethod
    def tearDownClass(cls):
        run_psql(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE);")
        run_psql(f"DROP ROLE IF EXISTS {ROLE};")

    def rows(self):
        return run_psql("SELECT * FROM closures ORDER BY 1, 2; "
                        "SELECT * FROM data_outages ORDER BY 1, 2;", url=self.owner)

    def test_applying_restores_added_changed_and_deleted_rows(self):
        before = self.rows()
        self.assertGreater(len(before.splitlines()), 20)
        run_psql("""
            INSERT INTO closures VALUES ('X', '2026-01-01', '2026-01-02', 'stray', NULL);
            UPDATE closures SET reason = 'wrong' WHERE starts_at = '2026-12-25 00:00+08';
            DELETE FROM closures WHERE starts_at = '2027-01-01 00:00+08';
            DELETE FROM data_outages;""", url=self.role)
        self.assertNotEqual(self.rows(), before)
        run_psql(CLOSURES, url=self.role)
        self.assertEqual(self.rows(), before)

    def test_the_role_can_do_nothing_else(self):
        for statement in ("SELECT 1 FROM occupancy",
                          "INSERT INTO occupancy (fetched_at, venue, current_count) VALUES (now(), 'X', 1)",
                          "UPDATE occupancy SET current_count = 0",
                          "DELETE FROM occupancy",
                          "TRUNCATE closures",
                          "DROP TABLE closures",
                          "ALTER TABLE closures DISABLE ROW LEVEL SECURITY",
                          "CREATE TABLE public.mine (a int)",
                          "SELECT api_private.refresh_gym_heatmap_cache()"):
            with self.subTest(statement), self.assertRaises(subprocess.CalledProcessError) as caught:
                run_psql(statement + ";", url=self.role)
            self.assertRegex(caught.exception.stderr, "permission denied|must be owner")


if __name__ == "__main__":
    unittest.main()
