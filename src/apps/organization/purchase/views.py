from django.shortcuts import render
from apps.account.models import get_active_organization
from apps.organization.purchase.serializers import *
from apps.organization.purchase.models import *
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db import transaction, IntegrityError
from rest_framework.exceptions import ValidationError
from apps.organization.purchase.models import (
    Product,
    PurchaseOrder,
    Category,
    Supplier,
    Payment,
    PurchaseOrderProduct,
)
from datetime import datetime
from apps.organization.purchase.serializers import (
    CategoriesSerializer,
    PurchaseOrderSerializer,
    PurchaseOrderProductSerializer,
    ProductSerialier,
    SupplierSerializer,
    PurchaseOrderForPOResponseSerializer,
)
# Create your views here.


def get_fiscal_year():
    today = nepali_datetime.date.today()
    year = today.year
    if today.month < 4:  # Before Shrawan
        return f"{year - 1}/{str(year)[-2:]}"
    else:
        return f"{year}/{str(year + 1)[-2:]}"


def _parse_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "yes", "vat", "vatable")


def _parse_vat_rate(val, default=13.0):
    if val is None or val == "":
        return default
    try:
        rate = float(val)
    except (TypeError, ValueError):
        raise ValidationError("VAT rate must be a valid number.")
    if rate < 0 or rate > 100:
        raise ValidationError("VAT rate must be between 0 and 100.")
    return round(rate, 2)


def _parse_non_negative_float(val, default=0.0, field_label="Rate"):
    if val is None or val == "":
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise ValidationError(f"{field_label} must be a valid number.")
    if num < 0:
        raise ValidationError(f"{field_label} must be 0 or greater.")
    return round(num, 2)


def _compute_purchase_lines_and_totals(raw_products, user, active_org):
    """Validate purchase products, enforce org scoping, and compute server-side VAT totals."""
    prepared_lines = []
    sub_total = 0.0
    taxable_amount = 0.0
    non_taxable_amount = 0.0
    vat_amount_total = 0.0

    for raw in raw_products:
        if not isinstance(raw, dict):
            raise ValidationError("Invalid product line format.")
        if not all(k in raw for k in ("product", "quantity", "rate")):
            raise ValidationError("Product, Quantity and Rate is required.")

        try:
            qty = float(raw["quantity"])
            rate = float(raw["rate"])
        except (TypeError, ValueError):
            raise ValidationError("Quantity and Rate must be valid numbers.")

        if rate <= 0 or qty <= 0:
            raise ValidationError("Quantity and Rate must be greater than zero.")

        prod_ref = raw["product"]
        prod_id = prod_ref.get("id") if isinstance(prod_ref, dict) else prod_ref
        prod_qs = Product.objects.filter(id=prod_id)
        if active_org:
            prod_qs = prod_qs.filter(organization=active_org)
        else:
            prod_qs = prod_qs.filter(user=user)
        prod_obj = prod_qs.first()
        if not prod_obj:
            raise ValidationError(f"Purchase product {prod_id} not found in active organization.")

        row_total = round(qty * rate, 2)
        if "is_vatable" in raw and raw["is_vatable"] is not None:
            is_vatable = _parse_bool(raw["is_vatable"], default=bool(prod_obj.is_vatable))
        else:
            is_vatable = bool(prod_obj.is_vatable)

        if is_vatable:
            raw_vat_rate = raw.get("vat_rate")
            vat_rate = _parse_vat_rate(
                raw_vat_rate if raw_vat_rate not in (None, "", 0, 0.0) else prod_obj.vat_rate,
                default=13.0,
            )
            line_vat = round(row_total * vat_rate / 100.0, 2)
            taxable_amount += row_total
            vat_amount_total += line_vat
        else:
            vat_rate = 0.0
            line_vat = 0.0
            non_taxable_amount += row_total

        sub_total += row_total
        prepared_lines.append(
            {
                "product": prod_obj.id,
                "quantity": qty,
                "rate": rate,
                "row_total": row_total,
                "is_vatable": is_vatable,
                "vat_rate": vat_rate,
                "vat_amount": line_vat,
            }
        )

    totals = {
        "sub_total": round(sub_total, 2),
        "taxable_amount": round(taxable_amount, 2),
        "non_taxable_amount": round(non_taxable_amount, 2),
        "vat_amount": round(vat_amount_total, 2),
    }
    return prepared_lines, totals


