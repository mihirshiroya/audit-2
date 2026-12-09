from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from organizations.scope import InOrganization

from .models import Dataset, DatasetVersion
from .schemas import KINDS
from .services import UploadError, ValidationStateError, create_upload, validate_version


def file_payload(item):
    return {
        "id": str(item.pk),
        "kind": item.kind,
        "originalName": item.original_name,
        "sizeBytes": item.size_bytes,
        "rowCount": item.row_count,
        "columns": item.columns,
        "columnMapping": item.column_mapping,
    }


def version_payload(version, *, detail=False):
    body = {
        "id": str(version.pk),
        "datasetId": str(version.dataset_id),
        "datasetName": version.dataset.name,
        "number": version.number,
        "status": version.status,
        "createdAt": version.created_at,
        "validatedAt": version.validated_at,
        "loadedAt": version.loaded_at,
        "totals": (version.profile or {}).get("totals"),
        "files": [file_payload(item) for item in version.files.all()],
    }
    if detail:
        body["profile"] = version.profile or None
    return body


def dataset_payload(dataset):
    versions = sorted(dataset.versions.all(), key=lambda v: -v.number)
    return {
        "id": str(dataset.pk),
        "name": dataset.name,
        "sourceSystem": dataset.source_system,
        "createdAt": dataset.created_at,
        "versions": [version_payload(version) for version in versions],
    }


class DataAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.UPLOAD_DATA), InOrganization]


@extend_schema(tags=["datasets"])
class DatasetListCreate(DataAccess, APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(summary="List datasets and their versions", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        datasets = (
            Dataset.objects.filter(organization=request.organization)
            .prefetch_related("versions__files")
            .order_by("-created_at")
        )
        return success("Datasets", [dataset_payload(dataset) for dataset in datasets])

    @extend_schema(
        summary="Upload CSV or XLSX files as a new dataset version",
        description=f"Multipart fields: name, sourceSystem, optional datasetId, and files named "
        f"{', '.join(KINDS)} with a .csv or .xlsx extension.",
        request={"multipart/form-data": OpenApiTypes.OBJECT},
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request):
        name = (request.data.get("name") or "").strip()[:200]
        source = request.data.get("sourceSystem") or Dataset.SourceSystem.GENERIC
        if source not in Dataset.SourceSystem.values:
            return failure("Unknown source system.", errors={"sourceSystem": "Unknown source system."})
        dataset = None
        dataset_id = request.data.get("datasetId")
        if dataset_id:
            dataset = Dataset.objects.filter(organization=request.organization, pk=dataset_id).first()
            if dataset is None:
                return failure("Dataset not found.", status=404)
        elif not name:
            return failure("Name is required.", errors={"name": "Give the dataset a name."})
        try:
            version = create_upload(
                organization=request.organization,
                actor=request.user,
                name=name,
                source_system=source,
                files=request.FILES.getlist("files"),
                dataset=dataset,
            )
        except UploadError as error:
            return failure(str(error), errors=error.errors)
        return success("Upload stored", version_payload(version, detail=True), status=201)


def _version_for(request, dataset_id, version_id=None):
    versions = (
        DatasetVersion.objects.filter(dataset__organization=request.organization, dataset_id=dataset_id)
        .select_related("dataset")
        .prefetch_related("files")
    )
    if version_id:
        return versions.filter(pk=version_id).first()
    return versions.order_by("-number").first()


@extend_schema(tags=["datasets"])
class DatasetValidate(DataAccess, APIView):
    parser_classes = [JSONParser]

    @extend_schema(
        summary="Validate a dataset version and load it if it passes",
        description="Body: optional versionId (defaults to the latest) and mapping {kind: {canonical: sourceColumn}}.",
        request=OpenApiTypes.OBJECT,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, dataset_id):
        version_id = request.data.get("versionId")
        try:
            version = _version_for(request, dataset_id, version_id)
        except (ValueError, TypeError):
            version = None
        if version is None:
            return failure("Dataset version not found.", status=404)
        mapping = request.data.get("mapping")
        if mapping is not None and not isinstance(mapping, dict):
            return failure("Mapping must be an object.")
        try:
            version = validate_version(version=version, actor=request.user, mapping=mapping)
        except ValidationStateError as error:
            return failure(str(error), status=409)
        version = _version_for(request, dataset_id, version.pk)
        return success("Validation complete", version_payload(version, detail=True))


@extend_schema(tags=["datasets"])
class DatasetVersionDetail(DataAccess, generics.GenericAPIView):
    @extend_schema(summary="Get a dataset version with its quality profile", responses=OpenApiTypes.OBJECT)
    def get(self, request, dataset_id, version_id):
        version = _version_for(request, dataset_id, version_id)
        if version is None:
            return failure("Dataset version not found.", status=404)
        return success("Dataset version", version_payload(version, detail=True))


@extend_schema(tags=["datasets"])
class DatasetSchema(DataAccess, APIView):
    @extend_schema(summary="Canonical columns for each upload file", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return success(
            "Schema",
            {
                kind: [
                    {"name": c.name, "type": c.type, "required": c.required, "references": c.references}
                    for c in spec["columns"]
                ]
                for kind, spec in KINDS.items()
            },
        )
