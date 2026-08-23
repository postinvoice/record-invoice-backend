from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings

@shared_task(name="send-email-task")
def send_email_task(subject, message, recipient_list, html_message=None):
    send_mail(
        subject,
        message,
        settings.EMAIL_HOST_USER,
        recipient_list,
        html_message=html_message
    )
