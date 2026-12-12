from zoneinfo import ZoneInfo

from django.utils import timezone, translation

from apps.accounts.models import UserSession


class UserPreferencesMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        preferences = getattr(request.user, "preferences", None) if request.user.is_authenticated else None
        if preferences is None:
            return self.get_response(request)
        last_touch = request.session.get("last_activity_at", 0)
        now = timezone.now()
        if request.session.session_key and now.timestamp() - last_touch >= 60:
            UserSession.objects.filter(session_id=request.session.session_key).update(last_seen_at=now)
            request.session["last_activity_at"] = now.timestamp()
        with timezone.override(ZoneInfo(preferences.timezone)), translation.override(preferences.language):
            return self.get_response(request)
