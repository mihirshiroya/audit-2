from django.urls import path

from . import google_views

urlpatterns = [
    path("google", google_views.google_start),
    path("google/callback", google_views.google_callback),
    path("google/register-login", google_views.google_register_login),
    path("google/link", google_views.google_link),
    path("google/unlink", google_views.google_unlink),
    path("google/status", google_views.google_status),
]
