"""On a fresh install the API and the scheduler start together, and both create the tables."""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
import pytest

URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
def test_migrations_started_together():
    admin = psycopg2.connect(URL)
    admin.autocommit = True
    admin.cursor().execute("DROP DATABASE IF EXISTS started_together")
    admin.cursor().execute("CREATE DATABASE started_together")
    url = urlsplit(URL)._replace(path="/started_together").geturl()
    try:
        runs = [subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"], stderr=subprocess.PIPE, text=True,
                                 cwd=Path(__file__).parent.parent, env={**os.environ, "DATABASE_URL": url}) for _ in range(4)]
        errors = [run.communicate(timeout=60)[1] for run in runs]
        assert [run.returncode for run in runs] == [0] * 4, errors
    finally:
        admin.cursor().execute("DROP DATABASE started_together WITH (FORCE)")
        admin.close()
