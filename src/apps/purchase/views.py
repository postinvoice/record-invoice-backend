from django.shortcuts import render
from apps.purchase.serializers import *
from apps.purchase.models import *
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db import transaction, IntegrityError
from rest_framework.exceptions import ValidationError
from apps.purchase.models import (
    Product,
    PurchaseOrder,
    Category,
    Supplier,
    Payment,
    PurchaseOrderProduct,
)
from datetime import datetime
from apps.purchase.serializers import (
    CategoriesSerializer,
    PurchaseOrderSerializer,
    PurchaseOrderProductSerializer,
    ProductSerialier,
    SupplierSerializer,
    PurchaseOrderForPOResponseSerializer,
)
# Create your views here.


def get_fiscal_year():
    today = datetime_nepali.date.today()
    year = today.year
    if today.month < 4:  # Before Shrawan
        return f"{year - 1}/{str(year)[-2:]}"
    else:
        return f"{year}/{str(year + 1)[-2:]}"


class ProductView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk=None):
        if pk is None:
            product = Product.objects.filter(user=request.user)
            print(product.__dict__, "product is here")
            serializer = ProductSerialier(product, many=True)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        else:
            try:
                product = Product.objects.get(user=request.user, id=pk)
                serializer = ProductSerialier(product, many=True)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            except Exception:
                return Response(
                    "Product Not Found",
                    status=status.HTTP_400_BAD_REQUEST,
                )

    def post(self, request):
        # with transaction.atomic():
        serializer = ProductSerialier(data=request.data)
        serializer.is_valid(raise_exception=True)
        print(request.data["products"], "<<<<<<<<<")
        saved_purchases = []
        for purchase_data in request.data["products"]:
            category = purchase_data.get("category", None)
            if category is None:
                return ValidationError("Category is Required")
            category_instance = Category.objects.get(id=category)
            name = purchase_data.get("product", None)
            # brand = purchase_data.get("brand", None)
            # size = purchase_data.get("size", None)
            if name is None:
                raise ValidationError("Product is required")
            try:
                product = Product(
                    category=category_instance,
                    name=name,
                    user=request.user,
                )
                product.save()
                saved_purchases.append(product)
            except IntegrityError:
                continue
        serializer = ProductSerialier(saved_purchases, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Id is required")

        product = Product.objects.get(id=pk)
        # serializer = ProductSerialier()


class PurchaseView(APIView):
    def get(self, request, pk=None):
        if pk is None:
            purchase = PurchaseOrder.objects.filter(user=request.user)
            serializer = PurchaseOrderForPOResponseSerializer(purchase, many=True)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        else:
            try:
                purchase = PurchaseOrder.objects.get(user=request.user, id=pk)
                serializer = PurchaseOrderForPOResponseSerializer(purchase, many=True)
                return Response(
                    serializer.data,
                    status=status.HTTP_200_OK,
                )
            except Exception:
                return Response(
                    {
                        "error": True,
                        "data": "Purchase Not Found",
                        "status": status.HTTP_404_NOT_FOUND,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

    def post(self, request, format=None):
        if PurchaseOrder.objects.filter(
            purchase_order_number=int(request.data["purchase_order_number"]),
            user=request.user,
        ).exists():
            raise ValidationError(
                f"PO {request.data['purchase_order_number']}  already exists"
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
                # VERIFY TOTAL COST AND RAISE IF ANY ERROR
                request_data = request.data.copy()
                if "date" in request_data:
                    today_str = request_data.get("date")
                    now = datetime.now().time().strftime("%H:%M:%S")
                    request_data["date"] = f"{today_str}T{now}"
                serializer = PurchaseOrderSerializer(data=request_data)
                try:
                    serializer.is_valid(raise_exception=True)
                except IntegrityError as e:
                    raise IntegrityError(e)
                purchase = serializer.save(user=request.user)

                for product_data in request.data["products"]:
                    product_data["purchase"] = purchase.id
                    product_serializer = PurchaseOrderProductSerializer(
                        data=product_data
                    )
                    product_serializer.is_valid(raise_exception=True)
                    product_serializer.save(user=request.user)

                if request.data["payment_status"] == "PAID":
                    payment = Payment(
                        purchase=purchase,
                        amount_paid=float(request.data["total_amount"]),
                        payment_date=request.data["date"],
                        payment_status="PAID",
                        payment_method=request.data.get("payment_method", None),
                        remarks=request.data.get("remarks", None),
                        payment_type="purchase",
                    )
                    # if float(request.data["total_amount"]) == float(
                    #     request.data["amount_paid"]
                    # ):
                    purchase.purchase_status = "PAID"
                    payment.save()

                if request.data["payment_status"] == "PARTIALLY_PAID":
                    amount_paid = float(request.data["partial_amount"])
                    total_amount = float(request.data["total_amount"])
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

                    total_amount = request.data["total_amount"]

                elif request.data["payment_status"] == "DUE":
                    purchase.due_amount = request.data["total_amount"]
                    purchase.purchase_status = "DUE"

                purchase.save()

                return Response(
                    serializer.data,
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
            return Response(
                {"error": "Unexpected error", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class SupplierView(APIView):
    def get(self, request, pk=None):
        if pk:
            try:
                supplier = Supplier.objects.get(pk=pk, user=request.user)
                serializer = SupplierSerializer(supplier)
                return Response(serializer.data)
            except Supplier.DoesNotExist:
                return Response({"error": "Supplier not found"}, status=status.HTTP_404_NOT_FOUND)
                
        queryset = Supplier.objects.filter(user=request.user)
        serializer = SupplierSerializer(queryset, many=True)
        return Response(serializer.data)

    def post(self, request):
        suppliers = request.data.get("products", [])
        if not isinstance(suppliers, list):
            suppliers = [request.data]
            
        saved_suppliers = []
        try:
            with transaction.atomic():
                for suppier in suppliers:
                    serializer = SupplierSerializer(data=suppier)
                    serializer.is_valid(raise_exception=True)
                    instance = serializer.save(user=request.user)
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
        queryset = PurchaseOrderProduct.objects.filter(user=request.user)
        serailizer = PurchaseOrderProductSerializer(queryset, many=True)
        return Response(serailizer.data, status=status.HTTP_200_ok)
