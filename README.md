# WellNest Full Stack Django Project

WellNest now runs as a Django-first Python full-stack application.

## Stack

- Backend framework: Django
- APIs: REST + GraphQL (Strawberry)
- Frontend delivery: Django templates + static files
- Data stores: MongoDB (primary) + SurrealDB (graph)
- AI assistant (Nesti): Ollama integration with fallback local NLP logic

## Main app path

- Use `backend_django` as the application root for run/deploy operations.

## Run

1. Go to `backend_django`.
2. Create and activate virtual environment.
3. Install dependencies with `pip install -r requirements.txt`.
4. Copy `.env.example` to `.env` and set your values.
5. Run `python manage.py migrate` and `python manage.py runserver 0.0.0.0:8000`.

For complete configuration details, see `backend_django/README.md`.
