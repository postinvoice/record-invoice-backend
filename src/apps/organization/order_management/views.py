from django.db import IntegrityError
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated

from apps.organization.order_management.models import Order, OrderItem
from apps.organization.order_management.serializers import (
    OrderReadSerializer,
    OrderWriteSerializer,
    OrderStatusUpdateSerializer,
    OrderItemReadSerializer,
    OrderItemWriteSerializer,
)
from apps.organization.sales.serializers import ProductSerializer
from apps.organization.sales.models import Product


class OrderSummaryView(APIView):
    """
    GET /api/orders/summary/   — Aggregated order KPIs for the dashboard.

    Supports query param filtering:
        ?client=<id>
        ?client_name=John
        ?from_date=YYYY-MM-DD
        ?to_date=YYYY-MM-DD
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from apps.account.models import get_active_organization
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                queryset = Order.objects.filter(organization=active_org)
            else:
                queryset = Order.objects.filter(user=request.user)

            client_id = request.query_params.get("client")
            if client_id and str(client_id).isdigit():
                queryset = queryset.filter(client_id=int(client_id))

            client_name = request.query_params.get("client_name")
            if client_name and client_name.strip():
                queryset = queryset.filter(client_name__icontains=client_name.strip())

            from apps.utils import parse_date_range_bs_to_ad
            from_date_str = request.query_params.get("from_date")
            to_date_str = request.query_params.get("to_date")
            from_datetime, to_datetime = parse_date_range_bs_to_ad(from_date_str, to_date_str)
            if from_datetime:
                queryset = queryset.filter(created_at__gte=from_datetime)
            if to_datetime:
                queryset = queryset.filter(created_at__lte=to_datetime)

            orders = list(queryset.select_related("invoice"))

            status_counts = {
                "PENDING": 0,
                "CONFIRMED": 0,
                "PROCESSING": 0,
                "SHIPPED": 0,
                "DELIVERED": 0,
                "CANCELLED": 0,
                "RETURNED": 0,
            }
            for o in orders:
                s = (o.order_status or "").upper()
                if s in status_counts:
                    status_counts[s] += 1

            total_orders = len(orders)
            revenue = sum(float(o.total_amount or 0) for o in orders)
            active = (
                status_counts["CONFIRMED"]
                + status_counts["PROCESSING"]
                + status_counts["SHIPPED"]
            )

            due = 0.0
            unpaid = 0
            for o in orders:
                inv = o.invoice
                if inv is None:
                    due += float(o.total_amount or 0)
                    unpaid += 1
                    continue
                inv_due = float(getattr(inv, "due_amount", 0) or 0)
                if inv_due > 0:
                    due += inv_due
                    unpaid += 1

            return Response(
                {
                    "total_orders": total_orders,
                    "count": total_orders,
                    "pending": status_counts["PENDING"],
                    "active": active,
                    "confirmed": status_counts["CONFIRMED"],
                    "processing": status_counts["PROCESSING"],
                    "shipped": status_counts["SHIPPED"],
                    "delivered": status_counts["DELIVERED"],
                    "cancelled": status_counts["CANCELLED"],
                    "returned": status_counts["RETURNED"],
                    "revenue": round(revenue, 2),
                    "due": round(due, 2),
                    "unpaid_orders": unpaid,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class OrderListCreateView(APIView):
    """
    GET  /api/orders/         — List all orders for the authenticated user.
    POST /api/orders/         — Create a new order with nested items.

    Supports query param filtering:
        ?status=PENDING
        ?client_phone=98XXXXXXXX
        ?client_name=John
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from apps.account.models import get_active_organization
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                queryset = Order.objects.filter(organization=active_org).select_related(
                    "client"
                ).prefetch_related("items__product")
            else:
                queryset = Order.objects.filter(user=request.user).select_related(
                    "client"
                ).prefetch_related("items__product")

            # Optional filters
            order_status = request.query_params.get("status")
            client_phone = request.query_params.get("client_phone")
            client_name = request.query_params.get("client_name")
            payment_status = request.query_params.get("payment_status")
            client_type = request.query_params.get("client_type")
            client_id = request.query_params.get("client")

            if order_status and order_status.strip():
                queryset = queryset.filter(order_status=order_status.strip().upper())
            if client_phone and client_phone.strip():
                queryset = queryset.filter(client_phone__icontains=client_phone.strip())
            if client_name and client_name.strip():
                queryset = queryset.filter(client_name__icontains=client_name.strip())
            if payment_status and payment_status.strip():
                queryset = queryset.filter(payment_status=payment_status.strip().upper())
            if client_type and client_type.strip():
                queryset = queryset.filter(client_type=client_type.strip().lower())
            if client_id and str(client_id).isdigit():
                queryset = queryset.filter(client_id=int(client_id))

            from_date_str = request.query_params.get("from_date")
            to_date_str = request.query_params.get("to_date")
            
            from apps.utils import parse_date_range_bs_to_ad
            from_datetime, to_datetime = parse_date_range_bs_to_ad(from_date_str, to_date_str)
            from_date = from_datetime.date() if from_datetime else None
            to_date = to_datetime.date() if to_datetime else None
            
            if from_date:
                queryset = queryset.filter(created_at__date__gte=from_date)
            else:
                from datetime import datetime, timedelta
                thirty_days_ago = (datetime.now() - timedelta(days=30)).date()
                queryset = queryset.filter(created_at__date__gte=thirty_days_ago)
                
            if to_date:
                queryset = queryset.filter(created_at__date__lte=to_date)

            serializer = OrderReadSerializer(queryset, many=True)
            return Response(
                {"count": queryset.count(), "results": serializer.data},
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response(
                {"error": "Unexpected error", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def post(self, request):
        serializer = OrderWriteSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        try:
            order = serializer.save()
        except IntegrityError as e:
            raise ValidationError({"detail": str(e)})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response(
                {"error": "Failed to create order", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        read_serializer = OrderReadSerializer(order)
        return Response(read_serializer.data, status=status.HTTP_201_CREATED)



class OrderDetailView(APIView):
    """
    GET    /api/orders/<pk>/         — Retrieve a single order.
    PUT    /api/orders/<pk>/         — Full update (replaces items).
    PATCH  /api/orders/<pk>/         — Partial update (items replaced if provided).
    DELETE /api/orders/<pk>/         — Delete an order (only PENDING / CANCELLED allowed).
    """

    permission_classes = [IsAuthenticated]

    def _get_order(self, pk, user, request=None):
        try:
            from apps.account.models import get_active_organization
            active_org = get_active_organization(user, request=request)
            if active_org:
                return Order.objects.select_related("client").prefetch_related(
                    "items__product"
                ).get(pk=pk, organization=active_org)
            return Order.objects.select_related("client").prefetch_related(
                "items__product"
            ).get(pk=pk, user=user)
        except Order.DoesNotExist:
            raise NotFound(f"Order with id={pk} not found.")

    def get(self, request, pk):
        order = self._get_order(pk, request.user, request=request)
        serializer = OrderReadSerializer(order)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        order = self._get_order(pk, request.user, request=request)
        serializer = OrderWriteSerializer(
            order, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        updated_order = serializer.save()
        return Response(
            OrderReadSerializer(updated_order).data, status=status.HTTP_200_OK
        )

    def patch(self, request, pk):
        order = self._get_order(pk, request.user, request=request)
        serializer = OrderWriteSerializer(
            order, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        updated_order = serializer.save()
        return Response(
            OrderReadSerializer(updated_order).data, status=status.HTTP_200_OK
        )

    def delete(self, request, pk):
        order = self._get_order(pk, request.user, request=request)
        if order.order_status not in ("PENDING", "CANCELLED"):
            raise ValidationError(
                {
                    "detail": f"Cannot delete an order with status '{order.order_status}'. "
                    "Only PENDING or CANCELLED orders can be deleted."
                }
            )
        if order.invoice:
            order.invoice.delete()

        order.delete()
        return Response(
            {"detail": "Order deleted successfully."}, status=status.HTTP_200_OK
        )


class OrderStatusUpdateView(APIView):
    """
    PATCH /api/orders/<pk>/status/   — Update only the order status & remarks.
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        try:
            from apps.account.models import get_active_organization
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                order = Order.objects.get(pk=pk, organization=active_org)
            else:
                order = Order.objects.get(pk=pk, user=request.user)
        except Order.DoesNotExist:
            raise NotFound(f"Order with id={pk} not found.")

        serializer = OrderStatusUpdateSerializer(order, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {
                "detail": "Order status updated.",
                "order_number": order.order_number,
                "order_status": order.order_status,
            },
            status=status.HTTP_200_OK,
        )


class OrderItemView(APIView):
    """
    GET    /api/orders/<order_pk>/items/              — List items of an order.
    POST   /api/orders/<order_pk>/items/              — Add a new item to an existing order.
    PATCH  /api/orders/<order_pk>/items/<item_pk>/    — Update a single order item.
    DELETE /api/orders/<order_pk>/items/<item_pk>/    — Remove a single item.
    """

    permission_classes = [IsAuthenticated]

    def _get_order(self, order_pk, user, request=None):
        try:
            from apps.account.models import get_active_organization
            active_org = get_active_organization(user, request=request)
            if active_org:
                return Order.objects.get(pk=order_pk, organization=active_org)
            return Order.objects.get(pk=order_pk, user=user)
        except Order.DoesNotExist:
            raise NotFound(f"Order with id={order_pk} not found.")

    def _get_item(self, order, item_pk):
        try:
            return OrderItem.objects.get(pk=item_pk, order=order)
        except OrderItem.DoesNotExist:
            raise NotFound(f"Item with id={item_pk} not found in this order.")

    def get(self, request, order_pk):
        order = self._get_order(order_pk, request.user, request=request)
        items = order.items.select_related("product").all()
        serializer = OrderItemReadSerializer(items, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, order_pk):
        order = self._get_order(order_pk, request.user, request=request)
        serializer = OrderItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.save(order=order)

        # Recalculate order totals
        order.calculate_totals()
        order.save(update_fields=["sub_total", "total_amount", "due_amount"])

        return Response(
            OrderItemReadSerializer(item).data, status=status.HTTP_201_CREATED
        )

    def patch(self, request, order_pk, item_pk):
        order = self._get_order(order_pk, request.user, request=request)
        item = self._get_item(order, item_pk)
        serializer = OrderItemWriteSerializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_item = serializer.save()

        order.calculate_totals()
        order.save(update_fields=["sub_total", "total_amount", "due_amount"])

        return Response(
            OrderItemReadSerializer(updated_item).data, status=status.HTTP_200_OK
        )

    def delete(self, request, order_pk, item_pk):
        order = self._get_order(order_pk, request.user, request=request)
        item = self._get_item(order, item_pk)
        item.delete()

        # Ensure at least one item remains
        if not order.items.exists():
            raise ValidationError(
                {"detail": "An order must have at least one item. Add another item before deleting this one."}
            )

        order.calculate_totals()
        order.save(update_fields=["sub_total", "total_amount", "due_amount"])
        return Response(
            {"detail": "Item removed from order."}, status=status.HTTP_200_OK
        )


class ProductCatalogueView(APIView):
    """
    GET /api/orders/products/   — Read-only list of available products from the
                                   sales product catalogue, so the frontend can
                                   populate a product-selection dropdown.
    Supports:
        ?search=<name>
        ?status=true|false
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            queryset = Product.objects.filter(organization=active_org, status=True)
        else:
            queryset = Product.objects.filter(user=request.user, status=True)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)

        serializer = ProductSerializer(queryset, many=True)
        return Response(
            {"count": queryset.count(), "results": serializer.data},
            status=status.HTTP_200_OK,
        )
