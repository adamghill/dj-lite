# Changelog

## Unreleased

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
