from templated_email import send_templated_mail
from django.conf import settings
from django.shortcuts import render


def send_email(**kwargs):
    try:
        print('Trying to print email')
        send_templated_mail(
            template_name="invoice_quotation.email",
            from_email=settings.EMAIL_HOST_USER,
            recipient_list=[kwargs.get("receiver_org_email")],
            context={
                "page_title": "Invoice",
                "sender_org": kwargs.get("sender_org"),
                "invoice_date": kwargs.get("invoice_date"),
                "bill_number": kwargs.get("bill_number"),
                "invoice_number": kwargs.get("invoice_number"),
                "items": kwargs.get("items"),
                "receiver_address": kwargs.get("receiver_address"),
                "receiver_name": kwargs.get("receiver_name"),
                "total_amount": kwargs.get("total_amount"),
                "shipping_charge": kwargs.get("shipping_charge"),
                "remarks": kwargs.get("remarks"),
            },
            # Optional:
            # cc=['cc@example.com'],
            # bcc=['bcc@example.com'],
            headers={
                "Invoice": kwargs.get("sender_org")
                if kwargs.get("sender_org")
                else kwargs.get("sender_name")
            },
            # template_prefix="my_emails/",
            # template_suffix="email",
        )
        
    except Exception as e:
        import traceback

        traceback.print_exc()
        print("error at email", e)
