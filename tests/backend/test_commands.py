"""Run Django's commands in a real project."""

import os
import sqlite3
import subprocess
import sys

import pytest

SETTINGS = """
from pathlib import Path

BASE_DIR = Path(__file__).parent
SECRET_KEY = "test"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "app"]
DATABASES = {
    "default": {"ENGINE": "dj_lite.backend", "NAME": BASE_DIR / "db.sqlite3"},
    "other": {"ENGINE": "dj_lite.backend", "NAME": BASE_DIR / "other.sqlite3", "OPTIONS": {"cache_size": 4000}},
}
"""

FILE_TEST_DATABASE = """
DATABASES["default"]["TEST"] = {"NAME": BASE_DIR / "test.sqlite3"}
"""

TESTS = """
from threading import Thread

from django.contrib.auth.models import User
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase

JOURNAL_MODE = "{journal_mode}"


def get_pragma(connection, name):
    with connection.cursor() as cursor:
        return cursor.execute(f"PRAGMA {{name}}").fetchone()[0]


class PragmaTests(TestCase):
    databases = ["default", "other"]

    def test_pragmas(self):
        User.objects.create(username="test")

        self.assertEqual(get_pragma(connection, "journal_mode"), JOURNAL_MODE)
        self.assertEqual(get_pragma(connection, "cache_size"), 2000)
        self.assertEqual(get_pragma(connections["other"], "cache_size"), 4000)
        self.assertEqual(connection.transaction_mode, "IMMEDIATE")


class ThreadTests(TransactionTestCase):
    def test_thread(self):
        User.objects.create(username="test")
        counts = []

        def count():
            counts.append(User.objects.count())
            connection.close()

        thread = Thread(target=count)
        thread.start()
        thread.join()

        self.assertEqual(counts, [1])

    def test_atomic(self):
        with transaction.atomic():
            User.objects.create(username="test")

        self.assertEqual(User.objects.count(), 1)
"""


@pytest.fixture
def project(tmp_path):
    (tmp_path / "project_settings.py").write_text(SETTINGS)
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "__init__.py").touch()
    (tmp_path / "app" / "tests.py").write_text(TESTS.format(journal_mode="memory"))

    return tmp_path


def manage(project, *args):
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "project_settings", "PYTHONPATH": str(project)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "django", *args], cwd=project, env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stdout + result.stderr

    return result.stdout + result.stderr


def test_check(project):
    assert "no issues" in manage(project, "check", "--database", "default", "--database", "other")


@pytest.mark.parametrize("alias", ["default", "other"])
def test_migrate(project, alias):
    manage(project, "migrate", "--database", alias)

    name = "db.sqlite3" if alias == "default" else "other.sqlite3"
    connection = sqlite3.connect(project / name)

    assert connection.execute("SELECT COUNT(*) FROM auth_permission").fetchone()[0] > 0
    # WAL is stored in the database file
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"

    connection.close()


@pytest.mark.parametrize("args", [[], ["--parallel", "2"]])
def test_in_memory_test_database(project, args):
    assert "Ran 3 tests" in manage(project, "test", *args)


def test_file_test_database(project):
    with (project / "project_settings.py").open("a") as f:
        f.write(FILE_TEST_DATABASE)

    (project / "app" / "tests.py").write_text(TESTS.format(journal_mode="wal"))

    assert "Ran 3 tests" in manage(project, "test")
    assert not list(project.glob("test.sqlite3*"))
