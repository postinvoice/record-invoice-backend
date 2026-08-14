from celery import shared_task
from apps.sales.models import Invoice
from apps.expense.models import Expense
from django.db.models import Sum, Q, F
from datetime import date
import logging
from datetime_nepali import date as nepali_date


logger = logging.getLogger("apps.sales.over_due_invoices")


@shared_task(name="invoice-due-status")
def invoice_due_status(user_id=None):
    logger.info(f"Cron task for overdue tasks started (user_id={user_id})")
    qs = Invoice.objects.filter(
        invoice_status="DUE", due_date__lt=date.today()
    )
    if user_id:
        qs = qs.filter(user_id=user_id)
    qs.update(invoice_status="OVERDUE")

    # all = Invoice.objects.all()
    # self.bs_date = datetime_nepali.date.from_datetime_date(self.date)

    # updates = []
    # for expense in Expense.objects.all():
    #     expense.bs_date = str(nepali_date.from_datetime_date(expense.date.date()))
    #     updates.append(expense)

    # Expense.objects.bulk_update(updates, ["bs_date"])
