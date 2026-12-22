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
| Embeddings | `sentence-transformers` MiniLM (384-d, runs locally) |
| API docs | drf-spectacular (OpenAPI 3 + Swagger UI) |

## Requirements

- Python 3.12 or newer
- **SQL Server 2025 or newer** — the catalog tables carry native `VECTOR(384)` columns
  (see `docs/adr/003-embeddings-per-catalog-row.md`)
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
| `EMBEDDING_PROVIDER` | `local` | `local` (offline MiniLM) or `fake` (tests only) |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Must emit 384-float vectors (the `VECTOR(384)` column size) |
| `OPENROUTER_API_KEY` | *(blank)* | Optional; the chatbot needs it. Create one at <https://openrouter.ai/keys> |
| `OPENROUTER_MODEL` | `z-ai/glm-5.3:free` | A free OpenRouter model that supports tool calling |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | |
| `OPENROUTER_TIMEOUT` | `60` | Seconds per LLM request |
| `OPENROUTER_SITE_URL` / `OPENROUTER_APP_NAME` | *(blank)* / `School AI Assistant` | Optional OpenRouter attribution headers |
| `AGENT_MAX_ITERATIONS` | `6` | Maximum LLM turns per chatbot question |
| `AGENT_TOOL_RESULT_LIMIT` | `5` | Rows each search tool returns to the model |
| `CHAT_THROTTLE_RATE` | `10/min` | Chat questions allowed per user |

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

Backfill the rows that were already there:

```bash
python manage.py refresh_embeddings
```

Each `Course`, `FAQ` and `Class_Timetable` row stores its own 384-float vector in an
`embedding` column; the command embeds every row whose vector is still `NULL`. The first run
downloads the default MiniLM model (~90 MB). After that, the CRUD API re-embeds a row
whenever one of its embedded fields changes; re-run the command any time to repair drift
after admin or bulk edits, or after changing the embedding provider. It writes nothing for
rows that already have a vector, and accepts `--type course|faq|timetable` and `--force`
(re-embed every row).

### 5. Run

```bash
python manage.py runserver
```

| URL | What it is |
| --- | --- |
| <http://127.0.0.1:8000/api/v1/> | API root (browsable) |
| <http://127.0.0.1:8000/api/docs/> | Swagger UI (interactive API docs) |
| <http://127.0.0.1:8000/api/schema/> | OpenAPI schema (YAML) |
| <http://127.0.0.1:8000/admin/> | Admin (needs a superuser) |

Create an admin account:

```bash
python manage.py createsuperuser
```

## API

All endpoints are under `/api/v1/`. Catalog reads are public; **writes require a staff account**
(`is_staff=True`). Log in through `/admin/` and use the browsable API, or send a session
cookie. Non-staff users get `403` on write methods.

| Resource | Endpoints | Filters |
| --- | --- | --- |
| Courses | `GET/POST /api/v1/courses/`<br>`GET/PUT/PATCH/DELETE /api/v1/courses/{id}/` | `search`, `ordering` |
| FAQs | `GET/POST /api/v1/faqs/`<br>`GET/PUT/PATCH/DELETE /api/v1/faqs/{id}/` | `search`, `ordering` |
| Timetable | `GET/POST /api/v1/timetable/`<br>`GET/PUT/PATCH/DELETE /api/v1/timetable/{id}/` | `ordering` |
| Chatbot | `POST /api/v1/chat/` (any logged-in user) | — |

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

### Validation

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
| `Course` | `course_id` (UUID PK), `course_name`, `course_description`, `course_fees`, `course_type`, `embedding VECTOR(384)` |
| `FAQ` | `faq_id` (UUID PK), `course_id` (FK, cascade), `faq_question`, `faq_answer`, `embedding VECTOR(384)` |
| `Class_Timetable` | `class_timetable_id` (UUID PK), `course_id` (FK, cascade), `class_timetable_date`, `_from`, `_to`, `_max_student`, `embedding VECTOR(384)` |

Deleting a course deletes its FAQs and timetable entries (`ON DELETE CASCADE`), and their
vectors with them — a row's vector is a column of that row, not a separate record.

Each `embedding` column is SQL Server's native `VECTOR(384)` type, added by raw DDL in
migration `0006` because mssql-django has no `VectorField`, and deliberately not a model
field; all vector reads/writes go through parameterised raw SQL in
`catalog/services/embeddings.py`. What each vector contains:

