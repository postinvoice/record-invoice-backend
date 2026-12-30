import base64
import hmac
import traceback
from itertools import chain
from apps.organization.sales.models import InvoiceProduct
from django.shortcuts import render
from django.http import HttpResponse
from django.db import connection, router, transaction, IntegrityError
from django.db.models import Sum, Q, F
from django.db.models.functions import TruncDate, TruncMonth
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

# from apps.utils.clients_utils import decrypt_client_data
from django.conf import settings


from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.decorators import action
from xml.sax.saxutils import escape as xml_escape
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework.exceptions import ValidationError

from apps.organization.sales.emails.email_invoice import send_email
from apps.organization.sales.emails.email_quotation import (
    send_email as send_quotation_email,
)


# from apps.organization.purchase.models import PurchaseOrder, Payment as PurchasePayment
from apps.organization.expense.models import Expense

# from apps.account.utils import get_session_encryption_key
from apps.account.models import get_active_organization, Organization
from apps.core.cache import (
    bump_cache_version,
    get_org_or_user_scope,
    make_versioned_key,
    safe_cache_get,
    safe_cache_set,
)
from apps.organization.sales.models import (
    Client,
    Product,
    ProductQR,
    Invoice,
    Payment,
    CreditNote,
    CreditNoteProduct,
    YtoClaim,
    Support,
    get_nepal_fiscal_year,
    get_nepal_fiscal_year_from_ad,
)
from apps.organization.finance.models import Liability, LiabilityPayment
from apps.organization.sales.serializers import (
    SupportSerializer,
    YTOSerializer,
    ClientSerializer,
    ProductSerializer,
    ProductQRSerializer,
    InvoiceSerializer,
    PaymentSerializer,
    CreditNoteSerializer,
    InvoiceProductGetSerializer,
    CreditNoteProductSerializer,
    InvoiceProductSerializer,
)

from datetime import date, timedelta, datetime
import nepali_datetime


def n_days_ago(n):
    return date.today() - timedelta(days=n)


