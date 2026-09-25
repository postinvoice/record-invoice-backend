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
        products_data = request.data.get("products", None)
        if products_data is None:
            products_data = [request.data]

        saved_products = []
        for p_data in products_data:
            category_id = p_data.get("category", None)
            if isinstance(category_id, dict):
                category_id = category_id.get("id")
            if not category_id:
                raise ValidationError("Category is required")

            name = p_data.get("product") or p_data.get("name")
            if not name:
                raise ValidationError("Product name is required")

            color = p_data.get("color", "")
            try:
                category_instance = Category.objects.get(id=category_id)
                active_org = get_active_organization(request.user, request=request)
                product, created = Product.objects.get_or_create(
                    user=request.user,
                    name=name,
                    category=category_instance,
                    organization=active_org,
                    defaults={"color": color},
                )
                if not created and color:
                    product.color = color
                    product.save()
                saved_products.append(product)
            except Category.DoesNotExist:
                raise ValidationError(f"Category with id {category_id} does not exist")
            except IntegrityError:
                continue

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
        color = data.get("color")
        category_id = data.get("category")

        if name:
            product.name = name
        if color is not None:
            product.color = color
        if category_id:
            if isinstance(category_id, dict):
                category_id = category_id.get("id")
            try:
                category_instance = Category.objects.get(id=category_id)
                product.category = category_instance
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
                request_data = request.data.copy()
                if "date" in request_data and request_data["date"]:
                    today_str = request_data.get("date")
                    if "T" not in str(today_str):
                        now = datetime.now().time().strftime("%H:%M:%S")
                        request_data["date"] = f"{today_str}T{now}"
                serializer = PurchaseOrderSerializer(data=request_data)
                try:
                    serializer.is_valid(raise_exception=True)
                except IntegrityError as e:
                    raise IntegrityError(e)
                purchase = serializer.save(user=request.user, organization=active_org)

                for product_data in request.data["products"]:
                    product_data["purchase"] = purchase.id
                    product_serializer = PurchaseOrderProductSerializer(
                        data=product_data
                    )
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user, organization=active_org)

                if request.data.get("payment_status") == "PAID":
                    payment = Payment(
                        purchase=purchase,
                        amount_paid=float(request.data["total_amount"]),
                        payment_date=request.data["date"],
                        payment_status="PAID",
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="purchase",
                    )
                    purchase.purchase_status = "PAID"
                    payment.save()

                elif request.data.get("payment_status") == "PARTIALLY_PAID":
                    amount_paid = float(request.data.get("partial_amount", 0))
                    total_amount = float(request.data.get("total_amount", 0))
                    due_amount = float(total_amount) - float(amount_paid)
                    purchase.due_amount = due_amount
                    if due_amount == 0:
                        payment_status = "PAID"
                        purchase.purchase_status = "PAID"
                    else:
                        payment_status = "PARTIALLY_PAID"
                        purchase.purchase_status = "DUE"
                        purchase.due_amount = total_amount - amount_paid

                    payment = Payment(
                        purchase=purchase,
                        amount_paid=amount_paid,
                        payment_status=payment_status,
                        payment_date=request.data["date"],
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="purchase",
                    )
                    payment.save()

                elif request.data.get("payment_status") == "DUE":
                    purchase.due_amount = float(request.data.get("total_amount", 0))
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

                serializer = PurchaseOrderSerializer(purchase, data=request_data, partial=True)
                serializer.is_valid(raise_exception=True)
                purchase = serializer.save(user=request.user)

                products_data = request.data.get("products") or request.data.get("items")
                if products_data and isinstance(products_data, list):
                    PurchaseOrderProduct.objects.filter(purchase=purchase).delete()
                    for p_data in products_data:
                        if not isinstance(p_data, dict):
                            continue
                        product_data = dict(p_data)
                        product_data["purchase"] = purchase.id
                        if "row_total" not in product_data:
                            qty = float(product_data.get("quantity") or 0.0)
                            rate = float(product_data.get("rate") or 0.0)
                            product_data["row_total"] = qty * rate
                        
                        product_serializer = PurchaseOrderProductSerializer(data=product_data)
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
    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategoriesSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PurchaseOrderProductView(APIView):
    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            queryset = PurchaseOrderProduct.objects.filter(organization=active_org)
        else:
            queryset = PurchaseOrderProduct.objects.filter(user=request.user)
        serailizer = PurchaseOrderProductSerializer(queryset, many=True)
        return Response(serailizer.data, status=status.HTTP_200_OK)