| Table | Embedded text | Re-embedded when |
| --- | --- | --- |
| `Course` | name + description + type (not fees) | one of those fields changes |
| `FAQ` | question + answer | either changes |
| `Class_Timetable` | date, from, to and max students | one of those changes |

The vector is written after the request commits (`transaction.on_commit`). If the embedding
model is unavailable the write still succeeds, the error is logged and the vector stays
`NULL` until `python manage.py refresh_embeddings` heals it. See
`docs/adr/003-embeddings-per-catalog-row.md`.

Indexes: `ix_course_name`, `ix_course_type`, `ix_timetable_date` (date, start),
`uq_timetable_slot` (course, date, start), `FAQ.course_id`, and `ix_faq_question` on
`FAQ.faq_question` (migration `0007`; the column is bounded to 500 characters because SQL
Server cannot index `nvarchar(max)`).

## Hybrid search

Every catalog search follows the same shape and exposes exactly one public function:

| Module | Public function | Text half | Vector half |
| --- | --- | --- | --- |
| `catalog/selectors/faq_search.py` | `search_faqs(query, *, limit=10)` | `FAQ.faq_question` (indexed) | `FAQ.embedding` |
| `catalog/selectors/course_search.py` | `search_courses(query, *, limit=10)` | `Course.course_name` (indexed) + `course_description` | `Course.embedding` |
| `catalog/selectors/timetable_search.py` | `search_timetables(query, *, limit=10)` | course name, through the FK | `Class_Timetable.embedding` |

```python
from catalog.selectors.faq_search import search_faqs

faqs = search_faqs("is attendance compulsory", limit=5)  # -> list[Faq], best first
```

Each call runs two searches concurrently — a text search (prefix match first, then substring)
and a cosine `VECTOR_DISTANCE` search over that table's `embedding` column — then fuses their
ranked lists with Reciprocal Rank Fusion (`k = 60`). An empty query returns `[]`; if either
search fails (e.g. the embedding model is down) the other's results are still returned, logged
as an `ERROR`. Rows with a `NULL` vector are text-searchable only.

The text predicates live in `catalog/selectors/text_predicates.py`. They use `CHARINDEX`
rather than `LIKE`, because this project's SQL Server answers `LIKE` unreliably (e.g.
`'Mathematics' LIKE 'Maths%'` returns no rows, while `LIKE 'Mathe%'` does). See
`docs/adr/005-faq-hybrid-search.md`.

## Chatbot (agentic function calling)

`POST /api/v1/chat/` answers one question. It needs a logged-in user (session cookie plus CSRF
token) and `OPENROUTER_API_KEY`, and is limited to `CHAT_THROTTLE_RATE` per user.

```json
{
  "question": "and what does it cost?",
  "history": [
    {"role": "user", "content": "When does the Physics class meet?"},
    {"role": "assistant", "content": "On 21 December, 08:00-09:30."}
  ]
}
```

The response is `{"answer": "..."}`. `history` is optional (at most 20 turns of 4,000
characters; a question is at most 1,000).

| Status | Meaning |
| --- | --- |
| `400` | Invalid question or history |
| `403` | Not logged in, or missing CSRF token |
| `429` | Rate limit reached |
| `502` | The model gave no usable answer |
| `503` | The model is unavailable or no API key is set |

The question, history and matching catalog rows are sent to OpenRouter. See
`docs/adr/008-chat-endpoint.md`.

`catalog/services/faq_agent.py` exposes one function for all three domains:

```python
from catalog.services.faq_agent import answer_faq_question

print(answer_faq_question("How much is Physics and when does it meet?"))
print(
    answer_faq_question(
        "and what does it cost?",
        history=[
            {"role": "user", "content": "When does the Physics class meet?"},
            {"role": "assistant", "content": "On 21 December, 08:00-09:30."},
        ],
    )
)
```

The model (OpenRouter, OpenAI-compatible Chat Completions, see
`catalog/services/openrouter.py`) is offered three tools — `search_faqs`, `search_courses` and
`search_timetables` — wired to the three search functions above, and picks whichever the
question needs. One turn may request several calls, across domains. Every requested call is
executed, its JSON results are added to the conversation, and the model is called again until
it answers — at most `AGENT_MAX_ITERATIONS` turns, after which `AgentLoopLimitError` is raised.
Each tool returns at most `AGENT_TOOL_RESULT_LIMIT` rows.

