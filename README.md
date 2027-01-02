# dj-lite 💡

>Use SQLite in production with Django

## Overview

Simplify deploying and maintaining production Django websites by using SQLite in production. `dj-lite` helps enable the best performance for SQLite for small to medium-sized projects.

`dj-lite` requires Django 5.1+ because it utilizes the `init_command` and `transaction_mode` [configuration options](https://docs.djangoproject.com/en/5.2/releases/5.1/#database-backends).

I wrote a [definitive guide to using Django SQLite in production](https://alldjango.com/articles/definitive-guide-to-using-django-sqlite-in-production) which has more details about the actual server setup and operations. It covers [Litestream](https://litestream.io/), deployments, Docker settings, and more.

Also read through the [official Django SQLite notes](https://docs.djangoproject.com/en/stable/ref/databases/#sqlite-notes) for additional low-level information.

## Installation

1. Install `dj-lite` with `pip`, `uv`, `poetry`, etc.

```bash
pip install dj-lite

OR

uv add dj-lite
```

2. In `settings.py` add the following.

```python
# settings.py

from dj_lite import sqlite_config

DATABASES = {
  "default": sqlite_config(BASE_DIR),
}
```

3. That's it! You're all set to go with the default configuration. Before you deploy, read [Running in production](#running-in-production).

## Default configuration

```python
{
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": base_dir / Path("db.sqlite3"),
    "OPTIONS": {
        "transaction_mode": "IMMEDIATE",
        "timeout": 5,
        "init_command": """PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA temp_store=MEMORY;
PRAGMA mmap_size=134217728;
PRAGMA journal_size_limit=27103364;
PRAGMA cache_size=2000;""",
    },
}
```

## Args and Kwargs

The `sqlite_config` method takes in many arguments to tweak the database settings.

### base_dir: `Path`

The directory where the database file will be stored. Required.

### file_name: `str`

Name of the SQLite database file. Defaults to `"db.sqlite3"`.

### engine: `str`

Django database backend to use. Defaults to `"django.db.backends.sqlite3"`.

### transaction_mode: `TransactionMode` | `None`

The transaction locking behavior. Defaults to `TransactionMode.IMMEDIATE`. `None` uses SQLite's own default, which is `DEFERRED`.

### timeout: `float`

Time in seconds to wait for a database lock before raising an error. Defaults to `5`.

### init_command: `str` | None

Custom SQL command to execute when the database connection is created. If `None`, will be generated from other parameters. An empty string sets no pragmas.

### journal_mode: `JournalMode`

The journal mode for the database. Defaults to `JournalMode.WAL`.

### synchronous: `Synchronous`

How aggressively SQLite syncs data to disk. Defaults to `Synchronous.NORMAL`.

### temp_store: `TempStore`

How to store temporary objects. Defaults to `TempStore.MEMORY`.

### mmap_size: `int`

Maximum number of bytes to use for memory-mapped I/O. Defaults to `134217728`.

### journal_size_limit: `int`

Maximum size of the journal in bytes. Defaults to `27103364`.

### cache_size: `int`

Maximum number of database disk pages to hold in memory. Defaults to `2000`.

### pragmas: `dict` | `None`

Additional PRAGMA statements to include in the init command. These will override any conflicting settings from other parameters.

A warning is logged for an invalid `journal_mode`, `synchronous` or `temp_store`. SQLite ignores a `pragma` name that it does not know, so check the spelling of any others.

### conn_max_age: `int` | `None`

Seconds to keep a database connection open, which sets Django's [`CONN_MAX_AGE`](https://docs.djangoproject.com/en/stable/ref/settings/#conn-max-age). `None` never closes it. Defaults to `0`, which closes it after each request. See [Keep connections open](#keep-connections-open) for why to change it.

## Database backend

`dj-lite` also includes a database backend with the same defaults as `sqlite_config`.

```python
# settings.py

DATABASES = {
  "default": {
    "ENGINE": "dj_lite.backend",
    "NAME": BASE_DIR / "db.sqlite3",
  },
}
```

Use the backend when settings cannot call Python, e.g. they are in a TOML file, or to only write plain settings. Otherwise, use `sqlite_config`. It keeps Django's own SQLite backend as the `ENGINE`, which some third-party packages look for.

### OPTIONS

`OPTIONS` can include any of the [`sqlite_config` keyword arguments](#args-and-kwargs) except for `file_name`, `engine` and `conn_max_age`. They work the same way and only need to be set to change a default.

```python
# settings.py

DATABASES = {
  "default": {
    "ENGINE": "dj_lite.backend",
    "NAME": BASE_DIR / "db.sqlite3",
    "OPTIONS": {
      "cache_size": 4000,
      "pragmas": {"wal_autocheckpoint": 500},
    },
  },
}
```

- `pragmas` override the other options.
- `init_command` replaces all of the default `pragmas`, so options like `cache_size` are ignored when it is set. Anything in `pragmas` is still added to the end.
- Any other option is passed to [`sqlite3.connect`](https://docs.python.org/3/library/sqlite3.html#sqlite3.connect), like Django does.

### Switching to WAL

The first connection to a new database switches it to WAL. SQLite does not wait for `timeout` when multiple processes do that at the same time, so some of them can fail right away with `database is locked`. The backend retries until `timeout`. `sqlite_config` cannot do that with Django's own backend.

### TOML

The backend works with [`dj-toml-settings`](https://github.com/adamghill/dj-toml-settings).

```toml
# pyproject.toml

[tool.django.DATABASES.default]
ENGINE = "dj_lite.backend"
NAME = { "$path" = "db.sqlite3" }

[tool.django.DATABASES.default.OPTIONS]
cache_size = 4000
```

## Running in production

### Keep connections open

Django closes the database connection at the end of each request by default, and the next request has to run all of the `pragmas` again. Set `conn_max_age` to use [persistent connections](https://docs.djangoproject.com/en/stable/ref/databases/#persistent-connections).

```python
# settings.py

DATABASES = {
  "default": sqlite_config(BASE_DIR, conn_max_age=None),  # never close the connection
}
```

With the [database backend](#database-backend), set `CONN_MAX_AGE` next to `ENGINE`, not in `OPTIONS`.

```python
# settings.py

DATABASES = {
  "default": {
    "ENGINE": "dj_lite.backend",
    "NAME": BASE_DIR / "db.sqlite3",
    "CONN_MAX_AGE": None,  # never close the connection
  },
}
```

This makes a large difference. In a benchmark of small queries on Linux, 90% reads and 10% writes:

| Reads per second | New connection per request | Persistent connection |
| --- | --- | --- |
| Django's defaults, 1 process | 2,091 | 2,850 |
| `dj-lite`, 1 process | 1,411 | 5,643 |
| Django's defaults, 8 processes | 1,863 | 1,506 |
| `dj-lite`, 8 processes | 9,107 | 18,285 |

- Django recommends to [not use persistent connections with ASGI](https://docs.djangoproject.com/en/stable/ref/databases/#caveats).
- Restart the server after replacing the database file, e.g. when restoring a backup. Open connections keep using the old file.

### Avoid `ATOMIC_REQUESTS`

With `transaction_mode="IMMEDIATE"`, every transaction takes the write lock when it starts, even if it only reads. `ATOMIC_REQUESTS = True` puts each request in a transaction, so requests wait for each other. In a benchmark with 8 processes and read-only requests that took about 8ms, `IMMEDIATE` handled 111 requests per second and the slowest 1% took at least 2 seconds. `DEFERRED` handled 1,008.

Leave `ATOMIC_REQUESTS` off and use `transaction.atomic()` around the code that writes. If it has to be on, add [`@transaction.non_atomic_requests`](https://docs.djangoproject.com/en/stable/topics/db/transactions/#django.db.transaction.non_atomic_requests) to the views that only read.

Changing to `DEFERRED` is not a good fix for a site that also writes. A transaction that reads and then writes can fail with `database is locked` without waiting for `timeout`.

### Run `migrate` before starting the server

The first connection to a new database switches it to WAL. SQLite does not wait for `timeout` when multiple processes do that at the same time, so some of them can fail right away with `database is locked`. WAL is stored in the database file, so this can only happen until the first switch. Running `migrate` before the server starts avoids it.

### Durability

With `journal_mode=WAL` and `synchronous=NORMAL`, a power cut or an operating system crash can lose the most recent transactions, even though they were committed. It [should not corrupt the database](https://sqlite.org/pragma.html#pragma_synchronous), and nothing is lost when only the Django process crashes.

Use `FULL` if losing the last few transactions is not acceptable, e.g. for payments. Writes are slower because SQLite syncs to disk after each transaction.

```python
# settings.py

from dj_lite import Synchronous, sqlite_config

DATABASES = {
  "default": sqlite_config(BASE_DIR, synchronous=Synchronous.FULL),
}
```

## Running tests in parallel

`manage.py test --parallel` can fail with `no such table` when the test database is a file, e.g. `"TEST": {"NAME": BASE_DIR / "test.sqlite3"}`. Django copies the database file for each process, but with `journal_mode=WAL` the newest changes can still be in the separate `-wal` file, which is not copied. This happens with both `sqlite_config` and the database backend.

Use an in-memory test database, which is Django's default, to run tests in parallel.

## What is even happening here?

The Django defaults for SQLite are fine for local dev or running tests, but they are not great for production use -- specifically when there are concurrent reads/writes to the database. `dj-lite` tunes SQLite for production use. The defaults favor speed over keeping the last few transactions after a power cut, see [Durability](#durability).

### Pragmas

When SQLite opens a database connection, settings (called [`pragmas`](https://sqlite.org/pragma.html)) can be passed in to tune the performance. `dj-lite` comes with highly tuned defaults for these `pragmas`.

```
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA temp_store=MEMORY;
PRAGMA mmap_size=134217728;
PRAGMA journal_size_limit=27103364;
PRAGMA cache_size=2000;
```

#### What about the foreign_keys pragma?

You might notice that the SQLite `foreign_keys` `pragma` is not included above. That is because it is the one `pragma` that is [always passed in when Django creates a connection to SQLite](https://github.com/django/django/blob/7a80e29feaa675a27bf525164502ebc8ecbdce1a/django/db/backends/sqlite3/base.py#L209).

### Transaction Mode

According to the [Django documentation](https://docs.djangoproject.com/en/stable/ref/databases/#transactions-behavior), SQLite supports three transaction modes: `DEFERRED`, `IMMEDIATE`, and `EXCLUSIVE` -- the default is `DEFERRED`. However, "[to] make sure your transactions wait until timeout before raising “Database is Locked”, change the transaction mode to `IMMEDIATE`."

In my experience, using `IMMEDIATE` has been ok as long as transactions are short. Be careful with [`ATOMIC_REQUESTS`](#avoid-atomic_requests), which makes every request a transaction.

## Inspiration

- [Litestack](https://github.com/oldmoe/litestack)
- [Django, SQLite, and the Database is Locked Error](https://blog.pecar.me/django-sqlite-dblock)
- [Gotchas with SQLite in Production](https://blog.pecar.me/sqlite-prod)
- [Django SQLite Production Config](https://blog.pecar.me/sqlite-django-config)
- [DjangoCon Europe 2024 | Django, SQLite, and Production](https://www.youtube.com/watch?v=GTDYwEXv-sE)
- [DjangoCon Europe 2023 | Use SQLite in production](https://www.youtube.com/watch?v=yTicYJDT1zE)

## Developing

### Run the tests

1. `uv pip install -e .`
2. `uv run pytest`
