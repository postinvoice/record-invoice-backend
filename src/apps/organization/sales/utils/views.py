from rest_framework.decorators import api_view
from rest_framework.response import Response
import nepali_datetime
from datetime import date


@api_view(["GET"])
def get_nepal_fiscal_year_api(request):
    fiscal_year = request.query_params.get("fiscal_year")
    
    country = request.query_params.get("country")
    start_month = request.query_params.get("fiscal_year_start_month")
    context = (request.query_params.get("context") or request.query_params.get("scope") or "ORGANIZATION").upper()
    
    # Try fetching based on context if not explicitly provided in query params
    if not country or not start_month:
        try:
            if request.user and request.user.is_authenticated:
                if context in ["FAMILY", "FRIEND", "PERSONAL"]:
                    # Family and Friends depends on where user is from
                    if not country and getattr(request.user, "country", None):
                        country = request.user.country
                else:
                    # Organization depends on country where active organization is located
                    from apps.account.models import get_active_organization
                    org = get_active_organization(request.user, request=request)
                    if org:
                        if not country and getattr(org, "country", None):
                            country = org.country
                        if not start_month and getattr(org, "fiscal_year_start_month", None):
                            start_month = org.fiscal_year_start_month
        except Exception:
            pass

    country = (country or "Nepal").strip()
    try:
        start_month = int(start_month) if start_month else 4
    except (ValueError, TypeError):
        start_month = 4

    c_lower = country.lower()
    is_nepal = c_lower == "nepal" or c_lower == "np" or "nepal" in c_lower

    if is_nepal:
        today = nepali_datetime.date.today()
        year = today.year
        month = today.month
        day = today.day

        if not fiscal_year:
            if today.month < 4:
                fiscal_year = f"{year - 1}/{str(year)[-2:]}"
            else:
                fiscal_year = f"{year}/{str(year + 1)[-2:]}"

        fy_start_year = int(fiscal_year.split("/")[0])
        fy_start = nepali_datetime.date(fy_start_year, 4, 1).to_datetime_date()

        # Calculate previous fiscal year
        prev_start_year = fy_start_year - 1
        prev_end_year_short = str(fy_start_year)[-2:]
        previous_fiscal_year = f"{prev_start_year}/{prev_end_year_short}"
        prev_fy_start = nepali_datetime.date(prev_start_year, 4, 1).to_datetime_date()

        return Response({
            "fiscal_year": fiscal_year,
            "date": f"{year}-{month:02d}-{day:02d}",
            "start_date_ad": fy_start.isoformat(),
            "previous_fiscal_year": previous_fiscal_year,
            "previous_start_date_ad": prev_fy_start.isoformat(),
            "country": country,
            "is_nepali_calendar": True,
            "fiscal_year_start_month": 4,
        })
    else:
        today = date.today()
        year = today.year
        month = today.month
        day = today.day

        if start_month == 1:
            if not fiscal_year:
                fiscal_year = str(year)
            current_fy_year = int(fiscal_year) if fiscal_year.isdigit() else year
            fy_start = date(current_fy_year, 1, 1)
            previous_fiscal_year = str(current_fy_year - 1)
            prev_fy_start = date(current_fy_year - 1, 1, 1)
        else:
            if not fiscal_year:
                if month < start_month:
                    fiscal_year = f"{year - 1}/{str(year)[-2:]}"
                else:
                    fiscal_year = f"{year}/{str(year + 1)[-2:]}"
            current_fy_year = int(fiscal_year.split("/")[0]) if "/" in fiscal_year else year
            fy_start = date(current_fy_year, start_month, 1)
            prev_start_year = current_fy_year - 1
            previous_fiscal_year = f"{prev_start_year}/{str(current_fy_year)[-2:]}"
            prev_fy_start = date(prev_start_year, start_month, 1)

        return Response({
            "fiscal_year": fiscal_year,
            "date": today.isoformat(),
            "start_date_ad": fy_start.isoformat(),
            "previous_fiscal_year": previous_fiscal_year,
            "previous_start_date_ad": prev_fy_start.isoformat(),
            "country": country,
            "is_nepali_calendar": False,
            "fiscal_year_start_month": start_month,
        })
