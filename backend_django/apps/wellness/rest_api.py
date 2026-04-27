import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from bson import ObjectId
from pymongo import ReturnDocument
from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from ai.ml import build_ai_gentle_goal, ml_mood_signal
from ai.pipeline import TextInsightEngine
from apps.auth_api.jwt_utils import decode_token
from apps.auth_api.services import get_user_by_id
from db.collections import ai_insights_col, care_pulses_col, checkins_col, goals_col, predictions_col, users_col
from db.mongo import mongo_db


def _db():
    return mongo_db()


def _users_col():
    return users_col()


def _checkins_col():
    return checkins_col()


def _goals_col():
    return goals_col()


def _care_pulses_col():
    return care_pulses_col()


def _predictions_col():
    return predictions_col()


def _ai_insights_col():
    return ai_insights_col()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads_body(request) -> dict:
    try:
        body = request.body.decode("utf-8") if request.body else "{}"
        return json.loads(body or "{}")
    except Exception:
        return {}


def _next_id(counter_name: str) -> int:
    doc = _db()["counters"].find_one_and_update(
        {"_id": counter_name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(doc.get("seq", 1))


def _strip_mongo_id(doc: dict) -> dict:
    out = dict(doc)
    out.pop("_id", None)
    return out


def _local_nesti_reply(user_message: str) -> str:
    text = (user_message or "").lower()
    if any(k in text for k in ["stress", "stressed", "anxious", "anxiety", "overwhelmed"]):
        return "I hear you. Let's slow down together: inhale for 4, hold 4, exhale 6 for three rounds. You are not alone 💛"
    if any(k in text for k in ["sad", "cry", "lonely", "empty", "down"]):
        return "Thank you for sharing this with me. Be gentle with yourself today and reach out to one trusted person if you can 🌿"
    if any(k in text for k in ["tired", "sleep", "exhausted", "fatigue"]):
        return "Your body sounds tired. Try a hydration break, a light stretch, and protect your sleep window tonight 🌙"
    if any(k in text for k in ["happy", "good", "better", "great"]):
        return "I love hearing that. Let's lock this in with one small wellness win you can repeat tomorrow 🌸"
    return "I'm here with you. Tell me what feels heaviest right now, and we'll take one small step at a time 💛"


def _ollama_reply(user_message: str) -> str | None:
    enabled = bool(getattr(settings, "OLLAMA_ENABLED", False))
    if not enabled:
        return None

    url = str(getattr(settings, "OLLAMA_URL", "http://localhost:11434/api/generate"))
    model = str(getattr(settings, "OLLAMA_MODEL", "llama3.2:3b"))
    timeout = int(getattr(settings, "OLLAMA_TIMEOUT_SECONDS", 12))

    prompt = (
        "You are Nesti, a warm wellness companion for mothers and families. "
        "Respond in 2-4 short supportive sentences. No diagnosis. "
        f"User message: {user_message}"
    )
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


def _auth_user(request):
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth.replace("Bearer ", "", 1).strip()
    if not token:
        return None
    try:
        payload = decode_token(token)
        return get_user_by_id(payload.get("sub"))
    except Exception:
        return None


def _unauthorized():
    return JsonResponse({"detail": "Unauthorized"}, status=401)


def _to_local_mood_key(mood: str | None) -> str:
    if not mood:
        return "NONE"
    m = mood.upper()
    if m in {"HAPPY", "CALM"}:
        return "CALM"
    if m in {"STRESSED", "SAD"}:
        return "STRESSED"
    if m in {"TIRED"}:
        return "TIRED"
    return "NEUTRAL"


def _today_str() -> str:
    return date.today().isoformat()


def _user_privacy(user_id: str) -> dict:
    defaults = {
        "privacyLevel": "FULL",
        "shareMood": True,
        "shareSleep": True,
        "shareActivity": True,
        "shareCalendar": True,
        "allowGoals": True,
        "allowVoice": True,
    }
    p = _db()["privacy_settings"].find_one({"user_id": user_id})
    if not p:
        _db()["privacy_settings"].insert_one({"user_id": user_id, **defaults})
        return defaults
    for k, v in defaults.items():
        p.setdefault(k, v)
    p.pop("_id", None)
    p.pop("user_id", None)
    return p


def _find_linked_mother(family_user: dict) -> dict | None:
    linked = family_user.get("linked_mother_id")
    if not linked:
        return None
    return get_user_by_id(str(linked))


def _latest_checkin(user_id: str) -> dict | None:
    return _checkins_col().find_one({"user_id": user_id}, sort=[("entryDate", -1), ("updatedAt", -1)])


def _goal_progress_for_mother(mother_id: str) -> dict:
    col = _goals_col()
    total = int(col.count_documents({"assignedTo": mother_id}))
    completed = int(col.count_documents({"assignedTo": mother_id, "completed": True}))
    active = int(col.count_documents({"assignedTo": mother_id, "completed": False}))
    last_goal = col.find_one({"assignedTo": mother_id}, sort=[("assignedAt", -1)])
    return {
        "total": total,
        "completed": completed,
        "active": active,
        "completionRate": round((completed / total) * 100, 1) if total > 0 else 0.0,
        "latestGoalText": (last_goal or {}).get("goalText"),
        "latestGoalCompleted": bool((last_goal or {}).get("completed", False)) if last_goal else None,
    }


def _auto_assign_goal_for_mood(mother: dict, latest: dict) -> dict | None:
    mood = (latest.get("mood") or "NEUTRAL").upper()
    if mood not in {"STRESSED", "SAD", "TIRED"}:
        return None

    col = _goals_col()
    # Keep only one active mood-based AI goal per mother to avoid noisy duplicates.
    has_active = col.count_documents({"assignedTo": mother["id"], "completed": False}) > 0
    if has_active:
        return None

    # Avoid assigning multiple AI goals on the same day when check-ins are edited.
    already_today = col.count_documents(
        {
            "assignedTo": mother["id"],
            "goalSource": "AI",
            "assignedAt": {"$regex": f"^{_today_str()}"},
        }
    )
    if already_today > 0:
        return None

    ml = ml_mood_signal(mother["id"], latest)

    goal = {
        "id": _next_id("goals"),
        "assignedBy": "AI_SYSTEM",
        "assignedTo": mother["id"],
        "goalText": build_ai_gentle_goal(mother, latest, ml=ml),
        "goalSource": "AI",
        "goalReason": f"mood:{mood}",
        "mlRiskScore": ml.get("riskScore"),
        "mlRiskLevel": ml.get("riskLevel"),
        "completed": False,
        "assignedAt": _now_iso(),
        "completedAt": None,
    }
    col.insert_one(goal)
    _create_notification(mother["id"], "GENTLE_GOAL", "Gentle goal", "Nesti assigned a mood-based gentle goal.")
    return goal


def _entries_for_user(user_id: str):
    # Include updatedAt to stabilize ordering when same-day records were duplicated.
    return list(_checkins_col().find({"user_id": user_id}).sort([("entryDate", -1), ("updatedAt", -1)]))


def _create_notification(user_id: str, n_type: str, title: str, message: str):
    n = {
        "id": _next_id("notifications"),
        "user_id": user_id,
        "type": n_type,
        "title": title,
        "message": message,
        "read": False,
        "createdAt": _now_iso(),
    }
    _db()["notifications"].insert_one(n)


@csrf_exempt
def checkin_save(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = _auth_user(request)
    if not user:
        return _unauthorized()

    payload = _loads_body(request)
    notes = (payload.get("notes") or "").strip()
    mood = (payload.get("mood") or "NEUTRAL").upper()

    bert_result = {}
    if notes:
        try:
            analysis = TextInsightEngine().analyze(notes)
            bert_result = {
                "emotion": str(analysis.get("mood", mood)).upper(),
                "confidence": 0.82,
                "message": analysis.get("recommendation", "You are not alone. Take one small gentle step today."),
            }
        except Exception:
            bert_result = {
                "emotion": mood,
                "confidence": 0.65,
                "message": "You are showing up for yourself. That matters.",
            }

    today = _today_str()
    checkin_doc = {
        "user_id": user["id"],
        "entryDate": today,
        "sleepQuality": (payload.get("sleepQuality") or "OKAY").upper(),
        "activity": (payload.get("activity") or "RESTED").upper(),
        "diet": (payload.get("diet") or "NORMAL").upper(),
        "mood": mood,
        "notes": notes or None,
        "bertDetectedEmotion": bert_result.get("emotion"),
        "bertConfidence": bert_result.get("confidence"),
        "bertConflictsWithManual": bool(
            bert_result.get("emotion") and bert_result.get("emotion") != mood
        ),
        "bertNestiMessage": bert_result.get("message"),
        "updatedAt": _now_iso(),
    }

    _checkins_col().update_one(
        {"user_id": user["id"], "entryDate": today},
        {"$set": checkin_doc},
        upsert=True,
    )

    risk_payload = ml_mood_signal(user["id"], checkin_doc)
    _predictions_col().update_one(
        {"user_id": user["id"], "entryDate": today},
        {
            "$set": {
                "user_id": user["id"],
                "entryDate": today,
                "mood": mood,
                "riskLevel": risk_payload.get("riskLevel", "LOW"),
                "riskScore": risk_payload.get("riskScore", 0.2),
                "model": "ml_mood_signal_v1",
                "createdAt": _now_iso(),
            }
        },
        upsert=True,
    )
    _ai_insights_col().update_one(
        {"user_id": user["id"], "entryDate": today},
        {
            "$set": {
                "user_id": user["id"],
                "entryDate": today,
                "insight": checkin_doc.get("bertNestiMessage")
                or "You are showing up for yourself. That matters.",
                "detectedEmotion": checkin_doc.get("bertDetectedEmotion") or mood,
                "confidence": checkin_doc.get("bertConfidence") or 0.65,
                "createdAt": _now_iso(),
            }
        },
        upsert=True,
    )

    # Defensive cleanup for legacy duplicate rows from earlier runs/migrations.
    # Keep the newest row and delete older rows for the same user/day.
    day_rows = list(
        _checkins_col()
        .find({"user_id": user["id"], "entryDate": today}, {"_id": 1, "updatedAt": 1})
        .sort([("updatedAt", -1), ("_id", -1)])
    )
    if len(day_rows) > 1:
        stale_ids = [row["_id"] for row in day_rows[1:] if row.get("_id")]
        if stale_ids:
            _checkins_col().delete_many({"_id": {"$in": stale_ids}})

    if mood in {"STRESSED", "SAD"}:
        family = list(_users_col().find({"linked_mother_id": ObjectId(user["id"])}))
        for f in family:
            _create_notification(
                str(f["_id"]),
                "MOM_HIGH_STRESS",
                "Mom Needs Attention",
                "Your mother logged high stress today. A gentle check-in could help right now.",
            )

    auto_goal = None
    if user.get("role") == "MOTHER":
        auto_goal = _auto_assign_goal_for_mood(user, checkin_doc)

    return JsonResponse(
        {
            "entry": {
                "bertDetectedEmotion": checkin_doc.get("bertDetectedEmotion"),
                "bertConfidence": checkin_doc.get("bertConfidence"),
                "bertConflictsWithManual": checkin_doc.get("bertConflictsWithManual"),
                "bertNestiMessage": checkin_doc.get("bertNestiMessage"),
            },
            "bert_result": {
                "emotion": checkin_doc.get("bertDetectedEmotion"),
                "confidence": checkin_doc.get("bertConfidence"),
                "message": checkin_doc.get("bertNestiMessage"),
            },
            "aiGoalAssigned": bool(auto_goal),
            "aiGoal": _strip_mongo_id(auto_goal) if auto_goal else None,
        }
    )


@csrf_exempt
def checkin_insight(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    today = _checkins_col().find_one({"user_id": user["id"], "entryDate": _today_str()})
    if not today:
        return JsonResponse({"insight": "Nothing logged yet. One gentle check-in can start your streak today."})
    mood = (today.get("mood") or "NEUTRAL").upper()
    msg = {
        "HAPPY": "Your energy looks bright today. Keep that rhythm with one kind break for yourself.",
        "CALM": "You look grounded today. Protect this calm with a short pause in the evening.",
        "STRESSED": "Today feels heavy. A 5-minute breathing break and one supportive message can help.",
        "SAD": "You are carrying a lot. Rest and connection can be your medicine today.",
        "TIRED": "Fatigue is showing up. Hydrate, rest, and keep goals very small today.",
    }.get(mood, "You are showing up for yourself. That consistency matters.")
    return JsonResponse({"insight": msg})


@csrf_exempt
def checkin_emotion_history(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = list(_checkins_col().find({"user_id": user["id"]}).sort([("entryDate", -1)]).limit(7))
    out = []
    for r in rows:
        emotion = r.get("bertDetectedEmotion") or r.get("mood") or "NEUTRAL"
        out.append(
            {
                "date": r.get("entryDate"),
                "emotion": emotion,
                "confidence": r.get("bertConfidence") if r.get("bertConfidence") is not None else 0.75,
                "nestiMessage": r.get("bertNestiMessage") or "Nesti heard your check-in.",
            }
        )
    return JsonResponse(out, safe=False)


@csrf_exempt
def dashboard_summary(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    entries = _entries_for_user(user["id"])
    today = _today_str()
    # Prefer the latest updated row for today when historical duplicates exist.
    today_entry = _checkins_col().find_one(
        {"user_id": user["id"], "entryDate": today},
        sort=[("updatedAt", -1), ("_id", -1)],
    ) or next((e for e in entries if e.get("entryDate") == today), None)

    streak = 0
    cursor = date.today()
    by_day = {e.get("entryDate") for e in entries}
    while cursor.isoformat() in by_day:
        streak += 1
        cursor = cursor - timedelta(days=1)

    mood = (today_entry.get("mood") if today_entry else None) or (
        entries[0].get("mood") if entries else "NEUTRAL"
    )

    return JsonResponse(
        {
            "streak": streak,
            "moodAura": mood,
            "sleepLogged": bool(today_entry and today_entry.get("sleepQuality")),
            "moodLogged": bool(today_entry and today_entry.get("mood")),
            "activityLogged": bool(today_entry and today_entry.get("activity")),
            "dietLogged": bool(today_entry and today_entry.get("diet")),
            "todayMood": today_entry.get("mood") if today_entry else None,
            "nestiStatus": "You're tending to yourself beautifully today." if today_entry else "Your circle is waiting for your gentle check-in.",
            "todayEntry": {
                "sleepQuality": today_entry.get("sleepQuality"),
                "mood": today_entry.get("mood"),
                "activity": today_entry.get("activity"),
                "diet": today_entry.get("diet"),
            } if today_entry else None,
        }
    )


@csrf_exempt
def dashboard_suggestion(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    latest = _latest_checkin(user["id"]) or {}
    mood = (latest.get("mood") or "NEUTRAL").upper()
    suggestion = {
        "STRESSED": "Take a 10-minute pause, hydrate, and ask for one small support today.",
        "SAD": "Try sunlight, warm tea, and one check-in with someone you trust.",
        "TIRED": "Protect your rest window tonight and keep tasks intentionally light.",
        "HAPPY": "Capture this momentum with a short walk and one gratitude note.",
        "CALM": "Your calm is strength. Preserve it with gentle boundaries today.",
    }.get(mood, "One mindful breath and one kind choice can reset your day.")
    return JsonResponse({"suggestion": suggestion})


@csrf_exempt
def dashboard_ml_insights(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = _entries_for_user(user["id"])
    notes_count = sum(1 for r in rows if r.get("notes"))
    latest_prediction = _predictions_col().find_one({"user_id": user["id"]}, sort=[("createdAt", -1)])
    if latest_prediction:
        risk_score = float(latest_prediction.get("riskScore", 0.2))
        label = str(latest_prediction.get("riskLevel") or "LOW").upper()
    else:
        risk_score = 0.2
        if rows:
            stressed = sum(1 for r in rows[:7] if (r.get("mood") or "").upper() in {"STRESSED", "SAD"})
            risk_score = min(0.95, stressed / 7)
        label = "HIGH" if risk_score >= 0.6 else "MEDIUM" if risk_score >= 0.35 else "LOW"
    return JsonResponse(
        {
            "risk_prediction": {
                "risk_level": label,
                "risk_score": round(risk_score, 2),
                "risk_label": label,
                "prediction_message": "Nesti suggests gentle support and consistent routines.",
                "alert_family": label == "HIGH",
                "top_risk_factors": ["recent stress", "low recovery"],
                "recommendations": ["Take a short mindful break", "Message your support circle"],
            },
            "topic_insights": {
                "topics": [],
                "dominant_topic": None,
                "insight_message": "Keep journaling to unlock richer topic insights.",
            },
            "notes_logged_count": notes_count,
        }
    )


@csrf_exempt
def care_pulse_latest(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    pulse = _care_pulses_col().find_one({"receiver_id": user["id"]}, sort=[("sentAt", -1)])
    if not pulse:
        return JsonResponse(None, safe=False)
    return JsonResponse(
        {
            "id": pulse.get("id"),
            "message": pulse.get("message"),
            "sentAt": pulse.get("sentAt"),
            "read": bool(pulse.get("read", False)),
        }
    )


@csrf_exempt
def care_pulse_inbox(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = list(_care_pulses_col().find({"receiver_id": user["id"]}).sort([("sentAt", -1)]))
    return JsonResponse(
        [
            {
                "id": r.get("id"),
                "message": r.get("message"),
                "sentAt": r.get("sentAt"),
                "read": bool(r.get("read", False)),
            }
            for r in rows
        ],
        safe=False,
    )


@csrf_exempt
def care_pulse_send(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)

    payload = _loads_body(request)
    doc = {
        "id": _next_id("care_pulses"),
        "sender_id": user["id"],
        "receiver_id": mother["id"],
        "goalText": _build_ai_gentle_goal(mother, latest, ml=ml),
        "sentAt": _now_iso(),
        "read": False,
        "mlRiskScore": ml.get("riskScore"),
        "mlRiskLevel": ml.get("riskLevel"),
    }
    _care_pulses_col().insert_one(doc)
    _create_notification(mother["id"], "CARE_PULSE", "Family love", "Your family is thinking of you.")
    return JsonResponse(_strip_mongo_id(doc))


@csrf_exempt
def family_mom_summary(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse(
            {
                "moodEmoji": "🌿",
                "moodLabel": "—",
                "last7Scores": [],
                "statusMessage": "Mom hasn't linked yet 🌿",
                "statusTone": "neutral",
            }
        )
    p = _user_privacy(mother["id"])
    if p.get("privacyLevel") == "PRIVATE":
        return JsonResponse(
            {
                "moodEmoji": "🔒",
                "moodLabel": "Private",
                "last7Scores": [],
                "statusMessage": "Mom's wellness is private — you can still send love 💕",
                "statusTone": "private",
            }
        )

    rows = list(_checkins_col().find({"user_id": mother["id"]}).sort([("entryDate", -1)]).limit(7))
    today = rows[0] if rows else None
    mood = (today or {}).get("mood")
    emoji = "🌿"
    if mood in {"HAPPY", "CALM"}:
        emoji = "🌸"
    elif mood in {"STRESSED", "SAD"}:
        emoji = "💜"
    elif mood == "TIRED":
        emoji = "😴"

    scores = []
    for r in reversed(rows):
        m = (r.get("mood") or "").upper()
        scores.append(1.0 if m in {"HAPPY", "CALM"} else 0.3 if m in {"STRESSED", "SAD"} else 0.6)

    tone = "neutral"
    msg = "Mom is taking it one day at a time 🌱"
    if mood in {"STRESSED", "SAD"}:
        tone = "alert"
        msg = "Mom might need some love today 💕"
    elif mood in {"HAPPY", "CALM"}:
        tone = "good"
        msg = "Mom is flourishing! 🌸"

    goal_progress = _goal_progress_for_mother(mother["id"])
    if goal_progress["total"] > 0:
        msg = f"{msg} | Goals: {goal_progress['completed']}/{goal_progress['total']} completed"

    return JsonResponse(
        {
            "moodEmoji": emoji,
            "moodLabel": mood or "No log today",
            "last7Scores": scores,
            "statusMessage": msg,
            "statusTone": tone,
            "goalProgress": goal_progress,
        }
    )


@csrf_exempt
def family_mom_calendar(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"days": []})
    p = _user_privacy(mother["id"])
    if not p.get("shareCalendar", True) or p.get("privacyLevel") in {"PRIVATE", "SUMMARY"}:
        return JsonResponse({"days": []})

    rows = list(_checkins_col().find({"user_id": mother["id"]}).sort([("entryDate", -1)]).limit(30))
    by_date = {r.get("entryDate"): r for r in rows}
    days = []
    d = date.today() - timedelta(days=29)
    while d <= date.today():
        ds = d.isoformat()
        entry = by_date.get(ds)
        days.append(
            {
                "date": ds,
                "moodKey": _to_local_mood_key((entry or {}).get("mood")),
                "hasEntry": entry is not None,
            }
        )
        d += timedelta(days=1)
    return JsonResponse({"days": days})


@csrf_exempt
def family_mom_ml_risk(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"showAlert": False, "message": "Link to mom first"})

    rows = list(_checkins_col().find({"user_id": mother["id"]}).sort([("entryDate", -1)]).limit(7))
    stressed = sum(1 for r in rows if (r.get("mood") or "").upper() in {"STRESSED", "SAD"})
    score = round(stressed / 7 if rows else 0.0, 2)
    show = score >= 0.5
    return JsonResponse(
        {
            "showAlert": show,
            "risk_prediction": {
                "risk_level": "HIGH" if show else "LOW",
                "risk_score": score,
                "risk_label": "HIGH" if show else "LOW",
                "alert_family": show,
            },
            "message": "Your mother may be under severe stress right now." if show else "No high-risk signal right now.",
        }
    )


@csrf_exempt
def family_mom_care_guide(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse(
            {
                "moodEmoji": "🌿",
                "moodLabel": "—",
                "wellnessLevel": "unknown",
                "moodTrend": "stable",
                "trendDescription": "Link to mom to get support guidance",
                "doDos": ["Link to mom first"],
                "dontDos": [],
                "suggestions": [],
                "personalCareTip": "Show up with kindness and consistency 💛",
            }
        )

    latest = _latest_checkin(mother["id"]) or {}
    mood = (latest.get("mood") or "NEUTRAL").upper()
    low = mood in {"STRESSED", "SAD"}
    goal_progress = _goal_progress_for_mother(mother["id"])
    return JsonResponse(
        {
            "moodEmoji": "💜" if low else "🌸",
            "moodLabel": mood,
            "wellnessLevel": "low" if low else "good",
            "moodTrend": "stable",
            "trendDescription": (
                f"Mood trend dipped this week; goals done: {goal_progress['completed']}/{goal_progress['total']}"
                if low
                else f"Mood appears steady. Goals done: {goal_progress['completed']}/{goal_progress['total']}"
            ),
            "doDos": ["Do a short check-in", "Offer one concrete help"],
            "dontDos": ["Avoid advice-first replies", "Avoid too many questions"],
            "suggestions": [
                {"title": "Send a Care Pulse", "description": "Keep it short and kind", "emoji": "❤️", "actionType": "care_pulse"},
                {
                    "title": "Assign AI Gentle Goal",
                    "description": "Create one mood-aware task for mom",
                    "emoji": "🌼",
                    "actionType": "assign_ai_goal",
                },
            ],
            "personalCareTip": "Small, consistent support helps a lot.",
            "goalProgress": goal_progress,
        }
    )


@csrf_exempt
def family_mom_inbox(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    if user.get("role") != "MOTHER":
        return JsonResponse([], safe=False)

    notes = list(_db()["love_notes"].find({"receiver_id": user["id"]}).sort([("sentAt", -1)]))
    voices = list(_db()["voice_hugs"].find({"receiver_id": user["id"]}).sort([("sentAt", -1)]))
    pulses = list(_care_pulses_col().find({"receiver_id": user["id"]}).sort([("sentAt", -1)]))

    users = _users_col()

    items = []
    for n in notes:
        sender = users.find_one({"_id": ObjectId(n["sender_id"])}) if n.get("sender_id") else None
        items.append(
            {
                "kind": "NOTE",
                "id": n.get("id"),
                "senderName": (sender or {}).get("name", "Family"),
                "content": n.get("content", ""),
                "date": n.get("sentAt"),
                "audioUrl": None,
            }
        )
    for v in voices:
        sender = users.find_one({"_id": ObjectId(v["sender_id"])}) if v.get("sender_id") else None
        items.append(
            {
                "kind": "VOICE",
                "id": v.get("id"),
                "senderName": (sender or {}).get("name", "Family"),
                "content": "Voice message",
                "date": v.get("sentAt"),
                "audioUrl": v.get("audioUrl"),
            }
        )
    for p in pulses:
        sender = users.find_one({"_id": ObjectId(p["sender_id"])}) if p.get("sender_id") else None
        items.append(
            {
                "kind": "PULSE",
                "id": p.get("id"),
                "senderName": (sender or {}).get("name", "Family"),
                "content": p.get("message", ""),
                "date": p.get("sentAt"),
                "audioUrl": None,
            }
        )

    items.sort(key=lambda x: x.get("date") or "", reverse=True)
    return JsonResponse(items, safe=False)


@csrf_exempt
def family_archive(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    notes = list(_db()["love_notes"].find({"sender_id": user["id"]}).sort([("sentAt", -1)]))
    pulses = list(_care_pulses_col().find({"sender_id": user["id"]}).sort([("sentAt", -1)]))
    voices = list(_db()["voice_hugs"].find({"sender_id": user["id"]}).sort([("sentAt", -1)]))

    items = []
    for n in notes:
        items.append({"kind": "NOTE", "id": n.get("id"), "preview": (n.get("content") or "")[:80], "date": n.get("sentAt"), "audioUrl": None})
    for p in pulses:
        items.append({"kind": "PULSE", "id": p.get("id"), "preview": (p.get("message") or "")[:80], "date": p.get("sentAt"), "audioUrl": None})
    for v in voices:
        items.append({"kind": "VOICE", "id": v.get("id"), "preview": "Voice message", "date": v.get("sentAt"), "audioUrl": v.get("audioUrl")})

    items.sort(key=lambda x: x.get("date") or "", reverse=True)
    return JsonResponse(items, safe=False)


@csrf_exempt
def gentle_goal_assign(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)
    payload = _loads_body(request)
    latest = _latest_checkin(mother["id"]) or {}
    ml = ml_mood_signal(mother["id"], latest)
    requested_text = (payload.get("goalText") or "").strip()
    use_ai = bool(payload.get("useAi", False)) or not requested_text
    goal_text = build_ai_gentle_goal(mother, latest, requested_text if requested_text else None, ml=ml) if use_ai else requested_text

    goal = {
        "id": _next_id("goals"),
        "assignedBy": user["id"],
        "assignedTo": mother["id"],
        "goalText": goal_text,
        "goalSource": "AI" if use_ai else "MANUAL",
        "mlRiskScore": ml.get("riskScore") if use_ai else None,
        "mlRiskLevel": ml.get("riskLevel") if use_ai else None,
        "completed": False,
        "assignedAt": _now_iso(),
        "completedAt": None,
    }
    _goals_col().insert_one(goal)
    _create_notification(mother["id"], "GENTLE_GOAL", "Gentle goal", "A gentle goal from your family.")
    return JsonResponse(_strip_mongo_id(goal))


@csrf_exempt
def gentle_goal_assign_ai(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)

    latest = _latest_checkin(mother["id"]) or {}
    ml = ml_mood_signal(mother["id"], latest)
    mood = (latest.get("mood") or "NEUTRAL").upper()
    goal_text = build_ai_gentle_goal(mother, latest, None, ml=ml)
    goal = {
        "id": _next_id("goals"),
        "assignedBy": user["id"],
        "assignedTo": mother["id"],
        "goalText": goal_text,
        "goalSource": "AI",
        "goalReason": f"mood:{mood}",
        "mlRiskScore": ml.get("riskScore"),
        "mlRiskLevel": ml.get("riskLevel"),
        "completed": False,
        "assignedAt": _now_iso(),
        "completedAt": None,
    }
    _goals_col().insert_one(goal)
    _create_notification(mother["id"], "GENTLE_GOAL", "Gentle goal", "A new AI gentle goal was assigned.")
    return JsonResponse(_strip_mongo_id(goal))


@csrf_exempt
def gentle_goal_active(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = list(_goals_col().find({"assignedTo": user["id"], "completed": False}).sort([("assignedAt", -1)]))
    return JsonResponse([_strip_mongo_id(r) for r in rows], safe=False)


@csrf_exempt
def gentle_goal_complete(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    goal_id = request.GET.get("goalId")
    try:
        gid = int(goal_id)
    except Exception:
        return JsonResponse({"detail": "Invalid goalId"}, status=400)

    _goals_col().update_one(
        {"id": gid, "assignedTo": user["id"]},
        {"$set": {"completed": True, "completedAt": _now_iso()}},
    )
    return JsonResponse({"ok": True})


@csrf_exempt
def love_note_send(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)
    payload = _loads_body(request)
    note = {
        "id": _next_id("love_notes"),
        "sender_id": user["id"],
        "receiver_id": mother["id"],
        "content": (payload.get("content") or "Thinking of you").strip(),
        "sentAt": _now_iso(),
    }
    _db()["love_notes"].insert_one(note)
    _create_notification(mother["id"], "LOVE_NOTE", "Love note", "A letter from your family.")
    return JsonResponse(_strip_mongo_id(note))


@csrf_exempt
def wellness_together_invite(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)
    payload = _loads_body(request)
    invite = {
        "id": _next_id("wellness_invites"),
        "inviter": user["id"],
        "invitee": mother["id"],
        "message": (payload.get("message") or "Let's connect today 🌿").strip(),
        "sentAt": _now_iso(),
    }
    _db()["wellness_invites"].insert_one(invite)
    _create_notification(mother["id"], "WELLNESS_TOGETHER", "Together", "A shared wellness invite.")
    return JsonResponse(_strip_mongo_id(invite))


@csrf_exempt
def voice_hug_send(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    mother = _find_linked_mother(user)
    if not mother:
        return JsonResponse({"detail": "Link to mom first"}, status=400)

    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"detail": "Missing file"}, status=400)

    uploads_dir = Path(settings.BASE_DIR.parent) / "uploads" / "voices"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{f.name}"
    path = uploads_dir / file_name

    with open(path, "wb") as out:
        for chunk in f.chunks():
            out.write(chunk)

    voice = {
        "id": _next_id("voice_hugs"),
        "sender_id": user["id"],
        "receiver_id": mother["id"],
        "audioUrl": f"/uploads/voices/{file_name}",
        "durationSeconds": int(request.POST.get("durationSeconds", "0") or 0),
        "sentAt": _now_iso(),
    }
    _db()["voice_hugs"].insert_one(voice)
    _create_notification(mother["id"], "VOICE_HUG", "Voice hug", "A voice hug is waiting.")
    return JsonResponse(_strip_mongo_id(voice))


@csrf_exempt
def voice_hug_download(request, voice_id: int):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    doc = _db()["voice_hugs"].find_one({"id": int(voice_id)})
    if not doc:
        return JsonResponse({"detail": "Not found"}, status=404)

    if user["id"] not in {doc.get("sender_id"), doc.get("receiver_id")}:
        return JsonResponse({"detail": "Forbidden"}, status=403)

    p = Path(settings.BASE_DIR.parent) / doc.get("audioUrl", "").lstrip("/")
    if not p.exists() or not p.is_file():
        return JsonResponse({"detail": "File missing"}, status=404)
    return FileResponse(open(p, "rb"), as_attachment=False)


@csrf_exempt
def settings_privacy(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    col = _db()["privacy_settings"]
    if request.method == "GET":
        return JsonResponse(_user_privacy(user["id"]))

    if request.method == "PUT":
        payload = _loads_body(request)
        allowed = {
            "privacyLevel",
            "shareMood",
            "shareSleep",
            "shareActivity",
            "shareCalendar",
            "allowGoals",
            "allowVoice",
        }
        patch = {k: payload[k] for k in payload.keys() if k in allowed}
        col.update_one({"user_id": user["id"]}, {"$set": patch}, upsert=True)
        return JsonResponse(_user_privacy(user["id"]))

    return JsonResponse({"detail": "Method not allowed"}, status=405)


@csrf_exempt
def nesti_history(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = list(_db()["nesti_messages"].find({"user_id": user["id"]}).sort([("timestamp", 1)]))
    return JsonResponse(
        [
            {"role": r.get("role", "ASSISTANT"), "content": r.get("content", ""), "timestamp": r.get("timestamp")}
            for r in rows
        ],
        safe=False,
    )


@csrf_exempt
def nesti_chat(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    payload = _loads_body(request)
    msg = (payload.get("message") or "").strip()
    if not msg:
        return JsonResponse({"detail": "Message required"}, status=400)

    reply = None

    # 1) Try Ollama for richer conversational response.
    reply = _ollama_reply(msg)

    # 2) Fall back to local NLP engine.
    if not reply:
        try:
            reply = TextInsightEngine().analyze(msg).get("recommendation")
        except Exception:
            reply = None

    # 3) Last-resort deterministic reply.
    if not reply:
        reply = _local_nesti_reply(msg)

    try:
        _db()["nesti_messages"].insert_many(
            [
                {"user_id": user["id"], "role": "USER", "content": msg, "timestamp": _now_iso()},
                {"user_id": user["id"], "role": "ASSISTANT", "content": reply, "timestamp": _now_iso()},
            ]
        )
    except Exception:
        # Never fail chat UX due to persistence issues.
        pass

    return JsonResponse({"reply": reply})


@csrf_exempt
def nesti_clear(request):
    if request.method != "DELETE":
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    _db()["nesti_messages"].delete_many({"user_id": user["id"]})
    return JsonResponse({"ok": True})


@csrf_exempt
def reports_weekly(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    since = date.today() - timedelta(days=6)
    rows = list(_checkins_col().find({"user_id": user["id"], "entryDate": {"$gte": since.isoformat()}}))

    sleep_map = {"POOR": 30, "OKAY": 60, "GOOD": 100}
    sleep_scores = [sleep_map.get((r.get("sleepQuality") or "OKAY").upper(), 60) for r in rows]
    avg_sleep = round(sum(sleep_scores) / len(sleep_scores), 1) if sleep_scores else 0

    mood_counts = {}
    for r in rows:
        m = (r.get("mood") or "NEUTRAL").upper()
        mood_counts[m] = mood_counts.get(m, 0) + 1

    return JsonResponse(
        {
            "avgSleepScore": avg_sleep,
            "moodCounts": mood_counts,
            "activeDays": len({r.get("entryDate") for r in rows}),
            "totalDays": 7,
        }
    )


@csrf_exempt
def reports_monthly(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()

    since = date.today() - timedelta(days=29)
    rows = list(_checkins_col().find({"user_id": user["id"], "entryDate": {"$gte": since.isoformat()}}))
    by_day = {r.get("entryDate"): r for r in rows}

    trend = []
    cur = since
    while cur <= date.today():
        ds = cur.isoformat()
        mood = (by_day.get(ds) or {}).get("mood")
        val = 0.5
        if mood in {"HAPPY", "CALM"}:
            val = 1.0
        elif mood in {"STRESSED", "SAD"}:
            val = 0.2
        elif mood == "TIRED":
            val = 0.35
        trend.append({"label": ds, "value": val})
        cur += timedelta(days=1)

    return JsonResponse({"moodTrend": trend})


@csrf_exempt
def reports_ai_insight(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    latest = _latest_checkin(user["id"]) or {}
    mood = (latest.get("mood") or "NEUTRAL").upper()
    text = "Your monthly pattern looks stable. Keep your routines gentle and consistent."
    if mood in {"STRESSED", "SAD"}:
        text = "Recent pattern suggests stress spikes. Protect sleep and ask family for one concrete support this week."
    return JsonResponse({"insight": text})


@csrf_exempt
def family_link(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed"}, status=405)

    user = _auth_user(request)
    if not user:
        return _unauthorized()

    payload = _loads_body(request)
    mother_email = (payload.get("motherEmail") or "").strip().lower()
    if not mother_email:
        return JsonResponse({"detail": "Mother email required"}, status=400)

    from apps.auth_api.services import link_mother_by_email

    try:
        updated_user = link_mother_by_email(user["id"], mother_email)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)

    return JsonResponse(updated_user)


@csrf_exempt
def notifications_all(request):
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    rows = list(_db()["notifications"].find({"user_id": user["id"]}).sort([("createdAt", -1)]).limit(100))
    return JsonResponse(
        [
            {
                "id": r.get("id"),
                "type": r.get("type", "INFO"),
                "title": r.get("title", "Update"),
                "message": r.get("message", ""),
                "read": bool(r.get("read", False)),
                "createdAt": r.get("createdAt"),
            }
            for r in rows
        ],
        safe=False,
    )


@csrf_exempt
def notifications_read(request, notif_id: int):
    if request.method not in {"PATCH", "POST"}:
        return JsonResponse({"detail": "Method not allowed"}, status=405)
    user = _auth_user(request)
    if not user:
        return _unauthorized()
    _db()["notifications"].update_one({"id": int(notif_id), "user_id": user["id"]}, {"$set": {"read": True}})
    return JsonResponse({"ok": True})


def serve_uploaded_file(request, file_path: str):
    full = Path(settings.BASE_DIR.parent) / "uploads" / file_path
    if not full.exists() or not full.is_file():
        return JsonResponse({"detail": "Not found"}, status=404)
    return FileResponse(open(full, "rb"))
