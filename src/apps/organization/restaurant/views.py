import hashlib
import logging
import re
import time
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)
_QR_TOKEN_RE = re.compile(r"^tbl_[A-Za-z0-9_-]{8,60}$")

from apps.account.models import OrganizationMember, get_active_organization
from apps.core.cache import (
    bump_cache_version,
    get_org_or_user_scope,
    make_versioned_key,
    safe_cache_get,
    safe_cache_set,
)
from apps.core.throttling import RedisBaseThrottle
from apps.organization.restaurant.live_events import (
    get_restaurant_events,
    publish_restaurant_event,
)
from apps.organization.restaurant.models import (
    KitchenOrder,
    KitchenOrderItem,
    MenuCategory,
    MenuItem,
    RestaurantTable,
    TableServiceRequest,
    TableSession,
)
from apps.organization.restaurant.serializers import (
    KitchenOrderSerializer,
    MenuCategorySerializer,
    MenuItemSerializer,
    RestaurantTableSerializer,
    TableServiceRequestSerializer,
    TableSessionSerializer,
)
from apps.organization.sales.models import (
    Invoice,
    InvoiceProduct,
    Payment,
    Product,
    get_nepal_fiscal_year_from_ad,
)


class PublicQrMenuThrottle(RedisBaseThrottle):
    """Rate-limit QR menu lookups per IP to stop QR token enumeration/scraping."""

    scope = "public_qr_menu"


class PublicQrDualKeyThrottle(RedisBaseThrottle):
    """Rate-limit public table actions by BOTH client IP and table QR token.

    Blocks both a single abusive IP and distributed attackers targeting one table.
    """

    def allow_request(self, request, view):
        if self.rate is None:
            return True

        ip_key = self.cache_format % {
            "scope": self.scope,
            "ident": f"ip:{self.get_ident(request)}",
        }
        keys = [ip_key]
        qr_token = (getattr(view, "kwargs", None) or {}).get("qr_token")
        if qr_token:
            token_hash = hashlib.sha256(str(qr_token).encode("utf-8")).hexdigest()[:24]
            keys.append(
                self.cache_format % {"scope": self.scope, "ident": f"tbl:{token_hash}"}
            )

        self.now = time.time()
        try:
            histories = {}
            for key in keys:
                history = list(self.cache.get(key, []))
                while history and history[-1] <= self.now - self.duration:
                    history.pop()
                if len(history) >= self.num_requests:
                    self.history = history
                    return self.throttle_failure()
                histories[key] = history

            for key, history in histories.items():
                history.insert(0, self.now)
                self.cache.set(key, history, self.duration)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Public QR throttle cache unavailable for scope=%s: %s", self.scope, exc)
            return True


class PublicQrOrderBurstThrottle(PublicQrDualKeyThrottle):
    """Strict burst limit on public QR order placement (3/min per IP and per table)."""

    scope = "public_qr_order_burst"


class PublicQrOrderHourlyThrottle(PublicQrDualKeyThrottle):
    """Sustained hourly limit on public QR order placement (15/hour per IP and per table)."""

    scope = "public_qr_order_hourly"


class PublicQrBillThrottle(PublicQrDualKeyThrottle):
    """Limit public 'Request Bill' clicks (3/min per IP and per table)."""

    scope = "public_qr_bill"


class PublicQrServiceRequestThrottle(PublicQrDualKeyThrottle):
    """Limit public 'Call' / 'How long?' clicks (5/min per IP and per table)."""

    scope = "public_qr_service_request"


def _is_valid_qr_token(qr_token: str) -> bool:
    return bool(qr_token and _QR_TOKEN_RE.match(str(qr_token)))


def _is_duplicate_qr_order(table_id: int, raw_items) -> bool:
    """Reject identical repeat orders on the same table within 15 seconds (double-click / replay)."""
    if not isinstance(raw_items, list) or not raw_items:
        return False
    canonical = []
    for row in raw_items:
        if isinstance(row, dict):
            mid = row.get("menu_item") or row.get("menu_item_id") or row.get("id")
            qty = row.get("quantity", 1)
            canonical.append(f"{mid}:{qty}")
    canonical.sort()
    sig = hashlib.sha256(f"{table_id}|{'|'.join(canonical)}".encode("utf-8")).hexdigest()[:24]
    cache_key = f"qr_order_dedup:{sig}"
    if safe_cache_get(cache_key):
        return True
    safe_cache_set(cache_key, 1, timeout=15)
    return False


def _sync_menu_item_product(menu_item: MenuItem, user):
    """Ensure every MenuItem has a synced sales.Product for seamless invoicing."""
    org = menu_item.organization
    if menu_item.product_id:
        Product.objects.filter(pk=menu_item.product_id).update(
            name=menu_item.name,
            rate=menu_item.price,
            is_vatable=menu_item.is_vatable,
            vat_rate=menu_item.vat_rate,
        )
        return menu_item.product

    existing = Product.objects.filter(
        organization=org,
        name__iexact=menu_item.name,
    ).first()
    if existing:
        existing.rate = menu_item.price
        existing.is_vatable = menu_item.is_vatable
        existing.vat_rate = menu_item.vat_rate
        existing.save(update_fields=["rate", "is_vatable", "vat_rate", "updated_at"])
        menu_item.product = existing
        menu_item.save(update_fields=["product"])
        return existing

    try:
        prod = Product.objects.create(
            organization=org,
            user=user or org.user,
            name=menu_item.name,
            rate=menu_item.price,
            is_vatable=menu_item.is_vatable,
            vat_rate=menu_item.vat_rate,
            status=True,
        )
    except IntegrityError:
        prod = Product.objects.create(
            organization=org,
            user=user or org.user,
            name=f"{menu_item.name} (Menu #{menu_item.id})",
            rate=menu_item.price,
            is_vatable=menu_item.is_vatable,
            vat_rate=menu_item.vat_rate,
            status=True,
        )
    menu_item.product = prod
    menu_item.save(update_fields=["product"])
    return prod


