import nepali_datetime
from datetime import datetime, time

def parse_date_range_bs_to_ad(from_date, to_date):
    start_datetime = None
    end_datetime = None
    
    if from_date:
        try:
            start_bs = nepali_datetime.datetime.strptime(from_date, "%Y-%m-%d").date()
            start_datetime = datetime.combine(start_bs.to_datetime_date(), time.min)
        except Exception:
            try:
                start_datetime = datetime.strptime(from_date, "%Y-%m-%d")
            except Exception:
                pass
                
    if to_date:
        try:
            end_bs = nepali_datetime.datetime.strptime(to_date, "%Y-%m-%d").date()
            end_datetime = datetime.combine(end_bs.to_datetime_date(), time.max)
        except Exception:
            try:
                end_datetime = datetime.combine(datetime.strptime(to_date, "%Y-%m-%d").date(), time.max)
            except Exception:
                pass
                
    return start_datetime, end_datetime
