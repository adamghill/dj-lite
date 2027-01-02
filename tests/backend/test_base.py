import logging
import sqlite3
import subprocess
import sys
import time
from copy import deepcopy
from threading import Thread, Timer

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError
from django.db.backends.sqlite3.client import DatabaseClient
from django.db.utils import ConnectionHandler
from typeguard import suppress_type_checks

from dj_lite import JournalMode, TransactionMode, sqlite_config
from dj_lite.backend.base import get_options

DEFAULT_PRAGMAS = {
    "journal_mode": "wal",
    "synchronous": 1,  # NORMAL
    "temp_store": 2,  # MEMORY
    "mmap_size": 134217728,
    "journal_size_limit": 27103364,
    "cache_size": 2000,
    "foreign_keys": 1,
}


def get_pragmas(connection, names=DEFAULT_PRAGMAS):
    with connection.cursor() as cursor:
        return {name: cursor.execute(f"PRAGMA {name}").fetchone()[0] for name in names}


@pytest.fixture
def connect(tmp_path):
    """Get a connection for `OPTIONS`."""

    connections = []

    def _connect(options=None, **settings):
        database = {"ENGINE": "dj_lite.backend", "NAME": tmp_path / "db.sqlite3", **settings}

        if options is not None:
            database["OPTIONS"] = options

        connection = ConnectionHandler({"default": database})["default"]
        connections.append(connection)

        return connection

    yield _connect

    for connection in connections:
        connection.close()


def test_get_options_default(tmp_path):
    assert get_options({}) == sqlite_config(tmp_path)["OPTIONS"]


def test_default(connect):
    connection = connect()

    assert get_pragmas(connection) == DEFAULT_PRAGMAS
    assert connection.transaction_mode == "IMMEDIATE"
    assert connection.get_connection_params()["timeout"] == 5
    assert connection.vendor == "sqlite"
    assert connection.client_class is DatabaseClient


def test_transaction_is_immediate(connect):
    connection = connect()
    connection.ensure_connection()
    statements = []
    connection.connection.set_trace_callback(statements.append)

    # `atomic` looks up the connection by alias, so use the methods it calls
    connection.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)
    connection.rollback()

    assert statements[0] == "BEGIN IMMEDIATE"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"journal_mode": "DELETE"}, {"journal_mode": "delete"}),
        ({"journal_mode": JournalMode.TRUNCATE}, {"journal_mode": "truncate"}),
        ({"synchronous": "FULL"}, {"synchronous": 2}),
        ({"temp_store": "FILE"}, {"temp_store": 1}),
        ({"mmap_size": 1048576}, {"mmap_size": 1048576}),
        ({"journal_size_limit": 1000}, {"journal_size_limit": 1000}),
        ({"cache_size": 4000}, {"cache_size": 4000}),
        ({"pragmas": {"busy_timeout": 1234}}, {"busy_timeout": 1234}),
        # `pragmas` wins over the other options
        ({"cache_size": 4000, "pragmas": {"cache_size": 3000}}, {"cache_size": 3000}),
    ],
)
def test_option_only_changes_its_pragma(connect, options, expected):
    connection = connect(options)

    assert get_pragmas(connection, {**DEFAULT_PRAGMAS, **expected}) == {**DEFAULT_PRAGMAS, **expected}


def test_init_command_replaces_pragmas(connect):
    connection = connect({"init_command": "PRAGMA cache_size=3000;", "cache_size": 4000, "synchronous": "OFF"})

    pragmas = get_pragmas(connection)

    assert pragmas["cache_size"] == 3000
    assert pragmas["journal_mode"] == "delete"
    assert pragmas["synchronous"] == 2


def test_init_command_with_pragmas(connect):
    connection = connect({"init_command": "PRAGMA cache_size=3000;", "pragmas": {"synchronous": "OFF"}})

    pragmas = get_pragmas(connection)

    assert pragmas["cache_size"] == 3000
    assert pragmas["synchronous"] == 0


def test_init_command_without_semicolon_with_pragmas(connect):
    connection = connect({"init_command": "PRAGMA cache_size=3000", "pragmas": {"synchronous": "OFF"}})

    pragmas = get_pragmas(connection)

    assert pragmas["cache_size"] == 3000
    assert pragmas["synchronous"] == 0


