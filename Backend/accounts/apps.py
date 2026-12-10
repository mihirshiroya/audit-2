from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "accounts"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from common import checks  # noqa: F401  registers the UTF-8 database check

        from . import schema  # noqa: F401  registers the OpenAPI auth extension
