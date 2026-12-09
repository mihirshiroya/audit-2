from django.urls import path

from . import auth_views

urlpatterns = [
    path("register", auth_views.register),
    path("login", auth_views.login),
    path("logout", auth_views.logout),
    path("logout-all", auth_views.logout_all),
    path("refresh-token", auth_views.refresh),
    path("verify-email", auth_views.verify_email),
    path("resend-verification", auth_views.resend_verification),
    path("forgot-password", auth_views.forgot_password),
    path("reset-password", auth_views.reset_password),
    path("change-password", auth_views.change_password),
    path("profile", auth_views.profile),
]
