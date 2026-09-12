from celery import shared_task
from celery.utils.log import get_task_logger
from django.core.mail import send_mail
from django.conf import settings

logger = get_task_logger(__name__)

@shared_task(name="send-email-task")
def send_email_task(subject, message, recipient_list, html_message=None):
    logger.info(f"Sending email task started. Subject: '{subject}' to recipients: {recipient_list}")
    try:
        send_mail(
            subject,
            message,
            settings.EMAIL_HOST_USER,
            recipient_list,
            html_message=html_message
        )
        logger.info(f"Email task succeeded. Sent to {recipient_list}")
    except Exception as e:
        logger.error(f"Email task failed. Error sending to {recipient_list}: {str(e)}")
        raise e

@shared_task(name="truncate-celery-logs")
def truncate_celery_logs():
    from apps.account.models import CeleryTaskLog
    logger.info("Truncating celery task logs.")
    count, _ = CeleryTaskLog.objects.all().delete()
    logger.info(f"Truncated {count} celery task logs.")
