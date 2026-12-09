from django.urls import path

from . import user_views

urlpatterns = [
    path("api/users", user_views.list_users, name="user-list"),
    path("api/users/stats", user_views.user_stats, name="user-stats"),
    path("api/users/me/sessions", user_views.list_sessions, name="session-list"),
    path(
        "api/users/me/sessions/<str:session_id>",
        user_views.revoke_session,
        name="session-revoke",
    ),
    path("api/users/<str:user_id>", user_views.user_detail, name="user-detail"),
    path(
        "api/users/<str:user_id>/activate",
        user_views.set_user_active,
        {"active": True},
        name="user-activate",
    ),
    path(
        "api/users/<str:user_id>/deactivate",
        user_views.set_user_active,
        {"active": False},
        name="user-deactivate",
    ),
    path("api/users/<str:user_id>/role", user_views.update_user_role, name="user-role"),
]
