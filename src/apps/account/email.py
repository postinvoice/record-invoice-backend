from django.core.mail import send_mail
from django.conf import settings
import random
from apps.account.models import User, OTP
from rest_framework.exceptions import ValidationError, APIException


def send_otp(email, user):
    try:
        if isinstance(email, (list, tuple, set)):
            raw_emails = list(email)
        else:
            raw_emails = [email]

        # Clean and deduplicate while preserving case-insensitive uniqueness and order
        seen = set()
        recipients = []
        for e in raw_emails:
            if e and "@" in str(e):
                cleaned = str(e).strip()
                if cleaned.lower() not in seen:
                    seen.add(cleaned.lower())
                    recipients.append(cleaned)

        if not recipients:
            return False, "No valid recipient email address provided."

        otp = random.randint(1000, 9999)
        OTP.objects.create(user=user, otp=otp)

        subject = "Record Invoice"
        message = f"Your otp is {otp}. Do not share this otp."
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"

        errors = []
        sent_count = 0
        for recipient in recipients:
            try:
                send_mail(
                    subject,
                    message,
                    sender,
                    [recipient],
                )
                sent_count += 1
            except Exception as e:
                errors.append(f"{recipient}: {str(e)}")

        if sent_count == 0 and errors:
            error_msg = "; ".join(errors)
            if "API key is invalid" in error_msg or "401" in error_msg:
                error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
            return False, error_msg

        return True, None

    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        return False, error_msg


def forgot_password_send_otp(email, username):
    import urllib.parse
    try:
        user = User.objects.get(email=email, username=username)
        otp = random.randint(1000, 9999)
        OTP.objects.create(user=user, otp=otp)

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
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
        send_mail(subject, message, sender, [email])
    except User.DoesNotExist as e:
        raise ValidationError(f"{e}")
    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        raise ValidationError(f"Failed to send password reset email: {error_msg}")


