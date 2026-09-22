import csv
import io
import json
from datetime import datetime, date as datetime_date
from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from nepali_datetime import date as nepali_date
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

User = get_user_model()

from apps.account.models import get_active_organization
from apps.expense.models import Category, Expense, Income, ExpenseScope
from apps.expense.serializers import (
    CategorySerializer,
    ExpenseSerializer,
    IncomeSerializer,
)
from apps.family.models import Family, FamilyMember


def parse_date_value(date_val):
    if not date_val:
        now = timezone.localtime(timezone.now())
        return now, str(nepali_date.from_datetime_date(now.date()))

    if isinstance(date_val, datetime):
        if timezone.is_naive(date_val):
            date_val = timezone.make_aware(date_val)
        return date_val, str(nepali_date.from_datetime_date(date_val.date()))

    if isinstance(date_val, datetime_date):
        current_time = timezone.localtime(timezone.now()).time()
        dt_naive = datetime.combine(date_val, current_time)
        dt_aware = timezone.make_aware(dt_naive)
        return dt_aware, str(nepali_date.from_datetime_date(date_val))

    if isinstance(date_val, str):
        date_str = date_val.strip()
        dt = parse_datetime(date_str)
        if dt is not None:
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt)
            return dt, str(nepali_date.from_datetime_date(dt.date()))

        d = parse_date(date_str)
        if d is not None:
            current_time = timezone.localtime(timezone.now()).time()
            dt_naive = datetime.combine(d, current_time)
            dt_aware = timezone.make_aware(dt_naive)
            return dt_aware, str(nepali_date.from_datetime_date(d))

    now = timezone.localtime(timezone.now())
    return now, str(nepali_date.from_datetime_date(now.date()))


