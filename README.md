# School AI Assistant

A Django REST API for a school course catalog: courses, their FAQs, and class
timetables. It is an **API-first** project — there are no server-rendered pages, only JSON
endpoints (plus the Django admin for data entry).

## Tech stack

| Component | Version |
| --- | --- |
| Python | 3.15.2 |
| Django | 6.1.4 |
| Django REST framework | 3.18.3 |
| django-cors-headers | 4.9.0 |
| Database | SQL Server 2025 Express (LocalDB) |
| DB driver | mssql-django 2.0.0 + ODBC Driver 18 |

## Requirements

- Python 3.12 or newer
- SQL Server (LocalDB is enough for development)
- Microsoft ODBC Driver 18 for SQL Server

## Getting started

```bash
git clone https://github.com/MyatThuta158/School-AI-Assistant.git
cd School-AI-Assistant
```

### 1. Virtual environment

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
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` for that shell, or call
> `.venv\Scripts\python.exe` directly instead of activating.

### 2. Dependencies

```bash
python -m pip install -r requirements.txt
```

### 3. Configuration

```bash
cp .env.example .env      # PowerShell: Copy-Item .env.example .env
```

Then fill in `.env`. Every setting is required unless noted:

| Key | Example | Notes |
| --- | --- | --- |
| `SECRET_KEY` | long random string | Generate with `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"` |
| `DEBUG` | `True` | `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `DB_NAME` | `SchoolAIAssistant` | |
| `DB_HOST` | `(localdb)\MSSQLLocalDB` | Or `localhost\SQLEXPRESS` |
| `DB_PORT` | *(blank)* | LocalDB ignores the port |
| `DB_DRIVER` | `ODBC Driver 18 for SQL Server` | Must match an installed driver |
| `DB_TRUSTED_CONNECTION` | `yes` | Windows authentication |
| `DB_USER` / `DB_PASSWORD` | *(blank)* | Only for SQL authentication |
| `DB_TRUST_SERVER_CERTIFICATE` | `yes` | Dev only; defaults to `no`; `no` in production |
| `CORS_ALLOWED_ORIGINS` | *(blank)* | Comma-separated browser origins; blank = same-origin only |

`.env` is git-ignored. Never commit it.

### 4. Create the database and schema

Create an empty database once:

```powershell
sqlcmd -S "(localdb)\MSSQLLocalDB" -E -Q "CREATE DATABASE SchoolAIAssistant"
```

Then build the tables:

```bash
python manage.py migrate
```

### 5. Run

```bash
python manage.py runserver
```

| URL | What it is |
| --- | --- |
| <http://127.0.0.1:8000/api/v1/> | API root (browsable) |
| <http://127.0.0.1:8000/admin/> | Admin (needs a superuser) |

Create an admin account:

```bash
python manage.py createsuperuser
```

## API

All endpoints are under `/api/v1/`. Reads are public; **writes require a staff account**
(`is_staff=True`). Log in through `/admin/` and use the browsable API, or send a session
cookie. Non-staff users get `403` on write methods.

| Resource | Endpoints | Filters |
| --- | --- | --- |
| Courses | `GET/POST /api/v1/courses/`<br>`GET/PUT/PATCH/DELETE /api/v1/courses/{id}/` | `search`, `ordering` |
| FAQs | `GET/POST /api/v1/faqs/`<br>`GET/PUT/PATCH/DELETE /api/v1/faqs/{id}/` | `search`, `ordering` |
| Timetable | `GET/POST /api/v1/timetable/`<br>`GET/PUT/PATCH/DELETE /api/v1/timetable/{id}/` | `ordering` |

`search` and `ordering` come from the project-wide `DEFAULT_FILTER_BACKENDS`
(`SearchFilter`, `OrderingFilter`); the searchable and orderable fields are declared per
ViewSet. List responses are paginated (`count`, `next`, `previous`, `results`, 20 per page)
and ordered by `course_name` / `course_name, pk` / `class_timetable_date, class_timetable_from, pk`.

Examples:

```bash
curl http://127.0.0.1:8000/api/v1/courses/
curl "http://127.0.0.1:8000/api/v1/courses/?search=math&ordering=course_fees"
curl "http://127.0.0.1:8000/api/v1/faqs/?search=refund"
curl "http://127.0.0.1:8000/api/v1/timetable/?ordering=class_timetable_date"
```

Validation mirrors the database constraints, so bad input returns `400` with a field
message instead of a server error:

- `course_fees` cannot be negative.
- A timetable entry needs `class_timetable_from < class_timetable_to`.
- One class per course per date per start time (`uq_timetable_slot`).

## Data model

```text
Course 1 ──── * FAQ
Course 1 ──── * Class_Timetable
```

| Table | Key columns |
| --- | --- |
| `Course` | `course_id` (UUID PK), `course_name`, `course_description`, `course_fees`, `course_type` |
| `FAQ` | `faq_id` (UUID PK), `course_id` (FK, cascade), `faq_question`, `faq_answer` |
| `Class_Timetable` | `class_timetable_id` (UUID PK), `course_id` (FK, cascade), `class_timetable_date`, `_from`, `_to`, `_max_student` |

Deleting a course deletes its FAQs and timetable entries (`ON DELETE CASCADE`).

Indexes: `ix_course_name`, `ix_course_type`, `ix_timetable_date` (date, start),
`uq_timetable_slot` (course, date, start), and `FAQ.course_id`.

## Project structure

```text
.
├── manage.py                 # Django command-line entry point
├── requirements.txt          # Pinned dependencies
├── .env.example              # Configuration template (copy to .env)
├── config/                   # Project package
│   ├── settings.py           # Settings, read from environment
│   ├── urls.py               # Root URLs: /admin/, /api/v1/
│   ├── db_backend/           # SQL Server backend with native uniqueidentifier UUIDs
│   ├── wsgi.py / asgi.py     # Server entry points
├── accounts/                 # Custom user model (UUID primary key)
├── catalog/                  # Course, FAQ, Class_Timetable + API
│   ├── models/               # One module per table, re-exported by __init__
│   │   ├── course.py
│   │   ├── faq.py            # imports Course from .course
│   │   └── class_timetable.py
│   ├── serializers/          # One module per resource, re-exported by __init__
│   │   ├── course.py
│   │   ├── faq.py
│   │   └── class_timetable.py
│   ├── permissions.py        # Public reads, staff-only writes
│   ├── api/                  # One ModelViewSet per resource
│   │   ├── courses.py        # CourseViewSet
│   │   ├── faqs.py           # FaqViewSet
│   │   ├── timetable.py      # ClassTimetableViewSet
│   │   └── urls.py           # DefaultRouter registrations
│   ├── admin.py              # Admin registration
│   ├── tests/
│   │   └── api/              # One test module per resource + shared fixtures
│   └── migrations/           # Schema history
├── docs/                     # ERD, test cases and ADRs
└── .venv/                    # Virtual environment (git-ignored)
```

## Common commands

| Task | Command |
| --- | --- |
| Run the API | `python manage.py runserver` |
| Apply migrations | `python manage.py migrate` |
| Record model changes | `python manage.py makemigrations` |
| Validate configuration | `python manage.py check` |
| Django shell | `python manage.py shell` |
| Create an admin user | `python manage.py createsuperuser` |
| Run the test suite | `python manage.py test catalog` |

## Notes for contributors

- **Never edit the database schema by hand.** Change `models.py`, run `makemigrations`,
  then `migrate`.
- Table names follow the ERD (`Course`, `FAQ`, `Class_Timetable`), not Django's
  `<app>_<model>` defaults.
- UUID primary keys use SQL Server's native `uniqueidentifier` via `config/db_backend/`.
  Plain `mssql` maps them to `char(32)`.
- Full-text FAQ search is not implemented: SQL Server Full-Text Search is not installed on
  LocalDB, and `nvarchar(max)` columns cannot be B-tree indexed. Semantic search is
  planned separately.
- The catalog API is one `ModelViewSet` per resource; see
  `docs/adr/001-catalog-api-viewsets.md` for why, and for the query-param filters the move
  dropped.

## Roadmap

- [x] Django project skeleton
- [x] Custom user model with UUID primary keys
- [x] Course / FAQ / Class_Timetable schema on SQL Server
- [x] REST API for catalog reads and writes
- [x] Staff-only writes and CORS support
- [x] Catalog test suite (`manage.py test catalog`)
- [ ] Authentication tokens for non-browser clients (JWT or DRF tokens)
- [ ] FAQ semantic search (embeddings)
- [ ] AI assistance features
- [ ] Linting baseline (`ruff`)

## License

Not yet decided.
