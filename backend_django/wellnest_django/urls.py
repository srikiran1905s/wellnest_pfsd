from django.contrib import admin
from django.conf import settings
from django.http import FileResponse
from django.http import JsonResponse
from django.urls import path, re_path
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import render
from strawberry.django.views import GraphQLView
from django.views.generic import TemplateView
import json

from apps.auth_api.jwt_utils import create_token
from graphql_api.schema import schema
from db.mongo import mongo_db
from apps.wellness.rest_api import (
    checkin_emotion_history,
    checkin_insight,
    checkin_save,
    dashboard_ml_insights,
    dashboard_summary,
    dashboard_suggestion,
    care_pulse_inbox,
    care_pulse_latest,
    care_pulse_send,
    family_archive,
    family_link,
    family_mom_calendar,
    family_mom_care_guide,
    family_mom_inbox,
    family_mom_ml_risk,
    family_mom_summary,
    gentle_goal_active,
    gentle_goal_assign,
    gentle_goal_assign_ai,
    gentle_goal_complete,
    love_note_send,
    nesti_chat,
    nesti_clear,
    nesti_history,
    notifications_all,
    notifications_read,
    reports_ai_insight,
    reports_monthly,
    reports_weekly,
    serve_uploaded_file,
    settings_privacy,
    voice_hug_download,
    voice_hug_send,
    wellness_together_invite,
)


def health(_: object) -> JsonResponse:
    return JsonResponse({"status": "ok", "service": "wellnest-django-graphql"})


class DebugGraphQLView(GraphQLView):
    graphiql = True


def frontend_asset(_: object, file_path: str):
    safe_path = settings.FRONTEND_STATIC_DIR / "assets" / file_path
    if not safe_path.exists() or not safe_path.is_file():
        return JsonResponse({"detail": "Not found"}, status=404)
    return FileResponse(open(safe_path, "rb"))


def frontend_public_file(_: object, file_path: str):
    safe_path = settings.FRONTEND_STATIC_DIR / file_path
    if not safe_path.exists() or not safe_path.is_file():
        return JsonResponse({"detail": "Not found"}, status=404)
    return FileResponse(open(safe_path, "rb"))


def frontend_index(request):
    demo_user = None
    try:
        db = mongo_db()
        demo_user = db["users"].find_one({"email": "family@gmail.com"})
        if not demo_user:
            demo_user = db["users"].find_one({"role": "FAMILY"})
    except Exception:
        # Keep frontend bootable even when Mongo is unavailable in local/dev setups.
        demo_user = None

    demo_token = None
    demo_user_json = None
    if demo_user:
        demo_token = create_token(str(demo_user["_id"]), demo_user.get("email", ""))
        demo_user_json = json.dumps(
            {
                "id": str(demo_user["_id"]),
                "name": demo_user.get("name", "Family"),
                "email": demo_user.get("email", ""),
                "phone": demo_user.get("phone"),
                "role": demo_user.get("role", "FAMILY"),
                "linkedMotherId": str(demo_user["linked_mother_id"]) if demo_user.get("linked_mother_id") else None,
            }
        )

    return render(request, "index.html", {"demo_token": demo_token, "demo_user_json": demo_user_json})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health),
    path("graphql", csrf_exempt(DebugGraphQLView.as_view(schema=schema))),
    path("api/checkin/save", checkin_save),
    path("api/checkin/insight", checkin_insight),
    path("api/checkin/emotion-history", checkin_emotion_history),
    path("api/dashboard/summary", dashboard_summary),
    path("api/dashboard/suggestion", dashboard_suggestion),
    path("api/dashboard/ml-insights", dashboard_ml_insights),
    path("api/care-pulse/latest", care_pulse_latest),
    path("api/care-pulse/inbox", care_pulse_inbox),
    path("api/care-pulse/send", care_pulse_send),
    path("api/family/mom-summary", family_mom_summary),
    path("api/family/mom-calendar", family_mom_calendar),
    path("api/family/mom-ml-risk", family_mom_ml_risk),
    path("api/family/mom-care-guide", family_mom_care_guide),
    path("api/family/mom-inbox", family_mom_inbox),
    path("api/family/archive", family_archive),
    path("api/family/link", family_link),
    path("api/gentle-goal/assign", gentle_goal_assign),
    path("api/gentle-goal/assign-ai", gentle_goal_assign_ai),
    path("api/gentle-goal/active", gentle_goal_active),
    path("api/gentle-goal/complete", gentle_goal_complete),
    path("api/love-note/send", love_note_send),
    path("api/wellness-together/invite", wellness_together_invite),
    path("api/voice-hug/send", voice_hug_send),
    path("api/voice-hug/<int:voice_id>/download", voice_hug_download),
    path("api/settings/privacy", settings_privacy),
    path("api/nesti/history", nesti_history),
    path("api/nesti/chat", nesti_chat),
    path("api/nesti/clear", nesti_clear),
    path("api/reports/weekly", reports_weekly),
    path("api/reports/monthly", reports_monthly),
    path("api/reports/ai-insight", reports_ai_insight),
    path("api/notifications/all", notifications_all),
    path("api/notifications/read/<int:notif_id>", notifications_read),
    re_path(r"^uploads/(?P<file_path>.+)$", serve_uploaded_file),
    re_path(r"^assets/(?P<file_path>.+)$", frontend_asset),
    path("favicon.ico", frontend_public_file, {"file_path": "favicon.ico"}),
    path("favicon.svg", frontend_public_file, {"file_path": "favicon.svg"}),
    path("robots.txt", frontend_public_file, {"file_path": "robots.txt"}),
    path("placeholder.svg", frontend_public_file, {"file_path": "placeholder.svg"}),
    re_path(r"^(?!graphql|health|admin|api|uploads|static|media).*$", frontend_index),
]
