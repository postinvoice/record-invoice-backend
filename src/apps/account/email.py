from django.core.mail import send_mail
from django.conf import settings
import random
from apps.account.models import User, OTP
from rest_framework.exceptions import ValidationError
from apps.account.tasks import send_email_task
from rest_framework.exceptions import APIException


def send_otp(email, user):
    try:
        otp = random.randint(1000, 9999)
        OTP.objects.create(user=user, otp=otp)

        otp = OTP.objects.filter(user=user).last().otp
        user.otp = otp
        user.save()

        subject = "Sita Sweet Home Production"
        message = f"Your otp is {otp}. Do not share this otp."

        send_email_task.delay(subject, message, [email])

        return True, None

    except Exception as e:
        # return safe message + actual error (optional)
        return False, str(e)


def forgot_password_send_otp(email, username):
    import urllib.parse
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

        frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200")
        params = urllib.parse.urlencode({
            "otp": otp,
            "email": email,
            "username": username,
        })
        reset_link = f"{frontend_url}/#/auth/forgot-password?{params}"

        subject = "Record Invoice – Password Reset"
        message = (
            f"Hello {username},\n\n"
            f"We received a request to reset your password.\n\n"
            f"Your OTP is: {otp}\n\n"
            f"Or click the link below to reset your password directly "
            f"(the OTP will be filled in automatically):\n"
            f"{reset_link}\n\n"
            f"This OTP expires in 5 minutes. Do not share it with anyone.\n\n"
            f"Kind regards,\n"
            f"Record Invoice\n"
        )
        send_email_task.delay(subject, message, [email])
    except User.DoesNotExist as e:
        raise ValidationError(f"{e}")
