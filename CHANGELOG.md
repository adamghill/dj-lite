# Changelog

## Unreleased

- Add the `conn_max_age` argument to `sqlite_config` to keep database connections open.
- Retry the switch to WAL in `dj_lite.backend` when multiple processes open a new database at the same time. Some of them failed with `database is locked` without waiting for `timeout`.
- Fix the error when `init_command` does not end with a semicolon and `pragmas` is also set.
- Accept a float for `timeout` and `None` for `transaction_mode`, like Django does.
- Match the names in `pragmas` regardless of case, so `SYNCHRONOUS` overrides the default.
- Log a warning for an invalid `journal_mode`, `synchronous` or `temp_store` in `pragmas`.
- An empty `init_command` now sets no pragmas. It used to apply all of the defaults.
- Remove the `typeguard` dependency. An incorrect type now raises `TypeError` instead of `typeguard.TypeCheckError`.
- Include `py.typed` in the package, so that type checkers use the type hints.
- Document persistent connections, `ATOMIC_REQUESTS`, running `migrate` first, and durability.

## 1.4.0

- Add `dj_lite.backend` database backend to use the default configuration without calling `sqlite_config`.
- Require Python 3.10 or later. `dj_lite` could not be imported with Python 3.9.
- Fix `sqlite_config` changing the `pragmas` dictionary that is passed in.

## 1.3.0

- Log warning when an invalid enum attribute is used.
- Fix type errors.

## 1.2.0

- Update readme.

## 1.1.0

- Add GitHub Action publish.

## 1.0.0

- Add kwargs for all default pragmas.
- Allow adding additional pragmas if needed.
- Substantial updates to the readme.
- Add `temp_store=MEMORY` pragma by default.

## 0.1.0

- Basic functionality.
