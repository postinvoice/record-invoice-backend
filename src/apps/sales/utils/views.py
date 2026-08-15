from rest_framework.decorators import api_view
from rest_framework.response import Response
import nepali_datetime


@api_view(["GET"])
def get_nepal_fiscal_year_api(request):
    fiscal_year = request.query_params.get("fiscal_year")
    today = nepali_datetime.date.today()
    year = today.year
    month = today.month
    day = today.day

    if not fiscal_year:
        if today.month < 4:
            fiscal_year = f"{year - 1}/{str(year)[-2:]}"
        else:
            fiscal_year = f"{year}/{str(year + 1)[-2:]}"

    return Response({"fiscal_year": fiscal_year, "date": f"{year}-{month}-{day}"})
