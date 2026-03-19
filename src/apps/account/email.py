from django.core.mail import send_mail
from django.conf import settings
import random
from apps.account.models import User, OTP
from rest_framework.exceptions import ValidationError
import os


def send_otp(email, user):
    otp = random.randint(1000, 9999)
    OTP.objects.create(user=user, otp=otp)
    otp = OTP.objects.filter(user=user).last()
    otp = otp.otp
    user.otp = otp
    user.save()
    # if os.environ.get("DEBUG"):
    #     return otp
    subject = "Sita Sweet Home Production"
    message = f"Your otp is {otp}. Do not share this otp with anyone1. \n Kinds regards\n Sita Sweet Home Production.\n"
    send_mail(subject, message, settings.EMAIL_HOST_USER, [email])


def forgot_password_send_otp(email, username):
    try:
        print("email", email)
        print("username", username)
        user = User.objects.get(email=email, username=username)
        otp = random.randint(1000, 9999)
        OTP.objects.create(user=user, otp=otp)
        otp = OTP.objects.filter(user=user).last()
        otp = otp.otp
        user.otp = otp
        user.save()
        # if os.environ.get("DEBUG"):
        #     return otp
        subject = "Sita Sweet Home Production"
        message = f"Your otp is {otp}. Do not share this otp with anyone. \n Kinds regards\n Sita Sweet Home Production.\n"
        send_mail(subject, message, settings.EMAIL_HOST_USER, [email])
    except User.DoesNotExist as e:
        raise ValidationError(f"{e}")
