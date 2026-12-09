from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView

from accounts.responses import failure, success
from common.pagination import StandardPagination

from .models import Vendor
from .vendor_risk import has_risk_filter, vendor_profile, vendor_rows
from .views import LedgerAccess, active_version

VENDOR_ORDERING = {
    "name": "name",
    "totalPaid": "total_paid",
    "openFindings": "open_findings",
    "riskScore": "top_risk",
    "transactions": "transaction_count",
}


class VendorRowSerializer(serializers.Serializer):
    def to_representation(self, vendor):
        return {
            "id": str(vendor.pk),
            "code": vendor.code,
            "name": vendor.name,
            "city": vendor.city,
            "kycStatus": vendor.kyc_status,
            "onboardedOn": vendor.onboarded_on.isoformat(),
            "transactions": vendor.transaction_count,
            "totalPaid": str(vendor.total_paid),
            "bankChanges": max(vendor.bank_accounts - 1, 0),
            "unverifiedAccounts": vendor.unverified_accounts,
            "openFindings": vendor.open_findings,
            "topRiskScore": vendor.top_risk,
        }


@extend_schema(tags=["vendors"])
class VendorList(LedgerAccess, generics.ListAPIView):
    serializer_class = VendorRowSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        version = active_version(self.request)
        if version is None:
            return Vendor.objects.none()
        params = self.request.query_params
        queryset = vendor_rows(self.request.organization, version)
        kyc = params.get("kycStatus", "")
        if kyc:
            if kyc not in Vendor.KycStatus.values:
                raise ValidationError({"kycStatus": "Unknown KYC status."})
            queryset = queryset.filter(kyc_status=kyc)
        risk = params.get("risk", "")
        if risk and risk != "flagged":
            raise ValidationError({"risk": "Use 'flagged' or leave empty."})
        queryset = has_risk_filter(queryset, risk)
        search = params.get("search", "").strip()[:100]
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(code__iexact=search))
        ordering = params.get("ordering", "")
        key = ordering.removeprefix("-")
        if key in VENDOR_ORDERING:
            order = f"{'-' if ordering.startswith('-') else ''}{VENDOR_ORDERING[key]}"
        else:
            order = "-top_risk"
        return queryset.order_by(order, "name", "pk")

    @extend_schema(
        summary="Vendors in the active dataset version with payment totals and open findings",
        parameters=[
            OpenApiParameter("datasetVersion", OpenApiTypes.UUID),
            OpenApiParameter("kycStatus", OpenApiTypes.STR, enum=Vendor.KycStatus.values),
            OpenApiParameter("risk", OpenApiTypes.STR, enum=["flagged"]),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter(
                "ordering", OpenApiTypes.STR, enum=[*VENDOR_ORDERING, *(f"-{k}" for k in VENDOR_ORDERING)]
            ),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


@extend_schema(tags=["vendors"])
class VendorRisk(LedgerAccess, APIView):
    @extend_schema(
        summary="Vendor history, bank-change timeline, risk indicators and findings",
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, vendor_id):
        vendor = (
            Vendor.objects.filter(organization=request.organization, pk=vendor_id)
            .select_related("dataset_version__dataset")
            .first()
        )
        if vendor is None:
            return failure("Vendor not found.", status=404)
        return success("Vendor risk", vendor_profile(request.organization, vendor))
