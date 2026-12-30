"""Requests wait for a database connection instead of failing when all are in use."""
import threading
import time
from unittest.mock import MagicMock

import psycopg2.pool
import pytest

from app.core import db
from app.core.db import get_conn  # taken now: conftest replaces db.get_conn while tests run


@pytest.fixture
def small_pool(monkeypatch):
    """Two connections; like psycopg2, the pool raises when asked for a third."""
    free = [MagicMock(), MagicMock()]

    def getconn():
        if not free:
            raise psycopg2.pool.PoolError("connection pool exhausted")
        return free.pop()

    pool = MagicMock(getconn=getconn, putconn=lambda conn, close=False: free.append(conn))
    monkeypatch.setattr(db, "_pool", pool)
    monkeypatch.setattr(db, "_pool_slots", threading.BoundedSemaphore(2))
    return free


def test_more_callers_than_connections_all_succeed(small_pool):
    done, errors = [], []

    def work():
        try:
            with get_conn():
                time.sleep(0.02)
            done.append(1)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=work) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and len(done) == 12 and len(small_pool) == 2


def test_waiting_ends_with_a_clear_error(small_pool, monkeypatch):
    monkeypatch.setattr(db, "_POOL_WAIT_SECONDS", 0.05)
    with get_conn(), get_conn():
        with pytest.raises(psycopg2.pool.PoolError, match="DB_POOL_MAX"):
            with get_conn():
                pass


def test_a_failed_query_frees_its_place(small_pool):
    for _ in range(5):
        with pytest.raises(psycopg2.OperationalError):
            with get_conn():
                raise psycopg2.OperationalError("connection lost")
    with get_conn(), get_conn():
        pass
