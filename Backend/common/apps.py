from django.apps import AppConfig


class CommonConfig(AppConfig):
    name = "common"
    verbose_name = "Shared services"

    def ready(self):
        # Registers the UTF-8 database check that `migrate` and `check --database default` run.
        from . import checks  # noqa: F401
