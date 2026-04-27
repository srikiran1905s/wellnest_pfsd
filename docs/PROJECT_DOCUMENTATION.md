# WellNest Project Documentation

## 1. Overview
WellNest is a Django-first full-stack wellness platform focused on mothers and family support loops.

Core ideas:
- Daily wellness check-ins (sleep, mood, activity, diet, notes)
- Family-mother linking and support actions
- AI-assisted insights and gentle goals
- Chat companion (Nesti) with local fallback and optional Ollama integration
- REST and GraphQL APIs served from the same Django app

Primary app root:
- backend_django

## 2. Technology Stack
Backend:
- Django
- Strawberry GraphQL
- PyMongo (with optional mongomock fallback)
- SurrealDB client for graph relationships

AI and NLP:
- TextBlob
- scikit-learn, nltk, numpy (installed; current runtime logic is mostly rule/NLP driven)
- Optional Ollama API integration

Security and Auth:
- JWT (PyJWT)
- Password hashing via passlib+bcrypt

Frontend delivery:
- Compiled frontend assets served via Django template and static file routes

## 3. High-Level Architecture
Request entry:
- Django URL routes in wellnest_django/urls.py

API layers:
- GraphQL schema composition in graphql_api/schema.py
- Auth GraphQL in apps/auth_api/schema.py
- Wellness GraphQL in apps/wellness/schema.py
- REST feature endpoints in apps/wellness/rest_api.py

Data layers:
- MongoDB client and index/bootstrap logic in db/mongo.py
- SurrealDB relation helper in db/surreal.py

AI layers:
- Text insight pipeline in ai/pipeline.py
- Mood risk and goal generation helpers in ai/ml.py

Frontend integration:
- HTML entry template in templates/index.html
- Compiled assets under static/frontend/assets

## 4. Repository Structure
- README.md: root summary
- backend_django/: runnable backend root
- backend_django/wellnest_django/: Django settings, URL routing, WSGI/ASGI
- backend_django/apps/auth_api/: auth services, JWT, GraphQL types and schema
- backend_django/apps/wellness/: wellness GraphQL and REST domain APIs
- backend_django/graphql_api/: merged GraphQL schema
- backend_django/db/: MongoDB and SurrealDB helpers
- backend_django/ai/: NLP and ML helper modules
- backend_django/templates/: Django template shell for frontend app
- backend_django/static/frontend/: compiled frontend output
- uploads/voices/: uploaded voice messages

## 5. Runtime and Configuration
Environment file:
- backend_django/.env
- sample provided: backend_django/.env.example

Important variables:
- DJANGO_SECRET_KEY, DJANGO_DEBUG, DJANGO_ALLOWED_HOSTS
- JWT_SECRET_KEY, JWT_ALGORITHM, JWT_EXPIRES_MINUTES
- MONGO_URI, MONGO_DB_NAME
- SURREAL_URL, SURREAL_USER, SURREAL_PASS, SURREAL_NAMESPACE, SURREAL_DATABASE
- OLLAMA_ENABLED, OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_SECONDS

Additional Mongo tuning exists in settings.py (timeouts, pool sizes, strict mode, fallback mode).

## 6. Local Setup and Run
From backend_django:

1. Create environment and install deps
- python -m venv .venv
- .venv\Scripts\activate
- pip install -r requirements.txt

2. Configure environment
- copy .env.example .env
- adjust secrets and host values

3. Start dependent services
- MongoDB reachable at MONGO_URI
- SurrealDB reachable at SURREAL_URL

4. Run Django
- python manage.py migrate
- python manage.py runserver 0.0.0.0:8000

## 7. Public Routes and APIs
Core routes:
- GET /health
- GET|POST /graphql (GraphiQL enabled in current debug view)
- GET / (frontend shell)

Frontend asset/file routes:
- /assets/<file>
- /favicon.ico, /favicon.svg, /robots.txt, /placeholder.svg
- /uploads/<path>

### REST Endpoints (wellness module)
Check-in and dashboard:
- POST /api/checkin/save
- GET /api/checkin/insight
- GET /api/checkin/emotion-history
- GET /api/dashboard/summary
- GET /api/dashboard/suggestion
- GET /api/dashboard/ml-insights

Care pulse and family views:
- GET /api/care-pulse/latest
- GET /api/care-pulse/inbox
- POST /api/care-pulse/send
- GET /api/family/mom-summary
- GET /api/family/mom-calendar
- GET /api/family/mom-ml-risk
- GET /api/family/mom-care-guide
- GET /api/family/mom-inbox
- GET /api/family/archive
- POST /api/family/link

Goals and interactions:
- POST /api/gentle-goal/assign
- POST /api/gentle-goal/assign-ai
- GET /api/gentle-goal/active
- POST /api/gentle-goal/complete?goalId=<id>
- POST /api/love-note/send
- POST /api/wellness-together/invite

Voice and settings:
- POST /api/voice-hug/send (multipart file)
- GET /api/voice-hug/<voice_id>/download
- GET|PUT /api/settings/privacy

Nesti chat:
- GET /api/nesti/history
- POST /api/nesti/chat
- DELETE /api/nesti/clear

