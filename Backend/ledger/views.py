from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import Capability, HasCapability
from accounts.responses import failure, success
from common.pagination import StandardPagination
from common.pii import mask_account
from datasets.models import DatasetVersion
from datasets.services import LOCAL_TZ
from organizations.scope import InOrganization

from .models import GoodsReceipt, PurchaseOrderItem, Transaction, Vendor, VendorBankHistory

ORDERING = {"postingDate": "posting_date", "transactionDate": "transaction_date", "amount": "amount", "code": "code"}


def _uuid(params, name):
    value = params.get(name)
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        raise ValidationError({name: "Must be a valid UUID."}) from None


def _date(params, name):
    value = params.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError({name: "Use YYYY-MM-DD."}) from None


def _amount(params, name):
    value = params.get(name)
    if value in (None, ""):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValidationError({name: "Must be a number."}) from None
    if not number.is_finite():
        raise ValidationError({name: "Must be a number."})
    return number


def active_version(request):
    """The requested loaded version, or the organization's most recently loaded one."""
    loaded = DatasetVersion.objects.filter(
        dataset__organization=request.organization, status=DatasetVersion.Status.LOADED
    )
    requested = _uuid(request.query_params, "datasetVersion")
    if requested:
        return loaded.filter(pk=requested).first()
    return loaded.order_by("-loaded_at").first()


def _ref(obj, **fields):
    if obj is None:
        return None
    return {"id": str(obj.pk), **{key: getattr(obj, attr) for key, attr in fields.items()}}


class TransactionRowSerializer(serializers.Serializer):
    def to_representation(self, txn):
        return {
            "id": str(txn.pk),
            "code": txn.code,
            "transactionDate": txn.transaction_date.astimezone(LOCAL_TZ).isoformat(),
            "postingDate": txn.posting_date.astimezone(LOCAL_TZ).isoformat(),
            "amount": str(txn.amount),
            "currency": txn.currency,
            "status": txn.status,
            "paymentMethod": txn.payment_method,
            "glAccount": txn.gl_account,
            "description": txn.description,
            "vendor": _ref(txn.vendor, code="code", name="name"),
            "department": _ref(txn.department, code="code", name="name"),
            "employee": _ref(txn.employee, code="code", name="name"),
            "purchaseOrder": _ref(txn.purchase_order, number="number"),
            "invoice": _ref(txn.invoice, code="code", invoiceNumber="invoice_number"),
            "payment": _ref(txn.payment, reference="reference"),
        }


class LedgerAccess:
    permission_classes = [IsAuthenticated, HasCapability(Capability.INVESTIGATE), InOrganization]