def _require_org(request):
    org = get_active_organization(request.user, request=request)
    return org


def _get_org_role(user, org) -> str | None:
    if not user or not org:
        return None
    if org.user_id == user.id:
        return "OWNER"
    member = OrganizationMember.objects.filter(organization=org, user=user).first()
    return member.role if member else None


def _is_restaurant_admin(role: str | None) -> bool:
    return role in ("OWNER", "ADMIN", "EDITOR")


def _is_restaurant_staff(role: str | None) -> bool:
    return role in ("OWNER", "ADMIN", "WAITER", "EDITOR")


def _get_or_open_session(table: RestaurantTable, customer_name="", customer_phone=""):
    session = (
        TableSession.objects.select_for_update()
        .filter(table=table, status__in=["OPEN", "BILL_REQUESTED"])
        .order_by("-opened_at")
        .first()
    )
    if session:
        changed = []
        if customer_name and not session.customer_name:
            session.customer_name = customer_name[:150]
            changed.append("customer_name")
        if customer_phone and not session.customer_phone:
            session.customer_phone = customer_phone[:30]
            changed.append("customer_phone")
        if changed:
            session.save(update_fields=changed)
        return session

    session = TableSession.objects.create(
        organization=table.organization,
        table=table,
        status="OPEN",
        customer_name=(customer_name or "")[:150],
        customer_phone=(customer_phone or "")[:30],
    )
    if table.status == "AVAILABLE" or table.status == "RESERVED":
        table.status = "OCCUPIED"
        table.save(update_fields=["status", "updated_at"])
    return session


def _create_kot_for_table(table, raw_items, source="CUSTOMER_QR", notes="", customer_name="", customer_phone="", created_by=None):
    """Validate items and create a KitchenOrder inside an atomic transaction."""
    if not isinstance(raw_items, list) or not raw_items:
        return None, "At least one menu item is required."
    if len(raw_items) > 25:
        return None, "Too many distinct items in a single order (max 25)."

    menu_ids = []
    parsed_rows = []
    total_qty = 0
    for row in raw_items:
        if not isinstance(row, dict):
            return None, "Invalid item format."
        mid = row.get("menu_item") or row.get("menu_item_id") or row.get("id")
        qty = row.get("quantity", 1)
        try:
            mid_int = int(mid)
            qty_int = int(qty)
        except (TypeError, ValueError):
            return None, "Each item must have a valid menu_item and integer quantity."
        if qty_int < 1 or qty_int > 50:
            return None, "Item quantity must be between 1 and 50."
        total_qty += qty_int
        if total_qty > 100:
            return None, "Total quantity in a single order cannot exceed 100."
        menu_ids.append(mid_int)
        parsed_rows.append((mid_int, qty_int, str(row.get("notes") or "")[:255]))

    menu_map = MenuItem.objects.filter(
        organization=table.organization,
        id__in=menu_ids,
        is_available=True,
    ).in_bulk()

    for mid_int, _, _ in parsed_rows:
        if mid_int not in menu_map:
            return None, f"Menu item {mid_int} is unavailable or not found."

    with transaction.atomic():
        session = _get_or_open_session(table, customer_name=customer_name, customer_phone=customer_phone)
        if source == "CUSTOMER_QR":
            open_kots_count = session.orders.exclude(status="CANCELLED").count()
            if open_kots_count >= 15:
                return None, "Maximum order limit reached for this table session. Please ask staff for assistance."
        last_kot = (
            KitchenOrder.objects.filter(organization=table.organization)
            .aggregate(mx=Max("kot_number"))["mx"]
            or 0
        )
        initial_status = "CONFIRMED" if source == "STAFF" else "PENDING"
        kot = KitchenOrder.objects.create(
            organization=table.organization,
            session=session,
            table=table,
            kot_number=last_kot + 1,
            status=initial_status,
            source=source,
            notes=str(notes or "")[:500],
            created_by=created_by,
        )
        for mid_int, qty_int, item_notes in parsed_rows:
            mi = menu_map[mid_int]
            KitchenOrderItem.objects.create(
                kitchen_order=kot,
                menu_item=mi,
                item_name=mi.name,
                quantity=qty_int,
                unit_price=mi.price,
                is_vatable=mi.is_vatable,
                vat_rate=mi.vat_rate if mi.is_vatable else 0.0,
                notes=item_notes,
            )
            MenuItem.objects.filter(pk=mi.pk).update(enroll_count=F("enroll_count") + qty_int)

        if table.status != "BILL_REQUESTED":
            table.status = "OCCUPIED"
            table.save(update_fields=["status", "updated_at"])

    bump_cache_version("restaurant_menu", table.organization_id)
    publish_restaurant_event(
        table.organization_id,
        "NEW_ORDER",
        table_name=table.name,
        title=f"New Order #{kot.kot_number} · {table.name}",
        message=f"{sum(q for _, q, _ in parsed_rows)} item(s) ordered"
        + (f" ({customer_name})" if customer_name else ""),
        play_sound=(source == "CUSTOMER_QR"),
        meta={"kot_id": kot.id, "kot_number": kot.kot_number, "table_id": table.id},
    )
    return kot, None


