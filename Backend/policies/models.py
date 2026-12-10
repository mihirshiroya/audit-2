"""Versioned policy documents and the clauses findings are assessed against (PRD §FR4, §12 Policies)."""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone
from pgvector.django import HnswIndex, VectorField

from organizations.models import Organization

from .embeddings import DIMENSIONS


class Policy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="policies")
    title = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "title"], name="policies_policy_title_unique"),
        ]

    def __str__(self):
        return self.title


class PolicyVersion(models.Model):
    class SourceType(models.TextChoices):
        TXT = "txt", "Text"
        PDF = "pdf", "PDF"
        DOCX = "docx", "Word"

    class Chunking(models.TextChoices):
        CLAUSES = "clauses", "Numbered clauses"
        TOKENS = "tokens", "Token chunks"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    policy = models.ForeignKey(Policy, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    label = models.CharField(max_length=40)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    source_name = models.CharField(max_length=255)
    source_type = models.CharField(max_length=8, choices=SourceType.choices)
    stored_path = models.CharField(max_length=500)
    sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveIntegerField()
    page_count = models.PositiveIntegerField(null=True, blank=True)
    chunking = models.CharField(max_length=8, choices=Chunking.choices)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["policy", "-number"]
        constraints = [
            models.UniqueConstraint(fields=["policy", "number"], name="policies_version_number_unique"),
            models.CheckConstraint(
                condition=models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=models.F("effective_from")),
                name="policies_version_effective_range",
            ),
        ]
        indexes = [models.Index(fields=["policy", "effective_from"], name="policies_version_effective_idx")]

    def __str__(self):
        return f"{self.policy.title} v{self.label}"


class PolicyClause(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    version = models.ForeignKey(PolicyVersion, on_delete=models.CASCADE, related_name="clauses")
    # "3.1" for a numbered clause, "chunk-004" when the document had no numbering.
    clause_id = models.CharField(max_length=32)
    title = models.CharField(max_length=200, blank=True)
    section = models.CharField(max_length=200, blank=True)
    page = models.PositiveIntegerField(null=True, blank=True)
    text = models.TextField()
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["version", "position"]
        constraints = [
            models.UniqueConstraint(fields=["version", "clause_id"], name="policies_clause_id_unique"),
        ]
        indexes = [models.Index(fields=["version", "clause_id"], name="policies_clause_lookup_idx")]

    def __str__(self):
        return f"{self.clause_id} ({self.version_id})"


class ClauseEmbedding(models.Model):
    """One vector per clause and embedding model, searched by cosine distance with an HNSW index (pgvector)."""

    id = models.BigAutoField(primary_key=True)
    clause = models.ForeignKey(PolicyClause, on_delete=models.CASCADE, related_name="embeddings")
    model = models.CharField(max_length=80)
    vector = VectorField(dimensions=DIMENSIONS)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["clause", "model"], name="policies_embedding_clause_model_unique"),
        ]
        indexes = [
            HnswIndex(
                name="policies_embedding_hnsw",
                fields=["vector"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self):
        return f"{self.model} for {self.clause_id}"