Invalid tool arguments, unknown tools and failed searches come back to the model as
`{"error": ...}` so it can recover; an empty search says so, so the model can answer that it
does not know instead of inventing an answer. Greetings are answered without a search. A
missing key or a provider outage raises `OpenRouterError`.

`history` takes earlier turns (`{"role": "user" | "assistant", "content": str}`, chronological)
so a follow-up keeps context. It is not stored: the caller keeps the conversation and appends
the returned answer. See
`docs/adr/006-agentic-faq-chatbot.md` and `docs/adr/007-unified-chatbot-tools.md`.

## Project structure

```text
.
├── manage.py                 # Django command-line entry point
├── requirements.txt          # Pinned dependencies
├── .env.example              # Configuration template (copy to .env)
├── config/                   # Project package
│   ├── settings.py           # Settings, read from environment
│   ├── settings_test.py      # Test settings: forced fake embedding provider
│   ├── urls.py               # Root URLs: /admin/, /api/v1/
│   ├── db_backend/           # SQL Server backend with native uniqueidentifier UUIDs
│   ├── wsgi.py / asgi.py     # Server entry points
├── accounts/                 # Custom user model (UUID primary key)
├── catalog/                  # Course, FAQ, Class_Timetable + API
│   ├── models/               # One module per table, re-exported
│   │   ├── course.py
│   │   ├── faq.py            # imports Course from .course
│   │   └── class_timetable.py
│   ├── serializers/          # One module per resource, re-exported by __init__
│   │   ├── course.py
│   │   ├── faq.py
│   │   └── class_timetable.py
│   ├── permissions.py        # Public reads, staff-only writes
│   ├── urls.py               # Router registrations
│   ├── embeddings/           # Pluggable providers: local MiniLM, fake
│   ├── selectors/            # Read side, one public hybrid search per table + text_predicates
│   ├── services/             # Use cases + external calls: embeddings, openrouter, faq_agent
│   ├── api/                  # One ModelViewSet per resource
│   │   ├── courses.py        # CourseViewSet
│   │   ├── faqs.py           # FaqViewSet
│   │   ├── timetable.py      # ClassTimetableViewSet
│   │   └── chat.py           # ChatView (POST /api/v1/chat/)
│   ├── admin.py              # Admin registration
│   ├── management/commands/  # refresh_embeddings (backfill/repair)
│   ├── tests/
│   │   ├── api/              # One test module per resource + embeddings
│   │   ├── test_faq_search.py       # Hybrid FAQ search (transactional: real threads)
│   │   ├── test_course_search.py    # Hybrid course search
│   │   ├── test_timetable_search.py # Hybrid timetable search
│   │   ├── test_text_predicates.py  # The shared CHARINDEX predicates
│   │   ├── test_faq_agent.py        # Agent loop, fake LLM, real selector wiring
│   │   └── test_openrouter.py       # Client config and error boundary
│   └── migrations/           # Schema history (0006 adds the VECTOR columns)
├── docs/                     # ERD, test cases and ADRs
└── .venv/                    # Virtual environment (git-ignored)
```

## Common commands

| Task | Command |
| --- | --- |
| Run the API | `python manage.py runserver` |
| Apply migrations | `python manage.py migrate` |
| Backfill/repair embeddings | `python manage.py refresh_embeddings [--type faq] [--force]` |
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
- The `embedding` columns hold SQL Server's native `VECTOR(384)` type, written through
  parameterised raw SQL in `catalog/services/embeddings.py`; they are not model fields, so
  `makemigrations` never mentions them. Changing the dimension is a migration, not a
  setting: SQL Server cannot `ALTER` a `VECTOR(n)` to another `n`.
- Embedding writes are explicit service calls from the CRUD views (never signals),
  scheduled with `transaction.on_commit`. A provider outage is logged and healed later by
  `refresh_embeddings`; it never fails a catalog write.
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
- [x] Per-row catalog embeddings (`VECTOR(384)` columns + `refresh_embeddings`)
- [x] FAQ hybrid search (indexed text + vector, RRF, one function)
- [x] Agentic FAQ chatbot (LLM tool calling over `search_faqs`, bounded loop)
- [x] Unified chatbot over FAQ, course and timetable search (one function, three tools)
- [x] Chatbot HTTP endpoint (`POST /api/v1/chat/`)
- [ ] Authentication tokens for non-browser clients (JWT or DRF tokens)
- [ ] AI assistance features
- [ ] Linting baseline (`ruff`)

## License

Not yet decided.