def parse_uploaded_file_data(file_obj):
    filename = getattr(file_obj, "name", "").lower()
    raw_data = []

    if filename.endswith((".xlsx", ".xls")):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_obj, data_only=True)
            sheet = wb.active
            rows = list(sheet.iter_rows(values_only=True))
            if rows:
                header = [str(cell).strip().lower() if cell is not None else "" for cell in rows[0]]
                for row in rows[1:]:
                    if not any(row):
                        continue
                    row_dict = {}
                    for idx, cell_val in enumerate(row):
                        if idx < len(header) and header[idx]:
                            row_dict[header[idx]] = cell_val if cell_val is not None else ""
                    raw_data.append(row_dict)
        except Exception:
            file_obj.seek(0)
            try:
                import zipfile, xml.etree.ElementTree as ET
                content = file_obj.read()
                with zipfile.ZipFile(io.BytesIO(content)) as z:
                    strings = []
                    if "xl/sharedStrings.xml" in z.namelist():
                        tree = ET.fromstring(z.read("xl/sharedStrings.xml"))
                        for elem in tree.iter():
                            if elem.tag.endswith("t") and elem.text:
                                strings.append(elem.text)
                    sheet_tree = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                    ns = {"ns": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                    all_rows = []
                    for row in sheet_tree.findall(".//ns:row", ns) or sheet_tree.findall(".//row"):
                        row_vals = []
                        for cell in row.findall(".//ns:c", ns) or row.findall(".//c"):
                            t = cell.attrib.get("t")
                            v_elem = cell.find("ns:v", ns) if cell.find("ns:v", ns) is not None else cell.find("v")
                            val = v_elem.text if v_elem is not None else ""
                            if t == "s" and val.isdigit():
                                idx = int(val)
                                val = strings[idx] if idx < len(strings) else val
                            row_vals.append(val)
                        if any(row_vals):
                            all_rows.append(row_vals)
                    if all_rows:
                        header = [str(h).strip().lower() for h in all_rows[0]]
                        for row in all_rows[1:]:
                            r_dict = {}
                            for idx, val in enumerate(row):
                                if idx < len(header) and header[idx]:
                                    r_dict[header[idx]] = val
                            raw_data.append(r_dict)
            except Exception:
                pass
    elif filename.endswith(".csv"):
        content = file_obj.read().decode("utf-8-sig", errors="ignore")
        reader = csv.DictReader(io.StringIO(content))
        for row in reader:
            raw_data.append({str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in row.items() if k})
    elif filename.endswith(".json"):
        content = file_obj.read().decode("utf-8", errors="ignore")
        parsed = json.loads(content)
        if isinstance(parsed, list):
            raw_data = parsed
        elif isinstance(parsed, dict):
            raw_data = parsed.get("categories") or parsed.get("items") or parsed.get("expenses") or [parsed]

    return raw_data


def resolve_category_id(item):
    cat_val = item.get("category")
    cat_name = item.get("category_name")

    if isinstance(cat_val, dict):
        if "id" in cat_val and Category.objects.filter(id=cat_val["id"]).exists():
            return cat_val["id"]
        cat_name = cat_val.get("name") or cat_name
        cat_val = None

    if cat_val is not None and not isinstance(cat_val, (dict, list)):
        try:
            cat_id = int(cat_val)
            if Category.objects.filter(id=cat_id).exists():
                return cat_id
        except (ValueError, TypeError):
            if isinstance(cat_val, str) and not cat_name:
                cat_name = cat_val

    if cat_name and isinstance(cat_name, str):
        cat_obj = Category.objects.filter(name__iexact=cat_name.strip()).first()
        if cat_obj:
            return cat_obj.id
        cat_type = item.get("category_type") or "General"
        new_cat = Category.objects.create(
            name=cat_name.strip(),
            description=cat_name.strip(),
            category_type=cat_type,
        )
        return new_cat.id

    default_cat = Category.objects.first()
    if default_cat:
        return default_cat.id

    new_cat = Category.objects.create(
        name="General", description="General Expense", category_type="General"
    )
    return new_cat.id


class CategoryView(APIView):
    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategorySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        items_list = []

        is_single_dict = False
        if request.FILES:
            file_obj = next(iter(request.FILES.values()))
            items_list = parse_uploaded_file_data(file_obj)

        if not items_list and request.data:
            raw_data = request.data
            if isinstance(raw_data, list):
                items_list = raw_data
            elif isinstance(raw_data, dict):
                if "categories" in raw_data and isinstance(raw_data["categories"], list):
                    items_list = raw_data["categories"]
                elif "items" in raw_data and isinstance(raw_data["items"], list):
                    items_list = raw_data["items"]
                elif "expenses" in raw_data and isinstance(raw_data["expenses"], list):
                    items_list = raw_data["expenses"]
                elif "data" in raw_data and isinstance(raw_data["data"], list):
                    items_list = raw_data["data"]
                else:
                    items_list = [raw_data]
                    is_single_dict = True

        if not items_list:
            return Response({"error": "No valid category data or file provided"}, status=status.HTTP_400_BAD_REQUEST)

        valid_types = {"Business", "Personal", "Household", "Lifestyle", "Kids", "General"}
        created_categories = []
        created_expenses = []

        active_org = get_active_organization(request.user, request=request)

        for item in items_list:
            if not isinstance(item, dict):
                continue

            name = item.get("name") or item.get("category_name") or item.get("category") or item.get("category name") or item.get("title")
            if not name or not str(name).strip():
                continue

            name_str = str(name).strip()
            cat_type = item.get("category_type") or item.get("category type") or item.get("type") or "Business"
            if isinstance(cat_type, str):
                cat_type = cat_type.strip().capitalize()
            if cat_type not in valid_types:
                cat_type = "General"

            desc = item.get("description") or item.get("remarks") or name_str

            cat_obj, created = Category.objects.get_or_create(
                name__iexact=name_str,
                defaults={
                    "name": name_str,
                    "description": str(desc),
                    "category_type": cat_type,
                }
            )

            if cat_obj not in created_categories:
                created_categories.append(cat_obj)

            price_val = item.get("price") or item.get("amount") or item.get("total_amount") or item.get("row_total")
            if price_val is not None:
                try:
                    price_float = float(price_val)
                    item_date_val = item.get("date")
                    dt_aware, bs_date = parse_date_value(item_date_val)
                    expense_title = item.get("title") or item.get("name") or name_str
                    expense_remarks = item.get("remarks") or ""

                    expense_obj = Expense.objects.create(
                        name=name_str,
                        price=price_float,
                        total_amount=price_float,
                        user=request.user,
                        organization=active_org,
                        date=dt_aware,
                        bs_date=bs_date,
                        title=expense_title,
                        remarks=expense_remarks,
                        shipping_charge=str(item.get("shipping_charge") or 0),
                        category=cat_obj,
                        description=str(item.get("description") or ""),
                    )
                    created_expenses.append(expense_obj)
                except (ValueError, TypeError):
                    pass

        if is_single_dict and created_categories:
            return Response(CategorySerializer(created_categories[0]).data, status=status.HTTP_201_CREATED)

        serializer = CategorySerializer(created_categories, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )


class ExpenseView(APIView):
    def get(self, request):
        from datetime import datetime, timedelta
        from apps.utils import parse_date_range_bs_to_ad
        from apps.family.models import FamilyMember
        
        active_org = get_active_organization(request.user, request=request)
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        scope = request.query_params.get("scope")
        if scope:
            scope = scope.upper()

        # Base queryset: user's personal expenses + shared expenses from their families
        if active_org:
            if scope == "PERSONAL":
                queryset = Expense.objects.filter(
                    models.Q(organization=active_org) | models.Q(user=request.user),
                    scope=ExpenseScope.PERSONAL
                )
            elif scope == "SHARED":
                queryset = Expense.objects.filter(
                    scope=ExpenseScope.SHARED,
                    family_id__in=family_ids
                )
            else:
                queryset = Expense.objects.filter(
                    (models.Q(organization=active_org) | models.Q(user=request.user)) & models.Q(scope=ExpenseScope.PERSONAL) |
                    models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids)
                )
        else:
            if scope == "PERSONAL":
                queryset = Expense.objects.filter(
                    user=request.user,
                    scope=ExpenseScope.PERSONAL
                )
            elif scope == "SHARED":
                queryset = Expense.objects.filter(
                    scope=ExpenseScope.SHARED,
                    family_id__in=family_ids
                )
            else:
                queryset = Expense.objects.filter(
                    models.Q(user=request.user, scope=ExpenseScope.PERSONAL) |
                    models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids)
                )
        queryset = queryset.distinct()
        
        # Search/filter parameters
        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                models.Q(name__icontains=search) |
                models.Q(description__icontains=search) |
                models.Q(remarks__icontains=search) |
                models.Q(category__name__icontains=search) |
                models.Q(title__icontains=search)
            )
        
        category = request.query_params.get("category")
        if category:
            queryset = queryset.filter(category_id=category)
            
        scope = request.query_params.get("scope")
        if scope:
            queryset = queryset.filter(scope=scope)
            
        family_id = request.query_params.get("family")
        if family_id:
            queryset = queryset.filter(family_id=family_id)
        
        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")
        
        from_date, to_date = parse_date_range_bs_to_ad(from_date_str, to_date_str)
        
        if from_date:
            queryset = queryset.filter(date__gte=from_date)
        else:
            from django.utils import timezone
            thirty_days_ago = timezone.now() - timedelta(days=30)
            queryset = queryset.filter(date__gte=thirty_days_ago)
            
        if to_date:
            queryset = queryset.filter(date__lte=to_date)
            
        queryset = queryset.order_by("-date")
        serializer = ExpenseSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        active_org = get_active_organization(request.user, request=request)

        raw_data = request.data
        items_list = []
        top_level_title = ""
        top_level_remarks = ""
        top_level_shipping = 0
        top_level_date = None
        top_level_scope = ExpenseScope.PERSONAL
        top_level_family_id = None
        top_level_paid_by_id = None

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_level_title = raw_data.get("title") or ""
            top_level_remarks = raw_data.get("remarks") or ""
            top_level_shipping = raw_data.get("shipping_charge") or 0
            top_level_date = raw_data.get("date")
            top_level_scope = raw_data.get("scope", ExpenseScope.PERSONAL)
            top_level_family_id = raw_data.get("family")
            top_level_paid_by_id = raw_data.get("paid_by")

            if "items" in raw_data and isinstance(raw_data["items"], list):
                items_list = raw_data["items"]
            elif "expenses" in raw_data and isinstance(raw_data["expenses"], list):
                items_list = raw_data["expenses"]
            elif "data" in raw_data and isinstance(raw_data["data"], list):
                items_list = raw_data["data"]
            else:
                items_list = [raw_data]

        expense_instances = []

        try:
            with transaction.atomic():
                for item in items_list:
                    if not isinstance(item, dict):
                        continue

                    item_date_val = item.get("date") or top_level_date
                    dt_aware, bs_date = parse_date_value(item_date_val)

                    name = item.get("name") or item.get("title") or top_level_title or "Expense"
                    title = item.get("title") or top_level_title or name
                    remarks = (
                        item.get("remarks")
                        if item.get("remarks") is not None
                        else top_level_remarks
                    )
                    shipping_charge = (
                        item.get("shipping_charge")
                        if item.get("shipping_charge") is not None
                        else top_level_shipping
                    )

                    item_price = float(
                        item.get("price")
                        or item.get("row_total")
                        or item.get("total_amount")
                        or 0
                    )

                    cat_id = resolve_category_id(item)

                    scope = item.get("scope", top_level_scope)
                    family_id = item.get("family", top_level_family_id)
                    paid_by_id = item.get("paid_by", top_level_paid_by_id)

                    family = None
                    paid_by = None

                    if scope == ExpenseScope.SHARED:
                        if not family_id:
                            return Response(
                                {"error": "family is required for shared expenses"},
                                status=status.HTTP_400_BAD_REQUEST,
                            )
                        from apps.family.views import get_user_families
                        user_families = get_user_families(request.user)
                        family = user_families.filter(id=family_id).first()
                        if not family:
                            return Response(
                                {"error": "You are not a member of this family"},
                                status=status.HTTP_403_FORBIDDEN,
                            )
                    elif family_id:
                        return Response(
                            {"error": "family must be null for personal expenses"},
                            status=status.HTTP_400_BAD_REQUEST,
                        )

                    if paid_by_id:
                        try:
                            paid_by = User.objects.get(id=paid_by_id)
                        except User.DoesNotExist:
                            return Response(
                                {"error": "paid_by user not found"},
                                status=status.HTTP_404_NOT_FOUND,
                            )

                    expense_instance = Expense(
                        name=name,
                        price=item_price,
                        total_amount=item_price,
                        user=request.user,
                        organization=active_org,
                        date=dt_aware,
                        bs_date=bs_date,
                        title=title,
                        remarks=remarks,
                        shipping_charge=str(shipping_charge) if shipping_charge is not None else "0",
                        category_id=cat_id,
                        description=item.get("description") or "",
                        scope=scope,
                        family=family,
                        paid_by=paid_by,
                    )
                    expense_instances.append(expense_instance)

                if expense_instances:
                    created_objs = Expense.objects.bulk_create(expense_instances)
                    
                    # Create personal expense copies for paid_by users (for shared expenses where paid_by != user)
                    personal_expenses = []
                    for obj in created_objs:
                        if obj.scope == ExpenseScope.SHARED and obj.paid_by and obj.paid_by != obj.user:
                            personal_expenses.append(Expense(
                                user=obj.paid_by,
                                organization=obj.organization,
                                scope=ExpenseScope.PERSONAL,
                                family=None,
                                paid_by=obj.paid_by,
                                date=obj.date,
                                category=obj.category,
                                name=obj.name,
                                price=obj.price,
                                title=obj.title,
                                remarks=obj.remarks,
                                description=obj.description,
                                shipping_charge=obj.shipping_charge,
                                total_amount=obj.total_amount,
                            ))
                    if personal_expenses:
                        Expense.objects.bulk_create(personal_expenses)
                    
                    serialized_data = ExpenseSerializer(created_objs, many=True).data
                    return Response(
                        serialized_data if len(serialized_data) > 1 else (serialized_data[0] if serialized_data else "Expense Created"),
                        status=status.HTTP_201_CREATED,
                    )
                else:
                    return Response("No valid expense items provided.", status=status.HTTP_400_BAD_REQUEST)

        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IntegrityError as e:
            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")
        active_org = get_active_organization(request.user, request=request)
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        try:
            expense = Expense.objects.filter(
                models.Q(id=pk) &
                (models.Q(organization=active_org) | models.Q(user=request.user) | models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids))
            ).distinct().first()
            if not expense:
                raise Expense.DoesNotExist
        except Expense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        if "price" in request.data:
            request.data["total_amount"] = request.data["price"]
        elif "row_total" in request.data:
            request.data["price"] = request.data["row_total"]
            request.data["total_amount"] = request.data["row_total"]
        elif "total_amount" in request.data:
            request.data["price"] = request.data["total_amount"]
        serializer = ExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")

        active_org = get_active_organization(request.user, request=request)
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        try:
            expense = Expense.objects.filter(
                models.Q(id=pk) &
                (models.Q(organization=active_org) | models.Q(user=request.user) | models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids))
            ).distinct().first()
            if not expense:
                raise Expense.DoesNotExist
        except Expense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)


