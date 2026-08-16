import nepali_datetime
from datetime import datetime, time

from django.utils import timezone

def parse_date_range_bs_to_ad(from_date, to_date):
    def parse_single_date(date_str, is_end_of_day=False):
        if not date_str:
            return None
        try:
            year = int(date_str.split('-')[0])
            if year > 2050:
                bs_date = nepali_datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
                if is_end_of_day:
                    dt = datetime.combine(bs_date.to_datetime_date(), time.max)
                else:
                    dt = datetime.combine(bs_date.to_datetime_date(), time.min)
            else:
                ad_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                if is_end_of_day:
                    dt = datetime.combine(ad_date, time.max)
                else:
                    dt = datetime.combine(ad_date, time.min)
            return timezone.make_aware(dt)
        except Exception:
            return None

    return parse_single_date(from_date, False), parse_single_date(to_date, True)
