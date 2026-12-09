from datetime import timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from common.schema import documented

from .auth_mail import prepare_email_change, send_verification_email
from .models import RefreshSession, User
from .responses import failure, success, user_payload
from .sessions import (
    active_session_count,
    clear_session_cookies,
    current_session,
    revoke_all_sessions,
    revoke_session_id,
)

USER_LIST_ORDERINGS = {
    "name": ("first_name", "last_name", "pk"),
    "-name": ("-first_name", "-last_name", "-pk"),
    "role": ("role", "first_name", "last_name", "pk"),
    "-role": ("-role", "first_name", "last_name", "pk"),
    "createdAt": ("created_at", "pk"),
    "-createdAt": ("-created_at", "-pk"),
}


class IsAccountAdmin(BasePermission):
    message = "Insufficient permissions"

    def has_permission(self, request, view):
        return request.user.role == User.Role.ADMIN


class UserListQuery(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(min_value=1, default=10)
    search = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False, allow_blank=True)
    provider = serializers.ChoiceField(choices=User.Provider.choices, required=False, allow_blank=True)
    verified = serializers.BooleanField(required=False)
    ordering = serializers.ChoiceField(choices=list(USER_LIST_ORDERINGS), default="-createdAt")


class ProfileUpdate(serializers.Serializer):
    firstName = serializers.CharField(
        source="first_name",
        max_length=User._meta.get_field("first_name").max_length,
        required=False,
    )
    lastName = serializers.CharField(
        source="last_name",
        max_length=User._meta.get_field("last_name").max_length,
        required=False,
    )
    email = serializers.EmailField(max_length=User._meta.get_field("email").max_length, required=False)

    def validate_email(self, value):
        return value.lower()


class AdminUserUpdate(ProfileUpdate):
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)
    isActive = serializers.BooleanField(source="is_active", required=False)


class UserRoleUpdate(serializers.Serializer):
    role = serializers.ChoiceField(choices=User.Role.choices)


def _get_user(user_id, *, for_update=False):
    users = User.objects.all()
    if for_update:
        users = users.select_for_update()
    try:
        return users.get(pk=user_id)
    except User.DoesNotExist as error:
        raise NotFound("User not found") from error


def _active_sessions(user):
    return RefreshSession.objects.filter(user=user, revoked_at__isnull=True, expires_at__gt=timezone.now())


@documented("List users (admin)", tags=["users"], parameters=[UserListQuery], operation_id="users_list")
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsAccountAdmin])
def list_users(request):
    query = UserListQuery(data=request.query_params.dict())
    query.is_valid(raise_exception=True)
    filters = query.validated_data

    users = User.objects.order_by(*USER_LIST_ORDERINGS[filters["ordering"]])
    if search := filters.get("search"):
        users = users.filter(
            Q(first_name__icontains=search) | Q(last_name__icontains=search) | Q(email__icontains=search)
        )
    if role := filters.get("role"):
        users = users.filter(role=role)
    if provider := filters.get("provider"):
        users = users.filter(provider=provider)
    if "verified" in filters:
        users = users.filter(is_email_verified=filters["verified"])

    page, limit = filters["page"], filters["limit"]
    offset = (page - 1) * limit
    total_count = users.count()
    results = users[offset : min(offset + limit, total_count)] if offset < total_count else []
    return Response(
        {
            "success": True,
            "data": {
                "users": [user_payload(user) for user in results],
                "pagination": {
                    "currentPage": page,
                    "totalPages": (total_count + limit - 1) // limit,
                    "totalCount": total_count,
                    "limit": limit,
                },
            },
        }
    )


@documented("User statistics (admin)", tags=["users"])
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsAccountAdmin])
def user_stats(request):
    recent_cutoff = timezone.now() - timedelta(days=7)
    groups = list(
        User.objects.values("role", "provider", "is_email_verified", "is_active")
        .annotate(
            user_count=Count("pk"),
            recent_count=Count("pk", filter=Q(created_at__gte=recent_cutoff)),
        )
        .order_by("role", "provider", "is_email_verified", "is_active")
    )
    return Response(
        {
            "success": True,
            "data": {
                "totalUsers": sum(group["user_count"] for group in groups),
                "activeUsers": sum(group["user_count"] for group in groups if group["is_active"]),
                "verifiedUsers": sum(group["user_count"] for group in groups if group["is_email_verified"]),
                "recentUsers": sum(group["recent_count"] for group in groups),
                "breakdown": [
                    {
                        "role": group["role"],
                        "provider": group["provider"],
                        "isEmailVerified": group["is_email_verified"],
                        "isActive": group["is_active"],
                        "_count": group["user_count"],
                    }
                    for group in groups
                ],
            },
        }
    )


