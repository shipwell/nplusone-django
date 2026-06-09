# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`nplusone` is a profiling library that detects the n+1 queries problem (and unnecessary eager loads) in Python ORMs. It supports the Django ORM, SQLAlchemy, Flask-SQLAlchemy, and Peewee. It is intended for development environments only, never production.

## Commands

Tests use pytest with Django's test settings already wired into `pytest.ini` (no extra env needed for the default run):

```sh
pytest                                              # full suite (Django + SQLAlchemy + Peewee + Flask-SQLAlchemy)
pytest tests/test_sqlalchemy.py                     # one file
pytest tests/test_sqlalchemy.py::TestLazy::test_query  # one test
pytest -k some_substring                            # filter by name
flake8 .                                            # lint (config in setup.cfg, max line length 90)
tox                                                 # full matrix across Python and Django versions
tox -e py36-django21                                # single env in the matrix
```

`pytest.ini` sets `pythonpath = tests/testapp` and `DJANGO_SETTINGS_MODULE = testapp.settings`. The test Django app under `tests/testapp/` uses an in-memory SQLite database, so no DB setup is required. `coverage` runs automatically (configured via `addopts`).

## Architecture

The library is split into a framework-agnostic **core** and per-ORM **extensions** that wire that core into a specific ORM/framework. Understanding this split is essential before changing anything:

### `nplusone/core/` — framework-agnostic engine

- **`signals.py`** — Defines four `blinker` signals (`load`, `ignore_load`, `lazy_load`, `eager_load`, `touch`) plus helpers `signalify` (wraps any callable to emit a signal after it runs) and `ignore` (context manager that temporarily disconnects receivers). This is the seam between core and extensions: extensions emit signals, core listens.
- **`listeners.py`** — `LazyListener` and `EagerListener` consume the signals. The lazy detector tracks which instances were *loaded eagerly* and fires when one of those instances is then *lazy-loaded* (the n+1 pattern). The eager detector tracks eager loads via `EagerTracker` and prunes them as `touch` signals come in; whatever remains at teardown is reported as an unused eager load. `Rule` provides whitelisting via exact match or `fnmatch` patterns.
- **`profiler.py`** — `Profiler` context manager that instantiates all registered listeners. Used for non-HTTP contexts.
- **`notifiers.py`** — `LogNotifier` (default, logs via `nplusone` logger) and `ErrorNotifier` (raises when `NPLUSONE_RAISE` is set). `init(config)` returns the enabled set based on config dict.

### `nplusone/ext/` — ORM/framework adapters

Each extension does two things: (1) **patches** the ORM's internals to emit core signals when loads happen, and (2) provides a **request/response harness** (middleware or app wrapper) that sets up/tears down listeners per request.

- **`ext/django/patch.py`** — Monkey-patches Django at import time. It overrides `signals.get_worker` to use the current thread id (so per-request listeners are isolated across threads), wraps `QuerySet._fetch_all`, `QuerySet._clone`, and the related descriptors (`ForwardManyToOneDescriptor`, `ReverseOneToOneDescriptor`, plus the dynamically generated `*_manager` factories for many-to-one and many-to-many relations). Has a Django-version branch at the top: imports differ between Django >= 1.9 and earlier. Patching happens via `from . import patch` in `ext/django/__init__.py`, so just having the app in `INSTALLED_APPS` is enough.
- **`ext/django/middleware.py`** — `NPlusOneMiddleware` creates per-request listeners (keyed by request via `WeakKeyDictionary`), reads `NPLUSONE_*` settings, applies the whitelist, and tears down on response. `DjangoRule` extends the core `Rule` to match models by `app_label.ModelName`.
- **`ext/sqlalchemy.py`** — Same pattern, hooking SQLAlchemy's `query`, `loading`, `attributes`, and `strategies` modules.
- **`ext/flask_sqlalchemy.py`** — The `NPlusOne` app wrapper for Flask. Importing it also pulls in `ext/sqlalchemy`.
- **`ext/peewee.py`** — Same idea for Peewee.
- **`ext/wsgi.py`** — `NPlusOneMiddleware` for generic WSGI apps; the user must import the relevant `ext/<orm>` module themselves to install the patches.

### Adding or modifying detection logic

- A new detection rule generally lives in `core/listeners.py` (subclass `Listener`, add to the `listeners` dict at the bottom of the file) and is fed by signals emitted from the extensions. Don't reach into ORM internals from `core/`.
- When updating an extension after an ORM upgrade, the patch points are version-sensitive — check the existing `django.VERSION >= ...` style guards in `ext/django/patch.py` before changing import paths.

## Compatibility constraints

`setup.py` declares Python 2.7+ / 3.3+ compatibility, and the code uses `six` accordingly. `tox.ini` runs the matrix against Django 1.8 through 2.1. New code should not assume Python 3-only syntax or modern Django-only APIs without guarding.