def send_forgot_username_email(email):
    from django.utils.html import escape

    email = email.strip()
    users = User.objects.filter(email__iexact=email)

    if not users.exists():
        raise ValidationError("No account found with this email address.")

    usernames = list(users.values_list("username", flat=True).distinct())

    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200")
    login_link = f"{frontend_url}/#/auth/login"

    usernames_text = "\n".join([f"- {u}" for u in usernames])
    usernames_html = "".join([f"<li style='margin-bottom: 6px; font-weight: bold; color: #1f2937;'>{escape(u)}</li>" for u in usernames])

    subject = "Record Invoice – Your Username(s)"
    message = (
        f"Hello,\n\n"
        f"We received a request to retrieve the username(s) associated with your email address ({email}).\n\n"
        f"Your registered username(s):\n"
        f"{usernames_text}\n\n"
        f"You can log in to your account here:\n"
        f"{login_link}\n\n"
        f"If you did not make this request, you can safely ignore this email.\n\n"
        f"Kind regards,\n"
        f"Record Invoice\n"
    )

    html_message = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e5e7eb; border-radius: 8px; background-color: #ffffff;">
        <h2 style="color: #111827; margin-top: 0;">Record Invoice</h2>
        <p style="color: #4b5563; font-size: 15px;">Hello,</p>
        <p style="color: #4b5563; font-size: 15px;">We received a request to retrieve the username(s) associated with your email address (<strong>{escape(email)}</strong>).</p>
        <div style="background-color: #f3f4f6; padding: 16px 20px; border-radius: 6px; margin: 20px 0;">
            <p style="margin: 0 0 10px 0; font-size: 14px; font-weight: 600; color: #374151;">Your registered username(s):</p>
            <ul style="margin: 0; padding-left: 20px;">
                {usernames_html}
            </ul>
        </div>
        <p style="color: #4b5563; font-size: 15px;">
            <a href="{login_link}" style="display: inline-block; padding: 10px 20px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 5px; font-weight: 500;">Go to Login</a>
        </p>
        <p style="color: #6b7280; font-size: 13px; margin-top: 24px;">If you did not make this request, you can safely ignore this email.</p>
        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;" />
        <p style="color: #9ca3af; font-size: 12px; margin-bottom: 0;">Kind regards,<br>Record Invoice Team</p>
    </div>
    """

    try:
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
        send_mail(subject, message, sender, [email], html_message=html_message)
    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        raise ValidationError(f"Failed to send username retrieval email: {error_msg}")

    return usernames


def send_organization_invitation_email(invite):
    from django.utils.html import escape
    import urllib.parse

    email = invite.email.strip()
    org_name = invite.organization.name
    inviter_name = invite.invited_by.name or invite.invited_by.username or "A team member"
    role_name = dict(invite.ROLE_CHOICES).get(invite.role, invite.role)
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200").rstrip("/")

    params = urllib.parse.urlencode({
        "token": invite.token,
        "org_id": invite.organization_id,
        "org_name": org_name,
        "email": email,
        "role": invite.role,
    })
    accept_link = f"{frontend_url}/#/accept-invite?{params}"

    subject = f"Invitation to join {org_name} on Record Invoice"
    message = (
        f"Hello,\n\n"
        f"{inviter_name} has invited you to join the organization \"{org_name}\" on Record Invoice as a {role_name}.\n\n"
        f"Click the link below to accept the invitation and access the organization:\n"
        f"{accept_link}\n\n"
        f"Your invitation token: {invite.token}\n"
        f"This invitation will expire in 7 days.\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n\n"
        f"Kind regards,\n"
        f"Record Invoice\n"
    )

    html_message = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e5e7eb; border-radius: 8px; background-color: #ffffff;">
        <h2 style="color: #111827; margin-top: 0;">Record Invoice</h2>
        <p style="color: #4b5563; font-size: 15px;">Hello,</p>
        <p style="color: #4b5563; font-size: 15px;">
            <strong>{escape(inviter_name)}</strong> has invited you to join <strong>{escape(org_name)}</strong> on Record Invoice as an <strong>{escape(role_name)}</strong>.
        </p>
        <div style="background-color: #f3f4f6; padding: 16px 20px; border-radius: 6px; margin: 20px 0;">
            <p style="margin: 0 0 8px 0; font-size: 14px; color: #374151;"><strong>Organization:</strong> {escape(org_name)}</p>
            <p style="margin: 0 0 8px 0; font-size: 14px; color: #374151;"><strong>Assigned Role:</strong> {escape(role_name)}</p>
            <p style="margin: 0; font-size: 13px; color: #6b7280;">Expires in 7 days</p>
        </div>
        <p style="margin: 24px 0;">
            <a href="{accept_link}" style="display: inline-block; padding: 12px 24px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; font-size: 15px;">Accept Invitation</a>
        </p>
        <p style="color: #6b7280; font-size: 13px;">Or copy and paste this token into your dashboard: <code style="background: #e5e7eb; padding: 2px 6px; border-radius: 4px; font-weight: bold;">{escape(invite.token)}</code></p>
        <p style="color: #6b7280; font-size: 13px; margin-top: 24px;">If you did not expect this invitation, you can safely ignore this email.</p>
        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;" />
        <p style="color: #9ca3af; font-size: 12px; margin-bottom: 0;">Kind regards,<br>Record Invoice Team</p>
    </div>
    """

    try:
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
        send_mail(subject, message, sender, [email], html_message=html_message)
        return True, None
    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        return False, error_msg