# ---------------------------------------------------------------------------
# Staff / Owner Authenticated Endpoints
# ---------------------------------------------------------------------------


class RestaurantDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)

        tables = RestaurantTable.objects.filter(organization=org, is_active=True)
        tables_data = RestaurantTableSerializer(tables, many=True).data

        active_kots = (
            KitchenOrder.objects.filter(
                organization=org,
                status__in=["PENDING", "CONFIRMED", "PREPARING", "READY"],
            )
            .select_related("table", "session")
            .prefetch_related("items")
            .order_by("created_at")[:30]
        )

        today = date.today()
        today_invoices = Invoice.objects.filter(
            organization=org,
            date__date=today,
        )
        today_sales = round(
            float(today_invoices.aggregate(total=Sum("total_amount"))["total"] or 0.0), 2
        )
        today_bills = today_invoices.count()

        # Total open running value across occupied tables
        open_running_total = round(
            sum(
                float((t.get("active_session") or {}).get("total_amount") or 0.0)
                for t in tables_data
            ),
            2,
        )

        status_counts = {
            "available": sum(1 for t in tables_data if t["status"] == "AVAILABLE"),
            "occupied": sum(1 for t in tables_data if t["status"] == "OCCUPIED"),
            "bill_requested": sum(1 for t in tables_data if t["status"] == "BILL_REQUESTED"),
            "reserved": sum(1 for t in tables_data if t["status"] == "RESERVED"),
            "unavailable": sum(1 for t in tables_data if t["status"] == "UNAVAILABLE"),
            "total": len(tables_data),
        }

        kot_counts = {
            "pending": KitchenOrder.objects.filter(organization=org, status="PENDING").count(),
            "confirmed": KitchenOrder.objects.filter(organization=org, status="CONFIRMED").count(),
            "preparing": KitchenOrder.objects.filter(organization=org, status="PREPARING").count(),
            "ready": KitchenOrder.objects.filter(organization=org, status="READY").count(),
            "served_today": KitchenOrder.objects.filter(
                organization=org, status="SERVED", created_at__date=today
            ).count(),
        }

        top_dishes = list(
            KitchenOrderItem.objects.filter(
                kitchen_order__organization=org,
            )
            .exclude(kitchen_order__status="CANCELLED")
            .values("item_name")
            .annotate(qty_sold=Sum("quantity"), revenue=Sum("row_total"))
            .order_by("-qty_sold")[:5]
        )

        menu_count = MenuItem.objects.filter(organization=org).count()
        available_menu_count = MenuItem.objects.filter(organization=org, is_available=True).count()

        return Response(
            {
                "organization": {
                    "id": org.id,
                    "name": org.name,
                    "system_type": org.system_type,
                    "business_category": org.business_category,
                },
                "user_role": _get_org_role(request.user, org) or "VIEWER",
                "table_counts": status_counts,
                "kot_counts": kot_counts,
                "today_sales": today_sales,
                "today_bills": today_bills,
                "open_running_total": open_running_total,
                "menu_count": menu_count,
                "available_menu_count": available_menu_count,
                "tables": tables_data,
                "active_orders": KitchenOrderSerializer(active_kots, many=True).data,
                "top_dishes": top_dishes,
            },
            status=status.HTTP_200_OK,
        )