@transaction.atomic
def _update_user(request, user_id, is_admin):
    user = _get_user(user_id, for_update=True)
    serializer_class = AdminUserUpdate if is_admin else ProfileUpdate
    serializer = serializer_class(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    changes = serializer.validated_data
    if user_id == request.user.pk:
        if changes.get("is_active") is False:
            return failure("You cannot deactivate your own account")
        if changes.get("role", user.role) != user.role:
            return failure("You cannot change your own role")

    email = changes.get("email")
    email_changed = email is not None and email != user.email.lower()
    if email_changed:
        email_in_use = User.objects.filter(email__iexact=email).exclude(pk=user_id)
        if email_in_use.exists():
            return failure("Email already in use")
        token, verification_changes = prepare_email_change(user)
        changes.update(verification_changes)

    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        try:
            with transaction.atomic():
                user.save(update_fields=[*changes, "updated_at"])
        except IntegrityError:
            if email_changed and email_in_use.exists():
                return failure("Email already in use")
            raise
    if changes.get("is_active") is False:
        revoke_all_sessions(user)
    if email_changed:
        transaction.on_commit(lambda: send_verification_email(user, token))
    return success("User updated successfully", {"user": user_payload(user)})


@documented("Read, update or delete a user", tags=["users"], request=AdminUserUpdate)
@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def user_detail(request, user_id):
    own_account = request.user.pk == user_id
    is_admin = request.user.role == User.Role.ADMIN
    if not own_account and not is_admin:
        return failure("Access denied", status=403)
    if request.method == "PUT":
        return _update_user(request, user_id, is_admin)
    if request.method == "DELETE":
        if own_account and is_admin:
            return failure("You cannot delete your own admin account")
        with transaction.atomic():
            _get_user(user_id, for_update=True).delete()
        response = success("User deleted successfully")
        if own_account:
            clear_session_cookies(response)
        return response

    user = _get_user(user_id)
    return Response(
        {
            "success": True,
            "data": {"user": user_payload(user), "activeDevices": active_session_count(user)},
        }
    )


@documented("Activate or deactivate a user (admin)", tags=["users"])
@api_view(["PATCH"])
@permission_classes([IsAuthenticated, IsAccountAdmin])
@transaction.atomic
def set_user_active(request, user_id, active):
    if not active and request.user.pk == user_id:
        return failure("You cannot deactivate your own account")
    user = _get_user(user_id, for_update=True)
    user.is_active = active
    user.save(update_fields=["is_active", "updated_at"])
    if active:
        return success("User activated successfully", {"user": user_payload(user)})
    revoke_all_sessions(user)
    return success("User deactivated successfully", {"user": user_payload(user)})


@documented("Change a user role (admin)", tags=["users"], request=UserRoleUpdate)
@api_view(["PATCH"])
@permission_classes([IsAuthenticated, IsAccountAdmin])
@transaction.atomic
def update_user_role(request, user_id):
    if request.user.pk == user_id:
        return failure("You cannot change your own role")
    user = _get_user(user_id, for_update=True)
    serializer = UserRoleUpdate(data=request.data)
    serializer.is_valid(raise_exception=True)
    user.role = serializer.validated_data["role"]
    user.save(update_fields=["role", "updated_at"])
    return success("User role updated successfully", {"user": user_payload(user)})


@documented("List my active sessions", tags=["users"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_sessions(request):
    sessions = _active_sessions(request.user).order_by("-created_at", "-pk")
    return Response(
        {
            "success": True,
            "data": {
                "sessions": [
                    {
                        "id": str(session.pk),
                        "createdAt": session.created_at,
                        "expiresAt": session.expires_at,
                        "isExpired": False,
                    }
                    for session in sessions
                ]
            },
        }
    )


@documented("Revoke one of my sessions", tags=["users"])
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def revoke_session(request, session_id):
    try:
        session_id = UUID(session_id)
    except ValueError:
        return failure("Session not found", status=404)
    is_current = current_session(request) == session_id
    if not revoke_session_id(request.user, session_id):
        return failure("Session not found", status=404)
    response = success("Session revoked successfully")
    if is_current:
        clear_session_cookies(response)
    return response
