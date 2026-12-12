from celery import shared_task
from apps.organization.sales.models import Invoice
from apps.organization.expense.models import Expense
from django.db.models import Sum, Q, F
from datetime import date
import logging
from nepali_datetime import date as nepali_date


logger = logging.getLogger("apps.organization.sales.over_due_invoices")


@shared_task(name="invoice-due-status")
def invoice_due_status(user_id=None):
    from apps.organization.sales.views import get_invoice_payable_total

    logger.info(f"Cron task for overdue tasks started (user_id={user_id})")
    qs = Invoice.objects.filter(
        invoice_status="DUE", due_date__lt=date.today()
    )
    if user_id:
        qs = qs.filter(user_id=user_id)

    overdue_ids = []
    for invoice in qs:
        payable_total = get_invoice_payable_total(invoice)
        paid = float(invoice.total_paid_amount or 0)
        effective_due = max(round(payable_total - paid, 2), 0.0)

        # If total excluding delivery charge is already paid, mark PAID instead of OVERDUE
        if paid > 0 and effective_due <= 0.01:
            Invoice.objects.filter(pk=invoice.pk).update(
                total_amount=payable_total,
                due_amount=0.0,
                invoice_status="PAID",
            )
            continue

        overdue_ids.append(invoice.pk)
        if invoice.due_amount != effective_due or invoice.total_amount != payable_total:
            Invoice.objects.filter(pk=invoice.pk).update(
                total_amount=payable_total,
                due_amount=effective_due,
            )

        organization = invoice.organization
        if organization and effective_due > 0:
            from apps.account.notifications import send_push_notification

            title = f"Action Required - {organization.name}: Invoice #{invoice.bill_number} is Overdue"
            client_name = invoice.client.client_name if invoice.client else invoice.retailer_name
            body = (
                f"[{organization.name}] Invoice #{invoice.bill_number} for {client_name} is OVERDUE. "
                f"Amount Due: {effective_due}"
            )

            members = organization.members.select_related('user').all()
            for member in members:
                user = member.user
                if user.fcm_tokens.exists():
                    try:
                        send_push_notification(user, title, body)
                        logger.info(f"Overdue push notification sent for Invoice #{invoice.bill_number} to {user.username}")
                    except Exception as e:
                        logger.error(f"Failed to send push notification to {user.username} for overdue invoice {invoice.id}: {e}")

    if overdue_ids:
        Invoice.objects.filter(pk__in=overdue_ids).update(invoice_status="OVERDUE")

    # all = Invoice.objects.all()
    # self.bs_date = nepali_datetime.date.from_datetime_date(self.date)

    # updates = []
    # for expense in Expense.objects.all():
    #     expense.bs_date = str(nepali_date.from_datetime_date(expense.date.date()))
    #     updates.append(expense)

    # Expense.objects.bulk_update(updates, ["bs_date"])

@shared_task(name="daily_summary_notification")
def daily_summary_notification():
    from apps.account.models import User, OrganizationMember
    from apps.organization.expense.models import Expense
    from apps.organization.sales.models import Invoice, Client
    from apps.account.notifications import send_push_notification
    from django.db.models import Sum
    from datetime import date

    logger.info("Cron task for daily summary notification started")
    today = date.today()

    # Get users who have FCM tokens
    users = User.objects.filter(fcm_tokens__isnull=False).distinct()

    for user in users:
        # Iterate over all organizations the user is a member of
        memberships = OrganizationMember.objects.filter(
            user=user,
            organization__isnull=False,
            organization__archive=False,
        ).select_related("organization")
        for member in memberships:
            org = member.organization
            if not org:
                continue

            # 1. Daily Expenses
            expenses_sum = Expense.objects.filter(
                organization=org, 
                date__date=today
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 2. Daily Sales
            sales_sum = Invoice.objects.filter(
                organization=org, 
                date__date=today
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 3. Daily Fresh Overdues
            overdues_count = Invoice.objects.filter(
                organization=org, 
                invoice_status__in=['DUE', 'OVERDUE'], 
                due_date=today
            ).count()

            # 4. New Clients
            new_clients_count = Client.objects.filter(
                organization=org, 
                created_at__date=today
            ).count()

            # Send separate notifications for non-zero metrics
            if sales_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Daily Sales - {org.name}", 
                    body=f"Today's total sales: {sales_sum}"
                )
                
            if expenses_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Daily Expenses - {org.name}", 
                    body=f"Today's total expenses: {expenses_sum}"
                )
                
            if overdues_count > 0:
                send_push_notification(
                    user, 
                    title=f"Overdue Invoices - {org.name}", 
                    body=f"You have {overdues_count} invoice(s) that became overdue today."
                )
                
            if new_clients_count > 0:
                send_push_notification(
                    user, 
                    title=f"New Clients - {org.name}", 
                    body=f"You added {new_clients_count} new client(s) today."
                )

    logger.info("Cron task for daily summary notification finished")
    try:
        from apps.account.models import CeleryTaskLog
        CeleryTaskLog.objects.create(task_name="daily_summary_notification", status="SUCCESS")
    except Exception as e:
        logger.error(f"Failed to log task: {e}")