class RestaurantTableView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if pk is not None:
            table = RestaurantTable.objects.filter(id=pk, organization=org).first()
            if not table:
                return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)
            data = dict(RestaurantTableSerializer(table).data)
            session = (
                table.sessions.filter(status__in=["OPEN", "BILL_REQUESTED"])
                .prefetch_related("orders__items")
                .order_by("-opened_at")
                .first()
            )
            data["session_detail"] = TableSessionSerializer(session).data if session else None
            return Response(data, status=status.HTTP_200_OK)

        tables = RestaurantTable.objects.filter(organization=org, is_active=True)
        return Response(RestaurantTableSerializer(tables, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response(
                {"error": "Admin or Owner role required to create tables."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = RestaurantTableSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            table = serializer.save(organization=org)
        except IntegrityError:
            return Response(
                {"error": "A table with this name already exists in this restaurant."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(RestaurantTableSerializer(table).data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response(
                {"error": "Admin or Owner role required to update tables."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table = RestaurantTable.objects.filter(id=pk, organization=org).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = RestaurantTableSerializer(table, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(RestaurantTableSerializer(table).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response(
                {"error": "Admin or Owner role required to delete tables."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table = RestaurantTable.objects.filter(id=pk, organization=org).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)
        table.is_active = False
        table.save(update_fields=["is_active", "updated_at"])
        return Response({"message": "Table removed."}, status=status.HTTP_200_OK)


class RestaurantTableQrRegenerateView(APIView):
    """Disabled: each table uses a permanent unique QR code placed on the physical table."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"error": "Table QR codes are permanent and cannot be regenerated."},
            status=status.HTTP_403_FORBIDDEN,
        )


class MenuCategoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        cats = MenuCategory.objects.filter(organization=org, is_active=True)
        return Response(MenuCategorySerializer(cats, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        serializer = MenuCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            cat = serializer.save(organization=org)
        except IntegrityError:
            return Response(
                {"error": "A menu category with this name already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bump_cache_version("restaurant_menu", org.id)
        return Response(MenuCategorySerializer(cat).data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        cat = MenuCategory.objects.filter(id=pk, organization=org).first()
        if not cat:
            return Response({"error": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = MenuCategorySerializer(cat, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        bump_cache_version("restaurant_menu", org.id)
        return Response(MenuCategorySerializer(cat).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        cat = MenuCategory.objects.filter(id=pk, organization=org).first()
        if not cat:
            return Response({"error": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        cat.delete()
        bump_cache_version("restaurant_menu", org.id)
        return Response({"message": "Category deleted."}, status=status.HTTP_200_OK)


class MenuItemView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        qs = MenuItem.objects.filter(organization=org).select_related("category")
        category_id = request.query_params.get("category")
        if category_id:
            qs = qs.filter(category_id=category_id)
        return Response(MenuItemSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        serializer = MenuItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                item = serializer.save(organization=org)
                _sync_menu_item_product(item, request.user)
        except IntegrityError:
            return Response(
                {"error": "Another menu dish already uses this menu code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bump_cache_version("restaurant_menu", org.id)
        bump_cache_version("sales_products", get_org_or_user_scope(request.user, org))
        return Response(MenuItemSerializer(item).data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        item = MenuItem.objects.filter(id=pk, organization=org).first()
        if not item:
            return Response({"error": "Menu item not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = MenuItemSerializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                item = serializer.save()
                _sync_menu_item_product(item, request.user)
        except IntegrityError:
            return Response(
                {"error": "Another menu dish already uses this menu code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bump_cache_version("restaurant_menu", org.id)
        bump_cache_version("sales_products", get_org_or_user_scope(request.user, org))
        return Response(MenuItemSerializer(item).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_admin(_get_org_role(request.user, org)):
            return Response({"error": "Admin or Owner role required."}, status=status.HTTP_403_FORBIDDEN)
        item = MenuItem.objects.filter(id=pk, organization=org).first()
        if not item:
            return Response({"error": "Menu item not found."}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        bump_cache_version("restaurant_menu", org.id)
        return Response({"message": "Menu item deleted."}, status=status.HTTP_200_OK)


class KitchenOrderView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        qs = (
            KitchenOrder.objects.filter(organization=org)
            .select_related("table", "session")
            .prefetch_related("items")
        )
        status_filter = request.query_params.get("status")
        if status_filter and status_filter.upper() != "ALL":
            statuses = [s.strip().upper() for s in status_filter.split(",") if s.strip()]
            qs = qs.filter(status__in=statuses)
        table_id = request.query_params.get("table")
        if table_id:
            qs = qs.filter(table_id=table_id)
        return Response(KitchenOrderSerializer(qs[:100], many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        """Staff places an order directly for a table."""
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        table_id = request.data.get("table") or request.data.get("table_id")
        table = RestaurantTable.objects.filter(id=table_id, organization=org, is_active=True).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)

        kot, err = _create_kot_for_table(
            table,
            request.data.get("items") or [],
            source="STAFF",
            notes=request.data.get("notes") or "",
            customer_name=request.data.get("customer_name") or "",
            customer_phone=request.data.get("customer_phone") or "",
            created_by=request.user,
        )
        if err:
            return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
        return Response(KitchenOrderSerializer(kot).data, status=status.HTTP_201_CREATED)


class KitchenOrderStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        kot = KitchenOrder.objects.filter(id=pk, organization=org).select_related("session", "table").first()
        if not kot:
            return Response({"error": "Kitchen order not found."}, status=status.HTTP_404_NOT_FOUND)

        new_status = str(request.data.get("status") or "").strip().upper()
        valid_statuses = {c for c, _ in KitchenOrder.STATUS_CHOICES}
        if new_status not in valid_statuses:
            return Response(
                {"error": f"Invalid status. Allowed: {sorted(valid_statuses)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        kot.status = new_status
        kot.save(update_fields=["status", "updated_at"])
        return Response(KitchenOrderSerializer(kot).data, status=status.HTTP_200_OK)


class TableCheckoutView(APIView):
    """Close a table's open session and generate a standard sales.Invoice + Payment."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)

        table = RestaurantTable.objects.filter(id=pk, organization=org).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)

        payment_method = str(request.data.get("payment_method") or "CASH").upper()
        payment_status = str(request.data.get("payment_status") or "PAID").upper()
        discount_amount = max(0.0, float(request.data.get("discount_amount") or 0.0))
        customer_name = str(request.data.get("customer_name") or "").strip()
        customer_phone = str(request.data.get("customer_phone") or "").strip()
        remarks = str(request.data.get("remarks") or "").strip()

        with transaction.atomic():
            session = (
                TableSession.objects.select_for_update()
                .filter(table=table, status__in=["OPEN", "BILL_REQUESTED"])
                .order_by("-opened_at")
                .first()
            )
            if not session:
                return Response(
                    {"error": "No active session found for this table."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            order_items = list(
                KitchenOrderItem.objects.filter(kitchen_order__session=session)
                .exclude(kitchen_order__status="CANCELLED")
                .select_related("menu_item", "menu_item__product")
            )
            if not order_items:
                # Close empty session cleanly without creating a 0-item invoice
                session.status = "CLOSED"
                session.closed_at = timezone.now()
                session.save(update_fields=["status", "closed_at"])
                table.status = "AVAILABLE"
                table.save(update_fields=["status", "updated_at"])
                return Response(
                    {"message": "Empty session closed.", "invoice_id": None},
                    status=status.HTTP_200_OK,
                )

            totals = session.compute_totals()
            sub_total = totals["sub_total"]
            taxable_amount = totals["taxable_amount"]
            non_taxable_amount = totals["non_taxable_amount"]
            vat_amount = totals["vat_amount"]
            final_total = max(0.0, round(sub_total + vat_amount - discount_amount, 2))

            now = timezone.now()
            fiscal_year = get_nepal_fiscal_year_from_ad(now)
            bill_owner = org.user or request.user
            last_bill = (
                Invoice.objects.filter(user=bill_owner, fiscal_year=fiscal_year)
                .aggregate(mx=Max("bill_number"))["mx"]
                or 0
            )

            guest_label = customer_name or session.customer_name or f"{table.name} Guest"
            invoice_remarks = remarks or f"Dine-in {table.name} ({session.session_code})"
            is_paid = payment_status == "PAID"

            invoice = Invoice.objects.create(
                organization=org,
                user=bill_owner,
                date=now,
                bill_number=last_bill + 1,
                client_type="retailer",
                retailer_name=guest_label[:50],
                address_line_1=table.area or table.name,
                remarks=invoice_remarks[:255],
                sub_total=sub_total,
                taxable_amount=taxable_amount,
                non_taxable_amount=non_taxable_amount,
                vat_amount=vat_amount,
                is_vat_invoice=vat_amount > 0,
                total_amount=final_total,
                due_amount=0.0 if is_paid else final_total,
                invoice_status="PAID" if is_paid else "DUE",
                shipping_charge=0.0,
            )

            # Aggregate identical menu items onto clean invoice lines
            grouped = {}
            for oi in order_items:
                key = (oi.menu_item_id, oi.item_name, float(oi.unit_price), bool(oi.is_vatable), float(oi.vat_rate))
                if key not in grouped:
                    prod = None
                    if oi.menu_item:
                        prod = _sync_menu_item_product(oi.menu_item, request.user)
                    grouped[key] = {
                        "product": prod,
                        "quantity": 0,
                        "rate": float(oi.unit_price),
                        "row_total": 0.0,
                        "is_vatable": bool(oi.is_vatable),
                        "vat_rate": float(oi.vat_rate),
                        "vat_amount": 0.0,
                    }
                grouped[key]["quantity"] += int(oi.quantity)
                grouped[key]["row_total"] = round(grouped[key]["row_total"] + float(oi.row_total), 2)
                grouped[key]["vat_amount"] = round(grouped[key]["vat_amount"] + float(oi.vat_amount), 2)

            for line in grouped.values():
                InvoiceProduct.objects.create(
                    organization=org,
                    user=bill_owner,
                    invoice=invoice,
                    product=line["product"],
                    quantity=line["quantity"],
                    rate=line["rate"],
                    row_total=line["row_total"],
                    is_vatable=line["is_vatable"],
                    vat_rate=line["vat_rate"],
                    vat_amount=line["vat_amount"],
                )

            if is_paid and final_total > 0:
                Payment.objects.create(
                    invoice=invoice,
                    payment_type="invoice",
                    amount_paid=final_total,
                    payment_status="FULLY_PAID",
                    payment_method=payment_method,
                    remarks=f"Table checkout ({table.name})",
                )

            # Mark any remaining non-cancelled KOTs as SERVED & resolve open waiter calls
            session.orders.exclude(status__in=["SERVED", "CANCELLED"]).update(status="SERVED")
            TableServiceRequest.objects.filter(
                organization=org,
                table=table,
                status__in=["OPEN", "ACKNOWLEDGED"],
            ).update(status="RESOLVED", updated_at=now)

            session.customer_name = guest_label[:150]
            if customer_phone:
                session.customer_phone = customer_phone[:30]
            session.invoice = invoice
            session.status = "CLOSED"
            session.closed_at = now
            session.save(update_fields=["customer_name", "customer_phone", "invoice", "status", "closed_at"])

            TableServiceRequest.objects.filter(
                organization=org,
                table=table,
                status__in=["OPEN", "ACKNOWLEDGED"],
            ).update(status="RESOLVED", updated_at=now)
            table.status = "AVAILABLE"
            table.save(update_fields=["status", "updated_at"])

        bump_cache_version("sales_invoice_summary", get_org_or_user_scope(request.user, org))

        return Response(
            {
                "message": f"Bill #{invoice.bill_number} generated for {table.name}.",
                "invoice_id": invoice.id,
                "bill_number": invoice.bill_number,
                "sub_total": sub_total,
                "taxable_amount": taxable_amount,
                "non_taxable_amount": non_taxable_amount,
                "vat_amount": vat_amount,
                "discount_amount": discount_amount,
                "total_amount": final_total,
                "invoice_status": invoice.invoice_status,
                "session_code": session.session_code,
            },
            status=status.HTTP_201_CREATED,
        )


class TableCloseSessionView(APIView):
    """Waiter or Admin closes the active customer order session on a table.

    Locks that customer's orders/bill under their isolated session and sets the
    table back to AVAILABLE so the next customer cannot see or mix into it.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_staff(_get_org_role(request.user, org)):
            return Response(
                {"error": "Waiter, Admin, or Owner role required to close table orders."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table = RestaurantTable.objects.filter(id=pk, organization=org).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)

        now = timezone.now()
        with transaction.atomic():
            active_sessions = list(
                TableSession.objects.select_for_update().filter(
                    table=table,
                    status__in=["OPEN", "BILL_REQUESTED"],
                )
            )
            closed_codes = []
            for sess in active_sessions:
                sess.orders.exclude(status__in=["SERVED", "CANCELLED"]).update(status="SERVED")
                sess.status = "CLOSED"
                sess.closed_at = now
                sess.save(update_fields=["status", "closed_at"])
                closed_codes.append(sess.session_code)

            TableServiceRequest.objects.filter(
                organization=org,
                table=table,
                status__in=["OPEN", "ACKNOWLEDGED"],
            ).update(status="RESOLVED", updated_at=now)
            table.status = "AVAILABLE"
            table.save(update_fields=["status", "updated_at"])

        return Response(
            {
                "message": f"{table.name} order session closed.",
                "closed_sessions": closed_codes,
                "table": RestaurantTableSerializer(table).data,
            },
            status=status.HTTP_200_OK,
        )


class TableNewCustomerView(APIView):
    """Waiter or Admin clicks 'New Customer in Table X'.

    Closes any prior open session on that table and opens a brand-new isolated
    TableSession so the table QR starts clean for the new customer.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_staff(_get_org_role(request.user, org)):
            return Response(
                {"error": "Waiter, Admin, or Owner role required to start a new customer session."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table = RestaurantTable.objects.filter(id=pk, organization=org, is_active=True).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)

        customer_name = str(request.data.get("customer_name") or "").strip()[:150]
        customer_phone = str(request.data.get("customer_phone") or "").strip()[:30]
        now = timezone.now()

        with transaction.atomic():
            prior_sessions = TableSession.objects.select_for_update().filter(
                table=table,
                status__in=["OPEN", "BILL_REQUESTED"],
            )
            for prev in prior_sessions:
                prev.orders.exclude(status__in=["SERVED", "CANCELLED"]).update(status="SERVED")
                prev.status = "CLOSED"
                prev.closed_at = now
                prev.save(update_fields=["status", "closed_at"])

            new_session = TableSession.objects.create(
                organization=org,
                table=table,
                status="OPEN",
                customer_name=customer_name,
                customer_phone=customer_phone,
            )
            table.status = "OCCUPIED"
            table.save(update_fields=["status", "updated_at"])

        return Response(
            {
                "message": f"New customer session ({new_session.session_code}) started on {table.name}.",
                "session": TableSessionSerializer(new_session).data,
                "table": RestaurantTableSerializer(table).data,
            },
            status=status.HTTP_201_CREATED,
        )


class TableStatusUpdateView(APIView):
    """Waiter or Admin marks a table Available, Full (Occupied), Reserved, or Not Available."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_staff(_get_org_role(request.user, org)):
            return Response(
                {"error": "Waiter, Admin, or Owner role required to update table status."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table = RestaurantTable.objects.filter(id=pk, organization=org, is_active=True).first()
        if not table:
            return Response({"error": "Table not found."}, status=status.HTTP_404_NOT_FOUND)

        new_status = str(request.data.get("status") or "").strip().upper()
        allowed = {"AVAILABLE", "OCCUPIED", "RESERVED", "UNAVAILABLE"}
        if new_status not in allowed:
            return Response(
                {"error": "Status must be AVAILABLE, OCCUPIED, RESERVED, or UNAVAILABLE."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        table.status = new_status
        table.save(update_fields=["status", "updated_at"])
        return Response(
            {
                "message": f"{table.name} marked as {table.get_status_display()}.",
                "table": RestaurantTableSerializer(table).data,
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Public Customer QR Ordering Endpoints (No Login Required)
# ---------------------------------------------------------------------------


class PublicTableMenuView(APIView):
    """Customer scans table QR -> loads restaurant menu + active table orders."""

    permission_classes = [AllowAny]
    throttle_classes = [PublicQrMenuThrottle]

    def get(self, request, qr_token):
        if not _is_valid_qr_token(qr_token):
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )
        table = (
            RestaurantTable.objects.select_related("organization")
            .filter(qr_token=qr_token, is_active=True, organization__archive=False)
            .first()
        )
        if not table:
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )

        org = table.organization
        menu_cache_key = make_versioned_key("restaurant_menu", org.id)
        menu_payload = safe_cache_get(menu_cache_key)
        if menu_payload is None:
            categories = MenuCategory.objects.filter(organization=org, is_active=True)
            items = MenuItem.objects.filter(organization=org, is_available=True).select_related("category")
            serialized_items = MenuItemSerializer(items, many=True).data
            quick_menu = sorted(
                [i for i in serialized_items if (i.get("enroll_count") or 0) > 0],
                key=lambda x: (-int(x.get("enroll_count") or 0), x.get("id", 0)),
            )[:6]
            menu_payload = {
                "categories": MenuCategorySerializer(categories, many=True).data,
                "items": serialized_items,
                "quick_menu": quick_menu,
            }
            safe_cache_set(menu_cache_key, menu_payload, timeout=300)

        active_session = (
            table.sessions.filter(status__in=["OPEN", "BILL_REQUESTED"])
            .prefetch_related("orders__items")
            .order_by("-opened_at")
            .first()
        )

        return Response(
            {
                "restaurant": {
                    "id": org.id,
                    "name": org.name,
                    "business_category": org.business_category or "Restaurant / Cafe",
                },
                "table": {
                    "id": table.id,
                    "name": table.name,
                    "area": table.area,
                    "capacity": table.capacity,
                    "status": table.status,
                },
                "categories": menu_payload["categories"],
                "items": menu_payload["items"],
                "quick_menu": menu_payload.get("quick_menu", []),
                "active_session": (
                    TableSessionSerializer(active_session).data if active_session else None
                ),
            },
            status=status.HTTP_200_OK,
        )


class PublicMenuItemClickView(APIView):
    """Track customer click/enroll on a menu item so top items surface in Quick Menu."""

    permission_classes = [AllowAny]
    throttle_classes = [PublicQrMenuThrottle]

    def post(self, request, qr_token, item_id):
        if not _is_valid_qr_token(qr_token):
            return Response({"error": "Invalid QR code."}, status=status.HTTP_404_NOT_FOUND)
        table = (
            RestaurantTable.objects.select_related("organization")
            .filter(qr_token=qr_token, is_active=True, organization__archive=False)
            .first()
        )
        if not table:
            return Response({"error": "Invalid QR code."}, status=status.HTTP_404_NOT_FOUND)

        updated = MenuItem.objects.filter(
            pk=item_id,
            organization=table.organization,
            is_available=True,
        ).update(enroll_count=F("enroll_count") + 1)
        if not updated:
            return Response({"error": "Menu item not found."}, status=status.HTTP_404_NOT_FOUND)

        item = MenuItem.objects.filter(pk=item_id).only("id", "enroll_count").first()
        bump_cache_version("restaurant_menu", table.organization_id)
        return Response(
            {"id": item.id, "enroll_count": item.enroll_count},
            status=status.HTTP_200_OK,
        )


class PublicTableOrderView(APIView):
    """Customer places an order from their table via QR code."""

    permission_classes = [AllowAny]
    throttle_classes = [PublicQrOrderBurstThrottle, PublicQrOrderHourlyThrottle]

    def post(self, request, qr_token):
        if not _is_valid_qr_token(qr_token):
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )
        table = (
            RestaurantTable.objects.select_related("organization")
            .filter(qr_token=qr_token, is_active=True, organization__archive=False)
            .first()
        )
        if not table:
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if table.status == "UNAVAILABLE":
            return Response(
                {"error": f"{table.name} is currently not available. Please check with staff."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_items = request.data.get("items") or []
        if _is_duplicate_qr_order(table.id, raw_items):
            return Response(
                {
                    "error": "Duplicate order detected. Please wait a few seconds before placing the same order again."
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        kot, err = _create_kot_for_table(
            table,
            raw_items,
            source="CUSTOMER_QR",
            notes=request.data.get("notes") or "",
            customer_name=request.data.get("customer_name") or "",
            customer_phone=request.data.get("customer_phone") or "",
            created_by=None,
        )
        if err:
            return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": f"Order #{kot.kot_number} sent to {table.organization.name}!",
                "order": KitchenOrderSerializer(kot).data,
                "active_session": TableSessionSerializer(kot.session).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PublicRequestBillView(APIView):
    """Customer taps 'Request Bill' on their phone to alert the restaurant counter."""

    permission_classes = [AllowAny]
    throttle_classes = [PublicQrBillThrottle]

    def post(self, request, qr_token):
        if not _is_valid_qr_token(qr_token):
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )
        table = (
            RestaurantTable.objects.select_related("organization")
            .filter(qr_token=qr_token, is_active=True, organization__archive=False)
            .first()
        )
        if not table:
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )

        session = (
            table.sessions.filter(status__in=["OPEN", "BILL_REQUESTED"])
            .order_by("-opened_at")
            .first()
        )
        if not session:
            return Response(
                {"error": "No active order session on this table yet."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        session.status = "BILL_REQUESTED"
        session.save(update_fields=["status"])
        table.status = "BILL_REQUESTED"
        table.save(update_fields=["status", "updated_at"])

        publish_restaurant_event(
            table.organization_id,
            "BILL_REQUEST",
            table_name=table.name,
            title=f"Bill Requested · {table.name}",
            message=f"{table.name} asked for the bill.",
            play_sound=True,
            meta={"table_id": table.id, "session_code": session.session_code},
        )

        return Response(
            {
                "message": "Bill requested! A staff member will be with you shortly.",
                "active_session": TableSessionSerializer(session).data,
            },
            status=status.HTTP_200_OK,
        )


_SERVICE_REQUEST_DEFAULTS = {
    "CALL_WAITER": ("Call", "Please come to our table."),
    "TIME_INQUIRY": ("How long does it take?", "How much time will my order take?"),
    "WATER": ("Need Water", "Please bring drinking water to our table."),
    "CLEAN_TABLE": ("Clean Table", "Please clean and wipe our table."),
    "CUTLERY": ("Spoon / Cutlery", "Please bring spoon, fork, or napkins."),
    "OTHER": ("Table Request", "Customer needs assistance at the table."),
}


class PublicTableServiceRequestView(APIView):
    """Unauthenticated customer calls staff or asks how long their order will take."""

    permission_classes = [AllowAny]
    throttle_classes = [PublicQrServiceRequestThrottle]

    def _get_table(self, qr_token):
        if not _is_valid_qr_token(qr_token):
            return None
        return (
            RestaurantTable.objects.select_related("organization")
            .filter(qr_token=qr_token, is_active=True, organization__archive=False)
            .first()
        )

    def get(self, request, qr_token):
        table = self._get_table(qr_token)
        if not table:
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )
        since = timezone.now() - timedelta(hours=3)
        qs = TableServiceRequest.objects.filter(
            organization=table.organization,
            table=table,
            created_at__gte=since,
        ).select_related("table")[:20]
        return Response(TableServiceRequestSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, qr_token):
        table = self._get_table(qr_token)
        if not table:
            return Response(
                {"error": "Invalid or inactive table QR code."},
                status=status.HTTP_404_NOT_FOUND,
            )

        req_type = str(request.data.get("request_type") or "CALL_WAITER").strip().upper()
        if req_type not in _SERVICE_REQUEST_DEFAULTS:
            req_type = "CALL_WAITER"

        default_label, default_message = _SERVICE_REQUEST_DEFAULTS[req_type]
        raw_message = str(request.data.get("message") or "").strip()[:160]
        final_message = raw_message or default_message

        active_session = (
            table.sessions.filter(status__in=["OPEN", "BILL_REQUESTED"])
            .order_by("-opened_at")
            .first()
        )

        service_req = TableServiceRequest.objects.create(
            organization=table.organization,
            table=table,
            session=active_session,
            request_type=req_type,
            label=default_label,
            message=final_message,
            status="OPEN",
        )
        publish_restaurant_event(
            table.organization_id,
            "SERVICE_BELL",
            table_name=table.name,
            title=f"Bell · {table.name} ({default_label})",
            message=final_message,
            play_sound=True,
            meta={
                "request_id": service_req.id,
                "request_type": req_type,
                "table_id": table.id,
            },
        )
        return Response(
            {
                "message": "Staff has been notified!",
                "request": TableServiceRequestSerializer(service_req).data,
            },
            status=status.HTTP_201_CREATED,
        )


class StaffServiceRequestView(APIView):
    """Authenticated restaurant staff view and respond to live table calls / ETA inquiries."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        since = timezone.now() - timedelta(hours=12)
        qs = TableServiceRequest.objects.filter(
            organization=org,
            created_at__gte=since,
        ).select_related("table")
        status_param = request.query_params.get("status")
        if status_param:
            statuses = [s.strip().upper() for s in status_param.split(",") if s.strip()]
            if statuses:
                qs = qs.filter(status__in=statuses)
        return Response(TableServiceRequestSerializer(qs[:50], many=True).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_restaurant_staff(_get_org_role(request.user, org)):
            return Response(
                {"error": "Waiter, Admin, or Owner role required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        service_req = TableServiceRequest.objects.filter(id=pk, organization=org).select_related("table").first()
        if not service_req:
            return Response({"error": "Service request not found."}, status=status.HTTP_404_NOT_FOUND)

        next_status = request.data.get("status")
        if next_status is not None:
            next_status = str(next_status).strip().upper()
            if next_status not in ("OPEN", "ACKNOWLEDGED", "RESOLVED"):
                return Response({"error": "Invalid status."}, status=status.HTTP_400_BAD_REQUEST)
            service_req.status = next_status

        if "staff_reply" in request.data:
            service_req.staff_reply = str(request.data.get("staff_reply") or "").strip()[:255]

        if "eta_mins" in request.data:
            raw_eta = request.data.get("eta_mins")
            if raw_eta is None or raw_eta == "":
                service_req.eta_mins = None
            else:
                try:
                    eta_val = int(raw_eta)
                    if eta_val < 0 or eta_val > 240:
                        return Response(
                            {"error": "eta_mins must be between 0 and 240."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    service_req.eta_mins = eta_val
                except (TypeError, ValueError):
                    return Response({"error": "Invalid eta_mins."}, status=status.HTTP_400_BAD_REQUEST)

        service_req.handled_by = request.user
        service_req.save()
        publish_restaurant_event(
            org.id,
            "TABLE_UPDATED",
            table_name=service_req.table.name,
            title=f"{service_req.table.name} request updated",
            message=service_req.staff_reply or service_req.status,
            play_sound=False,
            meta={"request_id": service_req.id, "status": service_req.status},
        )
        return Response(TableServiceRequestSerializer(service_req).data, status=status.HTTP_200_OK)


class RestaurantEventsPingView(APIView):
    """Zero-DB-query Redis live event ping for real-time restaurant bell & order alerts."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = _require_org(request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            since = int(request.query_params.get("since") or 0)
        except (TypeError, ValueError):
            since = 0
        resp = Response(get_restaurant_events(org.id, since_version=since), status=status.HTTP_200_OK)
        resp["Cache-Control"] = "no-store"
        return resp
