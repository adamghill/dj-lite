import logging
from pathlib import Path
from typing import Any

from dj_lite.enums import JournalMode, Synchronous, TempStore, TransactionMode

logger = logging.getLogger(__name__)

# Pragmas with a fixed set of values, and the numbers that SQLite also accepts for them
ENUM_PRAGMAS = {
    "journal_mode": (JournalMode, ()),
    "synchronous": (Synchronous, ("0", "1", "2", "3")),
    "temp_store": (TempStore, ("0", "1", "2")),
}


def warn_on_invalid_enum(enum_cls, text: str) -> None:
    """Log a warning if an attribute is used for an enum and it is not valid."""

    try:
        enum_cls(text.upper()) if isinstance(text, str) else text
    except ValueError:
        valid_modes = ", ".join(f"'{mode.value}'" for mode in enum_cls)
        logger.warning(f"Invalid attribute: '{enum_cls.__name__}.{text}'. Must be one of: {valid_modes}")


def warn_on_invalid_pragmas(pragmas: dict[str, Any]) -> None:
    """Log a warning for each pragma value that SQLite would ignore or replace without an error."""

    for name, (enum_cls, numbers) in ENUM_PRAGMAS.items():
        if name in pragmas:
            # SQLite allows quotes around the value
            value = str(pragmas[name]).strip(" '\"")

            if value not in numbers:
                warn_on_invalid_enum(enum_cls, value)


def sqlite_config(
    base_dir: Path,
    *,
    file_name: str = "db.sqlite3",
    engine: str = "django.db.backends.sqlite3",
    transaction_mode: TransactionMode | str | None = TransactionMode.IMMEDIATE,
    timeout: float = 5,
    init_command: str | None = None,
    journal_mode: JournalMode | str = JournalMode.WAL,
    synchronous: Synchronous | str = Synchronous.NORMAL,
    temp_store: TempStore | str = TempStore.MEMORY,
    mmap_size: int = 134217728,
    journal_size_limit: int = 27103364,
    cache_size: int = 2000,
    pragmas: dict[str, Any] | None = None,
    conn_max_age: int | None = 0,
) -> dict[str, Any]:
    """Generate a Django database configuration dictionary for SQLite. It provides sensible defaults
    while allowing customization of key SQLite parameters.

    Args:
        base_dir: Directory where the database file will be stored.
        file_name: Name of the SQLite database file. Defaults to 'db.sqlite3'.
        engine: Django database backend to use. Defaults to 'django.db.backends.sqlite3'.
        transaction_mode: The transaction locking behavior. Defaults to 'IMMEDIATE'.
            `None` uses SQLite's own default, which is 'DEFERRED'.
        timeout: Time in seconds to wait for a database lock before raising an error. Defaults to 5.
        init_command: Custom SQL command to execute when the database connection is created.
            If None, will be generated from other parameters. An empty string sets no pragmas.
        journal_mode: The journal mode for the database. Defaults to 'WAL'.
        synchronous: How aggressively SQLite syncs data to disk. Defaults to 'NORMAL'.
        temp_store: How to store temporary objects. Defaults to 'MEMORY'.
        mmap_size: Maximum number of bytes to use for memory-mapped I/O. Defaults to 134217728.
        journal_size_limit: Maximum size of the journal in bytes. Defaults to 27103364.
        cache_size: Maximum number of database disk pages to hold in memory. Defaults to 2000.
        pragmas: Additional PRAGMA statements to include in the init command.
            These will override any conflicting settings from other parameters.
        conn_max_age: Seconds to keep a database connection open, for Django's `CONN_MAX_AGE` setting.
            `None` never closes it. Defaults to 0, which closes it after each request.

    Returns:
        A dictionary containing the database configuration for Django's DATABASES setting.

    Example:
        ```python
        from pathlib import Path
        from dj_lite import sqlite_config

        DATABASES = {
            'default': sqlite_config(
                base_dir=Path(__file__).parent,
                file_name='myapp.db',
                cache_size=4000
            )
        }
        ```
    """

    if transaction_mode is not None:
        warn_on_invalid_enum(TransactionMode, transaction_mode)

    # SQLite ignores an invalid number, so the mistake would be silent
    for name, value in (
        ("mmap_size", mmap_size),
        ("journal_size_limit", journal_size_limit),
        ("cache_size", cache_size),
    ):
        if not isinstance(value, int):
            raise TypeError(f"`{name}` must be an int, not {type(value).__name__}: {value!r}")

    # Pragma names are case-insensitive, so use one spelling to find the ones that override a default.
    # This also makes a copy so that the passed-in dictionary is not changed.
    pragmas = {name.lower(): value for name, value in (pragmas or {}).items()}

    # Get default pragmas based on kwargs passed in if there isn't an init_command passed-in
    if init_command is None:
        init_command = ""

        default_pragmas = {
            "journal_mode": journal_mode,
            "synchronous": synchronous,
            "temp_store": temp_store,
            "mmap_size": mmap_size,
            "journal_size_limit": journal_size_limit,
            "cache_size": cache_size,
        }

        pragmas.update({k: v for k, v in default_pragmas.items() if k not in pragmas})

    warn_on_invalid_pragmas(pragmas)

    # Update the init_command with any extra pragmas
    if pragmas:
        if init_command.strip() and not init_command.rstrip().endswith(";"):
            init_command = f"{init_command};\n"

        for key, value in pragmas.items():
            init_command = f"""{init_command}PRAGMA {key}={value};
"""

    config: dict[str, Any] = {
        "ENGINE": engine,
        "NAME": base_dir / file_name,
        "OPTIONS": {
            "transaction_mode": None if transaction_mode is None else str(transaction_mode),
            "timeout": timeout,
            "init_command": init_command,
        },
    }

    # 0 is already Django's default, so leave it out to not replace a `CONN_MAX_AGE` that is set elsewhere
    if conn_max_age != 0:
        config["CONN_MAX_AGE"] = conn_max_age

    return config
