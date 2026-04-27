# Building WellNest: A Django-First Wellness Platform for Mothers and Families

## Why This Project Matters
Wellness apps often focus on individuals in isolation. WellNest takes a different approach: it treats wellness as a connected system, where mothers, family members, and supportive routines work together.

The platform combines check-ins, family support actions, and lightweight AI to create a practical day-to-day care loop.

## The Product Idea in One Line
WellNest helps mothers track emotional and daily wellness signals while giving family members respectful ways to support them.

## What We Built
At a high level, WellNest includes:
- Daily check-ins for mood, sleep, activity, and diet
- AI-generated insights and gentle goals
- Family actions like care pulses, notes, invites, and voice hugs
- A companion chat experience (Nesti)
- REST and GraphQL APIs in one Django app

## Architecture Decisions
### 1. Django as the integration layer
Django handles routing, API serving, static frontend delivery, and app orchestration. This keeps deployment and operations simple.

### 2. MongoDB for domain data
Most feature data is document-oriented and user-centric, so MongoDB is used for runtime app state such as check-ins, goals, chats, and notifications.

### 3. SurrealDB for graph-style relationships
Graph relationships are handled separately to model relational events, such as user-to-entry links, without forcing a graph model into the main data store.

### 4. AI with graceful fallback
The platform can call Ollama for richer responses, but it always has deterministic local fallbacks. This gives a better local developer experience and avoids hard failures when AI services are unavailable.

## The Main User Flows
### Mother flow
1. Log a daily check-in.
2. Receive suggestions and AI insight.
3. Track trends through dashboard and reports.
4. Receive supportive messages from family.

### Family flow
1. Link to mother account.
2. View mom summary and risk signals (respecting privacy settings).
3. Send care pulses, love notes, voice hugs, and wellness invites.
4. Assign gentle goals manually or with AI assistance.

## API Design Snapshot
WellNest intentionally exposes both:
- GraphQL for account and typed mutation flows
- REST for feature-heavy domain actions and frontend integration

This hybrid model speeds product iteration while keeping complex UI workflows straightforward.

## AI Strategy: Helpful, Not Clinical
The AI layer is designed for supportive wellness coaching, not diagnosis.

Current behavior includes:
- Sentiment and keyword extraction from journal/check-in text
- Risk scoring from recent patterns (stress-like moods, low sleep, fatigue)
- Goal generation adapted to mood and risk level
- Safe fallback responses when upstream AI is disabled or unreachable

## Operational Notes That Improved Developer Experience
- Automatic mongomock fallback in non-strict environments means local dev can still run without a live Mongo instance.
- Demo user bootstrap for frontend makes initial testing faster.
- Cookie-based sessions/messages avoid polluting SQLite with runtime domain state.

## Lessons Learned
1. Keep core flows resilient: if AI fails, user experience should still work.
2. Keep storage intentional: use the right database for the right workload.
3. Encode product safeguards in code: gentle language, bounded responses, and no diagnosis framing.
4. Build with real-world support loops, not only solo tracking metrics.

## Current Gaps and Next Improvements
- Add stronger automated tests around family action endpoints.
- Fix and validate the care pulse send runtime path where undefined symbols are referenced.
- Harden production settings (CORS lockdown, strict Mongo mode, security headers).
- Add richer analytics and longitudinal trend explanations.
- Add observability (structured logs, metrics, and traces).

## Closing Thought
WellNest is not just a symptom tracker. It is a coordination layer for care, combining human support with practical AI to make daily wellness easier to sustain.

That is the core technical and product pattern: a calm, resilient platform that helps people show up for each other, one day at a time.
