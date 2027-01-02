import time
from inspect import signature
from pathlib import Path
from typing import Any

from django.db.backends.sqlite3 import base

from dj_lite.configurator import sqlite_config

# `NAME`, `ENGINE` and `CONN_MAX_AGE` already cover the rest of the arguments
SQLITE_CONFIG_OPTIONS = signature(sqlite_config).parameters.keys() - {"base_dir", "file_name", "engine", "conn_max_age"}

# Seconds between tries when a command fails because the database is locked
RETRY_DELAY = 0.005


def get_options(options: dict[str, Any]) -> dict[str, Any]:
    """Convert `OPTIONS`, which can include `sqlite_config` keyword arguments, to what Django's SQLite backend expects.

    Any other options are left as-is because Django passes them to `sqlite3.connect`.
    """

    config_options = {k: v for k, v in options.items() if k in SQLITE_CONFIG_OPTIONS}
    connect_options = {k: v for k, v in options.items() if k not in SQLITE_CONFIG_OPTIONS}

    return {**connect_options, **sqlite_config(Path(), **config_options)["OPTIONS"]}


def execute_with_retry(connection, command: str, deadline: float) -> None:
    """Execute `command`, and try again until `deadline` while the database is locked.

    SQLite fails right away, without waiting for `timeout`, when it switches a database to WAL while another connection
    is writing to it or is switching it too. That happens when multiple processes open a new database at the same time.
    """

    while True:
        try:
            connection.execute(command)
            return
        except base.Database.OperationalError as e:
            # `sqlite_errorcode` requires Python 3.11
            if "database is locked" not in str(e) or time.monotonic() >= deadline:
                raise

        time.sleep(RETRY_DELAY)


class DatabaseWrapper(base.DatabaseWrapper):
    """Django's SQLite backend with the defaults from `sqlite_config`."""

    def get_connection_params(self):
        # Only replace `settings_dict` while Django reads it. It has to stay the same object as the one in
        # `django.db.connections` because Django's parallel test runner updates it in place.
        settings_dict = self.settings_dict
        self.settings_dict = {**settings_dict, "OPTIONS": get_options(settings_dict["OPTIONS"])}

        try:
            return super().get_connection_params()
        finally:
            self.settings_dict = settings_dict

    def get_new_connection(self, conn_params):
        # Run the init commands here, instead of in Django, to be able to retry them
        init_commands = self.init_commands
        self.init_commands = []

        try:
            connection = super().get_new_connection(conn_params)
        finally:
            self.init_commands = init_commands

        deadline = time.monotonic() + conn_params["timeout"]

        try:
            for init_command in init_commands:
                if command := init_command.strip():
                    execute_with_retry(connection, command, deadline)
        except BaseException:
            connection.close()
            raise

        return connection