class salesCount(ReadOnlyModelViewSet):
    def list(self, request):
        if not request.user or not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication credentials were not provided."}, status=401
            )

        client = request.query_params.get("client", None)
        from_date = request.query_params.get("from_date", None)
        to_date = request.query_params.get("to_date", None)

        active_org = get_active_organization(request.user, request=request)
        org_filter = Q(organization=active_org) if active_org else Q(user=request.user)

        def get_sales_data(filter_kwargs):
            qs = Invoice.objects.filter(Q(**filter_kwargs) & org_filter)

            return {
                "sales": qs.aggregate(Sum("total_amount"))["total_amount__sum"],
                "sales_count": qs.count(),
            }

        def get_receipts_data(filter_kwargs):
            filter_kwargs_copy = filter_kwargs.copy()
            filter_kwargs_copy.pop("client__id", None)
            if client:
                filter_kwargs_copy["invoice__client_id"] = client

            pay_org_filter = (
                Q(invoice__organization=active_org)
                if active_org
                else Q(invoice__user=request.user)
            )
            qs = Payment.objects.filter(Q(**filter_kwargs_copy) & pay_org_filter)

            return {
                "receipts": qs.aggregate(Sum("amount_paid"))["amount_paid__sum"],
                "receipts_count": qs.count(),
            }

        def get_sales_dues_data(filter_kwargs):
            qs = Invoice.objects.filter(
                Q(**filter_kwargs) & Q(invoice_status="DUE") & org_filter
            )
            return {
                "dues": qs.aggregate(Sum("due_amount"))["due_amount__sum"],
                "dues_count": qs.count(),
            }

        def get_sales_over_dues_data(filter_kwargs):
            qs = Invoice.objects.filter(
                Q(**filter_kwargs) & Q(invoice_status="OVERDUE") & org_filter
            )
            return {
                "over_dues": qs.aggregate(Sum("due_amount"))["due_amount__sum"],
                "over_dues_count": qs.count(),
            }

        def get_nepal_fiscal_year():
            today = nepali_datetime.date.today()
            year = today.year
            if today.month < 4:
                return f"{year - 1}/{str(year)[-2:]}"
            else:
                return f"{year}/{str(year + 1)[-2:]}"

        def client_date_and_fiscal_year_filter(filter_kwargs):
            if client:
                filter_kwargs["client__id"] = client
            return filter_kwargs

        def get_nepali_this_month_bounds():
            import nepali_datetime
            from datetime import timedelta

            today_bs = nepali_datetime.date.today()
            start_bs = nepali_datetime.date(today_bs.year, today_bs.month, 1)

            if today_bs.month == 12:
                next_month = 1
                next_year = today_bs.year + 1
            else:
                next_month = today_bs.month + 1
                next_year = today_bs.year

            end_bs = nepali_datetime.date(next_year, next_month, 1) - timedelta(days=1)
            return start_bs.to_datetime_date(), end_bs.to_datetime_date()

        def get_nepali_fiscal_year_bounds():
            import nepali_datetime
            from datetime import date

            today_bs = nepali_datetime.date.today()
            fy_year = today_bs.year if today_bs.month >= 4 else today_bs.year - 1
            return nepali_datetime.date(fy_year, 4, 1).to_datetime_date(), date.today()

        def get_expense_data(filter_kwargs):
            if client:
                return {
                    "expenses": 0.0,
                    "expenses_count": 0,
                }
            filter_kwargs_copy = filter_kwargs.copy()
            filter_kwargs_copy.pop("client__id", None)
            if "fiscal_year" in filter_kwargs_copy:
                filter_kwargs_copy.pop("fiscal_year")
                if not any(k.startswith("date") for k in filter_kwargs_copy):
                    fy_start, fy_end = get_nepali_fiscal_year_bounds()
                    filter_kwargs_copy["date__date__gte"] = fy_start
                    filter_kwargs_copy["date__date__lte"] = fy_end
            qs = Expense.objects.filter(Q(**filter_kwargs_copy) & org_filter)
            return {
                "expenses": qs.aggregate(Sum("total_amount"))["total_amount__sum"],
                "expenses_count": qs.count(),
            }

        start_of_month, end_of_month = get_nepali_this_month_bounds()

        data = [
            {
                "timeframe": "Today",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date": date.today(),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date": date.today(),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date": date.today(),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date": date.today(),
                        }
                    )
                ),
            },
            {
                "timeframe": "1 Week",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(7),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(7),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(7),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(7),
                        }
                    )
                ),
            },
            {
                "timeframe": "2 Weeks",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(14),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(14),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(14),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(14),
                        }
                    )
                ),
            },
            {
                "timeframe": "Last 30 Days",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(30),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(30),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(30),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(30),
                        }
                    )
                ),
            },
            {
                "timeframe": "3 Months",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(90),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(90),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(90),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(90),
                        }
                    )
                ),
            },
            {
                "timeframe": "6 Months",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(180),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(180),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(180),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(180),
                        }
                    )
                ),
            },
            {
                "timeframe": "1 Year",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(365),
                        }
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(365),
                        }
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "payment_date__date__gt": n_days_ago(365),
                        }
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {
                            "date__date__gt": n_days_ago(365),
                        }
                    )
                ),
            },
            {
                "timeframe": "Fiscal Year",
                **get_sales_data(
                    client_date_and_fiscal_year_filter(
                        {"fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
                **get_expense_data(
                    client_date_and_fiscal_year_filter(
                        {"fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
                **get_receipts_data(
                    client_date_and_fiscal_year_filter(
                        {"invoice__fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {"fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
                **get_sales_dues_data(
                    client_date_and_fiscal_year_filter(
                        {"fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
                **get_sales_over_dues_data(
                    client_date_and_fiscal_year_filter(
                        {"fiscal_year": get_nepal_fiscal_year()}
                    )
                ),
            },
        ]

        if from_date and to_date:
            from_date_cleaned = from_date.replace("/", "-")
            to_date_cleaned = to_date.replace("/", "-")
            from apps.utils import parse_date_range_bs_to_ad

            start_datetime, end_datetime = parse_date_range_bs_to_ad(
                from_date_cleaned, to_date_cleaned
            )

            data.append(
                {
                    "timeframe": "Selected Range",
                    **get_sales_data(
                        client_date_and_fiscal_year_filter(
                            {
                                "date__gte": start_datetime,
                                "date__lte": end_datetime,
                            }
                        )
                    ),
                    **get_expense_data(
                        client_date_and_fiscal_year_filter(
                            {
                                "date__gte": start_datetime,
                                "date__lte": end_datetime,
                            }
                        )
                    ),
                    **get_receipts_data(
                        client_date_and_fiscal_year_filter(
                            {
                                "payment_date__gte": start_datetime,
                                "payment_date__lte": end_datetime,
                            }
                        )
                    ),
                    **get_sales_dues_data(
                        client_date_and_fiscal_year_filter(
                            {
                                "date__gte": start_datetime,
                                "date__lte": end_datetime,
                            }
                        )
                    ),
                    **get_sales_over_dues_data(
                        client_date_and_fiscal_year_filter(
                            {
                                "date__gte": start_datetime,
                                "date__lte": end_datetime,
                            }
                        )
                    ),
                }
            )

        return Response(data)


class ClientView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        if settings.ENABLE_ENCRYPTION:
            if not request.session.get("key_unlocked"):
                return Response(
                    {
                        "error": "Session locked. Please unlock with password first to view encrypted data.",
                        "unlock_required": True,
                    },
                    status=status.HTTP_412_PRECONDITION_FAILED,
                )

        try:
            active_org = get_active_organization(request.user, request=request)
            if pk:
                # Get single client
                if active_org:
                    client = Client.objects.get(id=pk, organization=active_org)
                else:
                    client = Client.objects.get(id=pk, user=request.user)
                # Decrypt the data
                decrypted_data = client.decrypt_for_user(request.user, request=request)
                return Response(
                    decrypted_data,
                    status=status.HTTP_200_OK,
                )
            else:
                # Get all clients
                if active_org:
                    clients = Client.objects.filter(organization=active_org)
                else:
                    clients = Client.objects.filter(user=request.user)
                serializers = ClientSerializer(clients, many=True)
                print(clients, "clients queryset")
                if settings.ENABLE_ENCRYPTION:
                    decrypted_clients = []
                    for client in clients:
                        decrypted_data = client.decrypt_for_user(
                            request.user, request=request
                        )
                        decrypted_clients.append(decrypted_data)

                    return Response(
                        decrypted_clients,
                        status=status.HTTP_200_OK,
                    )
                return Response(
                    serializers.data,
                    status=status.HTTP_200_OK,
                )

        except Client.DoesNotExist:
            return Response(
                {"error": "No Client found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            traceback.print_exc()
            return Response(
                {"error": f"Failed to retrieve clients: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def post(self, request):
        if settings.ENABLE_ENCRYPTION:
            if not request.session.get("key_unlocked"):
                return Response(
                    {
                        "error": "Session locked. Please unlock with password first.",
                        "unlock_required": True,
                    },
                    status=status.HTTP_412_PRECONDITION_FAILED,
                )

        # Handle both single object and array of objects
        data_to_process = request.data
        is_array = isinstance(request.data, list)

        if not is_array:
            data_to_process = [request.data]

        serializer = ClientSerializer(
            data=data_to_process, many=True, context={"request": request}
        )

        if serializer.is_valid():
            instances = []

            try:
                active_org = get_active_organization(request.user, request=request)
                with transaction.atomic():
                    for item_data in serializer.validated_data:
                        item_data["user"] = request.user
                        item_data["organization"] = active_org
                        instance = Client(**item_data)
                        # Pass request instead of password
                        instance.save(request=request)
                        instances.append(instance)

                return Response(
                    serializer.data,
                    status=status.HTTP_201_CREATED,
                )

            except Exception as e:
                return Response(
                    {"error": f"Failed to create clients: {str(e)}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            return Response(
                {"error": "Validation failed", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def patch(self, request, pk=None):
        # Check if session is unlocked
        if settings.ENABLE_ENCRYPTION:
            if not request.session.get("key_unlocked"):
                return Response(
                    {
                        "error": "Session locked. Please unlock with password first.",
                        "unlock_required": True,
                    },
                    status=status.HTTP_401_UNAUTHORIZED,
                )

        try:
            if pk is None:
                raise ValidationError("client_id must be provided to update")

            active_org = get_active_organization(request.user, request=request)
            if active_org:
                client = Client.objects.get(id=pk, organization=active_org)
            else:
                client = Client.objects.get(id=pk, user=request.user)
            serializer = ClientSerializer(client, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save(user=request.user)

            return Response(
                {
                    "error": False,
                    "message": serializer.data,
                    "status": status.HTTP_200_OK,
                },
                status=status.HTTP_200_OK,
            )
        except Client.DoesNotExist:
            return Response(
                {
                    "message": f"Client not found with id {pk}",
                    "status": status.HTTP_404_NOT_FOUND,
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": f"Update failed: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def delete(self, request, pk=None):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            client = Client.objects.get(id=pk, organization=active_org)
        else:
            client = Client.objects.get(id=pk, user=request.user)
        try:
            client.delete()
        except IntegrityError:
            raise ValidationError("This client is linked with invoice")
        return Response("Deleted", status=status.HTTP_200_OK)


class UnlockSessionView(APIView):
    def post(self, request):
        password = request.data.get("password")

        if not password:
            return Response(
                {"error": "Password required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            key_record = UserEncryptionKey.objects.get(user=request.user)
        except ObjectDoesNotExist:
            return Response(
                {"error": "Encryption key not found for user"},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            actual_key = unwrap_key(key_record.wrapped_key, password, key_record.salt)
        except Exception as e:
            return Response(
                {"error": f"Invalid password or decryption failed: {str(e)}"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Store in session
        request.session["encryption_key"] = base64.b64encode(actual_key).decode()
        request.session["key_unlocked"] = True

        return Response(
            {"message": "Session unlocked successfully"},
            status=status.HTTP_200_OK,
        )


class ProductView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        active_org = get_active_organization(request.user, request=request)
        if pk is None:
            scope = get_org_or_user_scope(request.user, active_org)
            cache_key = make_versioned_key("sales_products", scope)
            cached = safe_cache_get(cache_key)
            if cached is not None:
                return Response(cached, status=status.HTTP_200_OK)
            if active_org:
                units = Product.objects.filter(organization=active_org)
            else:
                units = Product.objects.filter(user=request.user)
            if units:
                serializer = ProductSerializer(units, many=True)
                safe_cache_set(cache_key, serializer.data, timeout=300)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    "Product Not Found",
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            try:
                if active_org:
                    unit = Product.objects.get(id=pk, organization=active_org)
                else:
                    unit = Product.objects.get(id=pk, user=request.user)
                serializer = ProductSerializer(unit)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            except Product.DoesNotExist:
                # Raised NotFound exception when the product does not exist
                raise NotFound("Product Not Found")

    def _sync_department_store_purchase_products(self, products, user, active_org):
        """
        In Department Store mode, Purchase Products and Sales Products share the same
        catalog with different purchase_rate (cost price) and rate (selling price).
        Auto-sync each saved sales.Product into purchase.Product using purchase_rate.
        """
        if not active_org or (active_org.business_category or "").strip() != "Department Store":
            return
        try:
            from apps.organization.purchase.models import Product as PurchaseProduct

            for sp in products:
                purchase_price = float(sp.purchase_rate or 0.0)
                existing = PurchaseProduct.objects.filter(
                    organization=active_org, name__iexact=sp.name
                ).first()
                if existing:
                    existing.brand = sp.brand
                    existing.size = (sp.size or "")[:50] or None
                    existing.color = sp.color
                    existing.rate = purchase_price
                    existing.description = sp.description
                    existing.is_vatable = bool(sp.is_vatable)
                    existing.vat_rate = float(sp.vat_rate or 13.0)
                    existing.save()
                else:
                    PurchaseProduct.objects.create(
                        user=user,
                        organization=active_org,
                        name=sp.name[:200],
                        brand=sp.brand,
                        size=(sp.size or "")[:50] or None,
                        color=sp.color,
                        rate=purchase_price,
                        description=sp.description,
                        is_vatable=bool(sp.is_vatable),
                        vat_rate=float(sp.vat_rate or 13.0),
                    )
            bump_cache_version(
                "purchase_products", get_org_or_user_scope(user, active_org)
            )
        except Exception:
            pass

    def _apply_initial_stall_placements(self, raw_items, saved_products, user, active_org):
        if not isinstance(raw_items, list) or not saved_products:
            return
        from decimal import Decimal, InvalidOperation
        from apps.organization.sales.models import (
            InventoryMovement,
            InventoryStock,
            WarehouseStall,
        )

        stalls_qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=user)
        )

        for raw_item, product in zip(raw_items, saved_products):
            if not isinstance(raw_item, dict):
                continue
            raw_stall_qr = str(raw_item.get("initial_stall_qr") or "").strip()
            raw_stall_id = raw_item.get("initial_stall_id")
            raw_qty = raw_item.get("initial_quantity")
            if not raw_stall_qr and not raw_stall_id:
                continue

            stall = None
            if raw_stall_qr:
                stall_token = _extract_stall_qr_token(raw_stall_qr)
                stall = (
                    stalls_qs.filter(qr_token=stall_token).first()
                    or stalls_qs.filter(code__iexact=stall_token).first()
                )
            elif raw_stall_id:
                stall = stalls_qs.filter(pk=raw_stall_id).first()
            if not stall:
                continue

            try:
                qty = Decimal(str(raw_qty)) if raw_qty not in (None, "") else Decimal("0")
            except (InvalidOperation, TypeError, ValueError):
                qty = Decimal("0")
            if qty <= 0:
                continue

            stock, _ = InventoryStock.objects.select_for_update().get_or_create(
                organization=active_org,
                product=product,
                stall=stall,
                defaults={"user": user, "quantity": Decimal("0")},
            )
            stock.quantity = stock.quantity + qty
            stock.save(update_fields=["quantity", "updated_at"])

            InventoryMovement.objects.create(
                user=user,
                organization=active_org,
                product=product,
                stall=stall,
                movement_type="IN",
                quantity=qty,
                scanned_qr_code=raw_stall_qr[:200],
                source="QR_SCAN" if raw_stall_qr else "MANUAL",
                reference="Initial Product Creation",
                remarks=f"Opening stock placed in {stall.name}",
            )

    def post(self, request):
        serializer = ProductSerializer(data=request.data, many=True)
        if serializer.is_valid():
            try:
                active_org = get_active_organization(request.user, request=request)
                with transaction.atomic():
                    saved_products = serializer.save(user=request.user, organization=active_org)
                    self._sync_department_store_purchase_products(
                        saved_products, request.user, active_org
                    )
                    self._apply_initial_stall_placements(
                        request.data, saved_products, request.user, active_org
                    )
                bump_cache_version(
                    "sales_products", get_org_or_user_scope(request.user, active_org)
                )
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            except IntegrityError as e:
                return Response(
                    {"error": "IntegrityError", "detail": str(e)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Id is required")

        active_org = get_active_organization(request.user, request=request)
        if active_org:
            product = Product.objects.get(id=pk, organization=active_org)
        else:
            product = Product.objects.get(id=pk, user=request.user)
        serializer = ProductSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_product = serializer.save(user=request.user)
        self._sync_department_store_purchase_products(
            [updated_product], request.user, active_org
        )
        bump_cache_version(
            "sales_products", get_org_or_user_scope(request.user, active_org)
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        if pk is None:
            raise ValidationError("Product Id is required")

        active_org = get_active_organization(request.user, request=request)
        if active_org:
            product = Product.objects.get(id=pk, organization=active_org)
        else:
            product = Product.objects.get(id=pk, user=request.user)
        product.delete()
        bump_cache_version(
            "sales_products", get_org_or_user_scope(request.user, active_org)
        )
        return Response(
            "Deleted",
            status=status.HTTP_200_OK,
        )


def _get_scoped_product_or_404(request, pk):
    active_org = get_active_organization(request.user, request=request)
    try:
        if active_org:
            return Product.objects.get(id=pk, organization=active_org), active_org
        return Product.objects.get(id=pk, user=request.user), None
    except Product.DoesNotExist:
        raise NotFound("Product Not Found")


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "your registered email"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


class ProductQRRequestOtpView(APIView):
    """Send a 4-digit OTP to all organization admins to authorize creating a revised QR."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from apps.account.email import send_otp
        from apps.account.models import OTP, get_organization_admin_emails

        product, active_org = _get_scoped_product_or_404(request, pk)
        fallback_email = (getattr(request.user, "email", None) or "").strip()
        target_emails = get_organization_admin_emails(
            active_org, fallback_email=fallback_email
        )

        if not target_emails:
            return Response(
                {
                    "error": "No verified admin email found for this organization. Add an email in Settings to receive OTP."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        success, err = send_otp(target_emails, request.user)
        if not success:
            return Response(
                {
                    "error": "Failed to send OTP email. Please try again.",
                    "detail": str(err),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        masked_list = [_mask_email(e) for e in target_emails]
        masked_display = ", ".join(masked_list)
        resp = {
            "otp_sent": True,
            "product_id": product.id,
            "masked_email": masked_display,
            "masked_emails": masked_list,
            "recipient_count": len(target_emails),
            "message": (
                f"OTP sent to all {len(target_emails)} organization admins ({masked_display})"
                if len(target_emails) > 1
                else f"OTP sent to {masked_display}"
            ),
        }
        if settings.DEBUG:
            last_otp = OTP.objects.filter(user=request.user).order_by("-id").first()
            if last_otp and last_otp.otp:
                resp["dev_otp"] = str(last_otp.otp)
        return Response(resp, status=status.HTTP_200_OK)


class ProductQRView(APIView):
    """
    Manage immutable, versioned QR codes for a sales product.
    - First QR (v1) can be generated directly.
    - Any subsequent QR change requires a valid OTP and preserves all older QRs permanently.
    """

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _clean_text(val, max_len=500):
        if val is None:
            return None
        s = str(val).strip()
        return s[:max_len] if s else None

    @staticmethod
    def _clean_float(val):
        if val is None or val == "":
            return None
        try:
            num = float(val)
            return num if num >= 0 else None
        except (TypeError, ValueError):
            return None

    def get(self, request, pk):
        product, active_org = _get_scoped_product_or_404(request, pk)
        qrs = list(ProductQR.objects.filter(product=product).order_by("-version"))
        active_qr = next((q for q in qrs if q.is_active), qrs[0] if qrs else None)

        org = active_org or product.organization
        company_defaults = {
            "company_name": getattr(org, "name", None)
            or getattr(request.user, "name", ""),
            "company_address": getattr(org, "address", None) or "",
            "company_phone": getattr(org, "phone", None) or "",
            "company_email": getattr(org, "email", None)
            or getattr(request.user, "email", ""),
            "company_pan": getattr(org, "pan_number", None) or "",
            "company_registration_number": getattr(org, "registration_number", None)
            or "",
        }
        return Response(
            {
                "product": ProductSerializer(product).data,
                "active_qr": ProductQRSerializer(active_qr).data if active_qr else None,
                "qr_history": ProductQRSerializer(qrs, many=True).data,
                "requires_otp_to_change": len(qrs) > 0,
                "company_defaults": company_defaults,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, pk):
        product, active_org = _get_scoped_product_or_404(request, pk)
        data = request.data if isinstance(request.data, dict) else {}

        existing_qrs = ProductQR.objects.filter(product=product).order_by("-version")
        latest_existing = existing_qrs.first()

        # Once a QR exists for this product, changing/re-issuing requires OTP verification
        if latest_existing is not None:
            supplied_otp = str(data.get("otp") or "").strip()
            if not supplied_otp:
                return Response(
                    {
                        "otp_required": True,
                        "error": "This product already has a permanent QR. OTP verification is required to create a new QR version.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            from apps.account.models import OTP

            last_otp = OTP.objects.filter(user=request.user).order_by("-id").first()
            if not last_otp or not hmac.compare_digest(str(last_otp.otp), supplied_otp):
                return Response(
                    {
                        "error": "Invalid or expired OTP. Please request a new OTP and try again."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            # Consume OTP so it cannot be replayed
            OTP.objects.filter(user=request.user).delete()

        org = active_org or product.organization
        next_version = (latest_existing.version + 1) if latest_existing else 1

        # Resolve snapshot fields (use supplied values if provided, else current Product/Org fields)
        product_name_val = (
            self._clean_text(data.get("product_name"), 255)
            if "product_name" in data
            else None
        ) or product.name
        mrp_val = self._clean_float(data.get("mrp")) if "mrp" in data else product.mrp
        size_val = (
            self._clean_text(data.get("size"), 50) if "size" in data else product.size
        )
        color_val = (
            self._clean_text(data.get("color"), 100)
            if "color" in data
            else product.color
        )
        brand_val = (
            self._clean_text(data.get("brand"), 100)
            if "brand" in data
            else product.brand
        )
        net_weight_val = (
            self._clean_text(data.get("net_weight"), 50)
            if "net_weight" in data
            else product.net_weight
        )
        ingredients_val = (
            self._clean_text(data.get("ingredients"), 2000)
            if "ingredients" in data
            else product.ingredients
        )
        description_val = (
            self._clean_text(data.get("description"), 2000)
            if "description" in data
            else product.description
        )
        where_to_buy_val = (
            self._clean_text(data.get("where_to_buy"), 1000)
            if "where_to_buy" in data
            else product.where_to_buy
        )
        raw_extra = (
            data.get("extra_attributes")
            if "extra_attributes" in data
            else (product.extra_attributes or {})
        )
        extra_attrs_val = {}
        if isinstance(raw_extra, dict):
            for k, v in list(raw_extra.items())[:30]:
                key = str(k).strip()[:64]
                val_str = str(v or "").strip()[:300]
                if key and val_str:
                    extra_attrs_val[key] = val_str
        batch_note_val = self._clean_text(data.get("batch_note"), 255)

        company_name_val = (
            self._clean_text(data.get("company_name"), 255)
            or getattr(org, "name", None)
            or getattr(request.user, "name", None)
            or "Verified Manufacturer"
        )
        company_address_val = (
            self._clean_text(data.get("company_address"), 255)
            if "company_address" in data
            else getattr(org, "address", None)
        )
        company_phone_val = (
            self._clean_text(data.get("company_phone"), 50)
            if "company_phone" in data
            else getattr(org, "phone", None)
        )
        company_email_val = (
            self._clean_text(data.get("company_email"), 254)
            if "company_email" in data
            else (getattr(org, "email", None) or getattr(request.user, "email", None))
        )
        company_pan_val = (
            self._clean_text(data.get("company_pan"), 50)
            if "company_pan" in data
            else getattr(org, "pan_number", None)
        )
        company_reg_val = (
            self._clean_text(data.get("company_registration_number"), 100)
            if "company_registration_number" in data
            else getattr(org, "registration_number", None)
        )

        with transaction.atomic():
            # Preserve all older QR records intact — only flip is_active to False
            if latest_existing is not None:
                ProductQR.objects.filter(product=product, is_active=True).update(
                    is_active=False
                )

            new_qr = ProductQR.objects.create(
                product=product,
                organization=org,
                version=next_version,
                is_active=True,
                product_name=product_name_val,
                brand=brand_val,
                mrp=mrp_val,
                rate=product.rate,
                size=size_val,
                color=color_val,
                net_weight=net_weight_val,
                ingredients=ingredients_val,
                description=description_val,
                where_to_buy=where_to_buy_val,
                extra_attributes=extra_attrs_val,
                batch_note=batch_note_val,
                company_name=company_name_val,
                company_address=company_address_val,
                company_phone=company_phone_val,
                company_email=company_email_val,
                company_pan=company_pan_val,
                company_registration_number=company_reg_val,
                created_by=request.user,
            )

            # Sync updated customer-facing product fields back to Product record
            update_fields = []
            for field_name, field_val in [
                ("mrp", mrp_val),
                ("net_weight", net_weight_val),
                ("ingredients", ingredients_val),
                ("description", description_val),
                ("where_to_buy", where_to_buy_val),
                ("extra_attributes", extra_attrs_val),
            ]:
                if field_name in data and getattr(product, field_name) != field_val:
                    setattr(product, field_name, field_val)
                    update_fields.append(field_name)
            if update_fields:
                product.save(update_fields=update_fields + ["updated_at"])

        bump_cache_version(
            "sales_products", get_org_or_user_scope(request.user, active_org)
        )
        all_qrs = list(ProductQR.objects.filter(product=product).order_by("-version"))
        return Response(
            {
                "active_qr": ProductQRSerializer(new_qr).data,
                "qr_history": ProductQRSerializer(all_qrs, many=True).data,
                "requires_otp_to_change": True,
                "message": (
                    f"Permanent QR v{next_version} generated successfully."
                    if next_version == 1
                    else f"New QR v{next_version} generated. Previous QR v{next_version - 1} remains permanently preserved."
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class PublicProductQRDetailView(APIView):
    """
    Public customer-facing endpoint when scanning any product QR (active or preserved older version).
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, qr_token):
        token = str(qr_token or "").strip()
        if not token or len(token) > 64:
            raise NotFound("Product QR not found")

        qr = (
            ProductQR.objects.select_related("product", "organization")
            .filter(qr_token=token)
            .first()
        )
        if not qr:
            raise NotFound("Product QR not found")

        latest_active = (
            ProductQR.objects.filter(product_id=qr.product_id, is_active=True)
            .order_by("-version")
            .first()
        )
        payload = ProductQRSerializer(qr).data
        payload["latest_qr_token"] = (
            latest_active.qr_token
            if latest_active and latest_active.qr_token != qr.qr_token
            else None
        )
        payload["latest_version"] = (
            latest_active.version if latest_active else qr.version
        )
        return Response(payload, status=status.HTTP_200_OK)


DEFAULT_NEPAL_VAT_RATE = 13.0


def compute_invoice_vat_breakdown(products_data, product_map=None):
    """Compute per-line and invoice-level VAT breakdown for Nepal (13% default).

    VAT is applied ONLY to vatable products; PAN-only (non-vatable) products
    get ``vat_rate = 0.0`` and ``vat_amount = 0.0``.
    """
    if product_map is None:
        product_ids = [
            p.get("product")
            for p in products_data
            if isinstance(p, dict) and p.get("product") is not None
        ]
        product_map = Product.objects.in_bulk(product_ids)

    enriched_items = []
    sub_total = 0.0
    taxable_amount = 0.0
    non_taxable_amount = 0.0
    vat_amount = 0.0

    for item in products_data:
        item_copy = dict(item)
        prod = product_map.get(item_copy.get("product"))
        qty = float(item_copy.get("quantity", 0) or 0)
        rate = float(item_copy.get("rate", 0) or 0)
        row_total = round(
            float(item_copy["row_total"])
            if item_copy.get("row_total") is not None
            else qty * rate,
            2,
        )
        item_copy["row_total"] = row_total

        if "is_vatable" in item_copy and item_copy["is_vatable"] is not None:
            raw_vatable = item_copy["is_vatable"]
            is_vatable = (
                raw_vatable.lower() in ("1", "true", "yes")
                if isinstance(raw_vatable, str)
                else bool(raw_vatable)
            )
        else:
            is_vatable = bool(getattr(prod, "is_vatable", False))

        if is_vatable:
            raw_rate = item_copy.get("vat_rate")
            if raw_rate not in (None, "", 0, 0.0):
                vat_rate = float(raw_rate)
            else:
                vat_rate = float(
                    getattr(prod, "vat_rate", DEFAULT_NEPAL_VAT_RATE)
                    or DEFAULT_NEPAL_VAT_RATE
                )
            line_vat = round(row_total * vat_rate / 100.0, 2)
            taxable_amount += row_total
        else:
            vat_rate = 0.0
            line_vat = 0.0
            non_taxable_amount += row_total

        sub_total += row_total
        vat_amount += line_vat

        item_copy["is_vatable"] = is_vatable
        item_copy["vat_rate"] = vat_rate
        item_copy["vat_amount"] = line_vat
        enriched_items.append(item_copy)

    sub_total = round(sub_total, 2)
    taxable_amount = round(taxable_amount, 2)
    non_taxable_amount = round(non_taxable_amount, 2)
    vat_amount = round(vat_amount, 2)

    return enriched_items, {
        "sub_total": sub_total,
        "taxable_amount": taxable_amount,
        "non_taxable_amount": non_taxable_amount,
        "vat_amount": vat_amount,
        "is_vat_invoice": vat_amount > 0,
        "total_amount": round(sub_total + vat_amount, 2),
    }


def normalize_invoice_total_excluding_shipping(
    total_amount, shipping_charge, products_total, vat_amount=0.0
):
    """Ensure invoice total includes VAT on vatable items and excludes delivery/shipping charge.

    If ``total_amount`` includes ``shipping_charge`` on top of ``products_total + vat_amount``,
    strip ``shipping_charge`` and return ``products_total + vat_amount``.
    """
    shipping = float(shipping_charge or 0)
    vat = float(vat_amount or 0)
    expected_base = (
        round(float(products_total) + vat, 2) if products_total is not None else None
    )
    if total_amount in (None, ""):
        return expected_base if expected_base is not None else 0.0
    total = float(total_amount)
    if expected_base is not None:
        if shipping > 0 and abs(total - (expected_base + shipping)) <= 0.01:
            return expected_base
        # If client sent pre-VAT subtotal (or subtotal + shipping) on a VAT invoice,
        # upgrade total_amount to include the computed VAT.
        if vat > 0 and (
            abs(total - float(products_total)) <= 0.01
            or (
                shipping > 0 and abs(total - (float(products_total) + shipping)) <= 0.01
            )
        ):
            return expected_base
    return round(total, 2)


def get_invoice_payable_total(invoice, products_total=None):
    """Return an invoice's payable total (including VAT, excluding shipping/delivery charge)."""
    shipping = float(getattr(invoice, "shipping_charge", 0) or 0)
    total = float(getattr(invoice, "total_amount", 0) or 0)
    vat = float(getattr(invoice, "vat_amount", 0) or 0)
    if shipping <= 0:
        return round(total, 2)
    if products_total is None:
        products_total = invoice.products.aggregate(total=Sum("row_total"))["total"]
    return normalize_invoice_total_excluding_shipping(
        total, shipping, products_total, vat_amount=vat
    )


class InvoiceAPIView(APIView):
    # def get_session_encryption_key(self, request):
    #     """Get encryption key from session"""
    #     if settings.ENABLE_ENCRYPTION:
    #         if not request.session.get("key_unlocked"):
    #             raise ValueError("Session not unlocked. Please provide password.")

    #         key_b64 = request.session.get("encryption_key")
    #         if not key_b64:
    #             raise ValueError("Encryption key not found in session")

    #         return base64.b64decode(key_b64)

    def change_date_to_date_time(self, _date):
        now = datetime.now().time().strftime("%H:%M:%S")
        return f"{_date}T{now}"

    def post(self, request, format=None):
        try:
            bill_number = request.data.get("bill_number", None)
            if bill_number is None:
                raise ValidationError("Bill number is required")

            with transaction.atomic():
                # VERIFY TOTAL COST AND RAISE IF ANY ERROR
                request_data = request.data.copy()
                __date = request_data.get("date", None)
                if __date is None:
                    raise ValidationError("Date is required")

                request_data["date"] = self.change_date_to_date_time(__date)
                products = request.data.get("products", None)
                if products is None:
                    raise ValidationError("Products items are missing")

                enriched_products, vat_summary = compute_invoice_vat_breakdown(
                    products if isinstance(products, list) else []
                )
                request_data["sub_total"] = vat_summary["sub_total"]
                request_data["taxable_amount"] = vat_summary["taxable_amount"]
                request_data["non_taxable_amount"] = vat_summary["non_taxable_amount"]
                request_data["vat_amount"] = vat_summary["vat_amount"]
                request_data["is_vat_invoice"] = vat_summary["is_vat_invoice"]
                request_data["total_amount"] = (
                    normalize_invoice_total_excluding_shipping(
                        request_data.get("total_amount"),
                        request_data.get("shipping_charge"),
                        vat_summary["sub_total"],
                        vat_amount=vat_summary["vat_amount"],
                    )
                )

                serializer = InvoiceSerializer(data=request_data)

                try:
                    serializer.is_valid(raise_exception=True)
                except IntegrityError as e:
                    raise IntegrityError(e)

                active_org = get_active_organization(request.user, request=request)
                invoice = serializer.save(user=request.user, organization=active_org)

                for product_data in enriched_products:
                    product_data["invoice"] = invoice.id
                    product_serializer = InvoiceProductSerializer(data=product_data)
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user, organization=active_org)

                payable_total = float(invoice.total_amount)

                if request.data["payment_status"] == "PAID":
                    payment = Payment(
                        invoice=invoice,
                        amount_paid=payable_total,
                        payment_date=request.data["date"],
                        payment_status="PAID",
                        payment_method=request.data["payment_method"],
                        remarks=request.data.get("remarks", None),
                        payment_type="invoice",
                    )
                    invoice.due_amount = 0.0
                    invoice.invoice_status = "PAID"
                    payment.save()

                if request.data["payment_status"] == "PARTIALLY_PAID":
                    amount_paid = float(request.data["partial_amount"])
                    due_amount = max(round(payable_total - amount_paid, 2), 0.0)
                    invoice.due_amount = due_amount
                    if due_amount <= 0.01:
                        payment_status = "PAID"
                        invoice.invoice_status = "PAID"
                        invoice.due_amount = 0.0
                    else:
                        payment_status = "PARTIALLY_PAID"
                        invoice.invoice_status = "DUE"

                    payment = Payment(
                        invoice=invoice,
                        amount_paid=amount_paid,
                        payment_status=payment_status,
                        payment_date=request.data["date"],
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="invoice",
                    )
                    payment.save()

                elif request.data["payment_status"] == "DUE":
                    invoice.due_amount = payable_total
                    invoice.invoice_status = "DUE"

                invoice.save()
                # try:
                if invoice.client_type == "corporate":
                    client_id_val = request_data["client"]
                    if active_org:
                        client_instance = Client.objects.filter(
                            id=client_id_val, organization=active_org
                        ).first() or Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    else:
                        client_instance = Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    receiver_email = (
                        ClientSerializer(client_instance).data["email_address"],
                    )
                    receiver_address = ClientSerializer(client_instance).data[
                        "address_line_1"
                    ]
                    receiver_name = (
                        ClientSerializer(client_instance).data["client_name"],
                    )

                else:
                    receiver_email = invoice.email_address
                    receiver_address = invoice.address_line_1
                    receiver_name = invoice.retailer_name

                items = []
                for item in request.data["products"]:
                    product = Product.objects.get(id=item["product"])
                    items.append({**item, "product_name": product.name})

                sender_org_name = (
                    getattr(request.user, "active_organization", None).name
                    if getattr(request.user, "active_organization", None)
                    else request.user.name
                )
                context = {
                    "items": items,
                    "sender_org": sender_org_name,
                    "receiver_org_email": receiver_email,
                    "receiver_address": receiver_address,
                    "receiver_name": receiver_name,
                    "sender_name": request.user.name,
                    "sender_add": settings.EMAIL_HOST_USER,
                    "invoice_date": invoice.created_at,
                    "bill_number": invoice.bill_number,
                    "total_amount": invoice.total_amount,
                    "shipping_charge": invoice.shipping_charge,
                    "remarks": invoice.remarks,
                }

                if request_data.get("send_email"):
                    send_email(**context)

                bump_cache_version(
                    "sales_invoice_summary",
                    get_org_or_user_scope(request.user, active_org),
                )

                return Response(
                    {
                        "message": "Invoice has been created",
                        "invoice_id": invoice.pk,
                    },
                    status=status.HTTP_201_CREATED,
                )

        except IntegrityError as e:
            if "unique_bill_number_per_user" in str(e):
                raise ValidationError("This bill number already exists.")
            raise ValidationError(e)

        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": f"{e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def get_invoice(self, request, type, pk=None, **kwargs):
        try:
            if type == "patch":
                return Invoice.objects.get(bill_number=pk)
            else:
                return Invoice.objects.filter(bill_number=pk)
        except Invoice.DoesNotExist:
            raise

    def get_invoice_product(self, invoice):
        try:
            return InvoiceProduct.objects.filter(
                invoice=invoice, invoice__user=invoice.user
            )
        except Invoice.DoesNotExist:
            print("invoice product")
            raise

    def get(self, request, pk=None):
        from_date = request.query_params.get("from_date")
        if from_date:
            from_date = from_date.replace("/", "-")
        to_date = request.query_params.get("to_date")
        if to_date:
            to_date = to_date.replace("/", "-")

        start_datetime = None
        end_datetime = None
        if from_date and to_date:
            from apps.utils import parse_date_range_bs_to_ad

            start_datetime, end_datetime = parse_date_range_bs_to_ad(from_date, to_date)

        if from_date and to_date is None:
            raise ValidationError({"detail": "From date and To date is required"})

        active_org = get_active_organization(request.user, request=request)
        if pk is not None:
            filters = {"bill_number": pk}
            if active_org:
                filters["organization"] = active_org
            else:
                filters["user"] = request.user
            if start_datetime and end_datetime:
                filters["date__gte"] = start_datetime
                filters["date__lte"] = end_datetime
            invoice = Invoice.objects.get(**filters)
            invoice_serializer = InvoiceSerializer(invoice)
            invoice_product = self.get_invoice_product(invoice_serializer.data["id"])
            invoice_product_serializer = InvoiceProductSerializer(
                invoice_product, many=True
            )
            data = {
                "id": invoice.id,
                "due_date": invoice.due_date,
                "remarks": invoice.remarks,
                "payment_terms": invoice.payment_terms,
                "payment_status": invoice.payment_status,
                "bill_number": invoice.bill_number,
                "client": ClientSerializer(invoice.client).data["client_name"],
                "employee": None,
                "products": invoice_product_serializer.data,
            }
        else:
            client_id = request.query_params.get("client")
            base_filters = (
                {"organization": active_org} if active_org else {"user": request.user}
            )
            if start_datetime and end_datetime:
                invoices = Invoice.objects.filter(
                    **base_filters,
                    date__gte=start_datetime,
                    date__lte=end_datetime,
                ).select_related("client")
            else:
                fiscal_year = request.query_params.get("fiscal_year")
                invoices = Invoice.objects.filter(**base_filters).select_related(
                    "client"
                )
                if fiscal_year:
                    if fiscal_year.lower() != "all":
                        invoices = invoices.filter(fiscal_year=fiscal_year)
                else:
                    from apps.organization.sales.models import get_nepal_fiscal_year

                    invoices = invoices.filter(fiscal_year=get_nepal_fiscal_year())

            if client_id:
                invoices = invoices.filter(client_id=client_id)

            data = []

            # Bulk fetch products and payments
            invoice_ids = [inv.id for inv in invoices]

            all_products = InvoiceProduct.objects.filter(
                invoice_id__in=invoice_ids
            ).select_related("product")

            products_by_invoice = {}
            for prod in all_products:
                products_by_invoice.setdefault(prod.invoice_id, []).append(prod)

            all_payments = Payment.objects.filter(invoice_id__in=invoice_ids).order_by(
                "payment_date", "id"
            )

            payments_by_invoice = {}
            for pay in all_payments:
                payments_by_invoice.setdefault(pay.invoice_id, []).append(pay)

            totals_inv_qty = {
                item["invoice_id"]: item["total"]
                for item in InvoiceProduct.objects.filter(invoice_id__in=invoice_ids)
                .values("invoice_id")
                .annotate(total=Sum("quantity"))
            }

            for invoice in invoices:
                invoice_products = products_by_invoice.get(invoice.id, [])
                invoice_product_serializer = InvoiceProductGetSerializer(
                    invoice_products, many=True
                )

                invoice_payments = payments_by_invoice.get(invoice.id, [])
                payment_date = (
                    invoice_payments[0].payment_date if invoice_payments else None
                )
                client_type = invoice.client_type

                if client_type == "corporate":
                    client_instance = invoice.client
                    client_serializer = ClientSerializer(client_instance)
                try:
                    payment = invoice_payments[-1] if invoice_payments else None
                except Exception as e:
                    print(">>>>>>>>>>>>>>>>>>>>", e)

                try:
                    _client = (
                        client_instance if invoice.client_type == "corporate" else None
                    )
                    _contact_no = (
                        getattr(_client, "contact_no", None)
                        if _client
                        else getattr(invoice, "contact_no", None)
                    )
                    _pan_number = (
                        getattr(_client, "pan_number", None)
                        if _client
                        else getattr(invoice, "pan_number", None)
                    )
                    _vat_number = (
                        getattr(_client, "vat_number", None)
                        if _client
                        else getattr(invoice, "vat_number", None)
                    )
                    _address_line_1 = (
                        getattr(_client, "address_line_1", None)
                        if _client
                        else getattr(invoice, "address_line_1", None)
                    )
                    _email_address = (
                        getattr(_client, "email_address", None)
                        if _client
                        else getattr(invoice, "email_address", None)
                    )
                    _latest_payment = payment
                    _payment_method = None
                    if _latest_payment:
                        _pm = _latest_payment.payment_method
                        _payment_method = (
                            _pm.value
                            if hasattr(_pm, "value")
                            else str(_pm)
                            if _pm
                            else None
                        )

                    _inv_products_total = (
                        sum(float(p.row_total or 0) for p in invoice_products)
                        if invoice_products
                        else None
                    )
                    _payable_total = get_invoice_payable_total(
                        invoice, products_total=_inv_products_total
                    )
                    _amount_paid = round(
                        sum(float(pay.amount_paid) for pay in invoice_payments), 2
                    )
                    _effective_due = (
                        0.0
                        if invoice.invoice_status == "PAID"
                        else max(round(_payable_total - _amount_paid, 2), 0.0)
                    )
                    _effective_status = invoice.invoice_status
                    if (
                        _effective_status != "PAID"
                        and _amount_paid > 0
                        and _effective_due <= 0.01
                    ):
                        _effective_due = 0.0
                        _effective_status = "PAID"
                        Invoice.objects.filter(pk=invoice.pk).update(
                            total_amount=_payable_total,
                            due_amount=0.0,
                            invoice_status="PAID",
                        )

                    _vat_amount = round(
                        float(getattr(invoice, "vat_amount", 0.0) or 0.0), 2
                    )
                    _sub_total = round(
                        float(getattr(invoice, "sub_total", 0.0) or 0.0)
                        or round(_payable_total - _vat_amount, 2),
                        2,
                    )
                    _taxable_amount = round(
                        float(getattr(invoice, "taxable_amount", 0.0) or 0.0), 2
                    )
                    _non_taxable_amount = round(
                        float(getattr(invoice, "non_taxable_amount", 0.0) or 0.0)
                        if (_taxable_amount > 0 or _vat_amount > 0)
                        else _sub_total,
                        2,
                    )
                    _is_vat_invoice = bool(
                        getattr(invoice, "is_vat_invoice", False) or _vat_amount > 0
                    )

                    data.append(
                        {
                            "id": invoice.id,
                            "date": invoice.date,
                            "fiscal_year": invoice.fiscal_year,
                            "due_date": invoice.due_date,
                            "due_amount": _effective_due,
                            "remarks": invoice.remarks,
                            "payment_terms": invoice.payment_terms,
                            "invoice_status": _effective_status,
                            "payment": PaymentSerializer(
                                invoice_payments, many=True
                            ).data,
                            "payment_date": payment_date,
                            "amount_paid": _amount_paid,
                            "bill_number": invoice.bill_number,
                            "client_type": invoice.client_type,
                            "client": client_serializer.data
                            if invoice.client_type == "corporate"
                            else None,
                            "retailer_name": getattr(invoice, "retailer_name", None),
                            "address_line_1": _address_line_1,
                            "email_address": _email_address,
                            "contact_no": _contact_no,
                            "pan_number": _pan_number,
                            "vat_number": _vat_number,
                            "payment_method": _payment_method,
                            "bs_date": invoice.bs_date,
                            "total_quantity": totals_inv_qty.get(invoice.id, 0),
                            "sub_total": _sub_total,
                            "taxable_amount": _taxable_amount,
                            "non_taxable_amount": _non_taxable_amount,
                            "vat_amount": _vat_amount,
                            "is_vat_invoice": _is_vat_invoice,
                            "total_amount": _payable_total,
                            "shipping_charge": getattr(invoice, "shipping_charge", 0.0)
                            or 0.0,
                            "delivered_by": getattr(invoice, "delivered_by", "SELF")
                            or "SELF",
                            "products": invoice_product_serializer.data,
                        }
                    )
                except Exception as e:
                    import traceback

                    traceback.print_exc()
                    return Response({"detail": f"{e}"})

        if isinstance(data, list):
            total_sales = sum(float(item.get("total_amount") or 0) for item in data)
            total_vat = round(
                sum(float(item.get("vat_amount") or 0) for item in data), 2
            )
            total_due = sum(float(item.get("due_amount") or 0) for item in data)
            total_received = sum(float(item.get("amount_paid") or 0) for item in data)
            total_paid = total_received
            total_delivery_self = sum(
                float(item.get("shipping_charge") or 0)
                for item in data
                if item.get("delivered_by") != "OTHER"
            )
            total_delivery_other = sum(
                float(item.get("shipping_charge") or 0)
                for item in data
                if item.get("delivered_by") == "OTHER"
            )

            summary = {
                "total_invoices": len(data),
                "total_sales": total_sales,
                "total_vat": total_vat,
                "total_due": total_due,
                "total_paid": total_paid,
                "total_received": total_received,
                "total_delivery_self": total_delivery_self,
                "total_delivery_other": total_delivery_other,
            }

            return Response(
                {
                    "data": data,
                    "summary": summary,
                    "total_sales": total_sales,
                    "total_vat": total_vat,
                    "total_due": total_due,
                    "total_paid": total_paid,
                    "total_received": total_received,
                    "total_delivery_self": total_delivery_self,
                    "total_delivery_other": total_delivery_other,
                }
            )

        return Response(data)

    def patch(self, request, pk=None):
        if "products" not in request.data or not isinstance(
            request.data["products"], list
        ):
            return Response(
                {"error": "No products found"}, status=status.HTTP_400_BAD_REQUEST
            )

        for product_data in request.data["products"]:
            if not all(k in product_data for k in ("product", "quantity", "rate")):
                return Response(
                    {"error": "Product, Quantity and Rate is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if float(product_data["rate"]) <= 0 or int(product_data["quantity"]) <= 0:
                return Response(
                    {"message": "Quantity and Rate must be greater than zero."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            bill_number = request.data.get("bill_number", None)
            if bill_number is None:
                raise ValidationError("Bill Number is Required")

            # with transaction.atomic(using_db):
            with transaction.atomic():
                # VERIFY TOTAL COST AND RAISE IF ANY ERROR
                request_data = request.data.copy()

                if "date" in request_data:
                    today_str = request_data.get("date")
                    now = datetime.now().time().strftime("%H:%M:%S")
                    request_data["date"] = f"{today_str}T{now}"
                active_org = get_active_organization(request.user, request=request)
                if active_org:
                    invoice = Invoice.objects.get(id=pk, organization=active_org)
                else:
                    invoice = Invoice.objects.get(id=pk, user=request.user)
                enriched_products, vat_summary = compute_invoice_vat_breakdown(
                    request.data["products"]
                )
                shipping_val = request_data.get(
                    "shipping_charge", invoice.shipping_charge
                )
                request_data["sub_total"] = vat_summary["sub_total"]
                request_data["taxable_amount"] = vat_summary["taxable_amount"]
                request_data["non_taxable_amount"] = vat_summary["non_taxable_amount"]
                request_data["vat_amount"] = vat_summary["vat_amount"]
                request_data["is_vat_invoice"] = vat_summary["is_vat_invoice"]
                request_data["total_amount"] = (
                    normalize_invoice_total_excluding_shipping(
                        request_data.get("total_amount"),
                        shipping_val,
                        vat_summary["sub_total"],
                        vat_amount=vat_summary["vat_amount"],
                    )
                )
                serializer = InvoiceSerializer(invoice, data=request_data, partial=True)
                try:
                    serializer.is_valid(raise_exception=True)
                except IntegrityError as e:
                    raise IntegrityError(e)
                invoice = serializer.save(user=request.user, organization=active_org)

                for product_data in enriched_products:
                    product_id = product_data.get("product_id", None)
                    product_data["invoice"] = invoice.id
                    if product_id:
                        try:
                            invoice_product = InvoiceProduct.objects.get(id=product_id)
                            product_serializer = InvoiceProductSerializer(
                                invoice_product, data=product_data, partial=True
                            )
                            print("invoice id is here", invoice.id)
                            print("invoice is here", product_data["invoice"])

                        except InvoiceProduct.DoesNotExist:
                            raise ValidationError("Invalid product id")

                        # invoice_product = InvoiceProduct.objects.get(id=product_id)
                    else:
                        product_serializer = InvoiceProductSerializer(data=product_data)
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user, organization=active_org)

                for inv_payent in request.data["payment"]:
                    payment_id = inv_payent.get("id", None)
                    if payment_id:
                        try:
                            payment = Payment.objects.get(id=payment_id)
                        except Payment.DoesNotExist:
                            return ValidationError("Invalid payment id")

                        serializer = PaymentSerializer(
                            payment,
                            inv_payent,
                            partial=True,
                            context={"invoice_id": pk},
                        )
                    else:
                        serializer = InvoiceProductSerializer(data=product_data)

                    new_payments_total = sum(
                        [float(item["amount_paid"]) for item in request_data["payment"]]
                    )
                    invoice_total = get_invoice_payable_total(invoice)
                    final_total = new_payments_total
                    if final_total > invoice_total + 0.01:
                        raise ValidationError(
                            "Payment exceeds total amount of this invoice"
                        )
                    if final_total >= invoice_total - 0.01:
                        invoice.payment_status = "PAID"
                    invoice.save()

                    # ^^^^^^ VALIDATION ^^^^^^

                    serializer.is_valid(raise_exception=True)
                    serializer.save(user=request.user)

                if request.data["payment_status"] == "PAID":
                    try:
                        payment_obj = Payment.objects.get(invoice_id=pk)
                        if payment_obj is not None:
                            new_dict = {}
                            new_dict["amount_paid"] = float(
                                request.data["total_amount"]
                            )
                            new_dict["payment_date"] = float(request.data["date"])
                            new_dict["payment_method"] = request.data["payment_method"]
                            new_dict["remarks"] = request.data.get("remarks", None)
                            new_dict["invoice_type"] = "Invoice"
                            new_dict["invoice_status"] = "PAID"
                            serializer = PaymentSerializer(
                                payment_obj, new_dict, partial=True
                            )
                            serializer.save()
                    except Exception as e:
                        print("Error: ", e)

                if request.data["payment_status"] == "PARTIALLY_PAID":
                    try:
                        payment_obj = Payment.objects.get(invoice_id=pk)
                        if payment_obj is not None:
                            new_obj = {}
                            amount_paid = float(request.data["partial_amount"])
                            total_amount = float(request.data["total_amount"])
                            payment_method = request.data.get("payment_method", None)
                            remarks = request.data.get("remarks", None)
                            payment_date = request.data["date"]
                            new_obj["amount_paid"] = amount_paid
                            new_obj["total_amount"] = total_amount
                            new_obj["payment_date"] = payment_date
                            new_obj["payment_method"] = payment_method
                            new_obj["remarks"] = remarks
                            payment = PaymentSerializer(
                                payment_obj, new_dict, partial=True
                            )
                            payment.save()

                        total_amount = request.data["total_amount"]
                    except Exception as e:
                        print("Error: ", e)

                elif request.data["payment_status"] == "DUE":
                    invoice.invoice_status = "DUE"
                total_amount_paid = (
                    Payment.objects.filter(invoice_id=pk)
                    .aggregate(total_paid_amount=Sum("amount_paid"))
                    .get("total_paid_amount")
                ) or 0
                payable_total = get_invoice_payable_total(invoice)
                invoice.total_amount = payable_total
                invoice.due_amount = max(
                    round(payable_total - float(total_amount_paid), 2), 0.0
                )
                if invoice.due_amount <= 0.01:
                    invoice.due_amount = 0.0
                    invoice.invoice_status = "PAID"
                else:
                    invoice.invoice_status = "DUE"
                invoice.save()

                if invoice.client_type == "corporate":
                    client_id_val = request_data["client"]
                    if active_org:
                        client_instance = Client.objects.filter(
                            id=client_id_val, organization=active_org
                        ).first() or Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    else:
                        client_instance = Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    receiver_email = (
                        ClientSerializer(client_instance).data["email_address"],
                    )
                    receiver_address = ClientSerializer(client_instance).data[
                        "address_line_1"
                    ]
                    receiver_name = (
                        ClientSerializer(client_instance).data["client_name"],
                    )

                else:
                    receiver_email = invoice.email_address
                    receiver_address = invoice.address_line_1
                    receiver_name = invoice.retailer_name

                items = []
                for item in request.data["products"]:
                    product = Product.objects.get(id=item["product"])
                    items.append({**item, "product_name": product.name})

                sender_org_name = (
                    getattr(request.user, "active_organization", None).name
                    if getattr(request.user, "active_organization", None)
                    else request.user.name
                )
                context = {
                    "items": items,
                    "sender_org": sender_org_name,
                    "receiver_org_email": receiver_email,
                    "receiver_address": receiver_address,
                    "receiver_name": receiver_name,
                    "sender_name": request.user.name,
                    "sender_add": settings.EMAIL_HOST_USER,
                    "invoice_date": invoice.created_at,
                    "bill_number": invoice.bill_number,
                    "total_amount": invoice.total_amount,
                    "shipping_charge": invoice.shipping_charge,
                    "remarks": invoice.remarks,
                }

                if request_data.get("send_email"):
                    send_email(**context)

                # except Exception as e:
                #     import traceback

                #     traceback.print_exc()
                #     print("Error sending Email", e)

                return Response(
                    {
                        "message": "Invoice has been Updated",
                        "invoice_id": invoice.pk,
                    },
                    status=status.HTTP_200_OK,
                )

        except IntegrityError as e:
            if "unique_bill_number_per_user" in str(e):
                raise ValidationError("This bill number already exists.")

            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": f"{e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def delete(self, request, pk=None):
        if pk is None:
            raise ValidationError("Invoice ID is required")

        if not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication credentials were not provided."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                invoice = Invoice.objects.get(id=pk, organization=active_org)
            else:
                invoice = Invoice.objects.get(id=pk, user=request.user)
            invoice.delete()
            return Response("Deleted", status=status.HTTP_200_OK)

        except Invoice.DoesNotExist:
            return Response(
                {"error": "Invoice not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        except Exception as e:
            return Response(
                {"error": f"Failed to delete invoice: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class QuotationApiView(APIView):
    def post(self, request, format=None):
        if "products" not in request.data or not isinstance(
            request.data["products"], list
        ):
            return Response(
                {"error": "No products found"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Validate product entries first
        for product_data in request.data["products"]:
            if not all(k in product_data for k in ("product", "quantity", "rate")):
                return Response(
                    {"error": "Product, Quantity and Rate is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if float(product_data["rate"]) <= 0 or int(product_data["quantity"]) <= 0:
                return Response(
                    {"message": "Quantity and Rate must be greater than zero."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            with transaction.atomic():
                # VERIFY TOTAL COST AND RAISE IF ANY ERROR
                request_data = request.data.copy()
                if "date" in request_data:
                    today_str = request_data.get("date")
                    now = datetime.now().time().strftime("%H:%M:%S")
                    request_data["date"] = f"{today_str}T{now}"

                # try:
                if request_data.get("client_type") == "corporate":
                    active_org = get_active_organization(request.user, request=request)
                    client_id_val = request_data["client"]
                    if active_org:
                        client_instance = Client.objects.filter(
                            id=client_id_val, organization=active_org
                        ).first() or Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    else:
                        client_instance = Client.objects.get(
                            id=client_id_val, user=request.user
                        )
                    receiver_email = (
                        ClientSerializer(client_instance).data["email_address"],
                    )
                    receiver_address = ClientSerializer(client_instance).data[
                        "address_line_1"
                    ]
                    receiver_name = (
                        ClientSerializer(client_instance).data["client_name"],
                    )

                else:
                    receiver_email = request_data.get("email_address")
                    receiver_address = request_data.get("address_line_1")
                    receiver_name = request_data.get("retailer_name")

                items = []
                for item in request.data["products"]:
                    product = Product.objects.get(id=item["product"])
                    items.append({**item, "product_name": product.name})

                sender_org_name = (
                    getattr(request.user, "active_organization", None).name
                    if getattr(request.user, "active_organization", None)
                    else request.user.name
                )
                context = {
                    "items": items,
                    "sender_org": sender_org_name,
                    "receiver_org_email": receiver_email,
                    "receiver_address": receiver_address,
                    "receiver_name": receiver_name,
                    "sender_name": request.user.name,
                    "sender_add": settings.EMAIL_HOST_USER,
                    "quotation_date": request_data.get("date"),
                    "total_amount": request_data.get("total_amount"),
                    "shipping_charge": request_data.get("shipping_charge"),
                    "remarks": request_data.get("remarks"),
                }

                if request_data.get("send_email"):
                    send_quotation_email(**context)

                from apps.organization.sales.utils.report_utils import (
                    generate_quotation_pdf,
                )

                pdf_bytes = generate_quotation_pdf(context)

                export_format = (
                    request.query_params.get("export")
                    or request_data.get("export")
                    or "pdf"
                ).lower()
                if export_format == "json":
                    return Response(
                        {
                            "message": "Quotation created successfully.",
                            "context": context,
                        },
                        status=status.HTTP_200_OK,
                    )

                response = HttpResponse(pdf_bytes, content_type="application/pdf")
                response["Content-Disposition"] = (
                    'attachment; filename="Price_Quotation.pdf"'
                )
                return response

        except IntegrityError as e:
            if "unique_bill_number_per_user" in str(e):
                raise ValidationError("This bill number already exists.")

            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": f"{e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class PublicQuotationPdfView(APIView):
    """
    Public unauthenticated endpoint that generates a Price Quotation PDF
    for guest users without saving anything to the database.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    @staticmethod
    def _safe_float(val, default=0.0):
        try:
            num = float(val)
            return num if num >= 0 else default
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _safe_text(val, max_len=240, default=""):
        raw = str(val or default).strip()[:max_len]
        return xml_escape(raw)

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        raw_items = data.get("items") or []
        if not isinstance(raw_items, list):
            return Response(
                {"error": "items must be a list"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(raw_items) > 200:
            return Response(
                {"error": "Maximum 200 items allowed per quotation"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        items = []
        subtotal = 0.0
        for idx, item in enumerate(raw_items, start=1):
            if not isinstance(item, dict):
                continue
            name = self._safe_text(
                item.get("product_name") or item.get("name"),
                max_len=160,
                default=f"Item #{idx}",
            )
            qty = max(1, int(self._safe_float(item.get("quantity"), 1.0)))
            rate = self._safe_float(item.get("rate"), 0.0)
            discount_pct = min(100.0, self._safe_float(item.get("discount"), 0.0))
            line_gross = qty * rate
            line_net = round(line_gross * (1.0 - discount_pct / 100.0), 2)
            row_total = (
                round(self._safe_float(item.get("row_total"), line_net), 2)
                if item.get("row_total") is not None
                else line_net
            )
            subtotal += row_total
            items.append(
                {
                    "product_name": name,
                    "quantity": qty,
                    "rate": rate,
                    "row_total": row_total,
                }
            )

        vat_rate = min(100.0, self._safe_float(data.get("vat_rate"), 0.0))
        apply_vat = bool(data.get("apply_vat"))
        taxable_amount = round(subtotal, 2) if (apply_vat or vat_rate > 0) else 0.0
        vat_amount = (
            round(self._safe_float(data.get("vat_amount"), 0.0), 2)
            if data.get("vat_amount") is not None
            else (
                round(taxable_amount * ((vat_rate or 13.0) / 100.0), 2)
                if apply_vat
                else 0.0
            )
        )
        shipping_charge = round(self._safe_float(data.get("shipping_charge"), 0.0), 2)
        total_amount = round(subtotal + vat_amount, 2)

        context = {
            "sender_org": self._safe_text(
                data.get("sender_org"), max_len=160, default="PRICE QUOTATION"
            ),
            "sender_name": self._safe_text(
                data.get("sender_name"), max_len=120, default="Sales Team"
            ),
            "quotation_date": self._safe_text(
                data.get("quotation_date"),
                max_len=32,
                default=datetime.now().strftime("%Y-%m-%d"),
            ),
            "receiver_name": self._safe_text(
                data.get("receiver_name"), max_len=160, default="Valued Client"
            ),
            "receiver_org_email": self._safe_text(
                data.get("receiver_org_email"), max_len=160, default=""
            ),
            "receiver_address": self._safe_text(
                data.get("receiver_address"), max_len=240, default=""
            ),
            "items": items,
            "shipping_charge": shipping_charge,
            "taxable_amount": taxable_amount,
            "vat_amount": vat_amount,
            "total_amount": total_amount,
            "remarks": self._safe_text(data.get("remarks"), max_len=1000, default=""),
        }

        from apps.organization.sales.utils.report_utils import generate_quotation_pdf

        pdf_bytes = generate_quotation_pdf(context)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="Price_Quotation.pdf"'
        return response


class InvoicePaymentAPIView(APIView):
    @staticmethod
    def get_nepal_fiscal_year_from_ad(ad_date):
        bs_date = nepali_datetime.date.from_datetime_date(ad_date.date())
        year = bs_date.year
        month = bs_date.month

        if month < 4:  # Before Shrawan (BS month 4)
            return f"{year - 1}/{str(year)[-2:]}"
        return f"{year}/{str(year + 1)[-2:]}"

    def post(self, request):
        invoice_id = request.data.get("id")
        payment_method = request.data.get("payment_method")
        amount_paid = float(request.data.get("amount_paid", 0))

        if not payment_method:
            raise ValidationError({"message": "Payment Method is Required"})
        if not invoice_id:
            raise ValidationError({"message": "Invoice ID is Required"})

        try:
            invoice = Invoice.objects.get(id=invoice_id)
        except Invoice.DoesNotExist:
            raise ValidationError({"message": "Invoice not found"})

        payable_total = get_invoice_payable_total(invoice)
        already_paid = float(invoice.total_paid_amount or 0)
        current_due = max(round(payable_total - already_paid, 2), 0.0)

        if (
            invoice.invoice_status in ["DUE", "OVERDUE"]
            and amount_paid > current_due + 0.01
        ):
            raise ValidationError("Amount Paid is more than Due Amount")

        complete_payment = abs(current_due - amount_paid) <= 0.01
        partially_or_fully = None
        due_amount = current_due

        if not complete_payment:
            if invoice.invoice_status in ["DUE", "OVERDUE"]:
                date_string = request.data.get("payment_date")
                string_format = "%Y-%m-%d"

                serializer_map = {
                    "CREDIT_NOTE": CreditNoteSerializer,
                    "YTO": YTOSerializer,
                    "SUPPORT": SupportSerializer,
                }

                if payment_method in serializer_map:
                    data = {
                        "invoice": invoice.id,
                        "client": invoice.client.id,
                        "total_amount": amount_paid,
                        "credit_note_no": request.data.get("credit_note_no"),
                        "fiscal_year": datetime.strptime(
                            date_string, string_format
                        ).date(),
                        "date_issued": request.data.get("payment_date"),
                        "reason": request.data.get("reason"),
                        "description": request.data.get("description"),
                    }

                    serializer_class = serializer_map[payment_method]
                    serializer = serializer_class(data=data)
                    try:
                        serializer.is_valid(raise_exception=True)
                        serializer.save(user=request.user)
                    except Exception as e:
                        return Response(
                            {"detail": str(e)},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        )

                due_amount -= amount_paid
                partially_or_fully = "PARTIALLY_PAID"

        else:
            if invoice.invoice_status in ["DUE", "OVERDUE"]:
                date_string = request.data.get("payment_date")
                string_format = "%Y-%m-%d"

                serializer_map = {
                    "CREDIT_NOTE": CreditNoteSerializer,
                    "YTO": YTOSerializer,
                    "SUPPORT": SupportSerializer,
                }

                if payment_method in serializer_map:
                    data = {
                        "invoice": invoice.id,
                        "client": invoice.client.id,
                        "total_amount": amount_paid,
                        "credit_note_no": request.data.get("credit_note_no"),
                        "fiscal_year": datetime.strptime(
                            date_string, string_format
                        ).date(),
                        "date_issued": request.data.get("payment_date"),
                        "reason": request.data.get("reason"),
                        "description": request.data.get("description"),
                    }

                    serializer_class = serializer_map[payment_method]
                    serializer = serializer_class(data=data)
                    try:
                        serializer.is_valid(raise_exception=True)
                        serializer.save(user=request.user)
                        due_amount -= amount_paid
                    except Exception as e:
                        return Response(
                            {"detail": str(e)},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        )

            due_amount = 0.0
            partially_or_fully = "PAID"
            invoice.invoice_status = "PAID"

        # Save payment
        try:
            payment = Payment.objects.create(
                invoice=invoice,
                amount_paid=amount_paid,
                payment_status=partially_or_fully,
                payment_date=request.data["payment_date"],
                payment_method=payment_method,
                remarks=request.data.get("remarks"),
            )
        except Exception as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        invoice.total_amount = payable_total
        invoice.due_amount = max(round(due_amount, 2), 0.0)
        invoice.save()
        bump_cache_version(
            "sales_invoice_summary",
            get_org_or_user_scope(request.user, invoice.organization),
        )

        # Response
        data = {
            "id": invoice.id,
            "amount_paid": invoice.total_paid_amount,
            "invoice_status": invoice.invoice_status,
            "due_amount": invoice.due_amount,
            "payment_status": payment.payment_status,
            "payment_date": payment.payment_date,
        }
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request, pk=None):
        """Edit an existing Payment record by its ID."""
        if not pk:
            pk = request.data.get("payment_id")
        if not pk:
            return Response(
                {"detail": "Payment ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = Payment.objects.select_related("invoice").get(id=pk)
        except Payment.DoesNotExist:
            return Response(
                {"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        invoice = payment.invoice
        if invoice.user != request.user:
            return Response(
                {"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN
            )

        if "amount_paid" in request.data:
            payment.amount_paid = float(request.data["amount_paid"])
        if "payment_method" in request.data:
            payment.payment_method = request.data["payment_method"]
        if "payment_date" in request.data:
            payment.payment_date = request.data["payment_date"]
        if "remarks" in request.data:
            payment.remarks = request.data.get("remarks")
        payment.save()

        # Re-sync invoice status (excluding delivery/shipping charge)
        from django.db.models import Sum

        total_paid = invoice.payment.aggregate(total=Sum("amount_paid"))["total"] or 0
        payable_total = get_invoice_payable_total(invoice)
        invoice.total_amount = payable_total
        invoice.due_amount = max(round(payable_total - float(total_paid), 2), 0.0)
        if invoice.due_amount <= 0.01 and float(total_paid) > 0:
            invoice.due_amount = 0.0
            invoice.invoice_status = "PAID"
            payment.payment_status = "PAID"
            payment.save()
        else:
            invoice.invoice_status = "DUE"
        invoice.save()
        bump_cache_version(
            "sales_invoice_summary",
            get_org_or_user_scope(request.user, invoice.organization),
        )

        return Response(PaymentSerializer(payment).data, status=status.HTTP_200_OK)

    def delete(self, request, pk=None):
        """Delete a Payment record and re-sync the invoice status."""
        if not pk:
            pk = request.query_params.get("payment_id")
        if not pk:
            return Response(
                {"detail": "Payment ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = Payment.objects.select_related("invoice").get(id=pk)
        except Payment.DoesNotExist:
            return Response(
                {"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        invoice = payment.invoice
        if invoice.user != request.user:
            return Response(
                {"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN
            )

        payment.delete()

        from django.db.models import Sum

        total_paid = invoice.payment.aggregate(total=Sum("amount_paid"))["total"] or 0
        payable_total = get_invoice_payable_total(invoice)
        invoice.total_amount = payable_total
        invoice.due_amount = max(round(payable_total - float(total_paid), 2), 0.0)
        if invoice.due_amount <= 0.01 and float(total_paid) > 0:
            invoice.due_amount = 0.0
            invoice.invoice_status = "PAID"
        else:
            invoice.invoice_status = "DUE"
        invoice.save()
        bump_cache_version(
            "sales_invoice_summary",
            get_org_or_user_scope(request.user, invoice.organization),
        )

        return Response(
            {
                "detail": "Payment deleted.",
                "invoice_id": invoice.id,
                "invoice_status": invoice.invoice_status,
                "due_amount": invoice.due_amount,
                "amount_paid": total_paid,
            },
            status=status.HTTP_200_OK,
        )


class SalesPurchaseChartViewSet(ReadOnlyModelViewSet):
    @action(detail=False, methods=["get"])
    def daily(self, request):
        return self.get_aggregated_data(request, period="daily")

    @action(detail=False, methods=["get"])
    def monthly(self, request):
        return self.get_aggregated_data(request, period="monthly")

    def get_aggregated_data(self, request, period):
        trunc = TruncDate if period == "daily" else TruncMonth
        client = request.query_params.get("client")

        active_org = get_active_organization(request.user, request=request)
        invoice_filters = (
            {"organization": active_org} if active_org else {"user": request.user}
        )
        purchase_filters = (
            {"organization": active_org} if active_org else {"user": request.user}
        )
        expense_filters = (
            {"organization": active_org} if active_org else {"user": request.user}
        )

        if client:
            invoice_filters["client"] = client
            # purchase_filters["purchase__client"] = client

        try:
            sales = (
                Invoice.objects.filter(**invoice_filters)
                .annotate(period=trunc("date"))
                .values("period")
                .annotate(sales=Sum(("total_amount")))
                .order_by("period")
            )
            # sales = self.get_days_by_batched(sales)

            purchase = (
                PurchaseOrder.objects.filter(**purchase_filters)
                .annotate(period=trunc("date"))
                .values("period")
                .annotate(purchase=Sum(("total_amount")))
                .order_by("period")
            )

            expense = (
                Expense.objects.filter(**expense_filters)
                .annotate(period=trunc("date"))
                .values("period")
                .annotate(expense=Sum(("total_amount")))
                .order_by("period")
            )

            return Response({"sales": sales, "purchase": purchase, "expense": expense})

        except Exception as e:
            return Response(
                {"detail": f"{e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class LedgerViewSet(ReadOnlyModelViewSet):
    def list(self, request):
        client_id = request.query_params.get("client_id", None)
        from_date = request.query_params.get("from_date").replace("/", "-")
        to_date = request.query_params.get("to_date").replace("/", "-")
        active_org = get_active_organization(request.user, request=request)

        if client_id:
            org_filter_inv = (
                {"organization": active_org} if active_org else {"user": request.user}
            )
            invoice_qs = Invoice.objects.filter(
                client_id=client_id, date__range=[from_date, to_date], **org_filter_inv
            )
            pay_org_filter = (
                {"invoice__organization": active_org}
                if active_org
                else {"invoice__user": request.user}
            )
            payment_qs = Payment.objects.filter(
                invoice__client_id=client_id,
                payment_date__range=[from_date, to_date],
                **pay_org_filter,
            )
            credit_note_qs = CreditNote.objects.filter(
                client_id=client_id,
                date_issued__range=[from_date, to_date],
                **org_filter_inv,
            )

            client_obj = Client.objects.filter(id=client_id).first()
            if client_obj:
                org_filter_liab = (
                    {"organization": active_org}
                    if active_org
                    else {"user": request.user}
                )
                liability_qs = Liability.objects.filter(
                    Q(party__name=client_obj.client_name)
                    | Q(lender_name=client_obj.client_name),
                    **org_filter_liab,
                ).filter(
                    Q(start_date__range=[from_date, to_date])
                    | Q(
                        start_date__isnull=True,
                        created_at__date__range=[from_date, to_date],
                    )
                )
                pay_liab_org_filter = (
                    {"liability__organization": active_org}
                    if active_org
                    else {"liability__user": request.user}
                )
                liability_payment_qs = LiabilityPayment.objects.filter(
                    Q(liability__party__name=client_obj.client_name)
                    | Q(liability__lender_name=client_obj.client_name),
                    payment_date__range=[from_date, to_date],
                    **pay_liab_org_filter,
                )
            else:
                liability_qs = Liability.objects.none()
                liability_payment_qs = LiabilityPayment.objects.none()
        else:
            if active_org:
                invoice_qs = Invoice.objects.filter(
                    organization=active_org, date__date__range=[from_date, to_date]
                )
                payment_qs = Payment.objects.filter(
                    invoice__organization=active_org,
                    payment_date__date__range=[from_date, to_date],
                )
                credit_note_qs = CreditNote.objects.filter(
                    organization=active_org, date_issued__range=[from_date, to_date]
                )
                liability_qs = Liability.objects.filter(organization=active_org).filter(
                    Q(start_date__range=[from_date, to_date])
                    | Q(
                        start_date__isnull=True,
                        created_at__date__range=[from_date, to_date],
                    )
                )
                liability_payment_qs = LiabilityPayment.objects.filter(
                    liability__organization=active_org,
                    payment_date__range=[from_date, to_date],
                )
            else:
                invoice_qs = Invoice.objects.filter(
                    user=request.user, date__date__range=[from_date, to_date]
                )
                payment_qs = Payment.objects.filter(
                    invoice__user=request.user,
                    payment_date__date__range=[from_date, to_date],
                )
                credit_note_qs = CreditNote.objects.filter(
                    user=request.user, date_issued__range=[from_date, to_date]
                )
                liability_qs = Liability.objects.filter(user=request.user).filter(
                    Q(start_date__range=[from_date, to_date])
                    | Q(
                        start_date__isnull=True,
                        created_at__date__range=[from_date, to_date],
                    )
                )
                liability_payment_qs = LiabilityPayment.objects.filter(
                    liability__user=request.user,
                    payment_date__range=[from_date, to_date],
                )

        # Assign ledger type
        for inv in invoice_qs:
            inv.ledger_type = "debit"
        for pay in payment_qs:
            pay.ledger_type = "credit"
        for cn in credit_note_qs:
            cn.ledger_type = "credit"
        for liab in liability_qs:
            liab.ledger_type = "credit"
        for liab_pay in liability_payment_qs:
            liab_pay.ledger_type = "debit"

        # Function to get naive datetime for sorting
        def get_naive_datetime(obj):
            dt = (
                getattr(obj, "date", None)
                or getattr(obj, "payment_date", None)
                or getattr(obj, "date_issued", None)
                or getattr(obj, "start_date", None)
                or getattr(obj, "created_at", None)
            )
            if dt is None:
                return datetime.min
            if isinstance(dt, datetime):
                return dt.replace(tzinfo=None)
            # dt is a date
            return datetime(dt.year, dt.month, dt.day)

        combined_qs = sorted(
            chain(
                invoice_qs,
                payment_qs,
                credit_note_qs,
                liability_qs,
                liability_payment_qs,
            ),
            key=get_naive_datetime,
        )

        if not combined_qs:
            return Response({"detail": "No ledger entries found."}, status=204)

        ledger = []
        for obj in combined_qs:
            if isinstance(obj, Invoice):
                serializer = InvoiceSerializer(obj)
                data = serializer.data
                data["transaction_type"] = "debit"
                data["transaction_date"] = obj.date
                client_name = (
                    obj.retailer_name
                    if obj.client_type == "retailer"
                    else (obj.client.client_name if obj.client else "UNKNOWN")
                )
                data["client_name"] = client_name
                data["payment_status"] = "-"
                if obj.total_amount == obj.total_paid_amount:
                    data["description"] = "This Invoice is fully paid"
                else:
                    data["description"] = "This Invoice has due"
                ledger.append(data)

            elif isinstance(obj, Payment):
                serializer = PaymentSerializer(obj)
                data = serializer.data
                data["transaction_type"] = "credit"
                data["transaction_date"] = obj.payment_date
                data["bill_number"] = (
                    obj.invoice.bill_number if obj.invoice else "UNKNOWN"
                )
                data["fiscal_year"] = (
                    obj.invoice.fiscal_year if obj.invoice else "UNKNOWN"
                )
                data["client_name"] = (
                    obj.invoice.retailer_name
                    if obj.invoice and obj.invoice.client_type == "retailer"
                    else (
                        obj.invoice.client.client_name
                        if obj.invoice and obj.invoice.client
                        else "UNKNOWN"
                    )
                )
                data["payment_status"] = obj.payment_status
                if obj.payment_method == "CREDIT_NOTE":
                    data["description"] = "Credit Note"
                elif obj.payment_method == "YTO":
                    data["description"] = "YTO"
                else:
                    data["description"] = "Payment Made"
                ledger.append(data)

            elif isinstance(obj, CreditNote):
                serializer = CreditNoteSerializer(obj, context={"request": request})
                data = serializer.data
                data["transaction_type"] = "credit"
                data["transaction_date"] = obj.date_issued
                data["amount_paid"] = (
                    float(obj.total_amount) if obj.total_amount else 0.0
                )
                data["bill_number"] = (
                    obj.invoice.bill_number if obj.invoice else obj.credit_note_no
                )
                data["fiscal_year"] = (
                    obj.invoice.fiscal_year if obj.invoice else obj.fiscal_year
                )
                if obj.invoice:
                    data["client_name"] = (
                        obj.invoice.retailer_name
                        if obj.invoice.client_type == "retailer"
                        else (
                            obj.invoice.client.client_name
                            if obj.invoice.client
                            else "UNKNOWN"
                        )
                    )
                else:
                    data["client_name"] = (
                        obj.client.client_name if obj.client else "UNKNOWN"
                    )
                data["payment_status"] = "CREDIT_NOTE"
                data["description"] = (
                    f"Credit Note: {obj.reason}"
                    if obj.reason
                    else "Credit Note / Sales Return"
                )
                ledger.append(data)

            elif isinstance(obj, Liability):
                tx_date = obj.start_date or (
                    obj.created_at.date() if obj.created_at else date.today()
                )
                fiscal_year = get_nepal_fiscal_year_from_ad(tx_date)
                client_name = obj.lender_name or (
                    obj.party.name if obj.party else "Liability"
                )
                data = {
                    "id": obj.id,
                    "bill_number": f"LIAB-{obj.id}",
                    "total_amount": float(obj.principal_amount),
                    "amount_paid": float(obj.principal_amount),
                    "fiscal_year": fiscal_year,
                    "transaction_type": "credit",
                    "transaction_date": str(tx_date),
                    "client_name": client_name,
                    "payment_status": "LIABILITY",
                    "description": f"Liability ({obj.get_liability_type_display()}): {obj.name}",
                }
                ledger.append(data)

            elif isinstance(obj, LiabilityPayment):
                tx_date = obj.payment_date
                fiscal_year = get_nepal_fiscal_year_from_ad(tx_date)
                client_name = obj.liability.lender_name or (
                    obj.liability.party.name if obj.liability.party else "Liability"
                )
                data = {
                    "id": obj.id,
                    "bill_number": f"LPAY-{obj.id}",
                    "total_amount": float(obj.amount),
                    "amount_paid": float(obj.amount),
                    "fiscal_year": fiscal_year,
                    "transaction_type": "debit",
                    "transaction_date": str(tx_date),
                    "client_name": client_name,
                    "payment_status": "LIABILITY_PAYMENT",
                    "description": f"Liability Payment: {obj.liability.name} ({obj.get_payment_method_display()})",
                }
                ledger.append(data)

        return Response(ledger)

    @action(detail=False, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request):
        from apps.organization.sales.utils.report_utils import generate_ledger_pdf

        response = self.list(request)
        if response.status_code != 200:
            return response

        ledger_data = response.data
        if not ledger_data or not isinstance(ledger_data, list):
            return Response(
                {"detail": "No ledger entries to export."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Re-sort chronologically oldest first to calculate running balance correctly
        sorted_entries = sorted(
            ledger_data, key=lambda x: str(x.get("transaction_date") or "")
        )

        balance = 0.0
        tot_debit = 0.0
        tot_credit = 0.0

        computed_entries = []
        for entry in sorted_entries:
            tx_type = entry.get("transaction_type")
            debit = float(entry.get("total_amount") or 0) if tx_type == "debit" else 0.0
            credit = (
                float(entry.get("amount_paid") or 0) if tx_type == "credit" else 0.0
            )

            tot_debit += debit
            tot_credit += credit
            balance += debit - credit

            entry_copy = dict(entry)
            entry_copy["balance"] = balance
            computed_entries.append(entry_copy)

        # Re-sort descending (newest first) for document display
        computed_entries.sort(
            key=lambda x: str(x.get("transaction_date") or ""), reverse=True
        )

        client_id = request.query_params.get("client_id", None)
        active_org = get_active_organization(request.user, request=request)
        org_filter = Q(organization=active_org) if active_org else Q(user=request.user)

        client_info = {}
        if client_id:
            try:
                c_obj = Client.objects.get(Q(id=client_id) & org_filter)
                client_info = {
                    "id": c_obj.id,
                    "client_name": c_obj.client_name,
                    "contact_no": c_obj.contact_no,
                    "email_address": c_obj.email_address,
                    "address_line_1": c_obj.address_line_1,
                    "pan_number": c_obj.pan_number,
                    "vat_number": c_obj.vat_number,
                }
            except Client.DoesNotExist:
                client_info = {"client_name": "Selected Client"}
        else:
            client_info = {"client_name": "All Parties"}

        date_range = {
            "from_date": request.query_params.get("from_date", "N/A"),
            "to_date": request.query_params.get("to_date", "N/A"),
        }

        summary = {
            "total_debit": round(tot_debit, 2),
            "total_credit": round(tot_credit, 2),
            "net_balance": round(balance, 2),
        }

        org_name = active_org.organization_name if active_org else "My Business"

        pdf_bytes = generate_ledger_pdf(
            computed_entries, client_info, date_range, summary, org_name
        )

        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        filename = f"Statement_of_Account_{date_range['from_date']}_to_{date_range['to_date']}.pdf"
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp


class SalesProductView(APIView):
    def get(self, request):
        client = request.query_params.get("client", None)
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            filter_kwargs = {"invoice__organization": active_org}
        else:
            filter_kwargs = {"user": request.user}
        if client:
            filter_kwargs["invoice__client__id"] = client
        queryset = InvoiceProduct.objects.filter(**filter_kwargs)

        # values(product__name).anno... In response, product__name aaucha
        # Rename Gareko product = F("product__name")
        try:
            data = (
                # __date this does not extract just date while grouping
                queryset.annotate(
                    period=TruncDate("invoice__date")
                )  # extract just the date
                .values(
                    "period",
                    product_name=F("product__name"),
                )
                .annotate(count=Sum("quantity"))
                # .annotate(
                #     row_number=Window(
                #         expression=RowNumber(),
                #         order_by=F("count").desc(),
                #     )
                # )
                # .filter(row_number__lte=4)
                .order_by("period")
            )
        except Exception as e:
            traceback.print_exc()
            return Response(repr(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(data, status=status.HTTP_200_OK)


class InvoiceStatusSummaryView(APIView):
    """
    GET /api/sales/invoice-status-summary/   — Paid / partial / due / overdue
    breakdown for the dashboard, scoped to the authenticated user's data.

    Supports query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD
        ?client=<id>
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from django.db.models import Sum as _Sum
            from apps.account.models import get_active_organization
            from apps.utils import parse_date_range_bs_to_ad

            active_org = get_active_organization(request.user, request=request)
            scope = get_org_or_user_scope(request.user, active_org)
            client = request.query_params.get("client")
            from_date_str = request.query_params.get("from_date")
            to_date_str = request.query_params.get("to_date")
            cache_key = make_versioned_key(
                "sales_invoice_summary",
                scope,
                suffix=f"c={client or ''}&f={from_date_str or ''}&t={to_date_str or ''}",
            )
            cached = safe_cache_get(cache_key)
            if cached is not None:
                return Response(cached, status=status.HTTP_200_OK)

            org_filter = (
                Q(organization=active_org) if active_org else Q(user=request.user)
            )

            from_datetime, to_datetime = parse_date_range_bs_to_ad(
                from_date_str, to_date_str
            )

            qs = Invoice.objects.filter(org_filter)
            if client and str(client).isdigit():
                qs = qs.filter(client_id=int(client))
            if from_datetime:
                qs = qs.filter(date__gte=from_datetime)
            if to_datetime:
                qs = qs.filter(date__lte=to_datetime)

            invoices = list(
                qs.annotate(_paid=_Sum("payment__amount_paid")).select_related("client")
            )

            result = {
                "total": {"count": 0, "amount": 0.0},
                "paid": {"count": 0, "amount": 0.0},
                "partial": {"count": 0, "amount": 0.0},
                "due": {"count": 0, "amount": 0.0},
                "overdue": {"count": 0, "amount": 0.0},
            }
            today = date.today()

            for inv in invoices:
                total = float(inv.total_amount or 0)
                paid = float(inv._paid or 0) if inv._paid else 0.0
                due = inv.due_amount
                due_amt = float(due) if due is not None else max(0.0, total - paid)
                is_overdue = inv.invoice_status == "OVERDUE" or (
                    inv.due_date and inv.due_date < today and due_amt > 0
                )

                result["total"]["count"] += 1
                result["total"]["amount"] += total

                if due_amt <= 0:
                    result["paid"]["count"] += 1
                    result["paid"]["amount"] += total
                elif is_overdue:
                    result["overdue"]["count"] += 1
                    result["overdue"]["amount"] += due_amt
                elif inv.invoice_status == "PARTIALLY_PAID" or paid > 0:
                    result["partial"]["count"] += 1
                    result["partial"]["amount"] += due_amt
                else:
                    result["due"]["count"] += 1
                    result["due"]["amount"] += due_amt

            outstanding = (
                result["partial"]["amount"]
                + result["due"]["amount"]
                + result["overdue"]["amount"]
            )
            unpaid_count = (
                result["partial"]["count"]
                + result["due"]["count"]
                + result["overdue"]["count"]
            )

            def rounded(bucket):
                return {
                    "count": bucket["count"],
                    "amount": round(bucket["amount"], 2),
                }

            payload = {
                "total": rounded(result["total"]),
                "paid": rounded(result["paid"]),
                "partial": rounded(result["partial"]),
                "due": rounded(result["due"]),
                "overdue": rounded(result["overdue"]),
                "outstanding": round(outstanding, 2),
                "unpaid": {
                    "count": unpaid_count,
                    "amount": round(outstanding, 2),
                },
            }
            safe_cache_set(cache_key, payload, timeout=60)
            return Response(payload, status=status.HTTP_200_OK)
        except Exception:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class RecentPaymentsView(APIView):
    """
    GET /api/sales/recent-payments/   — Latest payment records for the dashboard.

    Supports query params:
        ?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD
        ?client=<id>
        ?limit=<int>
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from apps.account.models import get_active_organization
            from apps.utils import parse_date_range_bs_to_ad

            active_org = get_active_organization(request.user, request=request)
            pay_org_filter = (
                Q(invoice__organization=active_org)
                if active_org
                else Q(invoice__user=request.user)
            )

            client = request.query_params.get("client")
            from_date_str = request.query_params.get("from_date")
            to_date_str = request.query_params.get("to_date")
            try:
                limit = max(1, min(50, int(request.query_params.get("limit", 8))))
            except (TypeError, ValueError):
                limit = 8

            from_datetime, to_datetime = parse_date_range_bs_to_ad(
                from_date_str, to_date_str
            )

            qs = Payment.objects.filter(pay_org_filter).select_related(
                "invoice__client"
            )
            if client and str(client).isdigit():
                qs = qs.filter(invoice__client_id=int(client))
            if from_datetime:
                qs = qs.filter(payment_date__gte=from_datetime)
            if to_datetime:
                qs = qs.filter(payment_date__lte=to_datetime)

            payments = qs.order_by("-payment_date")[:limit]

            data = []
            for p in payments:
                inv = p.invoice
                client_name = None
                if inv:
                    if getattr(inv, "client", None):
                        client_name = inv.client.client_name
                    else:
                        client_name = inv.retailer_name
                data.append(
                    {
                        "id": p.id,
                        "invoice_id": inv.id if inv else None,
                        "bill_number": inv.bill_number if inv else None,
                        "client_name": client_name,
                        "date": p.payment_date,
                        "method": p.payment_method,
                        "amount": p.amount_paid,
                        "status": p.payment_status,
                    }
                )

            return Response(data, status=status.HTTP_200_OK)
        except Exception:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CreditNoteAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            credit_notes = CreditNote.objects.filter(organization=active_org)
        else:
            credit_notes = CreditNote.objects.filter(user=request.user)
        serializer = CreditNoteSerializer(
            credit_notes, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, format=None):
        if "products" not in request.data or not isinstance(
            request.data["products"], list
        ):
            return Response(
                {"error": "No products found"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Validate product entries first
        for product_data in request.data["products"]:
            if not all(k in product_data for k in ("product", "quantity", "price")):
                return Response(
                    {"error": "Product, Quantity and Price is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if float(product_data["price"]) <= 0 or int(product_data["quantity"]) <= 0:
                return Response(
                    {"message": "Quantity and price must be greater than zero."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            with transaction.atomic():
                # VERIFY TOTAL COST AND RAISE IF ANY ERROR
                products = request.data.get("products", [])
                calc_total = round(
                    sum(
                        float(p.get("quantity", 0)) * float(p.get("price", 0))
                        for p in products
                    ),
                    2,
                )

                request_data = request.data.copy()
                if "total_amount" not in request_data or request_data[
                    "total_amount"
                ] in (None, ""):
                    request_data["total_amount"] = calc_total

                if "date" in request_data:
                    today_str = request_data.get("date")
                    now = datetime.now().time().strftime("%H:%M:%S")
                    request_data["date_issued"] = f"{today_str}T{now}"

                active_org = get_active_organization(request.user, request=request)
                if not request_data.get("credit_note_no"):
                    last_credit_note = (
                        CreditNote.objects.filter(organization=active_org)
                        .order_by("id")
                        .last()
                    )
                    if last_credit_note and last_credit_note.credit_note_no:
                        import re

                        match = re.search(r"\d+$", last_credit_note.credit_note_no)
                        if match:
                            new_num = int(match.group()) + 1
                        else:
                            new_num = (
                                CreditNote.objects.filter(
                                    organization=active_org
                                ).count()
                                + 1
                            )
                    else:
                        new_num = 1
                    request_data["credit_note_no"] = f"CN-{new_num}"

                serializer = CreditNoteSerializer(
                    data=request_data, context={"request": request}
                )
                serializer.is_valid(raise_exception=True)

                active_org = get_active_organization(request.user, request=request)
                credit_note = serializer.save(
                    user=request.user, organization=active_org
                )

                for product_data in request.data["products"]:
                    product_data["credit_note"] = credit_note.id
                    if "row_total" not in product_data:
                        product_data["row_total"] = round(
                            float(product_data.get("quantity", 0))
                            * float(product_data.get("price", 0)),
                            2,
                        )
                    product_serializer = CreditNoteProductSerializer(
                        data=product_data, context={"request": request}
                    )
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user)

                # Update the invoice due_amount if invoice is linked
                if credit_note.invoice:
                    invoice = credit_note.invoice
                    credit_amount = float(credit_note.total_amount)

                    if float(invoice.due_amount) > credit_amount:
                        invoice.due_amount = float(invoice.due_amount) - credit_amount
                        invoice.invoice_status = "PARTIALLY_PAID"
                    else:
                        invoice.due_amount = 0.0
                        invoice.invoice_status = "PAID"
                    invoice.save()

                credit_note.save()

                return Response(
                    {
                        "message": "Credit note has been created",
                        "credit_note_id": credit_note.pk,
                        "invoice_id": credit_note.pk,
                    },
                    status=status.HTTP_201_CREATED,
                )

        except IntegrityError as e:
            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValidationError as e:
            if "credit_note_no" in str(e):
                raise ValidationError(
                    "Credit note with thie Credit Note Number already exists."
                )

            error_msg = e.detail
            if isinstance(error_msg, dict):
                if "non_field_errors" in error_msg:
                    error_msg = error_msg["non_field_errors"][0]
                else:
                    key, val = next(iter(error_msg.items()))
                    error_msg = (
                        f"{key}: {val[0]}" if isinstance(val, list) else f"{key}: {val}"
                    )
            elif isinstance(error_msg, list):
                error_msg = error_msg[0]

            return Response(
                {"error": error_msg, "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            import traceback

            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": f"{e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CreditNoteDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            return CreditNote.objects.get(pk=pk, organization=active_org)
        return CreditNote.objects.get(pk=pk, user=request.user)

    def get(self, request, pk):
        try:
            credit_note = self.get_object(pk, request)
            serializer = CreditNoteSerializer(credit_note, context={"request": request})
            return Response(serializer.data, status=status.HTTP_200_OK)
        except CreditNote.DoesNotExist:
            return Response(
                {"error": "Credit note not found"}, status=status.HTTP_404_NOT_FOUND
            )

    def put(self, request, pk):
        try:
            credit_note = self.get_object(pk, request)
        except CreditNote.DoesNotExist:
            return Response(
                {"error": "Credit note not found"}, status=status.HTTP_404_NOT_FOUND
            )

        products = request.data.get("products", [])
        if products and isinstance(products, list):
            for product_data in products:
                if (
                    float(product_data.get("price", 0)) <= 0
                    or int(product_data.get("quantity", 0)) <= 0
                ):
                    return Response(
                        {"message": "Quantity and price must be greater than zero."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            calc_total = round(
                sum(
                    float(p.get("quantity", 0)) * float(p.get("price", 0))
                    for p in products
                ),
                2,
            )
            request_data = request.data.copy()
            if "total_amount" not in request_data or request_data["total_amount"] in (
                None,
                "",
            ):
                request_data["total_amount"] = calc_total
        else:
            request_data = request.data.copy()

        if "date" in request_data:
            today_str = request_data.get("date")
            now = datetime.now().time().strftime("%H:%M:%S")
            request_data["date_issued"] = f"{today_str}T{now}"

        try:
            with transaction.atomic():
                serializer = CreditNoteSerializer(
                    credit_note,
                    data=request_data,
                    partial=True,
                    context={"request": request},
                )
                serializer.is_valid(raise_exception=True)
                updated_credit_note = serializer.save()

                if "products" in request.data and isinstance(products, list):
                    CreditNoteProduct.objects.filter(
                        credit_note=updated_credit_note
                    ).delete()
                    for product_data in products:
                        p_data = product_data.copy()
                        p_data["credit_note"] = updated_credit_note.id
                        if "row_total" not in p_data:
                            p_data["row_total"] = round(
                                float(p_data.get("quantity", 0))
                                * float(p_data.get("price", 0)),
                                2,
                            )
                        product_serializer = CreditNoteProductSerializer(
                            data=p_data, context={"request": request}
                        )
                        product_serializer.is_valid(raise_exception=True)
                        product_serializer.save(user=request.user)

                return Response(
                    {
                        "message": "Credit note has been updated",
                        "credit_note_id": updated_credit_note.pk,
                    },
                    status=status.HTTP_200_OK,
                )
        except ValidationError as e:
            return Response(
                {"error": getattr(e, "detail", str(e))},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def delete(self, request, pk):
        try:
            credit_note = self.get_object(pk, request)
        except CreditNote.DoesNotExist:
            return Response(
                {"error": "Credit note not found"}, status=status.HTTP_404_NOT_FOUND
            )

        try:
            with transaction.atomic():
                CreditNoteProduct.objects.filter(credit_note=credit_note).delete()
                credit_note.delete()
                return Response(
                    {"message": "Credit note deleted successfully"},
                    status=status.HTTP_200_OK,
                )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class YtoClaimAPIView(APIView):
    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            credit_notes = YtoClaim.objects.filter(invoice__organization=active_org)
        else:
            credit_notes = YtoClaim.objects.filter(user=request.user)
        serializer = YTOSerializer(credit_notes, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ClientSupprtAPIView(APIView):
    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            credit_notes = Support.objects.filter(invoice__organization=active_org)
        else:
            credit_notes = Support.objects.filter(user=request.user)
        serializer = SupportSerializer(credit_notes, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


def get_top_clients(
    user_id, organization_id, fiscal_year=None, from_date=None, to_date=None
):
    if from_date or to_date:
        query = """
            SELECT NULL::text AS fiscal_year,
                   c.id::integer AS client_id,
                   c.client_name::text,
                   SUM(inv.total_amount)::numeric AS total_sales
            FROM sales_data.client c
            JOIN sales_data.invoice inv ON c.id = inv.client_id
            WHERE (%s IS NOT NULL AND inv.organization_id = %s
                   OR (%s IS NULL AND c.user_id = %s))
              AND (%s IS NULL OR inv.date >= %s)
              AND (%s IS NULL OR inv.date <= %s)
            GROUP BY c.id, c.client_name
            ORDER BY total_sales DESC;
        """
        with connection.cursor() as cursor:
            cursor.execute(
                query,
                [
                    organization_id,
                    organization_id,
                    organization_id,
                    user_id,
                    from_date,
                    from_date,
                    to_date,
                    to_date,
                ],
            )
            columns = [col[0] for col in cursor.description]
            result = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return result
    if not fiscal_year:
        fiscal_year = get_nepal_fiscal_year()
    query = """
        SELECT * FROM sales_data.top_clients(%s, %s, %s);
    """
    with connection.cursor() as cursor:
        cursor.execute(query, [user_id, organization_id, fiscal_year])
        columns = [col[0] for col in cursor.description]
        result = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return result


class TopClientsApiView(APIView):
    def get(self, request):
        fiscal_year = request.query_params.get("fiscal_year")
        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")
        from_date = None
        to_date = None
        if from_date_str or to_date_str:
            from apps.utils import parse_date_range_bs_to_ad

            from_datetime, to_datetime = parse_date_range_bs_to_ad(
                from_date_str, to_date_str
            )
            from_date = from_datetime.date() if from_datetime else None
            to_date = to_datetime.date() if to_datetime else None
        active_org = get_active_organization(request.user, request=request)
        org_id = active_org.id if active_org else None
        clients = get_top_clients(
            request.user.id, org_id, fiscal_year, from_date, to_date
        )
        return Response(clients, status=status.HTTP_200_OK)


class MonthlySalesDuesOverDues(APIView):
    def get_fiscal_year(self):
        today = nepali_datetime.date.today()
        year = today.year
        if today.month < 4:
            return f"{year - 1}/{str(year)[-2:]}"
        else:
            return f"{year}/{str(year + 1)[-2:]}"

    def monthly_sales_dues_overdues(self, fiscal_year, user_id, organization_id=None):
        where_cond = "i.organization_id = %s" if organization_id else "i.user_id = %s"
        target_id = organization_id if organization_id else user_id
        query = f"""
            SELECT
                i.fiscal_year::text,
                i.user_id::int,
                CASE EXTRACT(MONTH FROM i.date)
                    WHEN 4 THEN 'Baishakh'
                    WHEN 5 THEN 'Jestha'
                    WHEN 6 THEN 'Ashadh'
                    WHEN 7 THEN 'Shrawan'
                    WHEN 8 THEN 'Bhadra'
                    WHEN 9 THEN 'Ashwin'
                    WHEN 10 THEN 'Kartik'
                    WHEN 11 THEN 'Mangsir'
                    WHEN 12 THEN 'Poush'
                    WHEN 1 THEN 'Magh'
                    WHEN 2 THEN 'Falgun'
                    WHEN 3 THEN 'Chaitra'
                END AS nepali_month,
                COALESCE(SUM(i.due_amount), 0)::numeric AS total_dues,
                COALESCE(SUM(
                    CASE 
                        WHEN i.invoice_status = 'OVERDUE' THEN i.due_amount
                        ELSE 0
                    END
                ), 0)::numeric AS total_overdues,
                COALESCE(SUM(i.total_amount), 0)::numeric AS total_sales,
                COALESCE(SUM(p.total_paid), 0)::numeric AS paid_amount
            FROM sales_data.invoice i
            LEFT JOIN (
                SELECT invoice_id, SUM(amount_paid) AS total_paid
                FROM sales_data.payment
                GROUP BY invoice_id
            ) p ON p.invoice_id = i.id
            WHERE i.fiscal_year = %s
              AND {where_cond}
            GROUP BY 
                i.fiscal_year,
                i.user_id,
                nepali_month
            ORDER BY 
                MIN(EXTRACT(MONTH FROM i.date));
        """
        with connection.cursor() as cursor:
            cursor.execute(query, [fiscal_year, target_id])
            columns = []
            for col in cursor.description:
                columns.append(col[0])
            result = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return result

    def monthly_sales_dues_overdues_client_wise(
        self, fiscal_year, user_id, client_id, organization_id=None
    ):
        where_cond = "i.organization_id = %s" if organization_id else "i.user_id = %s"
        target_id = organization_id if organization_id else user_id
        query = f"""
            SELECT
                i.fiscal_year::text,
                i.user_id::int,
                CASE EXTRACT(MONTH FROM i.date)
                    WHEN 4 THEN 'Baishakh'
                    WHEN 5 THEN 'Jestha'
                    WHEN 6 THEN 'Ashadh'
                    WHEN 7 THEN 'Shrawan'
                    WHEN 8 THEN 'Bhadra'
                    WHEN 9 THEN 'Ashwin'
                    WHEN 10 THEN 'Kartik'
                    WHEN 11 THEN 'Mangsir'
                    WHEN 12 THEN 'Poush'
                    WHEN 1 THEN 'Magh'
                    WHEN 2 THEN 'Falgun'
                    WHEN 3 THEN 'Chaitra'
                END AS nepali_month,
                COALESCE(SUM(i.due_amount), 0)::numeric AS total_dues,
                COALESCE(SUM(
                    CASE 
                        WHEN i.invoice_status = 'OVERDUE' THEN i.due_amount
                        ELSE 0
                    END
                ), 0)::numeric AS total_overdues,
                COALESCE(SUM(i.total_amount), 0)::numeric AS total_sales,
                COALESCE(SUM(p.total_paid), 0)::numeric AS paid_amount,
                i.client_id::int
            FROM sales_data.invoice i
            LEFT JOIN (
                SELECT invoice_id, SUM(amount_paid) AS total_paid
                FROM sales_data.payment
                GROUP BY invoice_id
            ) p ON p.invoice_id = i.id
            WHERE i.fiscal_year = %s
              AND {where_cond}
              AND i.client_id = %s
            GROUP BY 
                i.fiscal_year,
                i.user_id,
                nepali_month,
                i.client_id
            ORDER BY 
                MIN(EXTRACT(MONTH FROM i.date));
        """
        with connection.cursor() as cursor:
            cursor.execute(query, [fiscal_year, target_id, client_id])
            columns = []
            for col in cursor.description:
                columns.append(col[0])
            result = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return result

    def get(self, request):
        from_date = request.query_params.get("from_date")
        to_date = request.query_params.get("to_date")
        client_id = request.query_params.get("client", None)
        active_org = get_active_organization(request.user, request=request)
        org_id = active_org.id if active_org else None

        if from_date and to_date:
            from_date_cleaned = from_date.replace("/", "-")
            to_date_cleaned = to_date.replace("/", "-")
            from apps.utils import parse_date_range_bs_to_ad

            start_datetime, end_datetime = parse_date_range_bs_to_ad(
                from_date_cleaned, to_date_cleaned
            )

            where_cond = "i.organization_id = %s" if org_id else "i.user_id = %s"
            target_id = org_id if org_id else request.user.id
            query = f"""
                SELECT
                    i.fiscal_year::text,
                    i.user_id::int,
                    CASE EXTRACT(MONTH FROM i.date)
                        WHEN 4 THEN 'Baishakh'
                        WHEN 5 THEN 'Jestha'
                        WHEN 6 THEN 'Ashadh'
                        WHEN 7 THEN 'Shrawan'
                        WHEN 8 THEN 'Bhadra'
                        WHEN 9 THEN 'Ashwin'
                        WHEN 10 THEN 'Kartik'
                        WHEN 11 THEN 'Mangsir'
                        WHEN 12 THEN 'Poush'
                        WHEN 1 THEN 'Magh'
                        WHEN 2 THEN 'Falgun'
                        WHEN 3 THEN 'Chaitra'
                    END AS nepali_month,
                    COALESCE(SUM(i.due_amount), 0)::numeric AS total_dues,
                    COALESCE(SUM(CASE WHEN i.invoice_status = 'OVERDUE' THEN i.due_amount ELSE 0 END), 0)::numeric AS total_overdues,
                    COALESCE(SUM(i.total_amount), 0)::numeric AS total_sales,
                    COALESCE(SUM(p.total_paid), 0)::numeric AS paid_amount
                FROM sales_data.invoice i
                LEFT JOIN (
                    SELECT invoice_id, SUM(amount_paid) AS total_paid
                    FROM sales_data.payment
                    GROUP BY invoice_id
                ) p ON p.invoice_id = i.id
                WHERE {where_cond}
                  AND i.date >= %s
                  AND i.date <= %s
            """
            params = [target_id, start_datetime, end_datetime]
            if client_id:
                query += " AND i.client_id = %s"
                params.append(client_id)

            query += " GROUP BY i.fiscal_year, i.user_id, nepali_month ORDER BY MIN(EXTRACT(MONTH FROM i.date))"

            with connection.cursor() as cursor:
                cursor.execute(query, params)
                columns = [col[0] for col in cursor.description]
                result = [dict(zip(columns, row)) for row in cursor.fetchall()]
            return Response(result, status=status.HTTP_200_OK)

        fiscal_year = request.query_params.get("fiscal_year", self.get_fiscal_year())
        if client_id:
            result = self.monthly_sales_dues_overdues_client_wise(
                fiscal_year, request.user.id, client_id, org_id
            )
        else:
            result = self.monthly_sales_dues_overdues(
                fiscal_year, request.user.id, org_id
            )

        print("HERE I AM ARE RESULT")
        return Response(result, status=status.HTTP_200_OK)


class MonthlyProductSales(ReadOnlyModelViewSet):
    def sales_product_monthly(
        self, user_id, client_id, organization_id=None, from_date=None, to_date=None
    ):
        where_cond = "i.organization_id = %s" if organization_id else "i.user_id = %s"
        target_id = organization_id if organization_id else user_id
        date_cond = ""
        if from_date or to_date:
            date_cond = " AND "
            if from_date:
                date_cond += "i.date >= %s"
            if from_date and to_date:
                date_cond += " AND "
            if to_date:
                date_cond += "i.date <= %s"
        query = f"""
            SELECT
              CASE
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '01' THEN 'Baishakh'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '02' THEN 'Jestha'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '03' THEN 'Ashadh'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '04' THEN 'Shrawan'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '05' THEN 'Bhadra'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '06' THEN 'Ashwin'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '07' THEN 'Kartik'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '08' THEN 'Mangsir'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '09' THEN 'Poush'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '10' THEN 'Magh'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '11' THEN 'Falgun'
                WHEN SPLIT_PART(i.bs_date, '-', 2) = '12' THEN 'Chaitra'
              END AS month,
              sp.name AS product_name,
              SUM(ip.quantity) AS total_quantity
            FROM sales_data.invoice_product AS ip
            JOIN sales_data.invoice AS i ON i.id = ip.invoice_id
            JOIN sales_data.product AS sp ON ip.product_id = sp.id
            WHERE {where_cond}
              AND (%s IS NULL OR i.client_id = %s){date_cond}
            GROUP BY
              i.user_id,
              SPLIT_PART(i.bs_date, '-', 2),
              ip.product_id,
              sp.name,
              i.client_id
            ORDER BY
              CAST(SPLIT_PART(i.bs_date, '-', 2) AS INTEGER),
              sp.name;
        """
        with connection.cursor() as cursor:
            client_val = None if not client_id else int(client_id)
            params = [target_id, client_val, client_val]
            if from_date or to_date:
                if from_date:
                    params.append(from_date)
                if to_date:
                    params.append(to_date)
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            result = [dict(zip(columns, row)) for row in cursor.fetchall()]
            return result

    def list(self, request):
        user_id = request.user.id
        client = request.query_params.get("client", None)
        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")
        from_date = None
        to_date = None
        if from_date_str or to_date_str:
            from apps.utils import parse_date_range_bs_to_ad

            from_datetime, to_datetime = parse_date_range_bs_to_ad(
                from_date_str, to_date_str
            )
            from_date = from_datetime.date() if from_datetime else None
            to_date = to_datetime.date() if to_datetime else None
        try:
            active_org = get_active_organization(request.user, request=request)
            org_id = active_org.id if active_org else None
            data = self.sales_product_monthly(
                user_id, client, org_id, from_date, to_date
            )
            return Response(data)
        except Exception as e:
            raise APIException(f"Failed to fetch monthly product sales: {str(e)}")


class OrganizationSwitchView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            from apps.account.models import Organization
            from django.db.models import Q

            organization = (
                Organization.objects.filter(id=pk, archive=False)
                .filter(
                    Q(user=request.user)
                    | Q(created_by=request.user)
                    | Q(members__user=request.user)
                )
                .distinct()
                .first()
            )
            if not organization:
                raise Organization.DoesNotExist
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found"}, status=status.HTTP_404_NOT_FOUND
            )

        if request.user.active_organization_id == organization.id:
            return Response(
                {
                    "message": "Already active on this organization",
                    "organization_id": organization.id,
                    "organization_name": organization.name,
                    "account_type": "BUSINESS",
                    "prompt_pin_creation": False,
                },
                status=status.HTTP_200_OK,
            )

        if getattr(organization, "require_otp_for_switch", False):
            # OTP is required for switching organizations
            from apps.account.models import get_organization_associated_emails

            target_emails = get_organization_associated_emails(organization)

            # Fallback to current user's email if no other associated emails found
            if (
                not target_emails
                and request.user.email
                and "@" in str(request.user.email)
            ):
                target_emails = [str(request.user.email).strip()]

            if not target_emails:
                return Response(
                    {"error": "No valid email address found for OTP verification."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            emails_str = ", ".join(target_emails)
            otp = request.data.get("otp")
            if not otp:
                # Trigger OTP send to all associated emails automatically
                from apps.account.email import send_otp

                success, error = send_otp(target_emails, request.user)
                if error:
                    return Response(
                        {
                            "error": f"Failed to send verification code to {emails_str}",
                            "detail": str(error),
                        },
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )
                return Response(
                    {
                        "message": f"Verification code sent to {emails_str}",
                        "error": f"Verification code sent to {emails_str}",
                        "otp_required": True,
                        "email": emails_str,
                        "emails": target_emails,
                        "otp_sent": bool(success),
                    },
                    status=status.HTTP_200_OK,
                )
            else:
                from apps.account.models import OTP
                from django.utils import timezone
                from datetime import timedelta

                user_otp = (
                    OTP.objects.filter(user=request.user).order_by("created_at").last()
                )
                if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(
                    minutes=5
                ):
                    return Response(
                        {
                            "error": "OTP expired. Please request a new code.",
                            "otp_required": True,
                            "email": emails_str,
                            "emails": target_emails,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if str(user_otp.otp) != str(otp):
                    return Response(
                        {
                            "error": "Invalid OTP code",
                            "otp_required": True,
                            "email": emails_str,
                            "emails": target_emails,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                user_otp.delete()

        with transaction.atomic():
            if organization.user_id == request.user.id:
                Organization.objects.filter(user=request.user).update(is_default=False)
                organization.is_default = True
                organization.save(update_fields=["is_default"])
            request.user.active_organization = organization
        from apps.account.models import OrganizationMember

        member = OrganizationMember.objects.filter(
            organization=organization, user=request.user
        ).first()
        role = (
            member.role
            if member
            else ("OWNER" if organization.user_id == request.user.id else "MEMBER")
        )

        return Response(
            {
                "message": "Switched organization successfully",
                "organization_id": organization.id,
                "organization_name": organization.name,
                "portfolio_id": organization.id,
                "portfolio_name": organization.name,
                "account_type": "BUSINESS",
                "role": role,
                "prompt_pin_creation": False,
            },
            status=status.HTTP_200_OK,
        )


class OrganizationArchiveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            from apps.account.models import Organization
            from django.db.models import Q

            organization = (
                Organization.objects.filter(id=pk, archive=False)
                .filter(
                    Q(user=request.user)
                    | Q(created_by=request.user)
                    | Q(members__user=request.user)
                )
                .distinct()
                .first()
            )
            if not organization:
                raise Organization.DoesNotExist
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found"}, status=status.HTTP_404_NOT_FOUND
            )

        if organization.is_initial_default and organization.user_id == request.user.id:
            return Response(
                {"error": "Cannot archive the initial default organization"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = organization.email or request.user.email
        otp = request.data.get("otp")

        if not otp:
            from apps.account.email import send_otp

            success, error = send_otp(email, request.user)
            if error:
                return Response(
                    {
                        "error": "Failed to send verification code. Please check email.",
                        "detail": str(error),
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(
                {
                    "message": f"Verification code sent to {email}",
                    "otp_required": True,
                    "email": email,
                },
                status=status.HTTP_200_OK,
            )
        else:
            from apps.account.models import OTP
            from django.utils import timezone
            from datetime import timedelta

            user_otp = (
                OTP.objects.filter(user=request.user).order_by("created_at").last()
            )
            if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(
                minutes=5
            ):
                return Response(
                    {
                        "error": "OTP expired. Please request a new code.",
                        "otp_required": True,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if str(user_otp.otp) != str(otp):
                return Response(
                    {"error": "Invalid OTP code", "otp_required": True},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            with transaction.atomic():
                organization.archive = True
                organization.save(update_fields=["archive"])

                if organization.is_default:
                    organization.is_default = False
                    organization.save(update_fields=["is_default"])

                next_org = (
                    Organization.objects.filter(
                        Q(user=request.user)
                        | Q(created_by=request.user)
                        | Q(members__user=request.user),
                        archive=False,
                    )
                    .exclude(id=organization.id)
                    .distinct()
                    .first()
                )

                if next_org:
                    if next_org.user_id == request.user.id:
                        next_org.is_default = True
                        next_org.save(update_fields=["is_default"])
                    request.user.active_organization = next_org
                else:
                    request.user.active_organization = None
                request.user.save(update_fields=["active_organization"])

            return Response(
                {
                    "message": "Organization deleted successfully",
                    "organization_archived": True,
                    "next_organization_id": request.user.active_organization_id,
                },
                status=status.HTTP_200_OK,
            )


class OrganizationListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.account.models import Organization, OrganizationMember

        user = request.user
        # Auto-bind legacy owned organizations
        owned_orgs = Organization.objects.filter(user=user, archive=False)
        for org in owned_orgs:
            OrganizationMember.objects.get_or_create(
                organization=org, user=user, defaults={"role": "OWNER"}
            )

        # Get all memberships
        memberships = OrganizationMember.objects.filter(user=user).select_related(
            "organization"
        )
        active_memberships = [m for m in memberships if not m.organization.archive]

        data = []
        active_org_id = user.active_organization_id or (
            user.active_organization.id
            if getattr(user, "active_organization", None)
            else None
        )
        for m in memberships:
            p = m.organization
            if p.archive:
                continue
            is_verified = bool(
                getattr(p, "is_varified", False) or getattr(p, "is_verified", False)
            )
            is_active_org = bool(active_org_id == p.id)
            data.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "organization_name": p.organization_name or p.name,
                    "business_category": p.business_category or "",
                    "system_type": getattr(p, "system_type", None)
                    or "PRODUCTION_SALES",
                    "email": p.email,
                    "country": getattr(p, "country", "Nepal") or "Nepal",
                    "fiscal_year_start_month": getattr(p, "fiscal_year_start_month", 4)
                    or 4,
                    "require_otp_for_switch": bool(
                        getattr(p, "require_otp_for_switch", False)
                    ),
                    "is_varified": is_verified,
                    "is_verified": is_verified,
                    "is_active": is_active_org,
                    "is_default": is_active_org,
                    "is_initial_default": bool(p.is_initial_default),
                    "has_pin": bool(p.pin),
                    "role": m.role,
                    "is_owner": m.role == "OWNER",
                    "invoice_template": getattr(p, "invoice_template", None)
                    or "ird_classic",
                    "logo": getattr(p, "logo", None) or "",
                    "pan_number": getattr(p, "pan_number", None) or "",
                    "vat_number": getattr(p, "vat_number", None) or "",
                    "registration_number": getattr(p, "registration_number", None)
                    or "",
                    "address": getattr(p, "address", None) or "",
                    "phone": getattr(p, "phone", None) or "",
                }
            )
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        name = request.data.get("name")
        organization_name = request.data.get("organization_name")
        business_category = request.data.get("business_category")
        email = request.data.get("email")
        country = request.data.get("country", "Nepal")
        fiscal_year_start_month = request.data.get("fiscal_year_start_month", 4)
        from apps.account.models import normalize_system_type

        system_type = normalize_system_type(request.data.get("system_type"))

        if not name:
            return Response(
                {"error": "Organization name is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.account.models import (
            Organization,
            OrganizationMember,
            normalize_invoice_template,
            uploaded_logo_file_to_data_url,
            validate_organization_logo_data,
        )

        logo_data = ""
        if "logo" in request.FILES:
            try:
                logo_data = uploaded_logo_file_to_data_url(request.FILES.get("logo"))
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        elif "logo" in request.data:
            try:
                logo_data = validate_organization_logo_data(request.data.get("logo"))
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        invoice_template = normalize_invoice_template(
            request.data.get("invoice_template")
        )

        with transaction.atomic():
            is_first = not Organization.objects.filter(user=request.user).exists()

            org = Organization.objects.create(
                user=request.user,
                created_by=request.user,
                name=name,
                organization_name=organization_name or name,
                business_category=business_category,
                system_type=system_type,
                email=email,
                country=country,
                fiscal_year_start_month=fiscal_year_start_month,
                invoice_template=invoice_template,
                logo=logo_data or None,
                pan_number=(request.data.get("pan_number") or "")[:50] or None,
                vat_number=(request.data.get("vat_number") or "")[:50] or None,
                registration_number=(request.data.get("registration_number") or "")[
                    :100
                ]
                or None,
                address=(request.data.get("address") or "")[:255] or None,
                phone=(request.data.get("phone") or "")[:50] or None,
                pin=None,
                is_default=is_first,
                is_initial_default=is_first,
                is_varified=False,
            )
            OrganizationMember.objects.create(
                organization=org, user=request.user, role="OWNER"
            )
            if not getattr(request.user, "active_organization", None) or is_first:
                request.user.active_organization = org
                request.user.save(update_fields=["active_organization"])

            # Account app models
            from apps.account.models import Draft

            Draft.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )

            # Expense app models
            from apps.organization.expense.models import Expense

            Expense.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )

            # Finance app models
            from apps.organization.finance.models import Party, Liability

            Party.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )
            Liability.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)

            # Order management app models
            from apps.organization.order_management.models import Order

            Order.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )

            # Purchase app models
            from apps.organization.purchase.models import (
                Product as PurchaseProduct,
                Supplier,
                PurchaseOrder,
                PurchaseOrderProduct,
                Payment as PurchasePayment,
            )

            PurchaseProduct.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            Supplier.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            PurchaseOrder.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            PurchaseOrderProduct.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            PurchasePayment.objects.filter(
                purchase__user=request.user, organization__isnull=True
            ).update(organization=org)

            # Sales app models
            from apps.organization.sales.models import (
                Product as SalesProduct,
                Client,
                Invoice,
                InvoiceProduct,
                CreditNote,
            )

            SalesProduct.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            Client.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )
            Invoice.objects.filter(user=request.user, organization__isnull=True).update(
                organization=org
            )
            InvoiceProduct.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)
            CreditNote.objects.filter(
                user=request.user, organization__isnull=True
            ).update(organization=org)

        return Response(
            {
                "id": org.id,
                "name": org.name,
                "organization_name": org.organization_name,
                "business_category": org.business_category,
                "system_type": org.system_type,
                "email": org.email,
                "require_otp_for_switch": bool(
                    getattr(org, "require_otp_for_switch", False)
                ),
                "is_varified": org.is_varified,
                "is_verified": org.is_varified,
                "is_default": org.is_default,
                "is_initial_default": org.is_initial_default,
                "has_pin": bool(org.pin),
            },
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, pk=None):
        from apps.account.models import Organization, OrganizationMember

        org_id = pk or request.data.get("id") or request.data.get("organization_id")
        if not org_id:
            return Response(
                {"error": "Organization ID is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            org = Organization.objects.get(id=org_id, archive=False)
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found"}, status=status.HTTP_404_NOT_FOUND
            )

        membership = OrganizationMember.objects.filter(
            organization=org, user=request.user
        ).first()
        if not membership or membership.role != "OWNER":
            return Response(
                {"error": "You do not have permission to edit this organization"},
                status=status.HTTP_403_FORBIDDEN,
            )

        update_fields = []
        if "name" in request.data:
            org.name = request.data["name"]
            update_fields.append("name")
        if "organization_name" in request.data:
            org.organization_name = request.data["organization_name"]
            update_fields.append("organization_name")
        if "business_category" in request.data:
            org.business_category = request.data["business_category"]
            update_fields.append("business_category")
        if "system_type" in request.data:
            from apps.account.models import normalize_system_type

            org.system_type = normalize_system_type(request.data["system_type"])
            update_fields.append("system_type")
        if "country" in request.data:
            org.country = request.data["country"]
            update_fields.append("country")
        if "fiscal_year_start_month" in request.data:
            try:
                org.fiscal_year_start_month = int(
                    request.data["fiscal_year_start_month"]
                )
                update_fields.append("fiscal_year_start_month")
            except (ValueError, TypeError):
                pass
        if "require_otp_for_switch" in request.data:
            raw_otp = request.data["require_otp_for_switch"]
            if isinstance(raw_otp, str):
                org.require_otp_for_switch = raw_otp.strip().lower() in (
                    "true",
                    "1",
                    "yes",
                )
            else:
                org.require_otp_for_switch = bool(raw_otp)
            update_fields.append("require_otp_for_switch")
        if "invoice_template" in request.data:
            from apps.account.models import is_valid_invoice_template

            raw_tpl = request.data.get("invoice_template")
            if not is_valid_invoice_template(raw_tpl):
                return Response(
                    {"error": "Invalid invoice template"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            org.invoice_template = str(raw_tpl).strip()
            update_fields.append("invoice_template")
        if "logo" in request.FILES:
            from apps.account.models import uploaded_logo_file_to_data_url

            try:
                org.logo = uploaded_logo_file_to_data_url(request.FILES.get("logo"))
                update_fields.append("logo")
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        elif "logo" in request.data:
            from apps.account.models import validate_organization_logo_data

            try:
                org.logo = validate_organization_logo_data(request.data.get("logo"))
                update_fields.append("logo")
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        for field_name, max_len in (
            ("pan_number", 50),
            ("vat_number", 50),
            ("registration_number", 100),
            ("address", 255),
            ("phone", 50),
            ("currency", 10),
        ):
            if field_name in request.data:
                raw_val = request.data.get(field_name)
                clean_val = "" if raw_val is None else str(raw_val).strip()
                if len(clean_val) <= max_len:
                    setattr(org, field_name, clean_val)
                    update_fields.append(field_name)

        if update_fields:
            org.save(update_fields=update_fields)
            try:
                from apps.account.views import _invalidate_user_caches

                member_ids = list(
                    OrganizationMember.objects.filter(organization=org).values_list(
                        "user_id", flat=True
                    )
                )
                for uid in member_ids:
                    _invalidate_user_caches(uid)
            except Exception:
                pass

        return Response(
            {
                "message": "Organization updated successfully",
                "id": org.id,
                "name": org.name,
                "organization_name": org.organization_name,
                "business_category": org.business_category,
                "system_type": org.system_type,
                "country": org.country,
                "currency": getattr(org, "currency", None) or "NPR",
                "fiscal_year_start_month": org.fiscal_year_start_month,
                "invoice_template": getattr(org, "invoice_template", None)
                or "ird_classic",
                "logo": getattr(org, "logo", None) or "",
                "pan_number": getattr(org, "pan_number", None) or "",
                "vat_number": getattr(org, "vat_number", None) or "",
                "registration_number": getattr(org, "registration_number", None) or "",
                "address": getattr(org, "address", None) or "",
                "phone": getattr(org, "phone", None) or "",
            },
            status=status.HTTP_200_OK,
        )


class OrganizationSetPinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            from apps.account.models import Organization
            from django.db.models import Q

            organization = (
                Organization.objects.filter(id=pk, archive=False)
                .filter(
                    Q(user=request.user)
                    | Q(created_by=request.user)
                    | Q(members__user=request.user)
                )
                .distinct()
                .first()
            )
            if not organization:
                raise Organization.DoesNotExist
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found"}, status=status.HTTP_404_NOT_FOUND
            )

        pin = request.data.get("pin")
        if not pin or not str(pin).isdigit() or len(str(pin)) != 4:
            return Response(
                {"error": "PIN must be a 4-digit number"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        organization.pin = str(pin)
        organization.save(update_fields=["pin"])

        return Response(
            {"message": "PIN updated successfully"}, status=status.HTTP_200_OK
        )


class OrganizationEmailUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            from apps.account.models import Organization
            from django.db.models import Q

            organization = (
                Organization.objects.filter(id=pk, archive=False)
                .filter(
                    Q(user=request.user)
                    | Q(created_by=request.user)
                    | Q(members__user=request.user)
                )
                .distinct()
                .first()
            )
            if not organization:
                raise Organization.DoesNotExist
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        new_email = request.data.get("email")
        otp = request.data.get("otp")

        if not new_email:
            return Response(
                {"error": "Email is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        new_email = str(new_email).strip()

        # OTP is always required for updating organization email
        if not otp:
            target_email = new_email

            from apps.account.serializers import EmailValidationSerializer

            serializer = EmailValidationSerializer(
                data={"email": target_email}, context={"user": request.user}
            )
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            from apps.account.email import send_otp
            from apps.account.models import get_organization_admin_emails

            target_emails = get_organization_admin_emails(
                organization, fallback_email=target_email
            )
            success, error = send_otp(target_emails, request.user)
            if error:
                return Response(
                    {"error": error, "detail": str(error)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            emails_str = ", ".join(target_emails)
            return Response(
                {
                    "message": f"Verification code sent to {emails_str}",
                    "otp_required": True,
                    "email": target_email,
                    "emails": target_emails,
                    "target_email": target_email,
                },
                status=status.HTTP_200_OK,
            )
        else:
            from apps.account.models import OTP
            from django.utils import timezone
            from datetime import timedelta

            user_otp = (
                OTP.objects.filter(user=request.user).order_by("created_at").last()
            )
            if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(
                minutes=5
            ):
                return Response(
                    {
                        "error": "OTP expired. Please request a new code.",
                        "otp_required": True,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if str(user_otp.otp) != str(otp):
                return Response(
                    {"error": "Invalid OTP code", "otp_required": True},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            organization.email = new_email
            organization.is_varified = True
            organization.save(update_fields=["email", "is_varified"])

            if organization.is_default and not request.user.email:
                from apps.account.models import User

                if (
                    not User.objects.filter(email__iexact=new_email)
                    .exclude(id=request.user.id)
                    .exists()
                ):
                    request.user.email = new_email
                    request.user.save(update_fields=["email"])

            return Response(
                {
                    "message": "Email verified and updated successfully",
                    "is_verified": True,
                    "email": new_email,
                },
                status=status.HTTP_200_OK,
            )


class ClientReportAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.organization.sales.utils.report_utils import (
            generate_client_report_excel,
            generate_client_report_pdf,
        )

        client_id = request.query_params.get("client") or request.query_params.get(
            "client_id"
        )
        start_date = request.query_params.get("start_date")
        end_date = request.query_params.get("end_date")
        export_format = (
            request.query_params.get("export")
            or request.query_params.get("format")
            or "json"
        ).lower()

        active_org = get_active_organization(request.user, request=request)
        org_filter = Q(organization=active_org) if active_org else Q(user=request.user)

        # Build Invoices Query
        invoices_qs = (
            Invoice.objects.filter(org_filter)
            .select_related("client")
            .prefetch_related("products__product", "payment")
        )

        client_info = None
        if client_id and str(client_id).lower() not in ["all", "null", "undefined", ""]:
            invoices_qs = invoices_qs.filter(client_id=client_id)
            try:
                client_obj = Client.objects.get(Q(id=client_id) & org_filter)
                client_info = {
                    "id": client_obj.id,
                    "client_name": client_obj.client_name,
                    "contact_no": client_obj.contact_no,
                    "email_address": client_obj.email_address,
                    "address_line_1": client_obj.address_line_1,
                    "pan_number": client_obj.pan_number,
                    "vat_number": client_obj.vat_number,
                    "payment_terms": client_obj.payment_terms,
                }
            except Client.DoesNotExist:
                client_info = {"client_name": "Selected Client"}
        else:
            client_info = {"client_name": "All Clients"}

        # Date range filtering
        if start_date:
            try:
                s_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
                invoices_qs = invoices_qs.filter(date__date__gte=s_dt)
            except ValueError:
                pass

        if end_date:
            try:
                e_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
                invoices_qs = invoices_qs.filter(date__date__lte=e_dt)
            except ValueError:
                pass

        invoices_qs = invoices_qs.order_by("-date", "-bill_number")

        # Invoices list formatting
        invoices_data = []
        total_sales = 0.0
        total_paid = 0.0
        total_dues = 0.0
        overdue_dues = 0.0

        for inv in invoices_qs:
            tot = float(inv.total_amount or 0.0)
            paid = float(inv.total_paid_amount or 0.0)
            due = float(inv.due_amount or 0.0)

            total_sales += tot
            total_paid += paid
            total_dues += due
            if inv.invoice_status == "OVERDUE":
                overdue_dues += due

            inv_date_str = inv.date.strftime("%Y-%m-%d") if inv.date else ""

            products = []
            for p in inv.products.all():
                products.append(
                    {
                        "product_name": p.product.name if p.product else "N/A",
                        "quantity": p.quantity,
                        "rate": p.rate,
                        "row_total": p.row_total,
                    }
                )

            invoices_data.append(
                {
                    "id": inv.id,
                    "bill_number": inv.bill_number,
                    "date": inv_date_str,
                    "bs_date": str(inv.bs_date or ""),
                    "client_name": inv.client.client_name
                    if inv.client
                    else (inv.retailer_name or "N/A"),
                    "total_amount": tot,
                    "total_paid_amount": paid,
                    "due_amount": due,
                    "payment_terms": inv.payment_terms or "-",
                    "invoice_status": inv.invoice_status or "-",
                    "products": products,
                }
            )

        # Fetch payments associated with filtered invoices
        invoice_ids = [inv["id"] for inv in invoices_data]
        payments_qs = (
            Payment.objects.filter(invoice_id__in=invoice_ids)
            .select_related("invoice")
            .order_by("-payment_date")
        )

        payments_data = []
        for pay in payments_qs:
            p_date = (
                pay.payment_date.strftime("%Y-%m-%d %H:%M") if pay.payment_date else ""
            )
            payments_data.append(
                {
                    "id": pay.id,
                    "invoice_bill_number": pay.invoice.bill_number
                    if pay.invoice
                    else "-",
                    "payment_date": p_date,
                    "amount_paid": float(pay.amount_paid or 0.0),
                    "payment_method": pay.payment_method or "-",
                    "payment_status": pay.payment_status or "-",
                    "remarks": pay.remarks or "",
                }
            )

        # Fetch Credit Notes (Sales Returns)
        credit_notes_qs = CreditNote.objects.filter(org_filter).select_related(
            "client", "invoice"
        )
        if client_id and str(client_id).lower() not in ["all", "null", "undefined", ""]:
            credit_notes_qs = credit_notes_qs.filter(client_id=client_id)

        if start_date:
            try:
                s_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
                credit_notes_qs = credit_notes_qs.filter(date_issued__gte=s_dt)
            except ValueError:
                pass

        if end_date:
            try:
                e_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
                credit_notes_qs = credit_notes_qs.filter(date_issued__lte=e_dt)
            except ValueError:
                pass

        credit_notes_qs = credit_notes_qs.order_by("-date_issued", "-id")

        credit_notes_data = []
        total_credit_notes = 0.0
        for cn in credit_notes_qs:
            cn_amt = float(cn.total_amount or 0.0)
            if cn.status != "cancelled":
                total_credit_notes += cn_amt

            cn_date_str = cn.date_issued.strftime("%Y-%m-%d") if cn.date_issued else ""
            credit_notes_data.append(
                {
                    "id": cn.id,
                    "credit_note_no": cn.credit_note_no,
                    "date_issued": cn_date_str,
                    "invoice_bill_number": cn.invoice.bill_number
                    if cn.invoice
                    else "-",
                    "client_name": cn.client.client_name if cn.client else "N/A",
                    "total_amount": cn_amt,
                    "reason": cn.reason or "",
                    "status": cn.status or "issued",
                }
            )

        net_sales = total_sales - total_credit_notes
        org_name = active_org.organization_name if active_org else "My Business"

        report_data = {
            "organization_name": org_name,
            "client_info": client_info,
            "start_date": start_date or "Beginning",
            "end_date": end_date or "Present",
            "summary": {
                "total_invoices_count": len(invoices_data),
                "total_sales": round(total_sales, 2),
                "total_credit_notes": round(total_credit_notes, 2),
                "net_sales": round(net_sales, 2),
                "total_paid": round(total_paid, 2),
                "total_dues": round(total_dues, 2),
                "overdue_dues": round(overdue_dues, 2),
            },
            "invoices": invoices_data,
            "credit_notes": credit_notes_data,
            "payments": payments_data,
        }

        if export_format == "excel":
            excel_bytes = generate_client_report_excel(report_data)
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = (
                f'attachment; filename="Client_Report_{start_date or "all"}_to_{end_date or "all"}.xlsx"'
            )
            return response

        elif export_format == "pdf":
            pdf_bytes = generate_client_report_pdf(report_data)
            response = HttpResponse(pdf_bytes, content_type="application/pdf")
            response["Content-Disposition"] = (
                f'attachment; filename="Client_Report_{start_date or "all"}_to_{end_date or "all"}.pdf"'
            )
            return response

        return Response(report_data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Warehouse & Stall QR Inventory Tracking Views
# ---------------------------------------------------------------------------


def _extract_qr_token_from_scan(raw_code: str) -> str:
    """Extract clean qr_token from either a full product QR URL (.../p/<token>) or raw token."""
    cleaned = str(raw_code or "").strip()
    if not cleaned:
        return ""
    if "/p/" in cleaned:
        token = cleaned.split("/p/")[-1].split("?")[0].split("#")[0].strip("/")
        return token
    return cleaned


def _extract_stall_qr_token(raw_code: str) -> str:
    """Extract clean stall qr_token from URL (?stall_qr=<token> or /stall/<token>), STALL:<token>, or raw token."""
    cleaned = str(raw_code or "").strip()
    if not cleaned:
        return ""
    if "stall_qr=" in cleaned:
        return cleaned.split("stall_qr=")[-1].split("&")[0].split("#")[0].strip("/")
    if "/stall/" in cleaned:
        return cleaned.split("/stall/")[-1].split("?")[0].split("#")[0].strip("/")
    if cleaned.upper().startswith("STALL:"):
        return cleaned[6:].strip()
    return cleaned


def _publish_inventory_event(active_org, event_type, *, title="", message="", meta=None):
    """Fire-and-forget live inventory event so other devices (desktop/mobile) refresh instantly."""
    if not active_org:
        return
    try:
        from apps.organization.restaurant.live_events import publish_restaurant_event

        publish_restaurant_event(
            active_org.id,
            event_type,
            title=title,
            message=message,
            play_sound=False,
            meta=meta or {},
            channel="inventory",
        )
    except Exception:
        # Live updates are best-effort; never break the stock transaction.
        pass


def _serialize_warehouse_stall(stall, active_org=None, total_units=0.0, product_count=0):
    from apps.organization.sales.models import generate_stall_qr_token

    if not stall.qr_token:
        stall.qr_token = generate_stall_qr_token()
        stall.qr_version = stall.qr_version or 1
        stall.qr_generated_at = timezone.now()
        stall.save(update_fields=["qr_token", "qr_version", "qr_generated_at"])

    org = active_org or stall.organization
    return {
        "id": stall.id,
        "name": stall.name,
        "code": stall.code,
        "zone": stall.zone,
        "location_type": stall.location_type,
        "capacity": stall.capacity,
        "notes": stall.notes,
        "qr_token": stall.qr_token,
        "qr_version": int(stall.qr_version or 1),
        "qr_generated_at": (
            stall.qr_generated_at.isoformat() if stall.qr_generated_at else None
        ),
        "company_name": getattr(org, "name", "") if org else "",
        "is_active": stall.is_active,
        "total_units": float(total_units or 0),
        "product_count": int(product_count or 0),
        "created_at": stall.created_at.isoformat() if stall.created_at else "",
    }


class WarehouseStallView(APIView):
    """GET/POST/PATCH/DELETE warehouse & store stalls for the active organization."""

    permission_classes = [IsAuthenticated]

    def _scope_qs(self, request):
        from apps.organization.sales.models import WarehouseStall

        active_org = get_active_organization(request.user, request=request)
        qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=request.user)
        )
        return qs, active_org

    def get(self, request, pk=None):
        from django.db.models import Count, Q, Sum

        qs, active_org = self._scope_qs(request)
        if pk:
            stall = qs.filter(pk=pk).first()
            if not stall:
                return Response({"error": "Stall not found."}, status=status.HTTP_404_NOT_FOUND)
            stocks = list(
                stall.stocks.filter(quantity__gt=0)
                .select_related("product")
                .values(
                    "id",
                    "product_id",
                    "product__name",
                    "product__brand",
                    "product__size",
                    "quantity",
                    "updated_at",
                )
            )
            payload = _serialize_warehouse_stall(
                stall,
                active_org=active_org,
                total_units=sum(float(s["quantity"] or 0) for s in stocks),
                product_count=len(stocks),
            )
            payload["stocks"] = stocks
            return Response(payload, status=status.HTTP_200_OK)

        stalls = qs.annotate(
            total_units=Sum("stocks__quantity"),
            product_count=Count("stocks", filter=Q(stocks__quantity__gt=0)),
        )
        data = [
            _serialize_warehouse_stall(
                s,
                active_org=active_org,
                total_units=s.total_units,
                product_count=s.product_count,
            )
            for s in stalls
        ]
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        from apps.organization.sales.models import WarehouseStall

        _, active_org = self._scope_qs(request)
        name = str(request.data.get("name") or "").strip()[:120]
        if not name:
            return Response({"error": "Stall name is required."}, status=status.HTTP_400_BAD_REQUEST)
        code = str(request.data.get("code") or "").strip().upper()[:40]
        zone = str(request.data.get("zone") or "").strip()[:80]
        loc_type = str(request.data.get("location_type") or "WAREHOUSE").strip().upper()
        if loc_type not in ("WAREHOUSE", "STORE"):
            loc_type = "WAREHOUSE"
        raw_cap = request.data.get("capacity")
        capacity = None
        if raw_cap not in (None, ""):
            try:
                capacity = max(0, int(raw_cap))
            except (TypeError, ValueError):
                return Response({"error": "Capacity must be a positive integer."}, status=status.HTTP_400_BAD_REQUEST)

        stall = WarehouseStall.objects.create(
            user=request.user,
            organization=active_org,
            name=name,
            code=code,
            zone=zone,
            location_type=loc_type,
            capacity=capacity,
            notes=str(request.data.get("notes") or "").strip()[:500],
        )
        _publish_inventory_event(
            active_org,
            "STALL_CREATED",
            title=f"Stall created: {stall.name}",
            meta={"stall_id": stall.id},
        )
        return Response(
            _serialize_warehouse_stall(stall, active_org=active_org),
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, pk):
        from django.db.models import Sum

        qs, active_org = self._scope_qs(request)
        stall = qs.filter(pk=pk).first()
        if not stall:
            return Response({"error": "Stall not found."}, status=status.HTTP_404_NOT_FOUND)

        if "name" in request.data and str(request.data.get("name") or "").strip():
            stall.name = str(request.data["name"]).strip()[:120]
        if "code" in request.data:
            stall.code = str(request.data.get("code") or "").strip().upper()[:40]
        if "zone" in request.data:
            stall.zone = str(request.data.get("zone") or "").strip()[:80]
        if "location_type" in request.data:
            lt = str(request.data.get("location_type") or "WAREHOUSE").strip().upper()
            if lt in ("WAREHOUSE", "STORE"):
                stall.location_type = lt
        if "capacity" in request.data:
            raw_cap = request.data.get("capacity")
            stall.capacity = int(raw_cap) if raw_cap not in (None, "") else None
        if "notes" in request.data:
            stall.notes = str(request.data.get("notes") or "").strip()[:500]
        if "is_active" in request.data:
            stall.is_active = bool(request.data.get("is_active"))
        stall.save()
        active_stocks = stall.stocks.filter(quantity__gt=0)
        total_units = active_stocks.aggregate(total=Sum("quantity"))["total"] or 0
        _publish_inventory_event(
            active_org,
            "STALL_UPDATED",
            title=f"Stall updated: {stall.name}",
            meta={"stall_id": stall.id},
        )
        return Response(
            _serialize_warehouse_stall(
                stall,
                active_org=active_org,
                total_units=total_units,
                product_count=active_stocks.count(),
            ),
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        qs, active_org = self._scope_qs(request)
        stall = qs.filter(pk=pk).first()
        if not stall:
            return Response({"error": "Stall not found."}, status=status.HTTP_404_NOT_FOUND)
        if stall.stocks.filter(quantity__gt=0).exists():
            return Response(
                {"error": "Cannot delete a stall that still has stock. Move or scan items out first."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        stall_name = stall.name
        stall.delete()
        _publish_inventory_event(
            active_org, "STALL_DELETED", title=f"Stall deleted: {stall_name}"
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class WarehouseStallQRRequestOtpView(APIView):
    """Send a 4-digit OTP to organization admins to authorize regenerating an existing stall's QR."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from apps.account.email import send_otp
        from apps.account.models import OTP, get_organization_admin_emails
        from apps.organization.sales.models import WarehouseStall

        active_org = get_active_organization(request.user, request=request)
        qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=request.user)
        )
        stall = qs.filter(pk=pk).first()
        if not stall:
            return Response({"error": "Stall not found."}, status=status.HTTP_404_NOT_FOUND)

        fallback_email = (getattr(request.user, "email", None) or "").strip()
        target_emails = get_organization_admin_emails(
            active_org, fallback_email=fallback_email
        )
        if not target_emails:
            return Response(
                {
                    "error": "No verified admin email found for this organization. Add an email in Settings to receive OTP."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        success, err = send_otp(target_emails, request.user)
        if not success:
            return Response(
                {"error": "Failed to send OTP email. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        masked_list = [_mask_email(e) for e in target_emails]
        masked_display = ", ".join(masked_list)
        resp = {
            "otp_sent": True,
            "stall_id": stall.id,
            "masked_email": masked_display,
            "masked_emails": masked_list,
            "recipient_count": len(target_emails),
            "message": (
                f"OTP sent to all {len(target_emails)} organization admins ({masked_display})"
                if len(target_emails) > 1
                else f"OTP sent to {masked_display}"
            ),
        }
        if settings.DEBUG:
            last_otp = OTP.objects.filter(user=request.user).order_by("-id").first()
            if last_otp and last_otp.otp:
                resp["dev_otp"] = str(last_otp.otp)
        return Response(resp, status=status.HTTP_200_OK)


class WarehouseStallQRRegenerateView(APIView):
    """Regenerate a stall's QR token after verifying an admin OTP."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from django.db.models import Sum
        from apps.account.models import OTP
        from apps.organization.sales.models import WarehouseStall, generate_stall_qr_token

        active_org = get_active_organization(request.user, request=request)
        qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=request.user)
        )
        stall = qs.filter(pk=pk).first()
        if not stall:
            return Response({"error": "Stall not found."}, status=status.HTTP_404_NOT_FOUND)

        data = request.data if isinstance(request.data, dict) else {}

        # Any already-formed stall with an existing qr_token requires OTP verification
        if stall.qr_token:
            supplied_otp = str(data.get("otp") or "").strip()
            if not supplied_otp:
                return Response(
                    {
                        "otp_required": True,
                        "error": "OTP verification is required to regenerate this stall's QR code.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            last_otp = OTP.objects.filter(user=request.user).order_by("-id").first()
            is_expired = bool(
                last_otp
                and last_otp.created_at
                and (timezone.now() - last_otp.created_at) > timedelta(minutes=10)
            )
            if (
                not last_otp
                or is_expired
                or not hmac.compare_digest(str(last_otp.otp), supplied_otp)
            ):
                return Response(
                    {
                        "error": "Invalid or expired OTP. Please request a new OTP and try again."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            # Consume OTP so it cannot be replayed
            OTP.objects.filter(user=request.user).delete()

        with transaction.atomic():
            new_token = generate_stall_qr_token()
            while WarehouseStall.objects.filter(qr_token=new_token).exists():
                new_token = generate_stall_qr_token()
            stall.qr_token = new_token
            stall.qr_version = int(stall.qr_version or 1) + 1
            stall.qr_generated_at = timezone.now()
            stall.save(update_fields=["qr_token", "qr_version", "qr_generated_at", "updated_at"])

        active_stocks = stall.stocks.filter(quantity__gt=0)
        total_units = active_stocks.aggregate(total=Sum("quantity"))["total"] or 0
        _publish_inventory_event(
            active_org,
            "STALL_QR_REGENERATED",
            title=f"Stall QR regenerated: {stall.name}",
            meta={"stall_id": stall.id, "qr_version": stall.qr_version},
        )
        return Response(
            {
                "message": f'Stall "{stall.name}" QR regenerated (v{stall.qr_version}).',
                "stall": _serialize_warehouse_stall(
                    stall,
                    active_org=active_org,
                    total_units=total_units,
                    product_count=active_stocks.count(),
                ),
            },
            status=status.HTTP_200_OK,
        )


class InventorySummaryView(APIView):
    """GET /sales/inventory/summary/ — Live warehouse & store KPIs and per-product stall breakdown."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Sum
        from apps.organization.sales.models import (
            InventoryMovement,
            InventoryStock,
            Product,
            ProductQR,
            WarehouseStall,
        )

        active_org = get_active_organization(request.user, request=request)
        stocks_qs = (
            InventoryStock.objects.filter(organization=active_org)
            if active_org
            else InventoryStock.objects.filter(user=request.user)
        ).select_related("product", "stall")
        stalls_qs = (
            WarehouseStall.objects.filter(organization=active_org, is_active=True)
            if active_org
            else WarehouseStall.objects.filter(user=request.user, is_active=True)
        )
        movements_qs = (
            InventoryMovement.objects.filter(organization=active_org)
            if active_org
            else InventoryMovement.objects.filter(user=request.user)
        )
        products_qs = (
            Product.objects.filter(organization=active_org)
            if active_org
            else Product.objects.filter(user=request.user)
        )

        today = timezone.localdate()
        today_in = float(
            movements_qs.filter(movement_type="IN", created_at__date=today).aggregate(
                total=Sum("quantity")
            )["total"]
            or 0
        )
        today_out = float(
            movements_qs.filter(movement_type="OUT", created_at__date=today).aggregate(
                total=Sum("quantity")
            )["total"]
            or 0
        )

        # Active QR token map per product
        active_qr_map = {}
        for qr in ProductQR.objects.filter(
            product__in=products_qs, is_active=True
        ).values("product_id", "qr_token"):
            active_qr_map[qr["product_id"]] = qr["qr_token"]

        product_map = {}
        for p in products_qs.order_by("name").values("id", "name", "brand", "size", "rate"):
            product_map[p["id"]] = {
                "product_id": p["id"],
                "product_name": p["name"],
                "brand": p.get("brand") or "",
                "size": p.get("size") or "",
                "rate": float(p.get("rate") or 0),
                "qr_token": active_qr_map.get(p["id"], ""),
                "warehouse_qty": 0.0,
                "store_qty": 0.0,
                "total_qty": 0.0,
                "stalls": [],
            }

        total_warehouse = 0.0
        total_store = 0.0
        stocked_product_ids = set()

        for st in stocks_qs.filter(quantity__gt=0):
            qty = float(st.quantity)
            if st.product_id not in product_map:
                product_map[st.product_id] = {
                    "product_id": st.product_id,
                    "product_name": st.product.name,
                    "brand": st.product.brand or "",
                    "size": st.product.size or "",
                    "rate": float(st.product.rate or 0),
                    "qr_token": active_qr_map.get(st.product_id, ""),
                    "warehouse_qty": 0.0,
                    "store_qty": 0.0,
                    "total_qty": 0.0,
                    "stalls": [],
                }
            entry = product_map[st.product_id]
            if st.stall.location_type == "STORE":
                entry["store_qty"] = round(entry["store_qty"] + qty, 2)
                total_store += qty
            else:
                entry["warehouse_qty"] = round(entry["warehouse_qty"] + qty, 2)
                total_warehouse += qty
            entry["total_qty"] = round(entry["total_qty"] + qty, 2)
            entry["stalls"].append(
                {
                    "stall_id": st.stall_id,
                    "stall_name": st.stall.name,
                    "stall_code": st.stall.code,
                    "location_type": st.stall.location_type,
                    "quantity": round(qty, 2),
                }
            )
            stocked_product_ids.add(st.product_id)

        products_list = sorted(
            product_map.values(),
            key=lambda x: (-x["total_qty"], (x["product_name"] or "").lower()),
        )

        return Response(
            {
                "summary": {
                    "total_units_in_warehouse": round(total_warehouse, 2),
                    "total_units_in_store": round(total_store, 2),
                    "total_units": round(total_warehouse + total_store, 2),
                    "distinct_products_stocked": len(stocked_product_ids),
                    "total_stalls": stalls_qs.count(),
                    "today_in": round(today_in, 2),
                    "today_out": round(today_out, 2),
                },
                "products": products_list,
            },
            status=status.HTTP_200_OK,
        )


class InventoryScanView(APIView):
    """
    POST /sales/inventory/scan/
    Hardware QR scanner or manual stock IN / OUT / TRANSFER endpoint.
    Resolves scanned QR token (or product_id), updates InventoryStock atomically,
    and writes an immutable InventoryMovement audit record.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from decimal import Decimal, InvalidOperation
        from django.db import transaction
        from apps.organization.sales.models import (
            InventoryMovement,
            InventoryStock,
            Product,
            ProductQR,
            WarehouseStall,
        )

        active_org = get_active_organization(request.user, request=request)
        movement_type = str(request.data.get("movement_type") or "IN").strip().upper()
        if movement_type not in ("IN", "OUT", "TRANSFER"):
            return Response(
                {"error": "movement_type must be IN, OUT, or TRANSFER."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            qty = Decimal(str(request.data.get("quantity") or 1))
        except (InvalidOperation, TypeError, ValueError):
            return Response({"error": "Invalid quantity."}, status=status.HTTP_400_BAD_REQUEST)
        if qty <= 0:
            return Response(
                {"error": "Quantity must be greater than 0."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_qr = str(request.data.get("qr_code") or "").strip()
        raw_stall_qr = str(request.data.get("stall_qr_code") or "").strip()
        raw_to_stall_qr = str(request.data.get("to_stall_qr_code") or "").strip()
        product_id = request.data.get("product_id")
        stall_id = request.data.get("stall_id")
        to_stall_id = request.data.get("to_stall_id")
        source = "QR_SCAN" if (raw_qr or raw_stall_qr) else "MANUAL"

        stalls_qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=request.user)
        )

        # Resolve stall by scanned Stall QR if provided
        stall = None
        if raw_stall_qr:
            stall_token = _extract_stall_qr_token(raw_stall_qr)
            stall = (
                stalls_qs.filter(qr_token=stall_token).first()
                or stalls_qs.filter(code__iexact=stall_token).first()
            )
            if not stall:
                return Response(
                    {"error": f"No stall found matching scanned Stall QR '{stall_token[:60]}'."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        elif stall_id:
            stall = stalls_qs.filter(pk=stall_id).first()

        # 1. Resolve Product (org-scoped)
        products_qs = (
            Product.objects.filter(organization=active_org)
            if active_org
            else Product.objects.filter(user=request.user)
        )
        product = None
        if raw_qr:
            token = _extract_qr_token_from_scan(raw_qr)
            qr_obj = (
                ProductQR.objects.select_related("product")
                .filter(qr_token=token, product__in=products_qs)
                .first()
            )
            if qr_obj:
                product = qr_obj.product
            elif token.isdigit():
                product = products_qs.filter(pk=int(token)).first()
            if not product:
                product = products_qs.filter(name__iexact=token).first()
            if not product:
                return Response(
                    {"error": f"No product found matching scanned QR '{token[:60]}'."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        elif product_id:
            product = products_qs.filter(pk=product_id).first()
            if not product:
                return Response({"error": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            return Response(
                {"error": "Please scan a product QR code or select a product."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Validate Stall(s) (org-scoped)
        if not stall:
            return Response(
                {"error": "Please select a stall or scan a valid Stall QR."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        to_stall = None
        if movement_type == "TRANSFER":
            if raw_to_stall_qr:
                to_token = _extract_stall_qr_token(raw_to_stall_qr)
                to_stall = (
                    stalls_qs.filter(qr_token=to_token).first()
                    or stalls_qs.filter(code__iexact=to_token).first()
                )
            elif to_stall_id:
                to_stall = stalls_qs.filter(pk=to_stall_id).first()
            if not to_stall:
                return Response(
                    {"error": "Please select or scan a destination stall for transfer."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if to_stall.id == stall.id:
                return Response(
                    {"error": "Destination stall must be different from source stall."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Optional client idempotency key: lets phones safely retry a scan after a dropped
        # connection / closed tab without ever double-counting stock.
        import re as _re

        raw_cid = str(request.data.get("client_request_id") or "").strip()
        client_ref = ""
        if raw_cid:
            if not _re.fullmatch(r"[A-Za-z0-9_-]{8,64}", raw_cid):
                return Response(
                    {"error": "Invalid client_request_id."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            client_ref = f"cid:{raw_cid}"

        # 3. Atomic Stock Update + Audit Log
        with transaction.atomic():
            stock, _ = InventoryStock.objects.select_for_update().get_or_create(
                organization=active_org,
                product=product,
                stall=stall,
                defaults={"user": request.user, "quantity": Decimal("0")},
            )

            # Re-check AFTER taking the row lock so concurrent retries of the same scan serialize.
            if client_ref:
                dup = InventoryMovement.objects.filter(
                    organization=active_org, user=request.user, reference=client_ref
                ).first()
                if dup:
                    return Response(
                        {
                            "message": f"{dup.movement_type}: {float(dup.quantity):g} \u00d7 {product.name} ({stall.name}) \u2014 already recorded",
                            "duplicate": True,
                            "movement": {
                                "id": dup.id,
                                "movement_type": dup.movement_type,
                                "product_id": product.id,
                                "product_name": product.name,
                                "stall_id": stall.id,
                                "stall_name": stall.name,
                                "quantity": float(dup.quantity),
                                "source": dup.source,
                                "created_at": dup.created_at.isoformat(),
                            },
                        },
                        status=status.HTTP_200_OK,
                    )

            if movement_type == "IN":
                stock.quantity = stock.quantity + qty
                stock.save(update_fields=["quantity", "updated_at"])
                new_qty = stock.quantity
            elif movement_type == "OUT":
                if stock.quantity < qty:
                    return Response(
                        {
                            "error": f"Insufficient stock in {stall.name}. Available: {float(stock.quantity):g}, requested OUT: {float(qty):g}."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                stock.quantity = stock.quantity - qty
                stock.save(update_fields=["quantity", "updated_at"])
                new_qty = stock.quantity
            else:  # TRANSFER
                if stock.quantity < qty:
                    return Response(
                        {
                            "error": f"Insufficient stock in {stall.name} to transfer. Available: {float(stock.quantity):g}."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                stock.quantity = stock.quantity - qty
                stock.save(update_fields=["quantity", "updated_at"])
                dest_stock, _ = InventoryStock.objects.select_for_update().get_or_create(
                    organization=active_org,
                    product=product,
                    stall=to_stall,
                    defaults={"user": request.user, "quantity": Decimal("0")},
                )
                dest_stock.quantity = dest_stock.quantity + qty
                dest_stock.save(update_fields=["quantity", "updated_at"])
                new_qty = dest_stock.quantity

            mv = InventoryMovement.objects.create(
                user=request.user,
                organization=active_org,
                product=product,
                stall=stall,
                to_stall=to_stall,
                movement_type=movement_type,
                quantity=qty,
                scanned_qr_code=raw_qr[:200],
                source=source,
                reference=client_ref
                or str(request.data.get("reference") or "").strip()[:120],
                remarks=str(request.data.get("remarks") or "").strip()[:255],
            )

        _publish_inventory_event(
            active_org,
            f"STOCK_{movement_type}",
            title=f"{movement_type}: {float(qty):g} \u00d7 {product.name}",
            message=(
                f"{stall.name}" + (f" \u2192 {to_stall.name}" if to_stall else "")
                + f" \u00b7 by {request.user.name or request.user.username}"
            ),
            meta={
                "movement_id": mv.id,
                "product_id": product.id,
                "stall_id": stall.id,
                "to_stall_id": to_stall.id if to_stall else None,
                "source": source,
            },
        )

        return Response(
            {
                "message": f"{movement_type}: {float(qty):g} × {product.name} ({stall.name}"
                + (f" → {to_stall.name})" if to_stall else ")"),
                "movement": {
                    "id": mv.id,
                    "movement_type": mv.movement_type,
                    "product_id": product.id,
                    "product_name": product.name,
                    "stall_id": stall.id,
                    "stall_name": stall.name,
                    "to_stall_id": to_stall.id if to_stall else None,
                    "to_stall_name": to_stall.name if to_stall else None,
                    "quantity": float(qty),
                    "new_stall_quantity": float(new_qty),
                    "source": mv.source,
                    "created_at": mv.created_at.isoformat(),
                },
            },
            status=status.HTTP_201_CREATED,
        )


class InventoryMovementsView(APIView):
    """GET /sales/inventory/movements/ — Filterable QR scan & stock movement history."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Q
        from apps.organization.sales.models import InventoryMovement

        active_org = get_active_organization(request.user, request=request)
        qs = (
            InventoryMovement.objects.filter(organization=active_org)
            if active_org
            else InventoryMovement.objects.filter(user=request.user)
        ).select_related("product", "stall", "to_stall", "user")

        m_type = str(request.query_params.get("movement_type") or "").strip().upper()
        if m_type in ("IN", "OUT", "TRANSFER"):
            qs = qs.filter(movement_type=m_type)
        stall_id = request.query_params.get("stall_id")
        if stall_id:
            qs = qs.filter(Q(stall_id=stall_id) | Q(to_stall_id=stall_id))
        product_id = request.query_params.get("product_id")
        if product_id:
            qs = qs.filter(product_id=product_id)
        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(product__name__icontains=search)
                | Q(stall__name__icontains=search)
                | Q(scanned_qr_code__icontains=search)
                | Q(reference__icontains=search)
                | Q(remarks__icontains=search)
            )

        data = [
            {
                "id": m.id,
                "movement_type": m.movement_type,
                "product_id": m.product_id,
                "product_name": m.product.name,
                "stall_id": m.stall_id,
                "stall_name": m.stall.name if m.stall else "",
                "stall_location": m.stall.location_type if m.stall else "",
                "to_stall_id": m.to_stall_id,
                "to_stall_name": m.to_stall.name if m.to_stall else "",
                "quantity": float(m.quantity),
                "scanned_qr_code": m.scanned_qr_code,
                "source": m.source,
                "reference": m.reference,
                "remarks": m.remarks,
                "user_name": (m.user.name or m.user.username) if m.user else "",
                "created_at": m.created_at.isoformat(),
            }
            for m in qs[:150]
        ]
        return Response(data, status=status.HTTP_200_OK)


class InventoryEventsPingView(APIView):
    """
    GET /sales/inventory/events/ping/?since=<version>
    Zero-DB-query Redis live feed so any device (desktop dashboard, other employees'
    phones) refreshes instantly when someone scans stock IN / OUT / TRANSFER.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.organization.restaurant.live_events import get_restaurant_events

        active_org = get_active_organization(request.user, request=request)
        if not active_org:
            return Response(
                {"version": 0, "events": []}, status=status.HTTP_200_OK
            )
        try:
            since = max(0, int(request.query_params.get("since") or 0))
        except (TypeError, ValueError):
            since = 0
        resp = Response(
            get_restaurant_events(active_org.id, since_version=since, channel="inventory"),
            status=status.HTTP_200_OK,
        )
        resp["Cache-Control"] = "no-store"
        return resp


class WarehouseStallByQRView(APIView):
    """
    GET /sales/inventory/stalls/by-qr/?token=<stall qr token | stall code | full scan URL>
    Lets an employee's phone resolve a scanned Stall QR into the stall (org-scoped)
    along with its current stock so the mobile scan screen can show live quantities.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Sum
        from apps.organization.sales.models import WarehouseStall

        raw = str(request.query_params.get("token") or "").strip()[:300]
        token = _extract_stall_qr_token(raw)
        if not token:
            return Response(
                {"error": "Stall QR token is required."}, status=status.HTTP_400_BAD_REQUEST
            )

        active_org = get_active_organization(request.user, request=request)
        qs = (
            WarehouseStall.objects.filter(organization=active_org)
            if active_org
            else WarehouseStall.objects.filter(user=request.user)
        )
        stall = qs.filter(qr_token=token).first() or qs.filter(code__iexact=token).first()
        if not stall:
            return Response(
                {"error": "No stall matches this QR. It may have been regenerated."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not stall.is_active:
            return Response(
                {"error": "This stall is inactive."}, status=status.HTTP_400_BAD_REQUEST
            )

        stocks = list(
            stall.stocks.filter(quantity__gt=0)
            .select_related("product")
            .order_by("product__name")
            .values("product_id", "product__name", "product__size", "quantity")[:200]
        )
        total_units = stall.stocks.filter(quantity__gt=0).aggregate(
            total=Sum("quantity")
        )["total"] or 0
        payload = _serialize_warehouse_stall(
            stall,
            active_org=active_org,
            total_units=total_units,
            product_count=len(stocks),
        )
        payload["stocks"] = [
            {
                "product_id": s["product_id"],
                "product_name": s["product__name"],
                "size": s["product__size"] or "",
                "quantity": float(s["quantity"]),
            }
            for s in stocks
        ]
        return Response(payload, status=status.HTTP_200_OK)
