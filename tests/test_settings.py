"""Settings are checked at startup: required ones stop it, others are warnings."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.core import settings

ROOT = Path(__file__).parent.parent
GOOD = {
    "DATABASE_URL": "postgresql://u:s3cret@db:5432/hiverunr",
    "REDIS_URL": "redis://:s3cret@redis:6379/0",
    "API_KEY": "s3cret-key",
}


@pytest.fixture
def env(monkeypatch):
    def use(**values):
        for name in list(os.environ):
            if name not in ("PATH", "HOME", "PYTHONPATH", "PYTEST_CURRENT_TEST"):
                monkeypatch.delenv(name)
        for name, value in {**GOOD, **values}.items():
            monkeypatch.setenv(name, value)
    return use


def _example_env():
    lines = (ROOT / ".env.example").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if re.match(r"[A-Z_]+=", line))


def test_example_file_only_needs_an_api_key(env):
    env(**_example_env())
    errors = settings.find_errors(api=True)
    assert len(errors) == 1 and errors[0].startswith("API_KEY")
    assert settings.find_errors() == []      # worker and scheduler
    assert settings.find_warnings() == []


@pytest.mark.parametrize("name,value", [
    ("DATABASE_URL", ""), ("DATABASE_URL", "s3cret"), ("DATABASE_URL", "postgres://u:s3cret@db/x"),
    ("DATABASE_URL", "postgresql://u:s3cret@db:port/x"),
    ("REDIS_URL", ""), ("REDIS_URL", "redis:6379"), ("REDIS_URL", "http://:s3cret@redis"),
    ("API_KEY", ""), ("API_KEY", "dev_api_key"),
])
def test_unusable_required_setting_is_an_error(env, name, value):
    env(**{name: value})
    errors = settings.find_errors(api=True)
    assert len(errors) == 1 and errors[0].startswith(name)
    assert "s3cret" not in errors[0]


@pytest.mark.parametrize("name,value", [
    ("DB_POOL_MAX", "ten"), ("DB_POOL_MAX", "0"), ("WEBHOOK_RATE_LIMIT", "-1"), ("SMTP_TIMEOUT", "1.5"),
    ("SCHEDULER_LOCK_REFRESH_S", "40"), ("ENABLE_RUN_SCRIPT", "yes"), ("AGENTMAIL_API_KEY", "s3cret"),
    ("GITHUB_CLIENT_SECRET", "s3cret"), ("OWNER_EMAIL", "danny"), ("APP_URL", "example.com"),
    ("APP_TIMEZONE", "Europe/Nowhere"), ("APP_TIMEZONE", "../etc"), ("SECRETS_PROVIDER", "gcp"),
])
def test_other_mistakes_are_warnings(env, name, value):
    env(**{name: value})
    assert settings.find_errors(api=True) == []
    warnings = settings.find_warnings()
    assert len(warnings) == 1 and name in warnings[0]
    assert "s3cret" not in warnings[0]


def test_unusable_numbers_fall_back_to_the_default(env):
    env(DB_POOL_MIN="", DB_POOL_MAX="ten", WEBHOOK_RATE_LIMIT="0", SMTP_PORT=" 25 ")
    assert [settings.env_int(n) for n in ("DB_POOL_MIN", "DB_POOL_MAX", "WEBHOOK_RATE_LIMIT", "SMTP_PORT")] \
        == [2, 10, 0, 25]


def test_api_stops_with_the_full_list(env):
    env(DATABASE_URL="", REDIS_URL="nonsense", API_KEY="")
    done = subprocess.run([sys.executable, "-c", "import app.main"], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1
    assert "Traceback" not in done.stderr
    for name in GOOD:
        assert f"- {name} " in done.stderr