def test_init_command_empty(connect):
    connection = connect({"init_command": ""})

    assert get_pragmas(connection, ["journal_mode", "synchronous"]) == {"journal_mode": "delete", "synchronous": 2}


def test_pragma_name_is_case_insensitive(connect):
    connection = connect({"pragmas": {"SYNCHRONOUS": "FULL"}})

    assert get_pragmas(connection) == {**DEFAULT_PRAGMAS, "synchronous": 2}


def test_timeout_float(connect):
    assert get_pragmas(connect({"timeout": 0.5}), ["busy_timeout"]) == {"busy_timeout": 500}


def test_transaction_mode_none(connect):
    connection = connect({"transaction_mode": None})
    connection.ensure_connection()

    assert connection.transaction_mode is None


@pytest.mark.parametrize("transaction_mode", ["DEFERRED", "exclusive", TransactionMode.EXCLUSIVE])
def test_transaction_mode(connect, transaction_mode):
    connection = connect({"transaction_mode": transaction_mode})
    connection.ensure_connection()

    assert connection.transaction_mode == transaction_mode.upper()


def test_invalid_transaction_mode(connect):
    with pytest.raises(ImproperlyConfigured, match="fake-mode"):
        connect({"transaction_mode": "fake-mode"}).ensure_connection()


def test_invalid_journal_mode_logs_warning(connect, caplog):
    with caplog.at_level(logging.WARNING, logger="dj_lite"):
        connect({"journal_mode": "fakemode"}).ensure_connection()

    assert "Invalid attribute: 'JournalMode.fakemode'" in caplog.records[0].message


def test_incorrect_type(connect):
    with suppress_type_checks(), pytest.raises(TypeError, match="`cache_size` must be an int"):
        connect({"cache_size": "ohno"}).ensure_connection()


def test_connect_options(connect):
    connection = connect({"cached_statements": 10, "timeout": 7, "cache_size": 4000})

    params = connection.get_connection_params()

    assert params["cached_statements"] == 10
    assert params["timeout"] == 7
    assert "cache_size" not in params
    assert get_pragmas(connection)["cache_size"] == 4000


def test_unknown_option(connect):
    with pytest.raises(TypeError, match="fake_option"):
        connect({"fake_option": 1}).ensure_connection()


def test_sqlite_config_engine(tmp_path):
    config = sqlite_config(tmp_path, engine="dj_lite.backend", cache_size=4000)
    connection = ConnectionHandler({"default": config})["default"]

    assert get_pragmas(connection) == {**DEFAULT_PRAGMAS, "cache_size": 4000}

    connection.close()


@pytest.mark.parametrize("engine", ["django.db.backends.sqlite3", "dj_lite.backend"])
@pytest.mark.parametrize(("conn_max_age", "is_open"), [(0, False), (60, True), (None, True)])
def test_conn_max_age(tmp_path, engine, conn_max_age, is_open):
    config = sqlite_config(tmp_path, engine=engine, conn_max_age=conn_max_age)
    connection = ConnectionHandler({"default": config})["default"]
    connection.ensure_connection()

    # Django calls this at the end of each request
    connection.close_if_unusable_or_obsolete()

    assert (connection.connection is not None) is is_open

    connection.close()


def test_settings_are_not_changed(tmp_path):
    databases = {
        "default": {
            "ENGINE": "dj_lite.backend",
            "NAME": tmp_path / "db.sqlite3",
            "OPTIONS": {"cache_size": 4000, "pragmas": {"busy_timeout": 1234}},
        }
    }
    options = databases["default"]["OPTIONS"]
    expected = deepcopy(options)
    connections = ConnectionHandler(databases)
    connection = connections["default"]
    copied = connection.copy()

    for _ in range(2):
        for c in (connection, copied):
            assert get_pragmas(c)["cache_size"] == 4000
            c.close()

    assert databases["default"]["OPTIONS"] is options
    assert options == expected