class ProductView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        active_org = get_active_organization(request.user, request=request)
        if pk is None:
            if active_org:
                products = Product.objects.filter(organization=active_org)
            else:
                products = Product.objects.filter(user=request.user)
            serializer = ProductSerialier(products, many=True)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        else:
            try:
                if active_org:
                    product = Product.objects.get(id=pk, organization=active_org)
                else:
                    product = Product.objects.get(user=request.user, id=pk)
                serializer = ProductSerialier(product)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            except Product.DoesNotExist:
                return Response(
                    {"error": "Product Not Found"},
                    status=status.HTTP_404_NOT_FOUND,
                )

    def post(self, request):
        raw_products = request.data.get("products", None)
        is_bulk = isinstance(raw_products, list)
        products_data = raw_products if is_bulk else [request.data]

        active_org = get_active_organization(request.user, request=request)
        saved_products = []
        for p_data in products_data:
            category_id = p_data.get("category", None)
            if isinstance(category_id, dict):
                category_id = category_id.get("id")

            category_instance = None
            if category_id not in (None, ""):
                try:
                    category_instance = Category.objects.get(id=category_id)
                except Category.DoesNotExist:
                    raise ValidationError(f"Category with id {category_id} does not exist")

            name = (p_data.get("product") or p_data.get("name") or "").strip()
            if not name:
                raise ValidationError("Product name is required")

            brand = str(p_data.get("brand") or "").strip() or None
            size = str(p_data.get("size") or "").strip() or None
            color = str(p_data.get("color") or "").strip()
            description = str(p_data.get("description") or "").strip() or None
            rate = _parse_non_negative_float(p_data.get("rate"), default=0.0)
            is_vatable = _parse_bool(p_data.get("is_vatable"), default=False)
            vat_rate = _parse_vat_rate(p_data.get("vat_rate"), default=13.0) if is_vatable else 13.0

            try:
                product, created = Product.objects.get_or_create(
                    user=request.user,
                    name=name,
                    category=category_instance,
                    organization=active_org,
                    defaults={
                        "brand": brand,
                        "size": size,
                        "color": color,
                        "rate": rate,
                        "description": description,
                        "is_vatable": is_vatable,
                        "vat_rate": vat_rate,
                    },
                )
                if not created:
                    if brand is not None:
                        product.brand = brand
                    if size is not None:
                        product.size = size
                    if color:
                        product.color = color
                    if description is not None:
                        product.description = description
                    if "rate" in p_data:
                        product.rate = rate
                    if "is_vatable" in p_data:
                        product.is_vatable = is_vatable
                    if "vat_rate" in p_data or is_vatable:
                        product.vat_rate = vat_rate
                    product.save()
                saved_products.append(product)
            except IntegrityError:
                continue

        if not is_bulk and len(saved_products) == 1:
            return Response(
                ProductSerialier(saved_products[0]).data,
                status=status.HTTP_201_CREATED,
            )

        serializer = ProductSerialier(saved_products, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, pk=None):
        if pk is None:
            return Response({"error": "Product Id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                product = Product.objects.get(id=pk, organization=active_org)
            else:
                product = Product.objects.get(id=pk, user=request.user)
        except Product.DoesNotExist:
            return Response({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy()
        name = data.get("name") or data.get("product")
        if name is not None and str(name).strip():
            product.name = str(name).strip()
        if "color" in data:
            product.color = str(data.get("color") or "").strip()
        if "brand" in data:
            product.brand = str(data.get("brand") or "").strip() or None
        if "size" in data:
            product.size = str(data.get("size") or "").strip() or None
        if "description" in data:
            product.description = str(data.get("description") or "").strip() or None
        if "rate" in data:
            product.rate = _parse_non_negative_float(data.get("rate"), default=0.0)
        if "is_vatable" in data:
            product.is_vatable = _parse_bool(data.get("is_vatable"), default=False)
        if "vat_rate" in data:
            product.vat_rate = _parse_vat_rate(data.get("vat_rate"), default=13.0)
        if "category" in data:
            category_id = data.get("category")
            if isinstance(category_id, dict):
                category_id = category_id.get("id")
            if category_id in (None, ""):
                product.category = None
            else:
                try:
                    product.category = Category.objects.get(id=category_id)
                except Category.DoesNotExist:
                    return Response({"error": "Category not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            product.save()
        except IntegrityError:
            return Response({"error": "A product with this name and category already exists"}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ProductSerialier(product)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk=None):
        if pk is None:
            return Response({"error": "Product Id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                product = Product.objects.get(id=pk, organization=active_org)
            else:
                product = Product.objects.get(id=pk, user=request.user)
            product.delete()
            return Response({"message": "Product deleted successfully"}, status=status.HTTP_200_OK)
        except Product.DoesNotExist:
            return Response({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)
        except IntegrityError:
            return Response(
                {"error": "This product cannot be deleted as it is linked with existing purchase orders"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class PurchaseView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        active_org = get_active_organization(request.user, request=request)
        if pk is None:
            if active_org:
                queryset = PurchaseOrder.objects.filter(organization=active_org)
            else:
                queryset = PurchaseOrder.objects.filter(user=request.user)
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
                
            purchase = queryset.order_by("-created_at")
            serializer = PurchaseOrderForPOResponseSerializer(purchase, many=True)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        else:
            try:
                if active_org:
                    purchase = PurchaseOrder.objects.get(id=pk, organization=active_org)
                else:
                    purchase = PurchaseOrder.objects.get(user=request.user, id=pk)
                serializer = PurchaseOrderForPOResponseSerializer(purchase)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            except PurchaseOrder.DoesNotExist:
                return Response(
                    {
                        "error": True,
                        "data": "Purchase Not Found",
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

    def post(self, request, format=None):
        active_org = get_active_organization(request.user, request=request)
        po_num = request.data.get("purchase_order_number")
        if po_num:
            po_filter = {"purchase_order_number": int(po_num)}
            if active_org:
                po_filter["organization"] = active_org
            else:
                po_filter["user"] = request.user
            if PurchaseOrder.objects.filter(**po_filter).exists():
                raise ValidationError(
                    f"PO {po_num} already exists"
                )

        if "products" not in request.data or not isinstance(
            request.data["products"], list
        ):
            return Response(
                {"error": "No products found"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            prepared_lines, vat_totals = _compute_purchase_lines_and_totals(
                request.data["products"], request.user, active_org
            )
            shipping_charge = _parse_non_negative_float(
                request.data.get("shipping_charge"), default=0.0, field_label="Shipping charge"
            )
            computed_total = round(
                vat_totals["sub_total"] + vat_totals["vat_amount"] + shipping_charge, 2
            )

            with transaction.atomic():
                request_data = request.data.copy()
                if "date" in request_data and request_data["date"]:
                    today_str = request_data.get("date")
                    if "T" not in str(today_str):
                        now = datetime.now().time().strftime("%H:%M:%S")
                        request_data["date"] = f"{today_str}T{now}"
                request_data["sub_total"] = vat_totals["sub_total"]
                request_data["taxable_amount"] = vat_totals["taxable_amount"]
                request_data["non_taxable_amount"] = vat_totals["non_taxable_amount"]
                request_data["vat_amount"] = vat_totals["vat_amount"]
                request_data["total_amount"] = computed_total
                serializer = PurchaseOrderSerializer(data=request_data)
                try:
                    serializer.is_valid(raise_exception=True)
                except IntegrityError as e:
                    raise IntegrityError(e)
                purchase = serializer.save(user=request.user, organization=active_org)

                for line in prepared_lines:
                    line_data = dict(line)
                    line_data["purchase"] = purchase.id
                    product_serializer = PurchaseOrderProductSerializer(
                        data=line_data
                    )
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user, organization=active_org)

                if request.data.get("payment_status") == "PAID":
                    payment = Payment(
                        organization=active_org,
                        purchase=purchase,
                        amount_paid=computed_total,
                        payment_date=request_data.get("date", purchase.date),
                        payment_status="PAID",
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="purchase",
                    )
                    purchase.purchase_status = "PAID"
                    payment.save()

                elif request.data.get("payment_status") == "PARTIALLY_PAID":
                    amount_paid = float(request.data.get("partial_amount", 0))
                    total_amount = computed_total
                    due_amount = max(0.0, round(total_amount - amount_paid, 2))
                    purchase.due_amount = due_amount
                    if due_amount == 0:
                        payment_status = "PAID"
                        purchase.purchase_status = "PAID"
                    else:
                        payment_status = "PARTIALLY_PAID"
                        purchase.purchase_status = "DUE"

                    payment = Payment(
                        organization=active_org,
                        purchase=purchase,
                        amount_paid=amount_paid,
                        payment_status=payment_status,
                        payment_date=request_data.get("date", purchase.date),
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="purchase",
                    )
                    payment.save()

                elif request.data.get("payment_status") == "DUE":
                    purchase.due_amount = computed_total
                    purchase.purchase_status = "DUE"

                purchase.save()

                res_serializer = PurchaseOrderForPOResponseSerializer(purchase)
                return Response(
                    res_serializer.data,
                    status=status.HTTP_201_CREATED,
                )

        except IntegrityError as e:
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
                {"error": "Unexpected error", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def patch(self, request, pk=None):
        if pk is None:
            pk = request.data.get("id") or request.data.get("pk")
        if not pk:
            return Response({"error": "Purchase ID is required"}, status=status.HTTP_400_BAD_REQUEST)

        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                purchase = PurchaseOrder.objects.get(id=pk, organization=active_org)
            else:
                purchase = PurchaseOrder.objects.get(id=pk, user=request.user)
        except PurchaseOrder.DoesNotExist:
            return Response({"error": "Purchase Not Found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with transaction.atomic():
                request_data = request.data.copy()
                if "date" in request_data and request_data["date"]:
                    today_str = request_data.get("date")
                    if "T" not in str(today_str):
                        now = datetime.now().time().strftime("%H:%M:%S")
                        request_data["date"] = f"{today_str}T{now}"

                products_data = request.data.get("products") or request.data.get("items")
                if products_data and isinstance(products_data, list):
                    prepared_lines, vat_totals = _compute_purchase_lines_and_totals(
                        products_data, request.user, active_org
                    )
                    shipping_charge = _parse_non_negative_float(
                        request_data.get("shipping_charge", purchase.shipping_charge),
                        default=0.0,
                        field_label="Shipping charge",
                    )
                    request_data["sub_total"] = vat_totals["sub_total"]
                    request_data["taxable_amount"] = vat_totals["taxable_amount"]
                    request_data["non_taxable_amount"] = vat_totals["non_taxable_amount"]
                    request_data["vat_amount"] = vat_totals["vat_amount"]
                    request_data["total_amount"] = round(
                        vat_totals["sub_total"] + vat_totals["vat_amount"] + shipping_charge, 2
                    )

                serializer = PurchaseOrderSerializer(purchase, data=request_data, partial=True)
                serializer.is_valid(raise_exception=True)
                purchase = serializer.save(user=request.user)

                if products_data and isinstance(products_data, list):
                    PurchaseOrderProduct.objects.filter(purchase=purchase).delete()
                    for line in prepared_lines:
                        line_data = dict(line)
                        line_data["purchase"] = purchase.id
                        product_serializer = PurchaseOrderProductSerializer(data=line_data)
                        product_serializer.is_valid(raise_exception=True)
                        product_serializer.save(user=request.user, organization=active_org)

                payment_status_val = request.data.get("payment_status")
                if payment_status_val:
                    if payment_status_val == "PAID":
                        purchase.purchase_status = "PAID"
                        purchase.due_amount = 0.0
                        Payment.objects.filter(purchase=purchase).delete()
                        Payment.objects.create(
                            purchase=purchase,
                            amount_paid=float(request_data.get("total_amount", purchase.total_amount or 0.0)),
                            payment_date=request_data.get("date", purchase.date),
                            payment_status="PAID",
                            payment_method=request_data.get("payment_method", None),
                            remarks=request_data.get("remarks", None),
                            payment_type="purchase",
                        )
                    elif payment_status_val == "PARTIALLY_PAID":
                        amount_paid = float(request_data.get("partial_amount", 0.0))
                        total_amount = float(request_data.get("total_amount", purchase.total_amount or 0.0))
                        due_amount = max(0.0, total_amount - amount_paid)
                        purchase.due_amount = due_amount
                        purchase.purchase_status = "PAID" if due_amount == 0 else "DUE"
                        Payment.objects.filter(purchase=purchase).delete()
                        Payment.objects.create(
                            purchase=purchase,
                            amount_paid=amount_paid,
                            payment_status="PARTIALLY_PAID" if due_amount > 0 else "PAID",
                            payment_date=request_data.get("date", purchase.date),
                            payment_method=request_data.get("payment_method", None),
                            remarks=request_data.get("remarks", None),
                            payment_type="purchase",
                        )
                    elif payment_status_val == "DUE":
                        purchase.due_amount = float(request_data.get("total_amount", purchase.total_amount or 0.0))
                        purchase.purchase_status = "DUE"

                purchase.save()

                res_serializer = PurchaseOrderForPOResponseSerializer(purchase)
                return Response(res_serializer.data, status=status.HTTP_200_OK)

        except IntegrityError as e:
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
                {"error": "Unexpected error", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def put(self, request, pk=None):
        return self.patch(request, pk=pk)

    def delete(self, request, pk=None):
        if pk is None:
            pk = request.data.get("id") or request.data.get("pk")
        if not pk:
            return Response({"error": "Purchase ID is required"}, status=status.HTTP_400_BAD_REQUEST)

        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                purchase = PurchaseOrder.objects.get(id=pk, organization=active_org)
            else:
                purchase = PurchaseOrder.objects.get(id=pk, user=request.user)
            purchase.delete()
            return Response({"message": "Purchase deleted successfully"}, status=status.HTTP_200_OK)
        except PurchaseOrder.DoesNotExist:
            return Response({"error": "Purchase not found"}, status=status.HTTP_404_NOT_FOUND)


class SupplierView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, pk=None):
        active_org = get_active_organization(request.user, request=request)
        if pk:
            try:
                if active_org:
                    supplier = Supplier.objects.get(pk=pk, organization=active_org)
                else:
                    supplier = Supplier.objects.get(pk=pk, user=request.user)
                serializer = SupplierSerializer(supplier)
                return Response(serializer.data)
            except Supplier.DoesNotExist:
                return Response({"error": "Supplier not found"}, status=status.HTTP_404_NOT_FOUND)
                
        if active_org:
            queryset = Supplier.objects.filter(organization=active_org)
        else:
            queryset = Supplier.objects.filter(user=request.user)
        serializer = SupplierSerializer(queryset, many=True)
        return Response(serializer.data)

    def post(self, request):
        active_org = get_active_organization(request.user, request=request)
        suppliers = request.data.get("products", [])
        if not isinstance(suppliers, list):
            suppliers = [request.data]
            
        saved_suppliers = []
        try:
            with transaction.atomic():
                for suppier in suppliers:
                    serializer = SupplierSerializer(data=suppier)
                    serializer.is_valid(raise_exception=True)
                    instance = serializer.save(user=request.user, organization=active_org)
                    saved_suppliers.append(serializer.data)
            return Response(saved_suppliers, status=status.HTTP_201_CREATED)
        except ValidationError as e:
            return Response({"error": "ValidationError", "detail": e.detail}, status=status.HTTP_400_BAD_REQUEST)
        except IntegrityError as e:
            return Response({"error": "IntegrityError", "detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, pk=None):
        if pk is None:
            return Response({"error": "Supplier Id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                supplier = Supplier.objects.get(id=pk, organization=active_org)
            else:
                supplier = Supplier.objects.get(id=pk, user=request.user)
            serializer = SupplierSerializer(supplier, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        except Supplier.DoesNotExist:
            return Response({"error": "Supplier not found"}, status=status.HTTP_404_NOT_FOUND)
        except ValidationError as e:
            return Response({"error": "ValidationError", "detail": e.detail}, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk=None):
        if pk is None:
            return Response({"error": "Supplier Id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            active_org = get_active_organization(request.user, request=request)
            if active_org:
                supplier = Supplier.objects.get(id=pk, organization=active_org)
            else:
                supplier = Supplier.objects.get(id=pk, user=request.user)
            supplier.delete()
            return Response({"message": "Deleted successfully"}, status=status.HTTP_200_OK)
        except Supplier.DoesNotExist:
            return Response({"error": "Supplier not found"}, status=status.HTTP_404_NOT_FOUND)
        except IntegrityError:
            return Response({"error": "This supplier is linked with existing purchases"}, status=status.HTTP_400_BAD_REQUEST)


class CategoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategoriesSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PurchaseOrderProductView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            queryset = PurchaseOrderProduct.objects.filter(organization=active_org)
        else:
            queryset = PurchaseOrderProduct.objects.filter(user=request.user)
        serailizer = PurchaseOrderProductSerializer(queryset, many=True)
        return Response(serailizer.data, status=status.HTTP_200_OK)
