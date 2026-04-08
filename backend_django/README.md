# WellNest Django Full Stack (Python)

This project now runs as a Django full-stack app:
- Backend: Django + REST + GraphQL (Strawberry)
- Frontend serving: Django templates + Django static files
- Primary data store: MongoDB
- Graph relationships: SurrealDB
- Chatbot: Ollama (with local fallback when unavailable)

## 1) Setup

```bash
cd backend_django
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

## 2) Run services

- Start MongoDB (default: `mongodb://localhost:27017`)
- Start SurrealDB (default: `ws://localhost:8001/rpc`)

Example SurrealDB (dev):
```bash
surreal start --user root --pass root memory
```

## 3) Run Django app

```bash
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

Endpoints:
- App UI: `GET /`
- Health: `GET /health`
- GraphQL: `POST /graphql`
- GraphiQL: `GET /graphql`
- REST APIs: `GET/POST /api/...`

## 4) GraphQL operations (examples)

```graphql
mutation {
  signup(name: "Asha", email: "asha@example.com", password: "Secret@123", phone: "9999999999") {
    token
    user { id name email role linkedMotherId }
  }
}
```

```graphql
mutation {
  login(email: "asha@example.com", password: "Secret@123") {
    token
    user { id name email role }
  }
}
```

```graphql
query {
  me {
    id
    name
    email
    role
  }
}
```

```graphql
mutation {
  analyzeEntry(text: "I feel stressed today but hopeful.") {
    mood
    polarity
    subjectivity
    keywords
    recommendation
  }
}
```

## Notes

- MongoDB stores user and journal collections.
- In this setup, WellNest feature data (auth profile, check-ins, chat, family actions, reports, notifications) is stored in MongoDB.
- Django session/messages are configured as signed cookies to avoid persisting runtime app state in SQLite.
- SurrealDB stores graph edges for relationship events.
- AI pipeline is implemented with Python NLP libs and Ollama support in `apps/wellness/rest_api.py`.