def test_settings_dict_is_shared(tmp_path):
    """Django's parallel test runner changes `settings_dict` in place and expects new threads to see it."""

    connections = ConnectionHandler({"default": {"ENGINE": "dj_lite.backend", "NAME": tmp_path / "db.sqlite3"}})
    connections["default"].ensure_connection()
    connections["default"].close()

    assert connections["default"].settings_dict is connections.settings["default"]


def test_multiple_aliases(tmp_path):
    connections = ConnectionHandler(
        {
            "default": {"ENGINE": "dj_lite.backend", "NAME": tmp_path / "db.sqlite3"},
            "other": {
                "ENGINE": "dj_lite.backend",
                "NAME": tmp_path / "other.sqlite3",
                "OPTIONS": {"cache_size": 4000, "transaction_mode": "DEFERRED"},
            },
        }
    )

    assert get_pragmas(connections["default"]) == DEFAULT_PRAGMAS
    assert get_pragmas(connections["other"]) == {**DEFAULT_PRAGMAS, "cache_size": 4000}
    assert connections["default"].transaction_mode == "IMMEDIATE"
    assert connections["other"].transaction_mode == "DEFERRED"

    connections.close_all()


def test_threads(tmp_path):
    options = {"cache_size": 4000, "pragmas": {"busy_timeout": 5000}}
    expected = deepcopy(options)
    connections = ConnectionHandler(
        {"default": {"ENGINE": "dj_lite.backend", "NAME": tmp_path / "db.sqlite3", "OPTIONS": options}}
    )

    with connections["default"].cursor() as cursor:
        cursor.execute("CREATE TABLE test (id INTEGER PRIMARY KEY)")

    results = []

    def insert():
        for _ in range(10):
            with connections["default"].cursor() as cursor:
                cursor.execute("INSERT INTO test DEFAULT VALUES")

            results.append(get_pragmas(connections["default"]))
            connections["default"].close()

    threads = [Thread(target=insert) for _ in range(8)]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    with connections["default"].cursor() as cursor:
        assert cursor.execute("SELECT COUNT(*) FROM test").fetchone()[0] == 80

    assert results == [{**DEFAULT_PRAGMAS, "cache_size": 4000}] * 80
    assert options == expected

    connections.close_all()


@pytest.fixture
def writer(tmp_path):
    """A connection that is writing to a database that does not use WAL yet.

    SQLite does not wait for `timeout` when another connection switches the database to WAL.
    """

    connection = sqlite3.connect(tmp_path / "db.sqlite3", isolation_level=None, check_same_thread=False)
    connection.execute("CREATE TABLE test (id INTEGER PRIMARY KEY)")
    connection.execute("BEGIN IMMEDIATE")

    yield connection

    connection.close()


def test_wal_switch_waits_for_writer(connect, writer):
    timer = Timer(0.3, writer.execute, ["COMMIT"])
    timer.start()

    assert get_pragmas(connect()) == DEFAULT_PRAGMAS

    timer.join()


def test_wal_switch_stops_at_timeout(connect, writer):
    connection = connect({"timeout": 1})
    start = time.monotonic()

    with pytest.raises(OperationalError, match="database is locked"):
        connection.ensure_connection()

    assert 1 <= time.monotonic() - start < 3
    assert connection.connection is None


def test_init_command_error_is_not_retried(connect):
    connection = connect({"init_command": "SELECT * FROM missing;"})
    start = time.monotonic()

    with pytest.raises(OperationalError, match="no such table"):
        connection.ensure_connection()

    assert time.monotonic() - start < 1


def test_connection_is_closed_after_init_command_error(connect):
    opened = []

    class Connection(sqlite3.Connection):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

    with pytest.raises(OperationalError, match="no such table"):
        connect({"init_command": "SELECT * FROM missing;", "factory": Connection}).ensure_connection()

    assert len(opened) == 1

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")


def test_in_memory(connect):
    connection = connect(NAME=":memory:")

    # SQLite does not use WAL for an in-memory database
    assert get_pragmas(connection, ["journal_mode", "cache_size"]) == {"journal_mode": "memory", "cache_size": 2000}


def test_import_does_not_need_settings():
    code = "import sys, dj_lite; dj_lite.sqlite_config; assert 'django' not in sys.modules"

    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603
