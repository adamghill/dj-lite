from inspect import signature
from pathlib import Path
from typing import Any

from django.db.backends.sqlite3 import base

from dj_lite.configurator import sqlite_config

# `NAME` and `ENGINE` already cover the rest of the arguments
SQLITE_CONFIG_OPTIONS = signature(sqlite_config).parameters.keys() - {"base_dir", "file_name", "engine"}


def get_options(options: dict[str, Any]) -> dict[str, Any]:
    """Convert `OPTIONS`, which can include `sqlite_config` keyword arguments, to what Django's SQLite backend expects.

    Any other options are left as-is because Django passes them to `sqlite3.connect`.
    """

    config_options = {k: v for k, v in options.items() if k in SQLITE_CONFIG_OPTIONS}
    connect_options = {k: v for k, v in options.items() if k not in SQLITE_CONFIG_OPTIONS}

    # `sqlite_config` updates `pragmas` in place, so never pass in the dictionary from the settings
    if config_options.get("pragmas"):
        config_options["pragmas"] = dict(config_options["pragmas"])

    return {**connect_options, **sqlite_config(Path(), **config_options)["OPTIONS"]}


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