Reports and notifications:
- GET /api/reports/weekly
- GET /api/reports/monthly
- GET /api/reports/ai-insight
- GET /api/notifications/all
- PATCH|POST /api/notifications/read/<notif_id>

Auth for REST:
- Authorization: Bearer <JWT>

## 8. GraphQL API
Schema composed from:
- AuthQuery + WellnessQuery
- AuthMutation + WellnessMutation

Main operations:
- signup(name, email, password, phone)
- login(email, password)
- me
- set_role(role)
- link_mother(mother_email)
- ping_ai
- analyze_entry(text)

Auth context:
- GraphQL uses Authorization Bearer token parsing in auth schema helper.

## 9. Data Model (MongoDB Collections)
Observed collections and responsibilities:
- users: canonical users
- mother_users: role-cluster mirror for mothers
- child_users: role-cluster mirror for family accounts
- checkins: daily wellness entries
- gentle_goals: assigned goals with completion status
- care_pulses: short supportive messages
- love_notes: family notes to mother
- voice_hugs: voice file metadata and links
- privacy_settings: sharing and privacy preferences
- nesti_messages: user/assistant chat history
- notifications: in-app alerts
- wellness_invites: shared wellness invitation entries
- counters: integer sequence counters for numeric IDs
- journal_entries: GraphQL analyze_entry persistence

Indexing:
- Unique user emails
- Unique checkin per user/day
- Receiver and timestamp indexes for messaging-like collections

## 10. Authentication and Authorization
- Signup/login issues JWT token (subject=user id, includes exp)
- REST endpoints call a shared token decoder and user lookup helper
- GraphQL resolvers use the same token decode strategy
- Passwords are hashed with passlib bcrypt context

Role model:
- Roles include GUEST, MOTHER, FAMILY
- Family accounts can link to mother accounts by email
- role-cluster collections are synchronized after auth/role updates

## 11. AI and Wellness Intelligence
Text insight:
- TextInsightEngine analyzes polarity/subjectivity and extracts noun-phrase keywords
- Generates recommendation string based on mood bucket

Mood risk:
- ml_mood_signal calculates risk score from recent checkins using weighted signals:
  - stress-like mood frequency
  - tired mood frequency
  - poor sleep frequency
  - conflict between manual and detected emotion
- Produces riskLevel LOW/MEDIUM/HIGH

Gentle goals:
- build_ai_gentle_goal composes prompt and optionally calls Ollama
- Falls back to deterministic templates by mood and risk level

Nesti chat fallback order:
1. Ollama response (if enabled and available)
2. TextInsightEngine recommendation
3. local deterministic support message

## 12. Frontend Serving Model
- Django serves compiled SPA assets from backend_django/static/frontend/assets
- templates/index.html loads built JS/CSS bundles
- frontend index injects demo token/user into localStorage if missing

Demo bootstrap behavior:
- frontend route attempts to find demo family user (family@gmail.com or role FAMILY)
- creates JWT and injects serialized user data for easier local dev access

## 13. Operational Notes
- Django still uses sqlite for internal framework needs only
- Domain/runtime state is designed to live in MongoDB
- Sessions and messages are cookie-based to avoid runtime state in sqlite
- Mongo layer can fall back to mongomock in non-strict mode when real Mongo is unavailable

## 14. Known Risks and Caveats
1. care_pulse_send currently references undefined names in the document payload path (for example _build_ai_gentle_goal, latest, ml), which can produce server-side failure at runtime unless corrected.
2. GraphiQL is enabled in current GraphQL view; this is convenient in development but should be reviewed for production hardening.
3. Frontend static bundle names are hash-based and tied to a specific build output; rebuilding frontend requires keeping template asset references in sync.
4. The project includes a db/mongo_backup.py helper that is simpler than db/mongo.py and appears legacy; avoid importing it by mistake.

## 15. Suggested Production Hardening Checklist
- Disable debug mode and rotate secrets
- Restrict allowed hosts and CORS origins
- Decide strict Mongo policy and disable mock fallback in production
- Add structured logging and centralized error tracking
- Protect file uploads with validation and optional antivirus scanning
- Add rate limits for auth and chat endpoints
- Add automated tests for critical flows (auth, checkin save, dashboard summary, care pulse send)

## 16. Quick API Smoke Test Flow
1. signup two users (one mother, one family) via GraphQL
2. set roles via GraphQL
3. family links mother via /api/family/link
4. mother submits /api/checkin/save
5. family reads /api/family/mom-summary and /api/family/mom-ml-risk
6. family sends /api/love-note/send and /api/care-pulse/send
7. mother checks /api/family/mom-inbox and /api/notifications/all

## 17. Dependency Snapshot
From requirements.txt:
- Django
- django-cors-headers
- strawberry-graphql[django]
- pymongo
- mongomock
- surrealdb
- python-dotenv
- PyJWT
- passlib[bcrypt]
- bcrypt==4.0.1
- scikit-learn
- nltk
- textblob
- numpy
- requests

---
This documentation reflects the currently checked-in code structure and behavior in the repository at the time of writing.