@extend_schema(tags=["transactions"])
class TransactionList(LedgerAccess, generics.ListAPIView):
    serializer_class = TransactionRowSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        version = active_version(self.request)
        if version is None:
            return Transaction.objects.none()
        params = self.request.query_params
        queryset = Transaction.objects.filter(organization=self.request.organization, dataset_version=version)
        vendor = _uuid(params, "vendor")
        if vendor:
            queryset = queryset.filter(vendor_id=vendor)
        department = _uuid(params, "department")
        if department:
            queryset = queryset.filter(department_id=department)
        status = params.get("status", "").strip()[:30]
        if status:
            queryset = queryset.filter(status=status)
        date_from, date_to = _date(params, "dateFrom"), _date(params, "dateTo")
        if date_from:
            queryset = queryset.filter(posting_date__gte=datetime.combine(date_from, time.min, LOCAL_TZ))
        if date_to:
            queryset = queryset.filter(posting_date__lte=datetime.combine(date_to, time.max, LOCAL_TZ))
        amount_min, amount_max = _amount(params, "amountMin"), _amount(params, "amountMax")
        if amount_min is not None:
            queryset = queryset.filter(amount__gte=amount_min)
        if amount_max is not None:
            queryset = queryset.filter(amount__lte=amount_max)
        search = params.get("search", "").strip()[:100]
        if search:
            vendors = Vendor.objects.filter(dataset_version=version, name__icontains=search).values("pk")
            queryset = queryset.filter(
                Q(code__icontains=search) | Q(description__icontains=search) | Q(vendor_id__in=vendors)
            )
        ordering = params.get("ordering", "")
        key = ORDERING.get(ordering.removeprefix("-"), "posting_date")
        direction = "" if ordering and not ordering.startswith("-") and ordering.removeprefix("-") in ORDERING else "-"
        return queryset.order_by(f"{direction}{key}", "code")

    def list(self, request, *args, **kwargs):
        # Paginate the ledger before fetching wide related rows. The count and sort stay on ledger rows.
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset.values_list("pk", flat=True))
        records = (
            Transaction.objects.filter(organization=request.organization)
            .select_related("vendor", "department", "employee", "purchase_order", "invoice", "payment")
            .in_bulk(page)
        )
        serializer = self.get_serializer([records[pk] for pk in page if pk in records], many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        summary="List transactions in the active dataset version",
        parameters=[
            OpenApiParameter("datasetVersion", OpenApiTypes.UUID),
            OpenApiParameter("vendor", OpenApiTypes.UUID),
            OpenApiParameter("department", OpenApiTypes.UUID),
            OpenApiParameter("status", OpenApiTypes.STR),
            OpenApiParameter("dateFrom", OpenApiTypes.DATE),
            OpenApiParameter("dateTo", OpenApiTypes.DATE),
            OpenApiParameter("amountMin", OpenApiTypes.NUMBER),
            OpenApiParameter("amountMax", OpenApiTypes.NUMBER),
            OpenApiParameter("search", OpenApiTypes.STR),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=[*ORDERING, *(f"-{k}" for k in ORDERING)]),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


@extend_schema(tags=["transactions"])
class TransactionFilters(LedgerAccess, APIView):
    @extend_schema(summary="Filter options for the active dataset version", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        version = active_version(request)
        if version is None:
            return success("Filters", {"datasetVersion": None, "vendors": [], "departments": [], "statuses": []})
        rows = Transaction.objects.filter(organization=request.organization, dataset_version=version)
        vendors = (
            rows.exclude(vendor=None)
            .values("vendor_id", "vendor__code", "vendor__name")
            .distinct()
            .order_by("vendor__name")
        )
        departments = (
            rows.values("department_id", "department__code", "department__name").distinct().order_by("department__code")
        )
        return success(
            "Filters",
            {
                "datasetVersion": {"id": str(version.pk), "label": str(version)},
                "vendors": [
                    {"id": str(v["vendor_id"]), "code": v["vendor__code"], "name": v["vendor__name"]} for v in vendors
                ],
                "departments": [
                    {"id": str(d["department_id"]), "code": d["department__code"], "name": d["department__name"]}
                    for d in departments
                ],
                "statuses": sorted(rows.values_list("status", flat=True).distinct()),
            },
        )


@extend_schema(tags=["transactions"])
class TransactionDetail(LedgerAccess, APIView):
    @extend_schema(
        summary="A transaction with its related PO, receipts, invoice, payment and vendor",
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, transaction_id):
        txn = (
            Transaction.objects.filter(organization=request.organization, pk=transaction_id)
            .select_related(
                "vendor",
                "department",
                "employee",
                "approver",
                "purchase_order__requester",
                "purchase_order__approver",
                "invoice",
                "payment",
            )
            .first()
        )
        if txn is None:
            return failure("Transaction not found.", status=404)
        body = TransactionRowSerializer(txn).data
        body["approver"] = _ref(txn.approver, code="code", name="name")
        po = txn.purchase_order
        if po:
            body["purchaseOrder"] = {
                "id": str(po.pk),
                "number": po.number,
                "poDate": po.po_date,
                "totalAmount": str(po.total_amount),
                "currency": po.currency,
                "status": po.status,
                "requester": _ref(po.requester, code="code", name="name"),
                "approver": _ref(po.approver, code="code", name="name"),
                "items": [
                    {
                        "lineNumber": i.line_number,
                        "description": i.description,
                        "quantity": str(i.quantity),
                        "unitPrice": str(i.unit_price),
                        "amount": str(i.amount),
                    }
                    for i in PurchaseOrderItem.objects.filter(purchase_order=po).order_by("line_number")
                ],
                "receipts": [
                    {
                        "number": g.number,
                        "receivedDate": g.received_date,
                        "quantityReceived": str(g.quantity_received),
                        "status": g.status,
                    }
                    for g in GoodsReceipt.objects.filter(purchase_order=po).order_by("received_date")
                ],
            }
        invoice = txn.invoice
        if invoice:
            body["invoice"] = {
                "id": str(invoice.pk),
                "code": invoice.code,
                "invoiceNumber": invoice.invoice_number,
                "invoiceDate": invoice.invoice_date,
                "amount": str(invoice.amount),
                "taxAmount": str(invoice.tax_amount),
                "currency": invoice.currency,
                "status": invoice.status,
            }
        payment = txn.payment
        if payment:
            body["payment"] = {
                "id": str(payment.pk),
                "reference": payment.reference,
                "paymentDate": payment.payment_date,
                "amount": str(payment.amount),
                "currency": payment.currency,
                "method": payment.method,
                "bankAccount": mask_account(payment.bank_account) if payment.bank_account else "",
            }
        vendor = txn.vendor
        if vendor:
            body["vendor"] = {
                "id": str(vendor.pk),
                "code": vendor.code,
                "name": vendor.name,
                "gstin": vendor.gstin,
                "city": vendor.city,
                "kycStatus": vendor.kyc_status,
                "onboardedOn": vendor.onboarded_on,
                "bankHistory": [
                    {
                        "accountNumber": mask_account(b.account_number),
                        "ifsc": b.ifsc,
                        "bankName": b.bank_name,
                        "effectiveFrom": b.effective_from,
                        "verified": b.verified,
                    }
                    for b in VendorBankHistory.objects.filter(vendor=vendor).order_by("effective_from")
                ],
            }
        return success("Transaction", body)