@shared_task(name="weekly_summary_notification")
def weekly_summary_notification():
    from apps.account.models import User, OrganizationMember
    from apps.organization.expense.models import Expense
    from apps.organization.sales.models import Invoice, Client
    from apps.account.notifications import send_push_notification
    from django.db.models import Sum
    from datetime import date, timedelta
    
    logger.info("Cron task for weekly_summary_notification started")
    today = date.today()
    start_date = today - timedelta(days=7)

    # Get users who have FCM tokens
    users = User.objects.filter(fcm_tokens__isnull=False).distinct()

    for user in users:
        # Iterate over all organizations the user is a member of
        memberships = OrganizationMember.objects.filter(
            user=user,
            organization__isnull=False,
            organization__archive=False,
        ).select_related("organization")
        for member in memberships:
            org = member.organization
            if not org:
                continue

            # 1. Expenses
            expenses_sum = Expense.objects.filter(
                organization=org, 
                date__date__range=[start_date, today]
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 2. Sales
            sales_sum = Invoice.objects.filter(
                organization=org, 
                date__date__range=[start_date, today]
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 3. Fresh Overdues
            overdues_count = Invoice.objects.filter(
                organization=org, 
                invoice_status__in=['DUE', 'OVERDUE'], 
                due_date__range=[start_date, today]
            ).count()

            # 4. New Clients
            new_clients_count = Client.objects.filter(
                organization=org, 
                created_at__date__range=[start_date, today]
            ).count()

            # Send separate notifications for non-zero metrics
            if sales_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Weekly Sales - {org.name}", 
                    body=f"Your weekly total sales: {sales_sum}"
                )
                
            if expenses_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Weekly Expenses - {org.name}", 
                    body=f"Your weekly total expenses: {expenses_sum}"
                )
                
            if overdues_count > 0:
                send_push_notification(
                    user, 
                    title=f"Weekly Overdue Invoices - {org.name}", 
                    body=f"You had {overdues_count} invoice(s) become overdue this week."
                )
                
            if new_clients_count > 0:
                send_push_notification(
                    user, 
                    title=f"Weekly New Clients - {org.name}", 
                    body=f"You added {new_clients_count} new client(s) this week."
                )

    logger.info("Cron task for weekly_summary_notification finished")
    try:
        from apps.account.models import CeleryTaskLog
        CeleryTaskLog.objects.create(task_name="weekly_summary_notification", status="SUCCESS")
    except Exception as e:
        logger.error(f"Failed to log task: {e}")

@shared_task(name="monthly_summary_notification")
def monthly_summary_notification():
    from apps.account.models import User, OrganizationMember
    from apps.organization.expense.models import Expense
    from apps.organization.sales.models import Invoice, Client
    from apps.account.notifications import send_push_notification
    from django.db.models import Sum
    from datetime import date, timedelta
    
    logger.info("Cron task for monthly_summary_notification started")
    today = date.today()
    start_date = today - timedelta(days=30)

    # Get users who have FCM tokens
    users = User.objects.filter(fcm_tokens__isnull=False).distinct()

    for user in users:
        # Iterate over all organizations the user is a member of
        memberships = OrganizationMember.objects.filter(
            user=user,
            organization__isnull=False,
            organization__archive=False,
        ).select_related("organization")
        for member in memberships:
            org = member.organization
            if not org:
                continue

            # 1. Expenses
            expenses_sum = Expense.objects.filter(
                organization=org, 
                date__date__range=[start_date, today]
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 2. Sales
            sales_sum = Invoice.objects.filter(
                organization=org, 
                date__date__range=[start_date, today]
            ).aggregate(total=Sum('total_amount'))['total'] or 0

            # 3. Fresh Overdues
            overdues_count = Invoice.objects.filter(
                organization=org, 
                invoice_status__in=['DUE', 'OVERDUE'], 
                due_date__range=[start_date, today]
            ).count()

            # 4. New Clients
            new_clients_count = Client.objects.filter(
                organization=org, 
                created_at__date__range=[start_date, today]
            ).count()

            # Send separate notifications for non-zero metrics
            if sales_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Monthly Sales - {org.name}", 
                    body=f"Your monthly total sales: {sales_sum}"
                )
                
            if expenses_sum > 0:
                send_push_notification(
                    user, 
                    title=f"Monthly Expenses - {org.name}", 
                    body=f"Your monthly total expenses: {expenses_sum}"
                )
                
            if overdues_count > 0:
                send_push_notification(
                    user, 
                    title=f"Monthly Overdue Invoices - {org.name}", 
                    body=f"You had {overdues_count} invoice(s) become overdue this month."
                )
                
            if new_clients_count > 0:
                send_push_notification(
                    user, 
                    title=f"Monthly New Clients - {org.name}", 
                    body=f"You added {new_clients_count} new client(s) this month."
                )

    logger.info("Cron task for monthly_summary_notification finished")
    try:
        from apps.account.models import CeleryTaskLog
        CeleryTaskLog.objects.create(task_name="monthly_summary_notification", status="SUCCESS")
    except Exception as e:
        logger.error(f"Failed to log task: {e}")
