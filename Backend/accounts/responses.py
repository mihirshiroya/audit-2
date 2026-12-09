from rest_framework.response import Response


def success(message, data=None, status=200, **extra):
    body = {"success": True, "message": message, **extra}
    if data is not None:
        body["data"] = data
    return Response(body, status=status)


def failure(message, status=400, **extra):
    return Response({"success": False, "message": message, **extra}, status=status)


def user_payload(user):
    return {
        "id": user.pk,
        "email": user.email,
        "firstName": user.first_name,
        "lastName": user.last_name,
        "isEmailVerified": user.is_email_verified,
        "isActive": user.is_active,
        "role": user.role,
        "provider": user.provider,
        "avatar": user.avatar,
        "lastLoginAt": user.last_login,
        "emailVerifiedAt": user.email_verified_at,
        "createdAt": user.created_at,
        "updatedAt": user.updated_at,
    }
