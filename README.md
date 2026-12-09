# School AI Assistant

A Django web application for building AI-assisted tools for schools.

> **Status: early scaffold.** The project currently contains only the Django
> skeleton (settings, URLs, admin) and serves the default welcome page.
> No application features exist yet.

## Tech stack

| Component | Version |
| --- | --- |
| Python | 3.15.2 |
| Django | 6.1.4 |
| Database | SQLite (development) |

## Requirements

- Python 3.15 or newer
- Git

## Getting started

```bash
git clone https://github.com/MyatThuta158/School-AI-Assistant.git
cd School-AI-Assistant
```

### 1. Create and activate a virtual environment

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

> If PowerShell blocks the activation script, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` for that shell,
> or call `.venv\Scripts\python.exe` directly instead of activating.

### 2. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install "Django==6.1.4"
```

### 3. Create the database

```bash
python manage.py migrate
```

This creates `db.sqlite3` in the project root. The file is git-ignored.

### 4. Run the development server

```bash
python manage.py runserver
```

| URL | What it is |
| --- | --- |
| <http://127.0.0.1:8000/> | Default Django welcome page |
| <http://127.0.0.1:8000/admin/> | Admin (needs a superuser, below) |

Create an admin account:

```bash
python manage.py createsuperuser
```

## Project structure

```text
.
├── manage.py            # Django command-line entry point
├── config/              # Project package
│   ├── settings.py      # Settings (single module for now)
│   ├── urls.py          # Root URL configuration
│   ├── wsgi.py          # WSGI entry point
│   └── asgi.py          # ASGI entry point
├── docs/                # Documentation
└── .venv/               # Virtual environment (git-ignored)
```

Django apps will live next to `config/` at the repository root.

## Common commands

| Task | Command |
| --- | --- |
| Run the server | `python manage.py runserver` |
| Apply migrations | `python manage.py migrate` |
| Make migrations | `python manage.py makemigrations` |
| Validate configuration | `python manage.py check` |
| Open a Django shell | `python manage.py shell` |
| Create an admin user | `python manage.py createsuperuser` |

## Configuration

Settings live in `config/settings.py`.

- `DEBUG = True` and the placeholder `SECRET_KEY` are development-only and
  must not be used in production.
- `ALLOWED_HOSTS` is empty, which is correct for local development.
- The database is SQLite at `BASE_DIR / 'db.sqlite3'`.
- Time zone is `UTC`; timestamps are stored timezone-aware (`USE_TZ = True`).

## Roadmap

- [x] Django project skeleton (`config/` package, SQLite, admin)
- [ ] `accounts` app with a custom user model
- [ ] First page rendering end to end (URL → view → template)
- [ ] Linting (`ruff`) and test (`pytest`) baseline
- [ ] AI assistance features

## License

Not yet decided.
