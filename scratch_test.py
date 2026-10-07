import nepali_datetime
import datetime

start_date = datetime.date(2025, 11, 13)
bs_date = nepali_datetime.date.from_datetime_date(start_date)
print(f"BS start: {bs_date}")

current_bs = bs_date
for i in range(12):
    # Add 1 month to BS date
    next_month = current_bs.month + 1
    next_year = current_bs.year
    if next_month > 12:
        next_month = 1
        next_year += 1
    
    # Check max days in next month (handle 32 etc)
    # If the day doesn't exist, nepali_datetime might fail, but let's assume it does for now
    try:
        next_bs = nepali_datetime.date(next_year, next_month, current_bs.day)
    except ValueError:
        # If day is out of range, just use max day of that month
        # Not sure how to get max day, maybe trial and error backwards
        for d in range(current_bs.day, 0, -1):
            try:
                next_bs = nepali_datetime.date(next_year, next_month, d)
                break
            except ValueError:
                pass
    
    next_ad = next_bs.to_datetime_date()
    days = (next_ad - current_bs.to_datetime_date()).days
    print(f"{i+1}: {next_bs} (AD: {next_ad}), days: {days}")
    current_bs = next_bs
