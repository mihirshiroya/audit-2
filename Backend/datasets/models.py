from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone

from organizations.models import Organization


class Dataset(models.Model):
    class SourceSystem(models.TextChoices):
        GENERIC = "generic", "Generic CSV"
        SAP = "sap", "SAP export (simulated)"
        ORACLE = "oracle", "Oracle export (simulated)"
        DYNAMICS = "dynamics", "Dynamics export (simulated)"
        TALLY = "tally", "Tally export (simulated)"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="datasets")
    name = models.CharField(max_length=200)
    source_system = models.CharField(max_length=16, choices=SourceSystem.choices, default=SourceSystem.GENERIC)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "-created_at"], name="datasets_org_created_idx")]

    def __str__(self):
        return self.name


class DatasetVersion(models.Model):
    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        VALIDATED = "validated", "Validated"
        REJECTED = "rejected", "Rejected"
        LOADED = "loaded", "Loaded"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    dataset = models.ForeignKey(Dataset, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.UPLOADED)
    profile = models.JSONField(default=dict, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    validated_at = models.DateTimeField(null=True, blank=True)
    loaded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["dataset", "-number"]
        constraints = [models.UniqueConstraint(fields=["dataset", "number"], name="datasets_version_number_unique")]

    def __str__(self):
        return f"{self.dataset.name} v{self.number}"


class DatasetFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    version = models.ForeignKey(DatasetVersion, on_delete=models.CASCADE, related_name="files")
    kind = models.CharField(max_length=32)
    original_name = models.CharField(max_length=255)
    # Relative path inside PRIVATE_UPLOAD_ROOT. Uploads are never served over HTTP.
    stored_path = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    columns = models.JSONField(default=list)
    row_count = models.PositiveIntegerField(default=0)
    column_mapping = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["version", "kind"]
        constraints = [models.UniqueConstraint(fields=["version", "kind"], name="datasets_file_kind_unique")]

    def __str__(self):
        return f"{self.kind}.csv"
