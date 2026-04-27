import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

def _db():
    from db.mongo import mongo_db

    return mongo_db()


def _setting(name: str, default):
    try:
        from django.conf import settings

        return getattr(settings, name, default)
    except Exception:
        return os.getenv(name, default)


def _ollama_reply(prompt: str) -> str | None:
    enabled = str(_setting("OLLAMA_ENABLED", "False")).lower() == "true"
    if not enabled:
        return None

    url = str(_setting("OLLAMA_URL", "http://localhost:11434/api/generate"))
    model = str(_setting("OLLAMA_MODEL", "llama3.2:3b"))
    timeout = int(_setting("OLLAMA_TIMEOUT_SECONDS", 12))

    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.5},
    }

    try:
        request = Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
        txt = str(payload.get("response") or "").strip()
        return txt or None
    except (HTTPError, URLError, ValueError, TypeError, TimeoutError, OSError):
        return None


def ml_mood_signal(mother_id: str, latest: dict | None = None) -> dict:
    rows = list(_db()["checkins"].find({"user_id": mother_id}).sort([("entryDate", -1)]).limit(7))
    if latest and not rows:
        rows = [latest]

    stress_like = 0
    tired_like = 0
    low_sleep = 0
    conflict = 0
    for r in rows:
        m = (r.get("mood") or "NEUTRAL").upper()
        if m in {"STRESSED", "SAD"}:
            stress_like += 1
        if m == "TIRED":
            tired_like += 1
        if (r.get("sleepQuality") or "OKAY").upper() == "POOR":
            low_sleep += 1
        if bool(r.get("bertConflictsWithManual", False)):
            conflict += 1

    n = max(len(rows), 1)
    risk_score = (
        (stress_like / n) * 0.55
        + (tired_like / n) * 0.20
        + (low_sleep / n) * 0.20
        + (conflict / n) * 0.05
    )
    risk_score = max(0.0, min(1.0, round(risk_score, 2)))

    if risk_score >= 0.65:
        risk_level = "HIGH"
    elif risk_score >= 0.35:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return {
        "riskScore": risk_score,
        "riskLevel": risk_level,
        "windowDays": n,
        "features": {
            "stressLikeDays": stress_like,
            "tiredDays": tired_like,
            "poorSleepDays": low_sleep,
            "emotionConflictDays": conflict,
        },
    }


def build_ai_gentle_goal(mother: dict | None, latest: dict | None, hint: str | None = None, ml: dict | None = None) -> str:
    mood = ((latest or {}).get("mood") or "NEUTRAL").upper()
    notes = ((latest or {}).get("notes") or "").strip()
    ml = ml or {}
    risk_level = str(ml.get("riskLevel") or "LOW").upper()
    risk_score = ml.get("riskScore", 0.0)
    prompt = (
        "You are a wellness assistant for family caregivers. "
        "Create one gentle, practical task for today in one short sentence (max 14 words). "
        "No diagnosis, no warning language, no numbering. "
        f"Mother mood: {mood}. "
        f"ML risk level: {risk_level}. "
        f"ML risk score: {risk_score}. "
        f"Notes: {notes if notes else 'none'}. "
        f"Family hint: {hint.strip() if hint else 'none'}."
    )

    ai_text = _ollama_reply(prompt)
    if ai_text:
        first_line = ai_text.splitlines()[0].strip()
        return first_line[:140]

    fallback_by_mood = {
        "STRESSED": "Ask mom to do a 5-minute breathing pause and drink a glass of water.",
        "SAD": "Send mom a warm note and suggest a short walk near sunlight.",
        "TIRED": "Encourage mom to rest 20 minutes and hydrate before the next activity.",
        "HAPPY": "Invite mom to repeat one healthy habit that made today feel good.",
        "CALM": "Help mom protect her calm with a light stretch and quiet tea break.",
    }

    if risk_level == "HIGH":
        high_risk_by_mood = {
            "STRESSED": "Guide mom through 4-4-6 breathing and ask for one immediate support need.",
            "SAD": "Sit with mom for 10 minutes and invite a short daylight walk together.",
            "TIRED": "Help mom protect a full rest block and reduce one non-urgent task.",
        }
        return high_risk_by_mood.get(mood, "Prioritize one calming reset and remove one pressure from mom's day.")

    return fallback_by_mood.get(mood, "Ask mom to do one gentle self-care step and check in tonight.")