class IncomeView(APIView):
    def get(self, request):
        from datetime import datetime, timedelta
        from apps.utils import parse_date_range_bs_to_ad
        from apps.family.models import FamilyMember
        
        active_org = get_active_organization(request.user, request=request)
        
        # Get user's family IDs
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        scope = request.query_params.get("scope")
        if scope:
            scope = scope.upper()

        # Base queryset: user's personal income + shared income from their families
        if active_org:
            if scope == "PERSONAL":
                queryset = Income.objects.filter(
                    models.Q(organization=active_org) | models.Q(user=request.user),
                    scope=ExpenseScope.PERSONAL
                )
            elif scope == "SHARED":
                queryset = Income.objects.filter(
                    scope=ExpenseScope.SHARED,
                    family_id__in=family_ids
                )
            else:
                queryset = Income.objects.filter(
                    (models.Q(organization=active_org) | models.Q(user=request.user)) & models.Q(scope=ExpenseScope.PERSONAL) |
                    models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids)
                )
        else:
            if scope == "PERSONAL":
                queryset = Income.objects.filter(
                    user=request.user,
                    scope=ExpenseScope.PERSONAL
                )
            elif scope == "SHARED":
                queryset = Income.objects.filter(
                    scope=ExpenseScope.SHARED,
                    family_id__in=family_ids
                )
            else:
                queryset = Income.objects.filter(
                    models.Q(user=request.user, scope=ExpenseScope.PERSONAL) |
                    models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids)
                )
        queryset = queryset.distinct()
        
        # Search/filter parameters
        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                models.Q(name__icontains=search) |
                models.Q(description__icontains=search) |
                models.Q(remarks__icontains=search) |
                models.Q(category__name__icontains=search) |
                models.Q(title__icontains=search)
            )
        
        category = request.query_params.get("category")
        if category:
            queryset = queryset.filter(category_id=category)
            
        scope = request.query_params.get("scope")
        if scope:
            queryset = queryset.filter(scope=scope)
            
        family_id = request.query_params.get("family")
        if family_id:
            queryset = queryset.filter(family_id=family_id)
        
        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")
        
        from_date, to_date = parse_date_range_bs_to_ad(from_date_str, to_date_str)
        
        if from_date:
            queryset = queryset.filter(date__gte=from_date)
        else:
            from django.utils import timezone
            thirty_days_ago = timezone.now() - timedelta(days=30)
            queryset = queryset.filter(date__gte=thirty_days_ago)
            
        if to_date:
            queryset = queryset.filter(date__lte=to_date)
            
        queryset = queryset.order_by("-date")
        serializer = IncomeSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        active_org = get_active_organization(request.user, request=request)

        raw_data = request.data
        items_list = []
        top_level_title = ""
        top_level_remarks = ""
        top_level_date = None
        top_level_scope = ExpenseScope.PERSONAL
        top_level_family_id = None
        top_level_received_by_id = None

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_level_title = raw_data.get("title") or ""
            top_level_remarks = raw_data.get("remarks") or ""
            top_level_date = raw_data.get("date")
            top_level_scope = raw_data.get("scope", ExpenseScope.PERSONAL)
            top_level_family_id = raw_data.get("family")
            top_level_received_by_id = raw_data.get("received_by")

            if "items" in raw_data and isinstance(raw_data["items"], list):
                items_list = raw_data["items"]
            elif "incomes" in raw_data and isinstance(raw_data["incomes"], list):
                items_list = raw_data["incomes"]
            elif "data" in raw_data and isinstance(raw_data["data"], list):
                items_list = raw_data["data"]
            else:
                items_list = [raw_data]

        income_instances = []

        try:
            with transaction.atomic():
                for item in items_list:
                    if not isinstance(item, dict):
                        continue

                    item_date_val = item.get("date") or top_level_date
                    dt_aware, bs_date = parse_date_value(item_date_val)

                    name = item.get("name") or item.get("title") or top_level_title or "Income"
                    title = item.get("title") or top_level_title or name
                    remarks = (
                        item.get("remarks")
                        if item.get("remarks") is not None
                        else top_level_remarks
                    )

                    item_amount = float(
                        item.get("amount")
                        or item.get("price")
                        or item.get("row_total")
                        or item.get("total_amount")
                        or 0
                    )

                    cat_id = resolve_category_id(item)

                    scope = item.get("scope", top_level_scope)
                    family_id = item.get("family", top_level_family_id)
                    received_by_id = item.get("received_by", top_level_received_by_id)

                    family = None
                    received_by = None

                    if scope == ExpenseScope.SHARED:
                        if not family_id:
                            return Response(
                                {"error": "family is required for shared income"},
                                status=status.HTTP_400_BAD_REQUEST,
                            )
                        from apps.family.views import get_user_families
                        user_families = get_user_families(request.user)
                        family = user_families.filter(id=family_id).first()
                        if not family:
                            return Response(
                                {"error": "You are not a member of this family"},
                                status=status.HTTP_403_FORBIDDEN,
                            )
                    elif family_id:
                        return Response(
                            {"error": "family must be null for personal income"},
                            status=status.HTTP_400_BAD_REQUEST,
                        )

                    if received_by_id:
                        try:
                            received_by = User.objects.get(id=received_by_id)
                        except User.DoesNotExist:
                            return Response(
                                {"error": "received_by user not found"},
                                status=status.HTTP_404_NOT_FOUND,
                            )

                    income_instance = Income(
                        name=name,
                        amount=item_amount,
                        total_amount=item_amount,
                        user=request.user,
                        organization=active_org,
                        date=dt_aware,
                        bs_date=bs_date,
                        title=title,
                        remarks=remarks,
                        category_id=cat_id,
                        description=item.get("description") or "",
                        scope=scope,
                        family=family,
                        received_by=received_by,
                    )
                    income_instances.append(income_instance)

                if income_instances:
                    created_objs = Income.objects.bulk_create(income_instances)
                    
                    # Create personal income copies for received_by users (for shared income where received_by != user)
                    personal_incomes = []
                    for obj in created_objs:
                        if obj.scope == ExpenseScope.SHARED and obj.received_by and obj.received_by != obj.user:
                            personal_incomes.append(Income(
                                user=obj.received_by,
                                organization=obj.organization,
                                scope=ExpenseScope.PERSONAL,
                                family=None,
                                received_by=obj.received_by,
                                date=obj.date,
                                category=obj.category,
                                name=obj.name,
                                amount=obj.amount,
                                title=obj.title,
                                remarks=obj.remarks,
                                description=obj.description,
                                total_amount=obj.total_amount,
                            ))
                    if personal_incomes:
                        Income.objects.bulk_create(personal_incomes)
                    
                    serialized_data = IncomeSerializer(created_objs, many=True).data
                    return Response(
                        serialized_data if len(serialized_data) > 1 else (serialized_data[0] if serialized_data else "Income Created"),
                        status=status.HTTP_201_CREATED,
                    )
                else:
                    return Response("No valid income items provided.", status=status.HTTP_400_BAD_REQUEST)

        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IntegrityError as e:
            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Income Id is required")
        active_org = get_active_organization(request.user, request=request)
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        try:
            income = Income.objects.filter(
                models.Q(id=pk) &
                (models.Q(organization=active_org) | models.Q(user=request.user) | models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids))
            ).distinct().first()
            if not income:
                raise Income.DoesNotExist
        except Income.DoesNotExist:
            return Response({"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND)
        if "amount" in request.data:
            request.data["total_amount"] = request.data["amount"]
        elif "row_total" in request.data:
            request.data["amount"] = request.data["row_total"]
            request.data["total_amount"] = request.data["row_total"]
        elif "total_amount" in request.data:
            request.data["amount"] = request.data["total_amount"]
        serializer = IncomeSerializer(income, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if pk is None:
            raise ValidationError("Income Id is required")

        active_org = get_active_organization(request.user, request=request)
        from apps.family.views import get_user_families
        user_families = get_user_families(request.user)
        family_ids = user_families.values_list("id", flat=True)
        
        try:
            income = Income.objects.filter(
                models.Q(id=pk) &
                (models.Q(organization=active_org) | models.Q(user=request.user) | models.Q(scope=ExpenseScope.SHARED, family_id__in=family_ids))
            ).distinct().first()
            if not income:
                raise Income.DoesNotExist
        except Income.DoesNotExist:
            return Response({"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND)
        income.delete()
        return Response(status=status.HTTP_200_OK)
