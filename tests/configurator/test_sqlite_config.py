from copy import deepcopy
from pathlib import Path

import pytest
from typeguard import suppress_type_checks

from dj_lite import (
    SQLITE_INIT_COMMAND,
    JournalMode,
    Synchronous,
    TransactionMode,
    sqlite_config,
)
from dj_lite.enums import TempStore

default = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": Path("db.sqlite3"),
    "OPTIONS": {
        "transaction_mode": "IMMEDIATE",
        "timeout": 5,
        "init_command": SQLITE_INIT_COMMAND,
    },
}


def test_default():
    expected = deepcopy(default)

    actual = sqlite_config(Path("."))

    assert actual == expected


def test_file_name():
    expected = deepcopy(default)
    expected["NAME"] = Path("custom_db.sqlite3")

    actual = sqlite_config(Path("."), file_name="custom_db.sqlite3")

    assert actual == expected


def test_engine():
    expected = deepcopy(default)
    expected["ENGINE"] = "custom.engine.path"

    actual = sqlite_config(Path("."), engine="custom.engine.path")

    assert actual == expected


def test_transaction_mode_deferred():
    expected = deepcopy(default)
    expected["OPTIONS"]["transaction_mode"] = "DEFERRED"

    actual = sqlite_config(Path("."), transaction_mode=TransactionMode.DEFERRED)

    assert actual == expected


def test_transaction_mode_exclusive():
    expected = deepcopy(default)
    expected["OPTIONS"]["transaction_mode"] = "EXCLUSIVE"

    actual = sqlite_config(Path("."), transaction_mode=TransactionMode.EXCLUSIVE)

    assert actual == expected


def test_invalid_transaction_mode(caplog):
    sqlite_config(Path("."), transaction_mode="fake-transaction-mode")

    assert 1 == len(caplog.records)
    assert "Invalid attribute: 'TransactionMode.fake-transaction-mode'" in caplog.records[0].message


def test_timeout():
    expected = deepcopy(default)
    expected["OPTIONS"]["timeout"] = 30

    actual = sqlite_config(Path("."), timeout=30)

    assert actual == expected


@pytest.mark.parametrize("conn_max_age", [60, None])
def test_conn_max_age(conn_max_age):
    assert sqlite_config(Path("."), conn_max_age=conn_max_age) == {**default, "CONN_MAX_AGE": conn_max_age}


def test_conn_max_age_default_does_not_replace_setting():
    assert {"CONN_MAX_AGE": 60, **sqlite_config(Path("."))}["CONN_MAX_AGE"] == 60


def test_init_command():
    init_command = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;"""

    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = init_command

    actual = sqlite_config(Path("."), init_command=init_command)

    assert actual == expected


def test_cache_size():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA cache_size=2000", "PRAGMA cache_size=1"
    )

    actual = sqlite_config(Path("."), cache_size=1)

    assert actual == expected


def test_journal_mode():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA journal_mode=WAL;", "PRAGMA journal_mode=DELETE;"
    )

    actual = sqlite_config(Path("."), journal_mode=JournalMode.DELETE)

    assert actual == expected


def test_invalid_journal_mode(caplog):
    sqlite_config(Path("."), journal_mode="fake-journal-mode")

    assert 1 == len(caplog.records)
    assert "Invalid attribute: 'JournalMode.fake-journal-mode'" in caplog.records[0].message


def test_synchronous():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA synchronous=NORMAL;", "PRAGMA synchronous=FULL;"
    )

    actual = sqlite_config(Path("."), synchronous=Synchronous.FULL)

    assert actual == expected


def test_invalid_synchronous(caplog):
    sqlite_config(Path("."), synchronous="fake-synchronous")

    assert 1 == len(caplog.records)
    assert "Invalid attribute: 'Synchronous.fake-synchronous'" in caplog.records[0].message


def test_temp_store():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA temp_store=MEMORY;", "PRAGMA temp_store=FILE;"
    )

    actual = sqlite_config(Path("."), temp_store=TempStore.FILE)

    assert actual == expected


def test_invalid_temp_store(caplog):
    sqlite_config(Path("."), temp_store="fake-temp-store")

    assert 1 == len(caplog.records)
    assert "Invalid attribute: 'TempStore.fake-temp-store'" in caplog.records[0].message


def test_mmap_size():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA mmap_size=134217728;", "PRAGMA mmap_size=268435456;"
    )

    actual = sqlite_config(Path("."), mmap_size=268435456)

    assert actual == expected


def test_journal_size_limit():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA journal_size_limit=27103364;", "PRAGMA journal_size_limit=10000000;"
    )

    actual = sqlite_config(Path("."), journal_size_limit=10000000)

    assert actual == expected


@pytest.mark.parametrize("name", ["mmap_size", "journal_size_limit", "cache_size"])
def test_incorrect_type(name):
    with suppress_type_checks(), pytest.raises(TypeError) as e:
        sqlite_config(Path("."), **{name: "ohno"})

    assert str(e.value) == f"`{name}` must be an int, not str: 'ohno'"


@pytest.mark.parametrize(
    ("pragmas", "expected"),
    [
        ({"journal_mode": "WALL"}, "JournalMode.WALL"),
        ({"synchronous": "FULLL"}, "Synchronous.FULLL"),
        ({"SYNCHRONOUS": "FULLL"}, "Synchronous.FULLL"),
        ({"synchronous": 4}, "Synchronous.4"),
        ({"temp_store": "MEMROY"}, "TempStore.MEMROY"),
    ],
)
def test_invalid_pragma_logs_warning(caplog, pragmas, expected):
    sqlite_config(Path("."), pragmas=pragmas)

    assert [r.message.split("'")[1] for r in caplog.records] == [expected]


def test_invalid_pragma_with_init_command_logs_warning(caplog):
    sqlite_config(Path("."), init_command="", pragmas={"synchronous": "FULLL"})

    assert len(caplog.records) == 1


@pytest.mark.parametrize(
    "pragmas",
    [
        {"synchronous": 2},
        {"synchronous": "2"},
        {"synchronous": "full"},
        {"synchronous": Synchronous.FULL},
        {"journal_mode": "'wal'"},
        {"temp_store": 0},
    ],
)
def test_valid_pragma_does_not_log_warning(caplog, pragmas):
    sqlite_config(Path("."), pragmas=pragmas)

    assert not caplog.records


def test_extra_kwargs():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = f"""PRAGMA something_extra=123;
{expected["OPTIONS"]["init_command"]}"""

    actual = sqlite_config(Path("."), pragmas={"something_extra": 123})

    assert actual == expected


def test_extra_kwargs_overrides():
    expected = deepcopy(default)
    expected["OPTIONS"]["init_command"] = expected["OPTIONS"]["init_command"].replace(
        "PRAGMA journal_mode=WAL;", "PRAGMA journal_mode=OOPS;"
    )

    actual = sqlite_config(Path("."), pragmas={"journal_mode": "OOPS"})

    assert actual == expected


def test_pragmas_are_not_changed():
    pragmas = {"something_extra": 123}

    sqlite_config(Path("."), cache_size=9000, pragmas=pragmas)
    actual = sqlite_config(Path("."), pragmas=pragmas)

    assert pragmas == {"something_extra": 123}
    assert "PRAGMA cache_size=2000;" in actual["OPTIONS"]["init_command"]