def send_tourism_invitation_email(invite):
    """
    Sends a tourism-account invitation email via Django send_mail (Gmail / Resend).
    Uses the same pattern as send_organization_invitation_email – no Twilio / SMS.

    Parameters
    ----------
    invite : apps.tourism.models.TourismInvite
    """
    from django.utils.html import escape
    import urllib.parse

    email          = invite.email.strip()
    account_name   = invite.tourism_account.name
    account_type   = invite.tourism_account.get_account_type_display()
    inviter_name   = (
        invite.invited_by.name
        or invite.invited_by.username
        or "A team member"
    )
    role_name      = dict(invite.ROLE_CHOICES).get(invite.role, invite.role)
    frontend_url   = getattr(settings, "FRONTEND_URL", "http://localhost:9200").rstrip("/")

    params = urllib.parse.urlencode({
        "token":        invite.token,
        "account_id":   str(invite.tourism_account_id),
        "account_name": account_name,
        "email":        email,
        "role":         invite.role,
    })
    accept_link = f"{frontend_url}/#/tourism/accept-invite?{params}"

    subject = f"Invitation to join {account_name} (Tourism) on Record Invoice"
    message = (
        f"Hello,\n\n"
        f"{inviter_name} has invited you to join the tourism account "
        f'"{account_name}" ({account_type}) on Record Invoice as a {role_name}.\n\n'
        f"Click the link below to accept the invitation:\n"
        f"{accept_link}\n\n"
        f"Your invitation token: {invite.token}\n"
        f"This invitation will expire in 7 days.\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n\n"
        f"Kind regards,\n"
        f"Record Invoice\n"
    )

    html_message = (
        '<div style="font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif;'
        'max-width:600px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:8px;background:#fff;">'
        '<h2 style="color:#111827;margin-top:0;">Record Invoice</h2>'
        '<div style="background:linear-gradient(135deg,#1e40af,#065f46);padding:16px 20px;border-radius:8px;margin-bottom:20px;">'
        '<p style="color:#fff;font-size:13px;margin:0;opacity:.85;">Tourism Account Invitation</p>'
        f'<p style="color:#fff;font-size:22px;font-weight:700;margin:4px 0 0;">{escape(account_name)}</p>'
        f'<p style="color:#a7f3d0;font-size:13px;margin:2px 0 0;">{escape(account_type)}</p>'
        '</div>'
        '<p style="color:#4b5563;font-size:15px;">Hello,</p>'
        '<p style="color:#4b5563;font-size:15px;">'
        f'<strong>{escape(inviter_name)}</strong> has invited you to join '
        f'<strong>{escape(account_name)}</strong> on Record Invoice as a <strong>{escape(role_name)}</strong>.'
        '</p>'
        '<div style="background:#f0fdf4;border-left:4px solid #16a34a;padding:16px 20px;border-radius:6px;margin:20px 0;">'
        f'<p style="margin:0 0 8px;font-size:14px;color:#374151;"><strong>Tourism Account:</strong> {escape(account_name)}</p>'
        f'<p style="margin:0 0 8px;font-size:14px;color:#374151;"><strong>Type:</strong> {escape(account_type)}</p>'
        f'<p style="margin:0 0 8px;font-size:14px;color:#374151;"><strong>Assigned Role:</strong> {escape(role_name)}</p>'
        '<p style="margin:0;font-size:13px;color:#6b7280;">Expires in 7 days</p>'
        '</div>'
        '<p style="margin:24px 0;">'
        f'<a href="{accept_link}" style="display:inline-block;padding:12px 24px;background:#16a34a;color:#fff;'
        'text-decoration:none;border-radius:6px;font-weight:600;font-size:15px;">Accept Invitation</a>'
        '</p>'
        f'<p style="color:#6b7280;font-size:13px;">Or paste this token in your dashboard: '
        f'<code style="background:#e5e7eb;padding:2px 6px;border-radius:4px;font-weight:bold;">{escape(invite.token)}</code></p>'
        '<p style="color:#6b7280;font-size:13px;margin-top:24px;">If you did not expect this invitation, you can safely ignore this email.</p>'
        '<hr style="border:none;border-top:1px solid #e5e7eb;margin:20px 0;" />'
        '<p style="color:#9ca3af;font-size:12px;margin-bottom:0;">Kind regards,<br>Record Invoice Team</p>'
        '</div>'
    )

    try:
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
        send_mail(subject, message, sender, [email], html_message=html_message)
        return True, None
    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        return False, error_msg
