from rest_framework import serializers

from .email_addresses import normalize_legacy_email


def name_field():
    return serializers.RegexField(
        r"^[a-zA-Z\s]+$",
        min_length=2,
        max_length=50,
        error_messages={"invalid": "Use only letters and spaces."},
    )


def new_password_field():
    return serializers.RegexField(
        r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])",
        min_length=8,
        max_length=4096,
        trim_whitespace=False,
        write_only=True,
        error_messages={
            "invalid": (
                "Password must contain at least one uppercase letter, one lowercase "
                "letter, one number and one special character (@$!%*?&)."
            ),
        },
    )


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(
        max_length=254,
        error_messages={"invalid": "Please provide a valid email address."},
    )

    def validate_email(self, value):
        return value.lower()


class LoginSerializer(EmailSerializer):
    password = serializers.CharField(max_length=4096, trim_whitespace=False, write_only=True)


class AccountEmailSerializer(EmailSerializer):
    def validate_email(self, value):
        email = normalize_legacy_email(value)
        if email is None:
            raise serializers.ValidationError("Please provide a valid email address.")
        return email


class RegistrationSerializer(AccountEmailSerializer):
    password = serializers.CharField(min_length=8, max_length=4096, trim_whitespace=False, write_only=True)
    firstName = name_field()
    lastName = name_field()


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=255, write_only=True)


class ResetPasswordSerializer(TokenSerializer):
    password = new_password_field()


class ChangePasswordSerializer(serializers.Serializer):
    currentPassword = serializers.CharField(max_length=4096, trim_whitespace=False, write_only=True)
    newPassword = new_password_field()


class ProfileSerializer(AccountEmailSerializer):
    firstName = name_field()
    lastName = name_field()
