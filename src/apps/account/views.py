import os
import base64
import jwt
import json
import urllib.parse
import urllib.request

from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.db import transaction
from django.utils import timezone

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

import uuid

from apps.account.email import send_otp, forgot_password_send_otp, send_forgot_username_email, send_organization_invitation_email
from apps.core.cache import bump_cache_version, make_versioned_key, safe_cache_get, safe_cache_set
from apps.core.throttling import (
    InviteRateThrottle,
    LoginRateThrottle,
    PasswordResetRateThrottle,
    RegisterRateThrottle,
    SendOtpRateThrottle,
    TokenRefreshRateThrottle,
    VerifyOtpRateThrottle,
    AiBillScanThrottle,
)
from apps.account.models import (
    User,
    OTP,
    UserToken,
    BlacklistedToken,
    Draft,
    Feedback,
    Organization,
    OrganizationMember,
    OrganizationInvite,
    get_active_organization,
)
from apps.account.renderers import UserRenderer
from apps.account.serializers import (
    UserRegistationSerializer,
    UserLoginSerializer,
    UserProfileViewSerializer,
    UserChangePasswordViewSerializer,
    SendResetPasswordEmailViewSerializer,
    DraftSerializer,
    FeedbackSerializer,
    ForgotUsernameSerializer,
)

# from apps.account.models import UserEncryptionKey
# from apps.aes.aes import decrypt_text, unwrap_key, generate_salt, wrap_key
# from apps.aes.decrypt import decrypt_attribute
from .exceptions import MultileDeviceLoggedIn


def _invalidate_user_caches(user_id):
    bump_cache_version("user_orgs", user_id)
    bump_cache_version("user_dashboard", user_id)


def get_tokens_for_user(refresh):
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class UserRegistrationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RegisterRateThrottle]

    def post(self, request, format=None):
        serializer = UserRegistationSerializer(data=request.data)
        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size", "")
        )
        if serializer.is_valid():
            try:
                with transaction.atomic():
                    user = serializer.save()  # This calls create_user with is_varified=False

                    # Send OTP email for verification
                    from apps.account.email import send_otp
                    send_otp_success, send_otp_error = send_otp(user.email, user)

                    refresh = RefreshToken.for_user(user)
                    token = get_tokens_for_user(refresh)
                    decoded_token = jwt.decode(
                        str(refresh),
                        settings.SECRET_KEY,
                        algorithms=["HS256"],
                    )
                    expiry_time = datetime.fromtimestamp(
                        decoded_token.get("exp"), dt_timezone.utc
                    )
                    try:
                        UserToken.objects.create(
                            user=user,
                            token=token["refresh"],
                            access_token=token["access"],
                            refresh_token=refresh,
                            device_info=device_info,
                            expiry_time=expiry_time,
                        )
                    except Exception as e:
                        print("UserToken creation warning:", e)

                    from apps.account.models import Organization
                    reg_org = Organization.objects.filter(user=user).order_by("-id").first()

                    from apps.family.views import get_user_families
                    from apps.friends.views import get_user_groups
                    user_families = get_user_families(user)
                    user_friend_groups = get_user_groups(user)

                    from apps.account.models import OTP
                    last_otp = OTP.objects.filter(user=user).order_by("-id").first()
                    if not last_otp:
                        import random
                        last_otp = OTP.objects.create(user=user, otp=random.randint(1000, 9999))

                    response_data = {
                        "token": token,
                        "user": {
                            "id": user.id,
                            "username": user.username,
                            "email": user.email,
                            "name": user.name,
                        },
                        "message": f"Verification code sent to {user.email}",
                        "email": user.email,
                        "username": user.username,
                        "otp_required": True,
                        "otp_sent": bool(send_otp_success),
                        "otp": str(last_otp.otp),
                        "status": status.HTTP_201_CREATED,
                        "organization_id": reg_org.id if reg_org else None,
                        "organization_name": reg_org.name if reg_org else f"{user.name or user.username}'s Organization",
                        "account_type": "BUSINESS",
                        "family": {
                            "has_family": user_families.exists(),
                            "family_count": user_families.count(),
                            "families": [
                                {"id": f.id, "name": f.name} for f in user_families[:5]
                            ],
                        },
                        "friends": {
                            "has_friends": user_friend_groups.exists(),
                            "friends_count": user_friend_groups.count(),
                            "groups": [
                                {"id": g.id, "name": g.name} for g in user_friend_groups[:5]
                            ],
                        },
                    }

                    return Response(
                        response_data,
                        status=status.HTTP_201_CREATED,
                    )

            except Exception as e:
                import traceback
                traceback.print_exc()
                return Response(
                    {"error": str(e)},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserLoginView(APIView):
    throttle_classes = [LoginRateThrottle]

    def post(self, request, format=None):
        try:
            serializer = UserLoginSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            username_input = serializer.validated_data.get("username", "").strip()
            password = serializer.validated_data.get("password")

            # Support sign-in using email or username
            from django.db.models import Q
            user_obj = User.objects.filter(
                Q(username__iexact=username_input) | Q(email__iexact=username_input)
            ).first()

            user = None
            if user_obj:
                user = authenticate(username=user_obj.username, password=password)
            if user is None:
                user = authenticate(username=username_input, password=password)

            if user is None:
                raise ValidationError("Password or Username/Email did not match")

            refresh = RefreshToken.for_user(user)
            access_token = str(refresh.access_token)
            refresh_token = str(refresh)

            decoded_token = jwt.decode(
                refresh_token, settings.SECRET_KEY, algorithms=["HS256"]
            )
            expiry_time = datetime.fromtimestamp(
                decoded_token.get("exp"), dt_timezone.utc
            )

            device_info = str(request.META.get("HTTP_USER_AGENT", "")) + str(
                request.data.get("screen_size")
            )

            active_tokens_count = UserToken.objects.filter(user=user).count()
            print(active_tokens_count, "Active Token Count")

            if active_tokens_count >= 100:
                email = user.email

                success, error = send_otp(email, user)

                if not success:
                    return Response(
                        {
                            "detail": "Failed to send OTP",
                            "error": error,
                        },
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )
                print("OTP SEND SUCCESSFULLY")

                last_otp = OTP.objects.filter(user=user).order_by("-id").first()

                otp_for_response = (
                    last_otp.otp if last_otp and os.environ.get("DEBUG") else "****"
                )

                raise MultileDeviceLoggedIn(
                    detail=f"Device limit exceeded, OTP sent to {email}",
                    otp=otp_for_response,
                    id=user.id,
                )
            else:
                try:
                    from django.db import transaction
                    with transaction.atomic():
                        UserToken.objects.create(
                            user=User.objects.get(id=user.id),
                            token=refresh_token,
                            access_token=access_token,
                            refresh_token=refresh_token,
                            device_info=device_info,
                            expiry_time=expiry_time,
                        )
                except Exception as e:
                    print("UserToken creation warning:", e)

            from apps.account.models import get_active_organization
            active_org = get_active_organization(user)
            prompt_pin_creation = False

            from apps.family.views import get_user_families
            from apps.friends.views import get_user_groups
            user_families = get_user_families(user)
            user_friend_groups = get_user_groups(user)

            fcm_token = request.data.get("fcm_token") or request.data.get("fcmToken") or request.data.get("token") or request.data.get("device_token")
            if fcm_token:
                try:
                    from apps.account.models import FCMDeviceToken
                    FCMDeviceToken.objects.update_or_create(
                        token=fcm_token,
                        defaults={"user": user}
                    )
                except Exception as e:
                    print("Failed to save FCM token during login:", e)

            return Response(
                {
                    "token": {
                        "refresh": refresh_token,
                        "access": access_token,
                    },
                    "user": {
                        "id": user.id,
                        "username": user.username,
                        "email": user.email,
                        "name": user.name or user.username,
                        "first_name": user.first_name,
                        "last_name": user.last_name,
                        "is_varified": user.is_varified,
                    },
                    "organization": {
                        "id": active_org.id if active_org else None,
                        "name": active_org.name if active_org else None,
                        "account_type": "BUSINESS" if active_org else None,
                    },
                    "family": {
                        "has_family": user_families.exists(),
                        "family_count": user_families.count(),
                        "families": [
                            {"id": f.id, "name": f.name} for f in user_families[:5]
                        ],
                    },
                    "friends": {
                        "has_friends": user_friend_groups.exists(),
                        "friends_count": user_friend_groups.count(),
                        "groups": [
                            {"id": g.id, "name": g.name} for g in user_friend_groups[:5]
                        ],
                    },
                    "message": "Login Successful",
                    "organization_id": active_org.id if active_org else None,
                    "organization_name": active_org.name if active_org else None,
                    "account_type": "BUSINESS" if active_org else None,
                    "prompt_pin_creation": prompt_pin_creation,
                },
                status=status.HTTP_200_OK,
            )

        # ✅ CRITICAL: Catch specific exceptions FIRST, before generic ones
        except MultileDeviceLoggedIn as e:
            # Return the custom exception details properly
            return Response(
                e.detail,  # This contains the custom_detail dict
                status=status.HTTP_412_PRECONDITION_FAILED,
            )

        except ValidationError as e:
            import traceback

            traceback.print_exc()
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            # This should only catch unexpected errors now
            import traceback

            traceback.print_exc()
            return Response(
                {"detail": f"Internal Server Error: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CheckPasswordView(APIView):
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        user = request.user
        password = request.query_params.get("password")

        if not password:
            raise ValidationError("Password is required")
        if not user.check_password(password):
            raise ValidationError("Wrong Password")

        return Response(status=status.HTTP_200_OK)


class UserProfileView(APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [UserRenderer]

    def get(self, request, format=None):
        user = request.user
        serializer = UserProfileViewSerializer(user, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, format=None):
        return self._update_profile(request)

    def put(self, request, format=None):
        return self._update_profile(request)

    def patch(self, request, format=None):
        return self._update_profile(request)

    def _update_profile(self, request):
        user = request.user
        serializer = UserProfileViewSerializer(
            user, data=request.data, partial=True, context={"request": request}
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TriggerInvoiceDueStatusView(APIView):
    def post(self, request, format=None):
        user = request.user
        if user and user.is_authenticated:
            try:
                from apps.organization.sales.tasks import invoice_due_status
                try:
                    invoice_due_status.delay(user_id=user.id)
                except Exception:
                    import threading
                    threading.Thread(target=invoice_due_status, args=(user.id,), daemon=True).start()
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"Error triggering invoice_due_status in API: {e}")
        return Response({"status": "triggered"}, status=status.HTTP_200_OK)


class UserLogoutView(APIView):
    def post(self, request):
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer"):
            return Response(
                {"message": "Authorization header missing or invalid."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        else:
            access_token = auth_header.split(" ")[1]

        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size")
        )
        try:
            userDevice = UserToken.objects.get(
                user=request.user, access_token=access_token
            )
            userDevice.delete()
        except UserToken.DoesNotExist:
            pass
        except Exception as e:
            print(f"ERROR: ....{repr(e)}")

        refresh_token = request.data.get("token")
        authorization = request.headers.get("Authorization")
        if authorization and authorization.startswith("Bearer "):
            access_token = authorization.split("Bearer ")[1]
        if refresh_token:
            BlacklistedToken.objects.get_or_create(token=refresh_token)
            BlacklistedToken.objects.get_or_create(token=access_token)
        request.session.clear()

        return Response(
            {"message": "User logged out successfully."},
            status=status.HTTP_200_OK,
        )


class NoOldRefreshToken(APIException):
    status_code = 400
    detail_message = "Refresh token is required"


class CustomRefreshTokenView(TokenRefreshView):
    throttle_classes = [TokenRefreshRateThrottle]

    def post(self, request, *args, **kwargs):
        User = get_user_model()

        old_refresh = request.data.get("refresh", None)

        if not old_refresh:
            # return Response(
            #     {"error": "Refresh token is required"},
            #     status=status.HTTP_400_BAD_REQUEST,
            # )
            raise NoOldRefreshToken

        try:
            # Validate the token
            valid_old_refresh = RefreshToken(old_refresh)

            authorization = request.headers.get("Authorization")
            if authorization and authorization.startswith("Bearer "):
                access_token = authorization.split("Bearer ")[1]

            user_id = valid_old_refresh.payload.get("user_id")
            valid_old_refresh = str(valid_old_refresh)

            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return Response(
                    {"error": "User not found"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                BlacklistedToken.objects.get(token=valid_old_refresh)
                return Response(
                    {"error": "Token already blacklisted"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except BlacklistedToken.DoesNotExist:
                BlacklistedToken.objects.get_or_create(token=valid_old_refresh)
                BlacklistedToken.objects.get_or_create(token=access_token)

            refresh = RefreshToken.for_user(user)
            request.session.set_expiry(10000)
            new_refresh = str(refresh)
            decoded_token = jwt.decode(
                new_refresh,
                settings.SECRET_KEY,
                algorithms=["HS256"],
            )
            expiry_time = datetime.fromtimestamp(
                decoded_token.get("exp"), dt_timezone.utc
            )
            try:
                user_token = UserToken.objects.get(refresh_token=valid_old_refresh)
                token = get_tokens_for_user(refresh)
                user_token.token = token["refresh"]
                user_token.refresh_token = token["refresh"]
                user_token.access_token = token["access"]
                user_token.expiry_time = expiry_time
                user_token.save()
                return Response(
                    {
                        "token": token,
                        "message": "Login Successful",
                        "reason": "REFRESHED",
                    },
                    status=status.HTTP_200_OK,
                )

                return Response(
                    token,
                    status=status.HTTP_200_OK,
                )
            except Exception as e:
                import traceback

                traceback.print_exc()
                return Response(
                    {"detail: ", repr(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

        except TokenError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            import traceback

            traceback.print_exc()

            return Response(
                {
                    "error": "Unexpected error occurred",
                    "detail": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class DeleteOrganizationView(APIView):
    """
    Deletes (archives) an organization.
    If org_id is provided in URL or body, deletes that specific organization.
    Otherwise, deletes the user's currently active organization.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, org_id=None):
        return self._delete_org(request, org_id)

    def delete(self, request, org_id=None):
        return self._delete_org(request, org_id)

    def _delete_org(self, request, org_id=None):
        user = request.user
        from apps.account.models import Organization, OrganizationMember, get_active_organization
        from django.db.models import Q

        # 1. Determine target organization
        target_org_id = org_id
        if not target_org_id and isinstance(request.data, dict):
            target_org_id = request.data.get("organization_id") or request.data.get("id")

        if target_org_id:
            try:
                target_org_id = int(target_org_id)
                target_org = Organization.objects.filter(
                    id=target_org_id,
                    archive=False,
                ).filter(
                    Q(user=user) | Q(created_by=user) | Q(members__user=user)
                ).distinct().first()
            except (ValueError, TypeError):
                return Response({"error": "Invalid organization ID"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            target_org = get_active_organization(user, request=request)

        if not target_org:
            return Response(
                {"error": "Organization not found or already deleted."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # 2. Enforce owner-only deletion
        member = OrganizationMember.objects.filter(organization=target_org, user=user).first()
        is_creator = (target_org.user_id == user.id or target_org.created_by_id == user.id)
        if not is_creator and (not member or member.role != "OWNER"):
            return Response(
                {"error": "Only the organization owner can delete the organization."},
                status=status.HTTP_403_FORBIDDEN,
            )

        def _perform_archive():
            with transaction.atomic():
                target_org.archive = True
                target_org.is_default = False
                target_org.save(update_fields=["archive", "is_default"])

                # Find next active organization for user
                next_org = Organization.objects.filter(
                    Q(user=user) | Q(created_by=user) | Q(members__user=user),
                    archive=False,
                ).exclude(id=target_org.id).distinct().first()

                if next_org:
                    next_org.is_default = True
                    next_org.save(update_fields=["is_default"])
                    user.active_organization = next_org
                else:
                    user.active_organization = None
                user.save(update_fields=["active_organization"])

            next_id = user.active_organization_id
            next_name = user.active_organization.name if user.active_organization else None
            return Response(
                {
                    "message": f"Organization '{target_org.name}' deleted successfully.",
                    "detail": f"Organization '{target_org.name}' deleted successfully.",
                    "organization_archived": True,
                    "deleted_organization_id": target_org.id,
                    "active_organization_id": next_id,
                    "next_organization_id": next_id,
                    "next_organization_name": next_name,
                },
                status=status.HTTP_200_OK,
            )

        # If organization has no email or is unverified, delete directly without OTP
        if not target_org.email or not target_org.is_varified:
            try:
                return _perform_archive()
            except Exception as e:
                return Response({"error": f"Failed to delete organization: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)

        # OTP flow for verified organization email
        email = target_org.email
        otp = request.data.get("otp") if isinstance(request.data, dict) else None

        if not otp:
            from apps.account.email import send_otp
            success, error = send_otp(email, user)
            if error:
                return Response(
                    {"error": error, "detail": str(error)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            from apps.account.models import OTP
            last_otp = OTP.objects.filter(user=user).order_by("-id").first()
            is_debug = getattr(settings, "DEBUG", False) or str(os.environ.get("DEBUG", "")).lower() in ("1", "true", "yes")

            response_data = {
                "message": f"Verification code sent to {email}",
                "otp_required": True,
                "email": email,
                "organization_name": target_org.name,
                "organization_id": target_org.id,
            }
            if is_debug and last_otp and last_otp.otp:
                response_data["otp"] = str(last_otp.otp)

            return Response(
                response_data,
                status=status.HTTP_200_OK,
            )
        else:
            from apps.account.models import OTP
            from django.utils import timezone
            from datetime import timedelta
            user_otp = OTP.objects.filter(user=user).order_by("created_at").last()
            if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(minutes=5):
                return Response(
                    {"error": "OTP expired. Please request a new code.", "otp_required": True},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if str(user_otp.otp) != str(otp):
                return Response(
                    {"error": "Invalid OTP code", "otp_required": True},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                return _perform_archive()
            except Exception as e:
                return Response({"error": f"Failed to delete organization: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)


# Legacy functional view alias
reset_profile = DeleteOrganizationView.as_view()


class UserChangePasswordView(APIView):
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        """
        Change password (requires old password).
        """
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")
        if not new_password or not old_password:
            raise ValidationError("Old Password and New Password is required")

        if not request.user.check_password(old_password):
            raise ValidationError("Old password is incorrect")

        request.user.set_password(new_password)
        request.user.save()
        return Response({"detail": "Password changed successfully"}, status=status.HTTP_200_OK)


class UserSetPasswordView(APIView):
    """
    Set password for the first time (no old password required).
    Useful for users who registered via invitation or Google auth.
    """
    throttle_classes = [PasswordResetRateThrottle]
    def post(self, request):
        new_password = request.data.get("new_password")
        if not new_password:
            raise ValidationError("New Password is required")

        # Check if user already has a usable password
        if request.user.has_usable_password():
            raise ValidationError("Password already set. Use change-password endpoint instead.")

        request.user.set_password(new_password)
        request.user.save()
        return Response({"detail": "Password set successfully"}, status=status.HTTP_200_OK)


class SendResetPasswordEmailView(APIView):
    renderer_classes = [UserRenderer]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request, format=None):
        serializer = SendResetPasswordEmailViewSerializer(data=request.data)
        if serializer.is_valid(raise_exception=True):
            return Response(
                {"msg": "Password reset sent. Please check you email."},
                status=status.HTTP_200_OK,
            )
        else:
            return ValidationError("error")


class UserPasswordResetView(APIView):
    renderer_classes = [UserRenderer]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request, uid, token, format=None):
        serializer = SendResetPasswordEmailViewSerializer(
            data=request.data, context={"uid": uid, "token": token}
        )
        if serializer.is_valid(raise_exception=True):
            return Response({"msg": "Password reset successfully"})
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class SendOtpView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [SendOtpRateThrottle]

    def post(self, request):
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)

        registered_email = active_org.email if (active_org and active_org.email) else request.user.email

        # Check if the registered email of that organization is verified
        is_registered_verified = False
        if active_org:
            is_registered_verified = bool(active_org.is_varified)
        else:
            is_registered_verified = bool(request.user.is_varified)

        frontend_email = request.data.get("email") if isinstance(request.data, dict) else None
        if frontend_email:
            frontend_email = frontend_email.strip()

        # If email registered is verified for that organization, send OTP to registered email.
        # If unverified, send OTP directly to the email sent by frontend.
        if is_registered_verified and registered_email:
            target_email = registered_email
        else:
            target_email = frontend_email or registered_email

        if not target_email:
            return Response(
                {"error": "No email provided or registered for this account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.account.models import get_organization_admin_emails
        from apps.account.serializers import EmailValidationSerializer
        serializer = EmailValidationSerializer(data={"email": target_email}, context={"user": request.user})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Broadcast admin OTP to ALL admins/owners of the active organization
        target_emails = (
            get_organization_admin_emails(active_org, fallback_email=target_email)
            if active_org
            else [target_email]
        )
        success, error = send_otp(target_emails, request.user)

        if error:
            return Response(
                {
                    "detail": "OTP generated but failed to send email",
                    "error": str(error),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if success:
            emails_str = ", ".join(target_emails)
            return Response(
                {
                    "message": f"Otp has been successfully sent to {emails_str}",
                    "email": target_email,
                    "emails": target_emails,
                    "is_registered_verified": is_registered_verified,
                },
                status=status.HTTP_200_OK,
            )


class SendResetPasswordOtpView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [SendOtpRateThrottle]

    def post(self, request):
        email = request.data.get("email", None)
        username = request.data.get("username", None)
        if email is None or username is None:
            return ValidationError("Email and Username is required")

        forgot_password_send_otp(email, username)
        from apps.account.models import OTP, User
        user = User.objects.filter(email=email, username=username).first()
        last_otp = OTP.objects.filter(user=user).order_by("-id").first() if user else None
        is_debug = getattr(settings, "DEBUG", False) or str(os.environ.get("DEBUG", "")).lower() in ("1", "true", "yes")

        response_data = {"message": f"Otp has been successfully send to {email}"}
        if is_debug and last_otp and last_otp.otp:
            response_data["otp"] = str(last_otp.otp)

        return Response(
            response_data,
            status=status.HTTP_200_OK,
        )


class ForgotUsernameView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = ForgotUsernameSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = serializer.validated_data.get("email")
        try:
            send_forgot_username_email(email)
            return Response(
                {"message": f"Username(s) associated with {email} have been sent to your email."},
                status=status.HTTP_200_OK,
            )
        except ValidationError as e:
            error_message = e.detail if hasattr(e, "detail") else str(e)
            if isinstance(error_message, list) and error_message:
                error_message = str(error_message[0])
            return Response(
                {"error": error_message},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class VerifyOtpView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [VerifyOtpRateThrottle]

    def post(self, request):
        otp = request.data.get("otp")
        username = request.data.get("username", None)
        email = request.data.get("email", None)

        current_time = timezone.now()
        try:
            if request.user and request.user.is_authenticated:
                user = request.user
            elif username and email:
                user = User.objects.get(email=email, username=username)
            elif username:
                user = User.objects.get(username=username)
            elif email:
                user = User.objects.get(email=email)
            else:
                return Response({"error": "Username or email is required"}, status=400)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)
        except User.MultipleObjectsReturned:
            return Response({"error": "Multiple users found. Please provide both username and email."}, status=400)
        user_otp = OTP.objects.filter(user=user).order_by("created_at")
        last_otp = user_otp.last()
        if not last_otp:
            return Response({"error": "Invalid or expired OTP"}, status=status.HTTP_400_BAD_REQUEST)
        otp_created_at = last_otp.created_at
        time_difference = current_time - otp_created_at
        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size")
        )

        if time_difference < timedelta(minutes=5):
            if int(last_otp.otp) == int(otp):
                submitted_email = request.data.get("email") if isinstance(request.data, dict) else None
                if submitted_email and str(submitted_email).strip():
                    clean_email = str(submitted_email).strip()
                    if User.objects.filter(email__iexact=clean_email).exclude(id=user.id).exists():
                        return Response({"error": "A user with this email already exists."}, status=400)
                    user.email = clean_email
                user.is_varified = True
                user.save()

                from apps.account.models import get_active_organization
                active_org = get_active_organization(user)
                if active_org:
                    if submitted_email and str(submitted_email).strip():
                        active_org.email = str(submitted_email).strip()
                    active_org.is_varified = True
                    active_org.save()

                active_tokens_count = UserToken.objects.filter(user=user).count()

                if active_tokens_count > 1:
                    oldest_token = (
                        UserToken.objects.filter(user=user)
                        .order_by("created_at")
                        .first()
                    )
                    BlacklistedToken.objects.get_or_create(
                        token=oldest_token.refresh_token
                    )
                    BlacklistedToken.objects.get_or_create(
                        token=oldest_token.access_token
                    )
                    oldest_token.delete()
                    # all_avaliable_tokens = UserToken.objects.filter(user=user)
                    # for token in all_avaliable_tokens:
                    # BlacklistedToken.objects.create(token=token.token)

                refresh = RefreshToken.for_user(user)
                access_token = str(refresh.access_token)
                decoded_token = jwt.decode(
                    str(refresh), settings.SECRET_KEY, algorithms=["HS256"]
                )
                expiry_time = datetime.fromtimestamp(
                    decoded_token.get("exp"), dt_timezone.utc
                )
                try:
                    UserToken.objects.create(
                        user=user,
                        token=str(refresh),
                        access_token=(access_token),
                        refresh_token=(refresh),
                        device_info=device_info,
                        expiry_time=expiry_time,
                    )
                except Exception as e:
                    print("ERRR>>>>>>>>>>>>", e)
                return Response(
                    {
                        "message": "OTP verified",
                        "token": {
                            "refresh": str(refresh),
                            "access": access_token,
                        },
                    },
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": "Invalid OTP"}, status=status.HTTP_400_BAD_REQUEST
                )
        else:
            return Response(
                {"error": "OTP expired"}, status=status.HTTP_400_BAD_REQUEST
            )


class NewPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        email = request.data.get("email", None)
        username = request.data.get("username", None)
        new_password = request.data.get("new_password", None)
        confirm_password = request.data.get("confirm_password", None)
        if not new_password == confirm_password:
            raise ValidationError("Password did not match")
        try:
            if username and email:
                user = User.objects.get(email=email, username=username)
            else:
                raise ValidationError("Username and email are required")
        except User.DoesNotExist:
            raise ValidationError("User does not exist")

        user.set_password(new_password)
        user.save()
        return Response(
            {"detail": "Password reset successfully"}, status=status.HTTP_200_OK
        )


class UserLogoutView(APIView):
    def post(self, request):
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer"):
            return Response(
                {"message": "Authorization header missing or invalid."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        else:
            access_token = auth_header.split(" ")[1]

        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size")
        )
        try:
            userDevice = UserToken.objects.get(
                user=request.user, access_token=access_token
            )
            userDevice.delete()
        except UserToken.DoesNotExist:
            pass
        except Exception as e:
            print(f"ERROR: ....{repr(e)}")

        refresh_token = request.data.get("token")
        authorization = request.headers.get("Authorization")
        if authorization and authorization.startswith("Bearer "):
            access_token = authorization.split("Bearer ")[1]
        if refresh_token:
            BlacklistedToken.objects.get_or_create(token=refresh_token)
            BlacklistedToken.objects.get_or_create(token=access_token)
        request.session.clear()

        return Response(
            {"message": "User logged out successfully."},
            status=status.HTTP_200_OK,
        )


class NoOldRefreshToken(APIException):
    status_code = 400
    detail_message = "Refresh token is required"


class CustomRefreshTokenView(TokenRefreshView):
    throttle_classes = [TokenRefreshRateThrottle]

    def post(self, request, *args, **kwargs):
        User = get_user_model()

        old_refresh = request.data.get("refresh", None)

        if not old_refresh:
            # return Response(
            #     {"error": "Refresh token is required"},
            #     status=status.HTTP_400_BAD_REQUEST,
            # )
            raise NoOldRefreshToken

        try:
            # Validate the token
            valid_old_refresh = RefreshToken(old_refresh)

            authorization = request.headers.get("Authorization")
            if authorization and authorization.startswith("Bearer "):
                access_token = authorization.split("Bearer ")[1]

            user_id = valid_old_refresh.payload.get("user_id")
            valid_old_refresh = str(valid_old_refresh)

            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return Response(
                    {"error": "User not found"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                BlacklistedToken.objects.get(token=valid_old_refresh)
                return Response(
                    {"error": "Token already blacklisted"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except BlacklistedToken.DoesNotExist:
                BlacklistedToken.objects.get_or_create(token=valid_old_refresh)
                BlacklistedToken.objects.get_or_create(token=access_token)

            refresh = RefreshToken.for_user(user)
            request.session.set_expiry(10000)
            new_refresh = str(refresh)
            decoded_token = jwt.decode(
                new_refresh,
                settings.SECRET_KEY,
                algorithms=["HS256"],
            )
            expiry_time = datetime.fromtimestamp(
                decoded_token.get("exp"), dt_timezone.utc
            )
            try:
                user_token = UserToken.objects.get(refresh_token=valid_old_refresh)
                token = get_tokens_for_user(refresh)
                user_token.token = token["refresh"]
                user_token.refresh_token = token["refresh"]
                user_token.access_token = token["access"]
                user_token.expiry_time = expiry_time
                user_token.save()
                return Response(
                    {
                        "token": token,
                        "message": "Login Successful",
                        "reason": "REFRESHED",
                    },
                    status=status.HTTP_200_OK,
                )

                return Response(
                    token,
                    status=status.HTTP_200_OK,
                )
            except Exception as e:
                import traceback

                traceback.print_exc()
                return Response(
                    {"detail: ", repr(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

        except TokenError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            import traceback

            traceback.print_exc()

            return Response(
                {
                    "error": "Unexpected error occurred",
                    "detail": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )





class DraftView(APIView):
    """CRUD endpoints for form drafts (invoice, order, expense, purchase).

    GET    /api/account/drafts/                    - list all drafts for the current user
    GET    /api/account/drafts/?form_type=invoice  - get a specific draft
    POST   /api/account/drafts/                    - create or update (upsert) a draft
    DELETE /api/account/drafts/?form_type=invoice  - discard a specific draft
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        form_type = request.query_params.get('form_type')
        qs = Draft.objects.filter(user=request.user, organization=active_org)
        if form_type:
            qs = qs.filter(form_type=form_type)
        serializer = DraftSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        form_type = request.data.get('form_type')
        form_data = request.data.get('form_data')

        if not form_type:
            return Response(
                {'detail': 'form_type is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if form_data is None:
            return Response(
                {'detail': 'form_data is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        draft, _ = Draft.objects.update_or_create(
            user=request.user,
            organization=active_org,
            form_type=form_type,
            defaults={'form_data': form_data},
        )
        return Response(DraftSerializer(draft).data, status=status.HTTP_200_OK)

    def delete(self, request):
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        form_type = request.query_params.get('form_type')
        if not form_type:
            return Response(
                {'detail': 'form_type query param is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        Draft.objects.filter(user=request.user, organization=active_org, form_type=form_type).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class GrowthMetricsAPIView(APIView):
    """
    GET /api/account/growth-metrics/?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD
    Calculates percentage growth/change comparing current period vs equal length preceding period.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from datetime import date, datetime, timedelta
        from django.db.models import Sum
        from apps.organization.sales.models import Invoice
        from apps.organization.purchase.models import PurchaseOrder
        from apps.organization.expense.models import Expense
        import nepali_datetime

        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")

        today_ad = date.today()
        today_bs = nepali_datetime.date.today()

        current_start = None
        if from_date_str:
            try:
                current_start = datetime.strptime(from_date_str, "%Y-%m-%d").date()
            except ValueError:
                current_start = None

        if not current_start:
            fy_year = today_bs.year if today_bs.month >= 4 else today_bs.year - 1
            shrawan_1_bs = nepali_datetime.date(fy_year, 4, 1)
            current_start = shrawan_1_bs.to_datetime_date()

        current_end = None
        if to_date_str:
            try:
                current_end = datetime.strptime(to_date_str, "%Y-%m-%d").date()
            except ValueError:
                current_end = today_ad
        else:
            current_end = today_ad

        period_days = max(1, (current_end - current_start).days)
        previous_start = current_start - timedelta(days=period_days)
        previous_end = current_start - timedelta(days=1)

        from django.db.models import Q
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        client_id = request.query_params.get("client")

        # Sales (Invoice)
        if active_org:
            sales_filter_curr = Q(organization=active_org, date__date__gte=current_start, date__date__lte=current_end)
            sales_filter_prev = Q(organization=active_org, date__date__gte=previous_start, date__date__lte=previous_end)
        else:
            sales_filter_curr = Q(user=request.user, date__date__gte=current_start, date__date__lte=current_end)
            sales_filter_prev = Q(user=request.user, date__date__gte=previous_start, date__date__lte=previous_end)
        if client_id:
            sales_filter_curr &= Q(client_id=client_id)
            sales_filter_prev &= Q(client_id=client_id)

        sales_curr = float(Invoice.objects.filter(sales_filter_curr).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)
        sales_prev = float(Invoice.objects.filter(sales_filter_prev).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

        # Purchase (PurchaseOrder)
        if client_id:
            purchase_curr = 0.0
            purchase_prev = 0.0
        else:
            if active_org:
                purchase_filter_curr = Q(organization=active_org, date__date__gte=current_start, date__date__lte=current_end)
                purchase_filter_prev = Q(organization=active_org, date__date__gte=previous_start, date__date__lte=previous_end)
            else:
                purchase_filter_curr = Q(user=request.user, date__date__gte=current_start, date__date__lte=current_end)
                purchase_filter_prev = Q(user=request.user, date__date__gte=previous_start, date__date__lte=previous_end)

            purchase_curr = float(PurchaseOrder.objects.filter(purchase_filter_curr).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)
            purchase_prev = float(PurchaseOrder.objects.filter(purchase_filter_prev).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

        # Expense (Expense)
        if client_id:
            expense_curr = 0.0
            expense_prev = 0.0
        else:
            if active_org:
                expense_filter_curr = Q(organization=active_org, date__date__gte=current_start, date__date__lte=current_end)
                expense_filter_prev = Q(organization=active_org, date__date__gte=previous_start, date__date__lte=previous_end)
            else:
                expense_filter_curr = Q(user=request.user, date__date__gte=current_start, date__date__lte=current_end)
                expense_filter_prev = Q(user=request.user, date__date__gte=previous_start, date__date__lte=previous_end)

            expense_curr = float(Expense.objects.filter(expense_filter_curr).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)
            expense_prev = float(Expense.objects.filter(expense_filter_prev).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

        def calc_growth(curr_val, prev_val):
            if prev_val == 0:
                pct = 100.0 if curr_val > 0 else 0.0
            else:
                pct = round(((curr_val - prev_val) / prev_val) * 100, 1)

            if pct > 0:
                trend = "increase"
            elif pct < 0:
                trend = "decrease"
            else:
                trend = "flat"
            return {
                "current": curr_val,
                "previous": prev_val,
                "percentage_change": pct,
                "trend": trend,
            }

        return Response(
            {
                "sales": calc_growth(sales_curr, sales_prev),
                "purchase": calc_growth(purchase_curr, purchase_prev),
                "expense": calc_growth(expense_curr, expense_prev),
            },
            status=status.HTTP_200_OK,
        )


class NetSummaryAPIView(APIView):
    """
    GET /api/account/net-summary/?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD
    Calculates (sales - purchase - expense) for the specified date range.
    Defaults to current Nepali Fiscal Year start date if from_date is not specified.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from datetime import date, datetime, timedelta, time
        from django.db.models import Sum, Q
        from apps.organization.sales.models import Invoice, Payment, CreditNote
        from apps.organization.purchase.models import PurchaseOrder
        from apps.organization.expense.models import Expense
        from apps.organization.finance.models import LiabilityPayment
        import nepali_datetime

        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")

        today_ad = date.today()
        today_bs = nepali_datetime.date.today()

        start_date = None
        if from_date_str:
            try:
                start_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
            except ValueError:
                start_date = None

        if not start_date:
            fy_year = today_bs.year if today_bs.month >= 4 else today_bs.year - 1
            shrawan_1_bs = nepali_datetime.date(fy_year, 4, 1)
            start_date = shrawan_1_bs.to_datetime_date()

        end_date = None
        if to_date_str:
            try:
                end_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
            except ValueError:
                end_date = today_ad
        else:
            end_date = today_ad

        from django.utils import timezone
        from apps.account.models import get_active_organization
        active_org = get_active_organization(request.user, request=request)
        start_datetime = timezone.make_aware(datetime.combine(start_date, time.min))
        end_datetime = timezone.make_aware(datetime.combine(end_date, time.max))
        period_days = max(1, (end_date - start_date).days)
        prev_start = start_date - timedelta(days=period_days)
        prev_end = start_date - timedelta(days=1)
        prev_start_dt = timezone.make_aware(datetime.combine(prev_start, time.min))
        prev_end_dt = timezone.make_aware(datetime.combine(prev_end, time.max))
        client_id = request.query_params.get("client")
        
        if active_org:
            invoice_filter = Q(organization=active_org, date__gte=start_datetime, date__lte=end_datetime)
        else:
            invoice_filter = Q(user=request.user, date__gte=start_datetime, date__lte=end_datetime)
        if client_id:
            invoice_filter &= Q(client_id=client_id)

        sales_total = float(
            Invoice.objects.filter(invoice_filter).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        if client_id:
            purchase_total = 0.0
            expense_total = 0.0
            liability_payments_total = 0.0
        else:
            if active_org:
                purchase_total = float(
                    PurchaseOrder.objects.filter(
                        organization=active_org, date__gte=start_datetime, date__lte=end_datetime
                    ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
                )
                expense_total = float(
                    Expense.objects.filter(
                        organization=active_org, date__gte=start_datetime, date__lte=end_datetime
                    ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
                )
                liability_payments_total = float(
                    LiabilityPayment.objects.filter(
                        liability__organization=active_org,
                        payment_date__gte=start_date,
                        payment_date__lte=end_date,
                    ).aggregate(Sum("amount"))["amount__sum"] or 0
                )
            else:
                purchase_total = float(
                    PurchaseOrder.objects.filter(
                        user=request.user, date__gte=start_datetime, date__lte=end_datetime
                    ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
                )
                expense_total = float(
                    Expense.objects.filter(
                        user=request.user, date__gte=start_datetime, date__lte=end_datetime
                    ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
                )
                liability_payments_total = float(
                    LiabilityPayment.objects.filter(
                        liability__user=request.user,
                        payment_date__gte=start_date,
                        payment_date__lte=end_date,
                    ).aggregate(Sum("amount"))["amount__sum"] or 0
                )

        if active_org:
            receipt_filter = Q(invoice__organization=active_org, invoice__date__gte=start_datetime, invoice__date__lte=end_datetime)
            credit_note_filter = Q(organization=active_org, date_issued__gte=start_date, date_issued__lte=end_date)
            prev_sales_filter = Q(organization=active_org, date__gte=prev_start_dt, date__lte=prev_end_dt)
        else:
            receipt_filter = Q(invoice__user=request.user, invoice__organization=active_org, invoice__date__gte=start_datetime, invoice__date__lte=end_datetime) if active_org else Q(invoice__user=request.user, invoice__date__gte=start_datetime, invoice__date__lte=end_datetime)
            credit_note_filter = Q(user=request.user, date_issued__gte=start_date, date_issued__lte=end_date)
            prev_sales_filter = Q(user=request.user, date__gte=prev_start_dt, date__lte=prev_end_dt)

        if client_id:
            receipt_filter &= Q(invoice__client_id=client_id)
            credit_note_filter &= Q(client_id=client_id)
            prev_sales_filter &= Q(client_id=client_id)
            
        receipts_total = float(
            Payment.objects.filter(receipt_filter).aggregate(Sum("amount_paid"))["amount_paid__sum"] or 0
        )

        dues_total = float(
            Invoice.objects.filter(invoice_filter & Q(invoice_status__in=["DUE", "PARTIALLY_PAID"])).aggregate(Sum("due_amount"))["due_amount__sum"] or 0
        )

        overdues_total = float(
            Invoice.objects.filter(invoice_filter & Q(invoice_status="OVERDUE")).aggregate(Sum("due_amount"))["due_amount__sum"] or 0
        )

        credit_notes_total = float(
            CreditNote.objects.filter(credit_note_filter).exclude(status="cancelled").aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        prev_sales_total = float(
            Invoice.objects.filter(prev_sales_filter).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        if prev_sales_total > 0:
            sales_percentage = round(((sales_total - prev_sales_total) / prev_sales_total) * 100, 1)
        elif sales_total > 0:
            sales_percentage = 100.0
        else:
            sales_percentage = 0.0

        net_earnings = receipts_total - purchase_total - expense_total - credit_notes_total
        net_cashflow = receipts_total - purchase_total - expense_total - credit_notes_total - liability_payments_total
        net_percentage = round((net_earnings / sales_total * 100), 1) if sales_total > 0 else 0.0
        net_cashflow_percentage = round((net_cashflow / sales_total * 100), 1) if sales_total > 0 else 0.0
        purchase_percentage = round((purchase_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        expense_percentage = round((expense_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        credit_note_percentage = round((credit_notes_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        liability_percentage = round((liability_payments_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        from apps.organization.finance.models import FixedAsset
        if active_org:
            fixed_assets_qs = FixedAsset.objects.filter(organization=active_org)
        else:
            fixed_assets_qs = FixedAsset.objects.filter(user=request.user)

        fixed_assets_cost = float(fixed_assets_qs.aggregate(total=Sum("purchase_cost"))["total"] or 0)
        fixed_assets_accumulated_depreciation = float(sum(a.accumulated_depreciation for a in fixed_assets_qs))
        fixed_assets_net_book_value = float(sum(a.current_book_value for a in fixed_assets_qs))

        return Response(
            {
                "from_date": str(start_date),
                "to_date": str(end_date),
                "sales_total": round(sales_total, 2),
                "receipts_total": round(receipts_total, 2),
                "dues_total": round(dues_total, 2),
                "overdues_total": round(overdues_total, 2),
                "purchase_total": round(purchase_total, 2),
                "expense_total": round(expense_total, 2),
                "liability_payments_total": round(liability_payments_total, 2),
                "net_earnings": round(net_earnings, 2),
                "net_cashflow": round(net_cashflow, 2),
                "sales_percentage": sales_percentage,
                "net_percentage": net_percentage,
                "net_cashflow_percentage": net_cashflow_percentage,
                "purchase_percentage": purchase_percentage,
                "expense_percentage": expense_percentage,
                "credit_notes_total": round(credit_notes_total, 2),
                "credit_note_percentage": credit_note_percentage,
                "liability_percentage": liability_percentage,
                "fixed_assets_cost": round(fixed_assets_cost, 2),
                "fixed_assets_accumulated_depreciation": round(fixed_assets_accumulated_depreciation, 2),
                "fixed_assets_net_book_value": round(fixed_assets_net_book_value, 2),
            },
            status=status.HTTP_200_OK,
        )


class FeedbackView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = FeedbackSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(user=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ---------------------------------------------------------------------------
# Organization RBAC & Invites Views
# ---------------------------------------------------------------------------

import uuid


class MyOrganizationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        cache_key = make_versioned_key("user_orgs", user.id)
        cached = safe_cache_get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)

        # Auto-bind legacy owned organizations — but ONLY if no OWNER membership exists at all.
        # This prevents re-adding a user who was explicitly removed from their own org
        # (e.g. they transferred ownership and were removed as a member).
        owned_ports = Organization.objects.filter(user=user, archive=False)
        for port in owned_ports:
            already_member = OrganizationMember.objects.filter(organization=port, user=user).exists()
            if not already_member:
                # Only auto-bind if there is NO other owner — otherwise the removal was intentional
                other_owner_exists = OrganizationMember.objects.filter(
                    organization=port, role="OWNER"
                ).exclude(user=user).exists()
                if not other_owner_exists:
                    OrganizationMember.objects.get_or_create(
                        organization=port, user=user, defaults={"role": "OWNER"}
                    )

        memberships = OrganizationMember.objects.filter(user=user).select_related("organization")

        data = []
        for m in memberships:
            org = m.organization
            if org.archive:
                continue
            is_ver = bool(getattr(org, "is_varified", False) or getattr(org, "is_verified", False))
            active_org_id = user.active_organization_id or (user.active_organization.id if getattr(user, "active_organization", None) else None)
            data.append({
                "id": org.id,
                "name": org.name,
                "organization_name": org.organization_name or org.name,
                "account_type": "BUSINESS",
                "business_category": org.business_category or "",
                "system_type": getattr(org, "system_type", None) or "PRODUCTION_SALES",
                "created_by": org.created_by_id or org.user_id or user.id,
                "created_at": org.created_at.isoformat() if org.created_at else timezone.now().isoformat(),
                "updated_at": org.updated_at.isoformat() if org.updated_at else timezone.now().isoformat(),
                "role": m.role,
                "is_owner": m.role == "OWNER",
                "member_count": OrganizationMember.objects.filter(organization=org).count(),
                "email": org.email,
                "require_otp_for_switch": bool(getattr(org, "require_otp_for_switch", False)),
                "is_verified": is_ver,
                "is_varified": is_ver,
                "is_active": org.id == active_org_id,
                "is_default": bool(org.id == active_org_id),
                "invoice_template": getattr(org, "invoice_template", None) or "ird_classic",
                "logo": getattr(org, "logo", None) or "",
                "pan_number": getattr(org, "pan_number", None) or "",
                "vat_number": getattr(org, "vat_number", None) or "",
                "registration_number": getattr(org, "registration_number", None) or "",
                "address": getattr(org, "address", None) or "",
                "phone": getattr(org, "phone", None) or "",
            })
        safe_cache_set(cache_key, data, timeout=120)
        return Response(data, status=status.HTTP_200_OK)


class OrganizationInvoiceTemplateView(APIView):
    """
    Get or update the active organization's default invoice template and
    company billing profile (logo, PAN/VAT, address, phone) used in IRD invoices.
    """

    permission_classes = [IsAuthenticated]

    def _serialize_org_invoice_settings(self, org):
        return {
            "organization_id": org.id,
            "name": org.name,
            "organization_name": org.organization_name or org.name,
            "invoice_template": getattr(org, "invoice_template", None) or "ird_classic",
            "logo": getattr(org, "logo", None) or "",
            "pan_number": getattr(org, "pan_number", None) or "",
            "vat_number": getattr(org, "vat_number", None) or "",
            "registration_number": getattr(org, "registration_number", None) or "",
            "address": getattr(org, "address", None) or "",
            "phone": getattr(org, "phone", None) or "",
            "email": org.email or "",
            "country": getattr(org, "country", None) or "Nepal",
        }

    def get(self, request):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response(
                {"error": "No active organization found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            self._serialize_org_invoice_settings(org),
            status=status.HTTP_200_OK,
        )

    def patch(self, request):
        from apps.account.models import (
            is_valid_invoice_template,
            validate_organization_logo_data,
            uploaded_logo_file_to_data_url,
        )

        org = get_active_organization(request.user, request=request)
        if not org:
            return Response(
                {"error": "No active organization found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        membership = OrganizationMember.objects.filter(
            organization=org, user=request.user
        ).first()
        role = membership.role if membership else ("OWNER" if org.user_id == request.user.id else "VIEWER")

        if role not in ("OWNER", "ADMIN", "EDITOR"):
            return Response(
                {"error": "You do not have permission to update invoice template settings."},
                status=status.HTTP_403_FORBIDDEN,
            )

        profile_fields_requested = any(
            field in request.data or field in request.FILES
            for field in (
                "logo",
                "pan_number",
                "vat_number",
                "registration_number",
                "address",
                "phone",
                "email",
            )
        )
        if profile_fields_requested and role not in ("OWNER", "ADMIN"):
            return Response(
                {"error": "Only organization owners or admins can update company billing profile details."},
                status=status.HTTP_403_FORBIDDEN,
            )

        update_fields = []

        if "invoice_template" in request.data:
            raw_tpl = request.data.get("invoice_template")
            if not is_valid_invoice_template(raw_tpl):
                return Response(
                    {"error": "Invalid invoice template selected."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            org.invoice_template = str(raw_tpl).strip()
            update_fields.append("invoice_template")

        if "logo" in request.FILES:
            try:
                org.logo = uploaded_logo_file_to_data_url(request.FILES.get("logo"))
                update_fields.append("logo")
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        elif "logo" in request.data:
            try:
                org.logo = validate_organization_logo_data(request.data.get("logo"))
                update_fields.append("logo")
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        for field_name, max_len in (
            ("pan_number", 50),
            ("vat_number", 50),
            ("registration_number", 100),
            ("address", 255),
            ("phone", 50),
        ):
            if field_name in request.data:
                raw_val = request.data.get(field_name)
                clean_val = "" if raw_val is None else str(raw_val).strip()
                if len(clean_val) > max_len:
                    return Response(
                        {"error": f"{field_name} exceeds maximum length of {max_len} characters."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                setattr(org, field_name, clean_val)
                update_fields.append(field_name)

        if "email" in request.data:
            raw_email = request.data.get("email")
            clean_email = "" if raw_email is None else str(raw_email).strip()
            if clean_email and (len(clean_email) > 254 or "@" not in clean_email):
                return Response(
                    {"error": "Invalid company email address."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            org.email = clean_email or None
            update_fields.append("email")

        if update_fields:
            org.save(update_fields=update_fields)
            member_user_ids = list(
                OrganizationMember.objects.filter(organization=org).values_list(
                    "user_id", flat=True
                )
            )
            if request.user.id not in member_user_ids:
                member_user_ids.append(request.user.id)
            for uid in member_user_ids:
                _invalidate_user_caches(uid)

        payload = self._serialize_org_invoice_settings(org)
        payload["message"] = "Default invoice template saved for your company."
        return Response(payload, status=status.HTTP_200_OK)


class AiBillScanView(APIView):
    """
    AI-powered Bill / Receipt Scanner (BFF endpoint).
    - mode="invoice": Matches scanned bill items/client to registered DB products & clients.
    - mode="business_expense" | "family_expense" | "friend_expense":
      Extracts amount, title, date, remarks and picks the best defined category
      (defaulting to Others/Other), without ever suggesting product registration.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AiBillScanThrottle]

    def post(self, request):
        if not request.user.is_active:
            return Response(
                {"error": "Your account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from apps.account.ai_bill_scanner import (
            VALID_SCAN_MODES,
            AiScannerConfigError,
            AiScannerProviderError,
            AiScannerValidationError,
            build_expense_scan_prompt,
            build_invoice_scan_prompt,
            build_purchase_scan_prompt,
            call_vision_ai,
            decode_and_validate_scan_image,
            postprocess_expense_scan,
            postprocess_invoice_scan,
            postprocess_purchase_scan,
            validate_image_magic_bytes,
        )

        mode = str(request.data.get("mode") or "invoice").strip().lower()
        if mode not in VALID_SCAN_MODES:
            return Response(
                {"error": "Invalid scan mode."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            raw_bytes, mime = decode_and_validate_scan_image(
                image_file=request.FILES.get("image"),
                image_data_url=request.data.get("image"),
            )
            validate_image_magic_bytes(raw_bytes)
        except AiScannerValidationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            if mode in ("invoice", "order"):
                from apps.organization.sales.models import Client, Product

                org = get_active_organization(request.user, request=request)
                if org:
                    products_qs = Product.objects.filter(organization=org, status=True).order_by("-created_at")
                    clients_qs = Client.objects.filter(organization=org).order_by("-created_at")
                else:
                    products_qs = Product.objects.filter(user=request.user, status=True).order_by("-created_at")
                    clients_qs = Client.objects.filter(user=request.user).order_by("-created_at")

                products = list(
                    products_qs.values("id", "name", "brand", "size", "rate", "is_vatable", "vat_rate")[:250]
                )
                clients = list(
                    clients_qs.values("id", "client_name", "pan_number", "vat_number", "contact_no", "address_line_1")[:200]
                )

                prompt = build_invoice_scan_prompt(products, clients)
                ai_raw = call_vision_ai(raw_bytes, mime, prompt)
                result = postprocess_invoice_scan(ai_raw, products, clients, mode_label=mode)
                return Response(result, status=status.HTTP_200_OK)

            if mode == "purchase":
                from apps.organization.purchase.models import Product as PurchaseProduct, Supplier

                org = get_active_organization(request.user, request=request)
                if org:
                    products_qs = PurchaseProduct.objects.filter(organization=org).order_by("-id")
                    suppliers_qs = Supplier.objects.filter(organization=org).order_by("-created_at")
                else:
                    products_qs = PurchaseProduct.objects.filter(user=request.user).order_by("-id")
                    suppliers_qs = Supplier.objects.filter(user=request.user).order_by("-created_at")

                products = list(
                    products_qs.values("id", "name", "brand", "size", "rate", "is_vatable", "vat_rate")[:250]
                )
                suppliers = list(
                    suppliers_qs.values("id", "supplier_name", "pan_number", "vat_number", "contact_no")[:200]
                )

                prompt = build_purchase_scan_prompt(products, suppliers)
                ai_raw = call_vision_ai(raw_bytes, mime, prompt)
                result = postprocess_purchase_scan(ai_raw, products, suppliers)
                return Response(result, status=status.HTTP_200_OK)

            # Expense modes: business_expense, family_expense, friend_expense
            from apps.organization.expense.models import Category

            categories = list(Category.objects.all().order_by("name").values("id", "name")[:150])
            prompt = build_expense_scan_prompt(mode, categories)
            ai_raw = call_vision_ai(raw_bytes, mime, prompt)
            result = postprocess_expense_scan(mode, ai_raw, categories)
            return Response(result, status=status.HTTP_200_OK)

        except AiScannerConfigError as exc:
            return Response(
                {"error": str(exc), "code": "AI_KEY_MISSING"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AiScannerProviderError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )


class AiAssistantView(APIView):
    """
    Admin-only AI Assistant endpoint for Dashboard & Mobile Nav AI Bot.
    - Optimized single-pass Vision call for bill/receipt classification + extraction (2x faster).
    - Short-TTL response cache for repeated text questions.
    - Defense-in-depth: strict admin check, magic-byte image validation, prompt-injection delimiters,
      route allow-list, audit logging, and generic client error responses.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AiBillScanThrottle]

    def post(self, request):
        if not request.user.is_active:
            return Response(
                {"error": "Your account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        import logging
        import re
        import time

        from apps.account.ai_bill_scanner import (
            AiScannerConfigError,
            AiScannerProviderError,
            AiScannerValidationError,
            build_assistant_chat_prompt,
            build_unified_assistant_scan_prompt,
            call_text_ai,
            call_vision_ai,
            decode_and_validate_scan_image,
            extract_query_keywords,
            make_ai_chat_cache_key,
            postprocess_expense_scan,
            postprocess_invoice_scan,
            postprocess_purchase_scan,
            sanitize_user_prompt_text,
            should_fetch_org_context,
            validate_image_magic_bytes,
        )
        from apps.core.cache import safe_cache_get, safe_cache_set

        ai_logger = logging.getLogger("apps.account.ai")
        started_at = time.monotonic()

        message = sanitize_user_prompt_text(request.data.get("message") or "", max_len=800)
        app_mode = str(request.data.get("app_mode") or "BUSINESS").strip().upper()
        if app_mode not in ("BUSINESS", "RESTAURANT", "FAMILY", "FRIEND", "TOURISM"):
            app_mode = "BUSINESS"
        has_image = bool(request.FILES.get("image") or request.data.get("image"))

        if not message and not has_image:
            return Response(
                {"error": "Please enter a message or attach a bill/receipt image."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # 1. Single-pass Vision classification + extraction (1 Gemini call instead of 2)
            if has_image:
                raw_bytes, mime = decode_and_validate_scan_image(
                    image_file=request.FILES.get("image"),
                    image_data_url=request.data.get("image"),
                )
                validate_image_magic_bytes(raw_bytes)

                org = get_active_organization(request.user, request=request)
                from apps.organization.expense.models import Category
                from apps.organization.purchase.models import Product as PurchaseProduct, Supplier
                from apps.organization.sales.models import Client, Product

                products = list(
                    (
                        Product.objects.filter(organization=org, status=True)
                        if org
                        else Product.objects.filter(user=request.user, status=True)
                    )
                    .order_by("-created_at")
                    .values("id", "name", "brand", "size", "rate", "is_vatable", "vat_rate")[:120]
                )
                clients = list(
                    (
                        Client.objects.filter(organization=org)
                        if org
                        else Client.objects.filter(user=request.user)
                    )
                    .order_by("-created_at")
                    .values("id", "client_name", "pan_number", "vat_number", "contact_no", "address_line_1")[:80]
                )
                suppliers = list(
                    (
                        Supplier.objects.filter(organization=org)
                        if org
                        else Supplier.objects.filter(user=request.user)
                    )
                    .order_by("-created_at")
                    .values("id", "supplier_name")[:80]
                )
                p_products = list(
                    (
                        PurchaseProduct.objects.filter(organization=org)
                        if org
                        else PurchaseProduct.objects.filter(user=request.user)
                    )
                    .order_by("-id")
                    .values("id", "name", "brand", "size", "rate")[:120]
                )
                categories = list(Category.objects.all().order_by("name").values("id", "name")[:60])

                prompt = build_unified_assistant_scan_prompt(
                    products=products,
                    clients=clients,
                    suppliers=suppliers,
                    categories=categories,
                    app_mode=app_mode,
                )
                ai_raw = call_vision_ai(raw_bytes, mime, prompt)
                detected_type = str(ai_raw.get("detected_type") or "").strip().lower()
                if app_mode == "FAMILY":
                    detected_type = "family_expense"
                elif app_mode == "FRIEND":
                    detected_type = "friend_expense"
                elif detected_type not in ("invoice", "business_expense", "purchase"):
                    detected_type = "business_expense"

                if detected_type == "invoice":
                    scan_result = postprocess_invoice_scan(
                        ai_raw, products, clients, mode_label="invoice"
                    )
                    default_question = (
                        "This looks like a Sales Invoice bill. Review and create this Invoice?"
                    )
                elif detected_type == "purchase":
                    scan_result = postprocess_purchase_scan(ai_raw, p_products, suppliers)
                    default_question = (
                        "This looks like a Supplier Purchase bill. Review and record this Purchase?"
                    )
                elif detected_type == "family_expense":
                    scan_result = postprocess_expense_scan("family_expense", ai_raw, categories)
                    default_question = (
                        "Family expense details are ready from your screenshot/receipt. Review & submit?"
                    )
                elif detected_type == "friend_expense":
                    scan_result = postprocess_expense_scan("friend_expense", ai_raw, categories)
                    default_question = (
                        "Friends expense details are ready from your screenshot/receipt. Review & submit?"
                    )
                else:
                    scan_result = postprocess_expense_scan("business_expense", ai_raw, categories)
                    default_question = (
                        "Expense details are ready from your screenshot/receipt. Review & submit?"
                    )

                summary = sanitize_user_prompt_text(ai_raw.get("summary") or "", max_len=240)
                question = sanitize_user_prompt_text(
                    ai_raw.get("question") or default_question, max_len=260
                )
                reply_text = f"{summary}\n{question}" if summary else question

                ai_logger.info(
                    "ai_assistant_scan user_id=%s org_id=%s type=%s ms=%d",
                    request.user.id,
                    getattr(org, "id", None),
                    detected_type,
                    int((time.monotonic() - started_at) * 1000),
                )
                return Response(
                    {
                        "reply": reply_text,
                        "detected_type": detected_type,
                        "scan_result": scan_result,
                        "suggested_actions": [],
                    },
                    status=status.HTTP_200_OK,
                )

            # 2. Organization-scoped Live RAG for Clients, Sales & Purchases + Cached General Q&A
            use_live_data = should_fetch_org_context(message)
            org_context = None
            cache_key = None

            if use_live_data:
                from django.db.models import Count, Q, Sum
                from apps.organization.purchase.models import PurchaseOrder, Supplier
                from apps.organization.sales.models import Client, Invoice

                org = get_active_organization(request.user, request=request)
                currency = (getattr(org, "currency", None) or "NPR") if org else "NPR"
                keywords = extract_query_keywords(message)
                lower_msg = message.lower()

                base_clients = (
                    Client.objects.filter(organization=org)
                    if org
                    else Client.objects.filter(user=request.user)
                )
                base_invoices = (
                    Invoice.objects.filter(organization=org)
                    if org
                    else Invoice.objects.filter(user=request.user)
                )
                base_suppliers = (
                    Supplier.objects.filter(organization=org)
                    if org
                    else Supplier.objects.filter(user=request.user)
                )
                base_purchases = (
                    PurchaseOrder.objects.filter(organization=org)
                    if org
                    else PurchaseOrder.objects.filter(user=request.user)
                )

                # Matched Clients (by entity keywords or latest if asking generally about clients)
                matched_clients_qs = base_clients.none()
                if keywords:
                    q_cli = Q()
                    for kw in keywords:
                        q_cli |= (
                            Q(client_name__icontains=kw)
                            | Q(contact_person__icontains=kw)
                            | Q(contact_no__icontains=kw)
                            | Q(alternate_phone__icontains=kw)
                        )
                    matched_clients_qs = base_clients.filter(q_cli).order_by("-created_at")[:8]
                elif any(w in lower_msg for w in ("client", "customer", "phone", "contact", "number")):
                    matched_clients_qs = base_clients.order_by("-created_at")[:8]

                matched_clients = []
                matched_client_ids = []
                for c in matched_clients_qs:
                    matched_client_ids.append(c.id)
                    c_stats = base_invoices.filter(client_id=c.id).aggregate(
                        inv_count=Count("id"),
                        total_sales=Sum("total_amount"),
                        total_due=Sum("due_amount"),
                    )
                    matched_clients.append(
                        {
                            "name": c.client_name,
                            "phone": c.contact_no or "",
                            "alternate_phone": c.alternate_phone or "",
                            "contact_person": c.contact_person or "",
                            "email": c.email_address or "",
                            "address": c.address_line_1 or "",
                            "pan": c.pan_number or "",
                            "invoice_count": int(c_stats["inv_count"] or 0),
                            "total_sales": round(float(c_stats["total_sales"] or 0), 2),
                            "total_due": round(float(c_stats["total_due"] or 0), 2),
                        }
                    )

                # Matched Suppliers
                matched_suppliers_qs = base_suppliers.none()
                if keywords:
                    q_sup = Q()
                    for kw in keywords:
                        q_sup |= Q(supplier_name__icontains=kw) | Q(contact_no__icontains=kw)
                    matched_suppliers_qs = base_suppliers.filter(q_sup).order_by("-created_at")[:6]
                elif any(w in lower_msg for w in ("supplier", "vendor")):
                    matched_suppliers_qs = base_suppliers.order_by("-created_at")[:6]

                matched_suppliers = []
                matched_supplier_ids = []
                for s in matched_suppliers_qs:
                    matched_supplier_ids.append(s.id)
                    s_stats = base_purchases.filter(supplier_id=s.id).aggregate(
                        po_count=Count("id"),
                        total_purchase=Sum("total_amount"),
                        total_due=Sum("due_amount"),
                    )
                    matched_suppliers.append(
                        {
                            "name": s.supplier_name,
                            "phone": s.contact_no or "",
                            "purchase_count": int(s_stats["po_count"] or 0),
                            "total_purchase": round(float(s_stats["total_purchase"] or 0), 2),
                            "total_due": round(float(s_stats["total_due"] or 0), 2),
                        }
                    )

                org_context = {"currency": currency}
                if matched_clients:
                    org_context["clients"] = matched_clients
                if matched_suppliers:
                    org_context["suppliers"] = matched_suppliers

                today = timezone.localdate()
                month_start = today.replace(day=1)

                # Sales summary & recent invoices
                want_sales = bool(matched_client_ids) or any(
                    w in lower_msg
                    for w in ("sale", "invoice", "bill", "due", "overdue", "revenue", "paid", "today", "month", "summary")
                )
                if want_sales:
                    sales_agg = base_invoices.aggregate(
                        count=Count("id"),
                        total=Sum("total_amount"),
                        due=Sum("due_amount"),
                    )
                    today_sales = base_invoices.filter(date__date=today).aggregate(total=Sum("total_amount"))["total"] or 0
                    month_sales = base_invoices.filter(date__date__gte=month_start).aggregate(total=Sum("total_amount"))["total"] or 0
                    recent_inv_qs = (
                        base_invoices.filter(client_id__in=matched_client_ids)
                        if matched_client_ids
                        else base_invoices
                    ).select_related("client").order_by("-date", "-id")[:6]
                    org_context["sales_summary"] = {
                        "total_invoices": int(sales_agg["count"] or 0),
                        "total_sales": round(float(sales_agg["total"] or 0), 2),
                        "total_due": round(float(sales_agg["due"] or 0), 2),
                        "today_sales": round(float(today_sales), 2),
                        "this_month_sales": round(float(month_sales), 2),
                    }
                    org_context["recent_invoices"] = [
                        {
                            "bill_no": inv.bill_number,
                            "date": inv.date.strftime("%Y-%m-%d") if inv.date else "",
                            "client": inv.client.client_name if inv.client else (inv.retailer_name or "Walk-in"),
                            "total": round(float(inv.total_amount or 0), 2),
                            "due": round(float(inv.due_amount or 0), 2),
                            "status": inv.invoice_status or "",
                        }
                        for inv in recent_inv_qs
                    ]

                # Purchase summary & recent purchases
                want_purchases = bool(matched_supplier_ids) or any(
                    w in lower_msg
                    for w in ("purchase", "supplier", "vendor", "bought", "today", "month", "summary")
                )
                if want_purchases:
                    po_agg = base_purchases.aggregate(
                        count=Count("id"),
                        total=Sum("total_amount"),
                        due=Sum("due_amount"),
                    )
                    today_po = base_purchases.filter(date__date=today).aggregate(total=Sum("total_amount"))["total"] or 0
                    month_po = base_purchases.filter(date__date__gte=month_start).aggregate(total=Sum("total_amount"))["total"] or 0
                    recent_po_qs = (
                        base_purchases.filter(supplier_id__in=matched_supplier_ids)
                        if matched_supplier_ids
                        else base_purchases
                    ).select_related("supplier").order_by("-date", "-id")[:6]
                    org_context["purchase_summary"] = {
                        "total_purchases_count": int(po_agg["count"] or 0),
                        "total_purchase_amount": round(float(po_agg["total"] or 0), 2),
                        "total_due": round(float(po_agg["due"] or 0), 2),
                        "today_purchase": round(float(today_po), 2),
                        "this_month_purchase": round(float(month_po), 2),
                    }
                    org_context["recent_purchases"] = [
                        {
                            "po_no": po.purchase_order_number,
                            "date": po.date.strftime("%Y-%m-%d") if po.date else "",
                            "supplier": po.supplier.supplier_name if po.supplier else (po.contact_person or "Supplier"),
                            "total": round(float(po.total_amount or 0), 2),
                            "due": round(float(po.due_amount or 0), 2),
                            "status": po.purchase_status or "",
                        }
                        for po in recent_po_qs
                    ]
            else:
                cache_key = make_ai_chat_cache_key(app_mode, message)
                cached = safe_cache_get(cache_key)
                if isinstance(cached, dict):
                    return Response(cached, status=status.HTTP_200_OK)

            ai_json = call_text_ai(
                build_assistant_chat_prompt(message, app_mode=app_mode, org_context=org_context)
            )
            reply = sanitize_user_prompt_text(
                ai_json.get("reply") or "I'm here to help you navigate Record Invoice!",
                max_len=600,
            )
            raw_actions = ai_json.get("suggested_actions") or []
            allowed_routes = {
                "/sales/create",
                "/sales/list",
                "/sales/products",
                "/sales/createProduct",
                "/sales/clients",
                "/sales/createClient",
                "/orders/create",
                "/purchase/create",
                "/purchase/list",
                "/expense/create",
                "/expense/list",
                "/quotation/create/",
                "/finance/cash-flow",
                "/settings",
            }
            safe_actions = []
            if isinstance(raw_actions, list):
                for act in raw_actions[:4]:
                    if isinstance(act, dict) and act.get("route") in allowed_routes:
                        safe_actions.append(
                            {
                                "label": sanitize_user_prompt_text(act.get("label") or "Open", 40),
                                "route": str(act["route"]),
                                "icon": re.sub(
                                    r"[^a-z0-9_]", "", str(act.get("icon") or "arrow_forward")
                                )[:30]
                                or "arrow_forward",
                            }
                        )

            quick_expense = ai_json.get("quick_expense")
            if isinstance(quick_expense, dict) and quick_expense.get("amount"):
                try:
                    amt = float(quick_expense.get("amount"))
                    quick_expense = (
                        {
                            "title": sanitize_user_prompt_text(quick_expense.get("title") or "Expense", 120),
                            "amount": round(amt, 2),
                            "category_name": sanitize_user_prompt_text(
                                quick_expense.get("category_name") or "Others", 60
                            ),
                            "remarks": sanitize_user_prompt_text(quick_expense.get("remarks") or "", 240),
                        }
                        if amt > 0
                        else None
                    )
                except (TypeError, ValueError):
                    quick_expense = None
            else:
                quick_expense = None

            response_payload = {
                "reply": reply,
                "detected_type": "business_expense" if quick_expense else None,
                "quick_expense": quick_expense,
                "suggested_actions": safe_actions,
            }
            # Cache only non-org-data pure Q&A responses for 5 minutes (never cache live tenant data)
            if quick_expense is None and cache_key:
                safe_cache_set(cache_key, response_payload, timeout=300)

            ai_logger.info(
                "ai_assistant_chat user_id=%s mode=%s ms=%d",
                request.user.id,
                app_mode,
                int((time.monotonic() - started_at) * 1000),
            )
            return Response(response_payload, status=status.HTTP_200_OK)

        except AiScannerValidationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except AiScannerConfigError as exc:
            return Response(
                {"error": str(exc), "code": "AI_KEY_MISSING"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AiScannerProviderError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            ai_logger.exception("Unhandled AI Assistant error for user_id=%s", request.user.id)
            return Response(
                {"error": "Unable to process AI request right now. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CreateOrganizationView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        org = get_active_organization(request.user, request=request)
        if not org:
            org = Organization.objects.filter(user=request.user).first()
        if not org:
            return Response({"error": "No active organization found"}, status=status.HTTP_404_NOT_FOUND)

        if request.data.get("name"):
            org.name = request.data.get("name")
        if request.data.get("organization_name"):
            org.organization_name = request.data.get("organization_name")
        if request.data.get("business_category") is not None:
            org.business_category = request.data.get("business_category")
        if request.data.get("system_type") is not None:
            from apps.account.models import normalize_system_type
            org.system_type = normalize_system_type(request.data.get("system_type"))
        org.save()
        _invalidate_user_caches(request.user.id)

        return Response(
            {
                "id": org.id,
                "name": org.name,
                "organization_name": org.organization_name,
                "account_type": "BUSINESS",
                "business_category": org.business_category,
                "system_type": org.system_type,
                "email": org.email,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        name = request.data.get("name") or request.data.get("organization_name")
        if not name:
            return Response({"error": "Organization name is required"}, status=status.HTTP_400_BAD_REQUEST)

        org_name = request.data.get("organization_name", name)
        business_category = request.data.get("business_category", "Services")
        from apps.account.models import normalize_system_type
        system_type = normalize_system_type(request.data.get("system_type"))

        org = Organization.objects.create(
            user=request.user,
            created_by=request.user,
            name=name,
            organization_name=org_name,
            business_category=business_category,
            system_type=system_type,
            email=request.user.email,
        )

        member = OrganizationMember.objects.create(
            organization=org,
            user=request.user,
            role="OWNER",
        )

        request.user.active_organization = org
        request.user.save(update_fields=["active_organization"])
        _invalidate_user_caches(request.user.id)

        data = {
            "id": org.id,
            "name": org.name,
            "organization_name": org.organization_name,
            "account_type": "BUSINESS",
            "business_category": org.business_category,
            "system_type": org.system_type,
            "created_by": request.user.id,
            "created_at": org.created_at.isoformat() if org.created_at else timezone.now().isoformat(),
            "updated_at": org.updated_at.isoformat() if org.updated_at else timezone.now().isoformat(),
            "role": member.role,
            "is_owner": True,
            "member_count": 1,
            "email": org.email,
            "require_otp_for_switch": bool(getattr(org, "require_otp_for_switch", False)),
            "is_verified": org.is_varified,
            "is_varified": org.is_varified,
        }
        return Response(data, status=status.HTTP_201_CREATED)


class SwitchOrganizationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        org_id = request.data.get("organization_id") or request.data.get("org_id")

        target_org = None
        member = None

        if org_id:
            try:
                org_id = int(org_id)
            except (ValueError, TypeError):
                return Response({"error": "Invalid organization_id"}, status=status.HTTP_400_BAD_REQUEST)

            member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
            if not member:
                org = Organization.objects.filter(id=org_id, user=request.user).first()
                if org:
                    member, _ = OrganizationMember.objects.get_or_create(
                        organization=org, user=request.user, defaults={"role": "OWNER"}
                    )
                else:
                    return Response({"error": "Not a member of this organization"}, status=status.HTTP_403_FORBIDDEN)
            target_org = member.organization
        else:
            # Fallback to user's first available organization
            member = OrganizationMember.objects.filter(user=request.user, organization__archive=False).select_related("organization").first()
            if member:
                target_org = member.organization
            else:
                org = Organization.objects.filter(user=request.user, archive=False).first()
                if org:
                    member, _ = OrganizationMember.objects.get_or_create(
                        organization=org, user=request.user, defaults={"role": "OWNER"}
                    )
                    target_org = org
                else:
                    return Response({"error": "organization_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        if getattr(target_org, 'require_otp_for_switch', False):
            from apps.account.models import get_organization_associated_emails
            target_emails = get_organization_associated_emails(target_org)
    
            if not target_emails and request.user.email and "@" in str(request.user.email):
                target_emails = [str(request.user.email).strip()]
    
            if not target_emails:
                return Response(
                    {"error": "No valid email address found for OTP verification."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
    
            emails_str = ", ".join(target_emails)
            otp = request.data.get("otp")
            if not otp:
                from apps.account.email import send_otp
                success, error = send_otp(target_emails, request.user)
                if error:
                    return Response(
                        {"error": f"Failed to send verification code to {emails_str}", "detail": str(error)},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )
                return Response(
                    {
                        "message": f"Verification code sent to {emails_str}",
                        "error": f"Verification code sent to {emails_str}",
                        "otp_required": True,
                        "email": emails_str,
                        "emails": target_emails,
                        "otp_sent": bool(success),
                    },
                    status=status.HTTP_200_OK,
                )
            else:
                from apps.account.models import OTP
                from django.utils import timezone
                from datetime import timedelta
                user_otp = OTP.objects.filter(user=request.user).order_by("created_at").last()
                if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(minutes=5):
                    return Response(
                        {"error": "OTP expired. Please request a new code.", "otp_required": True, "email": emails_str, "emails": target_emails},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if str(user_otp.otp) != str(otp):
                    return Response(
                        {"error": "Invalid OTP code", "otp_required": True, "email": emails_str, "emails": target_emails},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                user_otp.delete()

        from django.db import transaction
        with transaction.atomic():
            if target_org.user_id == request.user.id:
                Organization.objects.filter(user=request.user).update(is_default=False)
                target_org.is_default = True
                target_org.save(update_fields=["is_default"])
            request.user.active_organization = target_org
            request.user.save(update_fields=["active_organization"])
            _invalidate_user_caches(request.user.id)

            fcm_token = request.data.get("fcm_token") or request.data.get("fcmToken") or request.data.get("token") or request.data.get("device_token")
            if fcm_token:
                try:
                    from apps.account.models import FCMDeviceToken
                    FCMDeviceToken.objects.update_or_create(
                        token=fcm_token,
                        defaults={"user": request.user}
                    )
                except Exception as e:
                    print("Failed to save FCM token during org switch:", e)

        members_qs = OrganizationMember.objects.filter(organization=target_org).select_related("user")
        members_data = []
        for m in members_qs:
            members_data.append({
                "id": m.id,
                "user_id": m.user_id,
                "username": m.user.username,
                "name": m.user.name or m.user.username,
                "email": m.user.email,
                "role": m.role,
                "joined_at": m.created_at,
                "is_current_user": m.user_id == request.user.id,
            })

        return Response({
            "message": "Switched organization successfully",
            "organization": {
                "id": target_org.id,
                "name": target_org.name,
                "email": target_org.email,
                "account_type": "BUSINESS",
                "is_default": target_org.is_default,
            },
            "organization_id": target_org.id,
            "organization_name": target_org.name,
            "account_type": "BUSINESS",
            "role": member.role,
            "members": members_data,
        }, status=status.HTTP_200_OK)


class OrganizationMembersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, org_id=None):
        if not org_id:
            if request.user.active_organization_id:
                org_id = request.user.active_organization_id
            else:
                default_org = Organization.objects.filter(user=request.user, archive=False, is_default=True).first()
                if default_org:
                    org_id = default_org.id

        if not org_id:
            return Response([], status=status.HTTP_200_OK)

        user_member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        from django.db.models import Q
        is_owner_or_creator = Organization.objects.filter(id=org_id, archive=False).filter(
            Q(user=request.user) | Q(created_by=request.user)
        ).exists()

        if not user_member and not is_owner_or_creator:
            return Response({"error": "Permission denied"}, status=status.HTTP_403_FORBIDDEN)

        members = OrganizationMember.objects.filter(organization_id=org_id).select_related("user")
        data = [
            {
                "id": m.id,
                "user_id": m.user.id,
                "username": m.user.username,
                "name": m.user.name or m.user.username,
                "email": m.user.email or m.user.username,
                "role": m.role,
                "joined_at": m.created_at.isoformat(),
                "updated_at": m.updated_at.isoformat(),
                "is_current_user": m.user_id == request.user.id,
            }
            for m in members
        ]
        return Response(data, status=status.HTTP_200_OK)


class OrganizationMemberDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, org_id, member_id):
        requester_member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()
        
        if not is_org_owner and (not requester_member or requester_member.role not in ["OWNER", "ADMIN"]):
            return Response({"error": "OWNER or ADMIN role required to manage member roles"}, status=status.HTTP_403_FORBIDDEN)

        target_member = OrganizationMember.objects.filter(id=member_id, organization_id=org_id).first()
        if not target_member:
            return Response({"error": "Member not found"}, status=status.HTTP_404_NOT_FOUND)

        new_role = request.data.get("role")
        if not new_role or new_role not in ["OWNER", "ADMIN", "WAITER", "EDITOR", "VIEWER"]:
            return Response(
                {"error": "Role must be OWNER, ADMIN, WAITER, EDITOR, or VIEWER"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Non-owners (admins) cannot demote or promote to OWNER, and cannot modify other owners
        requester_is_owner = is_org_owner or (requester_member and requester_member.role == "OWNER")
        if not requester_is_owner:
            if target_member.role == "OWNER" or new_role == "OWNER":
                return Response({"error": "Only organization OWNER can manage OWNER roles"}, status=status.HTTP_403_FORBIDDEN)

        # If demoting an OWNER, ensure at least one OWNER remains
        if target_member.role == "OWNER" and new_role != "OWNER":
            owner_count = OrganizationMember.objects.filter(organization_id=org_id, role="OWNER").count()
            if owner_count <= 1:
                return Response({"error": "Cannot demote the only owner of the organization"}, status=status.HTTP_400_BAD_REQUEST)

        target_member.role = new_role
        target_member.save(update_fields=["role"])

        return Response({
            "message": f"Member role updated to {new_role}",
            "id": target_member.id,
            "user_id": target_member.user_id,
            "username": target_member.user.username,
            "role": target_member.role,
        }, status=status.HTTP_200_OK)

    def put(self, request, org_id, member_id):
        return self.patch(request, org_id, member_id)

    def delete(self, request, org_id, member_id):
        requester_member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()
        
        target_member = OrganizationMember.objects.filter(id=member_id, organization_id=org_id).first()
        if not target_member:
            return Response({"error": "Member not found"}, status=status.HTTP_404_NOT_FOUND)

        # Allow member self-removal OR removal by OWNER/ADMIN
        is_self_removal = (target_member.user_id == request.user.id)
        requester_is_admin_or_owner = is_org_owner or (requester_member and requester_member.role in ["OWNER", "ADMIN"])

        if not is_self_removal and not requester_is_admin_or_owner:
            return Response({"error": "OWNER or ADMIN role required to remove members"}, status=status.HTTP_403_FORBIDDEN)

        requester_is_owner = is_org_owner or (requester_member and requester_member.role == "OWNER")
        if not is_self_removal and not requester_is_owner and target_member.role == "OWNER":
            return Response({"error": "Only organization OWNER can remove an OWNER"}, status=status.HTTP_403_FORBIDDEN)

        if target_member.role == "OWNER":
            owner_count = OrganizationMember.objects.filter(organization_id=org_id, role="OWNER").count()
            if owner_count <= 1:
                return Response({"error": "Cannot remove the only owner of the organization"}, status=status.HTTP_400_BAD_REQUEST)

        target_user = target_member.user
        target_member.delete()

        # If active org was this one, clear it
        if target_user.active_organization_id == org_id:
            target_user.active_organization = None
            target_user.save(update_fields=["active_organization"])

        return Response({"message": "Member removed successfully"}, status=status.HTTP_200_OK)


class CreateInviteView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [InviteRateThrottle]

    def post(self, request, org_id):
        requester_member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()

        if not is_org_owner and (not requester_member or requester_member.role not in ["OWNER", "ADMIN"]):
            return Response({"error": "OWNER or ADMIN role required to send invites"}, status=status.HTTP_403_FORBIDDEN)

        email = request.data.get("email", "").strip().lower()
        role = request.data.get("role", "EDITOR").upper()

        if not email or "@" not in email:
            return Response({"error": "A valid email address is required"}, status=status.HTTP_400_BAD_REQUEST)

        if role not in ["ADMIN", "WAITER", "EDITOR", "VIEWER"]:
            return Response(
                {"error": "Role must be ADMIN, WAITER, EDITOR, or VIEWER"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        org = Organization.objects.filter(id=org_id, archive=False).first()
        if not org:
            return Response({"error": "Organization not found"}, status=status.HTTP_404_NOT_FOUND)

        # Check if a user with this email is already a member
        existing_member = OrganizationMember.objects.filter(
            organization=org,
            user__email__iexact=email,
        ).first()
        if existing_member:
            return Response(
                {"error": f"User with email {email} is already a member of this organization ({existing_member.role})"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        token = uuid.uuid4().hex
        expires_at = timezone.now() + timedelta(days=7)

        # Re-use or update existing pending invite
        invite = OrganizationInvite.objects.filter(organization=org, email__iexact=email, accepted_at__isnull=True).first()
        if invite:
            invite.role = role
            invite.token = token
            invite.invited_by = request.user
            invite.expires_at = expires_at
            invite.save()
        else:
            invite = OrganizationInvite.objects.create(
                organization=org,
                email=email,
                role=role,
                token=token,
                invited_by=request.user,
                expires_at=expires_at,
            )

        # Send invitation email
        email_sent, email_err = send_organization_invitation_email(invite)

        data = {
            "id": invite.id,
            "email": invite.email,
            "organization": org.id,
            "organization_name": org.name,
            "role": invite.role,
            "token": invite.token,
            "invited_by": request.user.id,
            "invited_by_name": request.user.name or request.user.username,
            "expires_at": invite.expires_at.isoformat(),
            "created_at": invite.created_at.isoformat(),
            "accepted_at": None,
            "is_expired": invite.is_expired(),
            "is_pending": invite.is_pending(),
            "email_sent": bool(email_sent),
            "email_error": email_err,
        }
        return Response(data, status=status.HTTP_201_CREATED)


class ResendInviteView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [InviteRateThrottle]

    def post(self, request, org_id, invite_id):
        requester_member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()

        if not is_org_owner and (not requester_member or requester_member.role not in ["OWNER", "ADMIN"]):
            return Response({"error": "OWNER or ADMIN role required to resend invites"}, status=status.HTTP_403_FORBIDDEN)

        invite = OrganizationInvite.objects.filter(id=invite_id, organization_id=org_id, accepted_at__isnull=True).first()
        if not invite:
            return Response({"error": "Pending invite not found"}, status=status.HTTP_404_NOT_FOUND)

        invite.expires_at = timezone.now() + timedelta(days=7)
        invite.save(update_fields=["expires_at"])

        email_sent, email_err = send_organization_invitation_email(invite)
        if not email_sent:
            return Response(
                {"error": f"Failed to send invitation email: {email_err}", "detail": str(email_err)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response({"message": f"Invitation email resent successfully to {invite.email}"}, status=status.HTTP_200_OK)


class OrganizationInvitesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, org_id):
        member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()
        if not member and not is_org_owner:
            return Response({"error": "Permission denied"}, status=status.HTTP_403_FORBIDDEN)

        invites = OrganizationInvite.objects.filter(organization_id=org_id, accepted_at__isnull=True).select_related("invited_by", "organization")
        data = [
            {
                "id": inv.id,
                "email": inv.email,
                "organization": inv.organization_id,
                "organization_name": inv.organization.name,
                "role": inv.role,
                "token": inv.token,
                "invited_by": inv.invited_by_id,
                "invited_by_name": inv.invited_by.name or inv.invited_by.username,
                "expires_at": inv.expires_at.isoformat(),
                "created_at": inv.created_at.isoformat(),
                "accepted_at": None,
                "is_expired": inv.is_expired(),
                "is_pending": inv.is_pending(),
            }
            for inv in invites if not inv.is_expired()
        ]
        return Response(data, status=status.HTTP_200_OK)


class RevokeInviteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, org_id, invite_id):
        member = OrganizationMember.objects.filter(organization_id=org_id, user=request.user).first()
        is_org_owner = Organization.objects.filter(id=org_id, user=request.user).exists()
        if not is_org_owner and (not member or member.role not in ["OWNER", "ADMIN"]):
            return Response({"error": "OWNER or ADMIN role required to revoke invites"}, status=status.HTTP_403_FORBIDDEN)

        invite = OrganizationInvite.objects.filter(id=invite_id, organization_id=org_id).first()
        if not invite:
            return Response({"error": "Invite not found"}, status=status.HTTP_404_NOT_FOUND)

        invite.delete()
        return Response({"message": "Invite revoked successfully"}, status=status.HTTP_200_OK)


class MyInvitesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_email = request.user.email or request.user.username
        invites = OrganizationInvite.objects.filter(
            email__iexact=user_email, accepted_at__isnull=True
        ).select_related("organization", "invited_by")

        data = [
            {
                "id": inv.id,
                "email": inv.email,
                "organization": inv.organization_id,
                "organization_name": inv.organization.name,
                "role": inv.role,
                "token": inv.token,
                "invited_by": inv.invited_by_id,
                "invited_by_name": inv.invited_by.name or inv.invited_by.username,
                "expires_at": inv.expires_at.isoformat(),
                "created_at": inv.created_at.isoformat(),
                "accepted_at": None,
                "is_expired": inv.is_expired(),
                "is_pending": inv.is_pending(),
            }
            for inv in invites if not inv.is_expired()
        ]
        return Response(data, status=status.HTTP_200_OK)


class AcceptInviteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("token")
        if not token:
            return Response({"error": "Token is required"}, status=status.HTTP_400_BAD_REQUEST)

        invite = OrganizationInvite.objects.filter(token=token).select_related("organization").first()
        if not invite:
            return Response({"error": "Invalid invitation token"}, status=status.HTTP_404_NOT_FOUND)

        if invite.is_expired():
            return Response({"error": "Invitation token has expired"}, status=status.HTTP_400_BAD_REQUEST)

        if invite.accepted_at:
            return Response({"error": "Invitation already accepted"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            member, created = OrganizationMember.objects.get_or_create(
                organization=invite.organization,
                user=request.user,
                defaults={"role": invite.role},
            )
            if not created and member.role != "OWNER":
                member.role = invite.role
                member.save(update_fields=["role"])

            invite.accepted_at = timezone.now()
            invite.save(update_fields=["accepted_at"])

            request.user.active_organization = invite.organization
            request.user.save(update_fields=["active_organization"])
            _invalidate_user_caches(request.user.id)

        members_qs = OrganizationMember.objects.filter(organization=invite.organization).select_related("user")
        members_data = []
        for m in members_qs:
            members_data.append({
                "id": m.id,
                "user_id": m.user_id,
                "username": m.user.username,
                "name": m.user.name or m.user.username,
                "email": m.user.email,
                "role": m.role,
                "joined_at": m.created_at,
                "is_current_user": m.user_id == request.user.id,
            })

        return Response({
            "message": "Invite accepted successfully",
            "organization": {
                "id": invite.organization.id,
                "name": invite.organization.name,
                "email": invite.organization.email,
                "is_default": invite.organization.is_default,
            },
            "organization_id": invite.organization_id,
            "organization_name": invite.organization.name,
            "role": member.role,
            "members": members_data,
        }, status=status.HTTP_200_OK)



# ---------------------------------------------------------------------------
# Google OAuth Views
# ---------------------------------------------------------------------------

class GoogleAuthUrlView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        client_id = os.environ.get("GOOGLE_CLIENT_ID", "demo-google-client-id")
        raw_redirect = (
            request.query_params.get("redirect_uri")
            or os.environ.get("GOOGLE_REDIRECT_URI")
            or "http://localhost:9000/auth/google/callback"
        )
        # Strip hash fragment if present (supporting clean History Routing)
        redirect_uri = raw_redirect.split("#")[0]
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "email profile",
            "prompt": "select_account",
            "access_type": "offline",
        }
        url = f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"
        return Response(
            {"url": url, "redirect_uri_used": redirect_uri},
            status=status.HTTP_200_OK,
        )


def _process_post_oauth_tasks(user_id, email, needs_verification_update=False):
    """
    Background worker thread to handle non-blocking DB operations after OAuth login,
    such as persisting user.is_varified status and auto-claiming pending organization invites.
    """
    try:
        from apps.account.models import User, Organization, OrganizationInvite, OrganizationMember
        from django.utils import timezone

        User.objects.filter(id=user_id, is_varified=False).update(is_varified=True)
        Organization.objects.filter(user_id=user_id, archive=False, is_varified=False).update(is_varified=True)

        # Auto-claim any pending organization invites for this email
        pending_invites = OrganizationInvite.objects.filter(email__iexact=email, accepted_at__isnull=True)
        for inv in pending_invites:
            if not inv.is_expired():
                user = User.objects.filter(id=user_id).first()
                if user:
                    OrganizationMember.objects.get_or_create(
                        organization=inv.organization,
                        user=user,
                        defaults={"role": inv.role},
                    )
                    inv.accepted_at = timezone.now()
                    inv.save(update_fields=["accepted_at"])
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Error in post-OAuth background task: {e}")


class GoogleCallbackView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        code = request.data.get("code")
        id_token = request.data.get("id_token")
        email = request.data.get("email")
        name = request.data.get("name")
        first_name = request.data.get("first_name") or request.data.get("given_name")
        last_name = request.data.get("last_name") or request.data.get("family_name")
        profile_picture = request.data.get("picture") or request.data.get("profile_picture")

        if not email and not code and not id_token:
            return Response(
                {"error": "Code, ID token, or email is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Exchange authorization code for Google profile data if code provided
        if code and not email:
            try:
                client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
                client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "")
                raw_redirect = (
                    request.data.get("redirect_uri")
                    or request.query_params.get("redirect_uri")
                    or os.environ.get("GOOGLE_REDIRECT_URI")
                    or "http://localhost:9000/auth/google/callback"
                )
                redirect_uri = raw_redirect.split("#")[0]

                token_data = urllib.parse.urlencode({
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                }).encode("utf-8")

                req = urllib.request.Request(
                    "https://oauth2.googleapis.com/token",
                    data=token_data,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                with urllib.request.urlopen(req) as resp:
                    resp_json = json.loads(resp.read().decode("utf-8"))
                    id_token = resp_json.get("id_token")
            except Exception as e:
                pass

        # Extract email and profile info from ID token if available
        if id_token and not email:
            try:
                info_url = f"https://oauth2.googleapis.com/tokeninfo?id_token={id_token}"
                with urllib.request.urlopen(info_url) as resp:
                    user_info = json.loads(resp.read().decode("utf-8"))
                    email = user_info.get("email")
                    name = user_info.get("name") or name or user_info.get("email", "").split("@")[0]
                    if not first_name:
                        first_name = user_info.get("given_name")
                    if not last_name:
                        last_name = user_info.get("family_name")
                    if not profile_picture:
                        profile_picture = user_info.get("picture")
            except Exception as e:
                pass

        if not email:
            return Response(
                {"error": "Unable to verify email from Google authentication"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Derive first_name and last_name from name if not provided separately
        if not first_name and name:
            name_parts = name.strip().split(None, 1)
            first_name = name_parts[0]
            if not last_name and len(name_parts) > 1:
                last_name = name_parts[1]

        if not name:
            if first_name or last_name:
                name = f"{first_name or ''} {last_name or ''}".strip()
            else:
                name = email.split("@")[0]

        # Check if user already exists by registered email or username
        user = User.objects.filter(email__iexact=email).first()
        if not user:
            user = User.objects.filter(username__iexact=email).first()

        existing_account = user is not None
        needs_verification_update = False

        if not user:
            username = email
            # Google OAuth registration automatically verifies email in users table
            user = User.objects.create_user(
                username=username,
                email=email,
                name=name,
                first_name=first_name,
                last_name=last_name,
                is_varified=True,
                profile_picture=profile_picture or "",
            )
            if not user.is_varified:
                user.is_varified = True
                user.save(update_fields=["is_varified"])

            # Create initial default organization for newly registered user (verified by default for Google OAuth)
            org = Organization.objects.create(
                user=user,
                created_by=user,
                name=f"{name}'s Organization",
                organization_name=f"{name}'s Organization",
                email=email,
                is_initial_default=True,
                is_default=True,
                is_varified=True,
            )
            OrganizationMember.objects.create(organization=org, user=user, role="OWNER")
            user.active_organization = org
            user.save(update_fields=["active_organization"])
        else:
            # Google OAuth login automatically verifies existing account email and updates profile
            user_updated = False
            if not user.is_varified:
                user.is_varified = True
                user_updated = True
            if (not user.email or user.email != email) and email:
                user.email = email
                user_updated = True
            if first_name and user.first_name != first_name:
                user.first_name = first_name
                user_updated = True
            if last_name and user.last_name != last_name:
                user.last_name = last_name
                user_updated = True
            if name and (not user.name or user.name != name):
                user.name = name
                user_updated = True
            if profile_picture and user.profile_picture != profile_picture:
                user.profile_picture = profile_picture
                user_updated = True
            if user_updated:
                user.save()

        # Dispatch background thread for pending invites so OAuth login API returns fast
        import threading
        threading.Thread(
            target=_process_post_oauth_tasks,
            args=(user.id, email, False),
            daemon=True,
        ).start()

        active_org = get_active_organization(user)

        refresh = RefreshToken.for_user(user)
        access_token = str(refresh.access_token)
        refresh_token = str(refresh)

        org_email = active_org.email if (active_org and active_org.email) else user.email
        org_verified = bool(active_org.is_varified) if active_org else False

        return Response({
            "token": {
                "access": access_token,
                "refresh": refresh_token,
            },
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "name": user.name or user.username,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_varified": True,
                "is_verified": True,
                "profile_picture": user.profile_picture or "",
            },
            "organization": {
                "id": active_org.id if active_org else None,
                "name": active_org.name if active_org else None,
                "email": org_email,
                "is_varified": org_verified,
                "is_verified": org_verified,
            },
            "message": "Google login successful",
            "existing_account": existing_account,
            "organization_id": active_org.id if active_org else None,
            "organization_name": active_org.name if active_org else None,
            "prompt_pin_creation": False,
        }, status=status.HTTP_200_OK)


class GoogleLoginView(GoogleCallbackView):
    pass


class SetCredentialsWithOtpView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [VerifyOtpRateThrottle]

    def post(self, request):
        user = request.user
        request_otp = request.data.get("request_otp")
        otp = request.data.get("otp")
        new_username = request.data.get("username")
        new_password = request.data.get("password") or request.data.get("new_password")
        confirm_password = request.data.get("confirm_password") or request.data.get("password2")

        # Step 1: Request OTP send
        if request_otp or not otp:
            from apps.account.models import get_active_organization, get_organization_admin_emails
            active_org = get_active_organization(user, request=request)
            target_email = user.email
            if (not target_email or "@" not in str(target_email)) and active_org and active_org.email:
                target_email = active_org.email

            target_emails = (
                get_organization_admin_emails(active_org, fallback_email=target_email)
                if active_org
                else ([str(target_email).strip()] if target_email and "@" in str(target_email) else [])
            )

            if not target_emails:
                return Response(
                    {"error": "No verified email associated with your account to receive OTP."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            from apps.account.email import send_otp
            success, error = send_otp(target_emails, user)
            emails_str = ", ".join(target_emails)
            if error:
                return Response(
                    {"error": f"Failed to send OTP to {emails_str}: {error}"},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(
                {
                    "message": f"Verification code sent to {emails_str}",
                    "email": emails_str,
                    "emails": target_emails,
                    "otp_sent": True,
                    "otp_required": True,
                },
                status=status.HTTP_200_OK,
            )

        # Step 2: Verify OTP and apply credential updates
        from apps.account.models import OTP
        from django.utils import timezone
        from datetime import timedelta

        user_otp = OTP.objects.filter(user=user).order_by("created_at").last()
        if not user_otp or (timezone.now() - user_otp.created_at) > timedelta(minutes=5):
            return Response(
                {"error": "OTP expired. Please request a new code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if str(user_otp.otp).strip() != str(otp).strip():
            return Response(
                {"error": "Invalid verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        updated_fields = []
        # Update username if provided
        if new_username and str(new_username).strip():
            clean_username = str(new_username).strip().lower()
            if clean_username != user.username.lower():
                if User.objects.filter(username__iexact=clean_username).exclude(id=user.id).exists():
                    return Response(
                        {"error": "A user with this username already exists."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                user.username = clean_username
                updated_fields.append("username")

        # Update password if provided
        if new_password:
            if confirm_password and new_password != confirm_password:
                return Response(
                    {"error": "Password and Confirm Password do not match."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if len(new_password) < 8:
                return Response(
                    {"error": "Password must be at least 8 characters long."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.set_password(new_password)
            updated_fields.append("password")

        if not updated_fields:
            return Response(
                {"error": "Please provide a new username or password to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.save()

        return Response(
            {
                "message": "Account credentials updated successfully.",
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "name": user.name,
                    "email": user.email,
                },
            },
            status=status.HTTP_200_OK,
        )


class UserDashboardView(APIView):
    """Get user dashboard summary with family, friends, and organization status."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        org_header = request.headers.get("X-Organization-Id") or request.headers.get("X-Orginazation-Id") or "default"
        cache_key = make_versioned_key("user_dashboard", user.id, suffix=f"org:{org_header}")
        cached = safe_cache_get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)

        from apps.family.views import get_user_families
        from apps.friends.views import get_user_groups
        from apps.account.models import get_active_organization, OrganizationMember, Organization

        user_families = get_user_families(user)
        user_friend_groups = get_user_groups(user)
        active_org = get_active_organization(user, request=request)

        # Get all organizations user belongs to
        user_organizations = Organization.objects.filter(
            user=user, archive=False
        ) | Organization.objects.filter(members__user=user, archive=False)
        user_organizations = user_organizations.distinct()

        family_data = []
        for f in user_families:
            from apps.family.models import FamilyMember
            members = FamilyMember.objects.filter(family=f)
            family_data.append({
                "id": f.id,
                "name": f.name,
                "description": f.description,
                "member_count": members.count(),
                "created_at": f.created_at,
            })

        friends_data = []
        for g in user_friend_groups:
            from apps.friends.models import FriendMember
            members = FriendMember.objects.filter(group=g, is_active=True)
            friends_data.append({
                "id": g.id,
                "name": g.name,
                "description": g.description,
                "member_count": members.count(),
                "created_by": g.user_id,
                "created_at": g.created_at,
            })

        org_data = []
        for org in user_organizations:
            members = OrganizationMember.objects.filter(organization=org)
            org_data.append({
                "id": org.id,
                "name": org.name,
                "email": org.email,
                "is_varified": org.is_varified,
                "country": getattr(org, "country", "Nepal"),
                "business_category": org.business_category or "",
                "system_type": getattr(org, "system_type", None) or "PRODUCTION_SALES",
                "member_count": members.count(),
                "is_active": org.id == active_org.id if active_org else False,
                "role": "OWNER" if org.user_id == user.id else (
                    OrganizationMember.objects.filter(organization=org, user=user).first().role
                    if OrganizationMember.objects.filter(organization=org, user=user).exists()
                    else "MEMBER"
                ),
            })

        data = {
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "name": user.name,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_varified": user.is_varified,
            },
            "family": {
                "has_family": user_families.exists(),
                "family_count": user_families.count(),
                "families": family_data,
            },
            "friends": {
                "has_friends": user_friend_groups.exists(),
                "friends_count": user_friend_groups.count(),
                "groups": friends_data,
            },
            "organization": {
                "has_organization": user_organizations.exists(),
                "organization_count": user_organizations.count(),
                "active_organization": {
                    "id": active_org.id if active_org else None,
                    "name": active_org.name if active_org else None,
                    "email": active_org.email if active_org else None,
                    "is_varified": active_org.is_varified if active_org else None,
                    "business_category": active_org.business_category if active_org else None,
                    "system_type": getattr(active_org, "system_type", None) or "PRODUCTION_SALES" if active_org else "PRODUCTION_SALES",
                } if active_org else None,
                "organizations": org_data,
            },
        }
        safe_cache_set(cache_key, data, timeout=60)
        return Response(data, status=status.HTTP_200_OK)


class FCMDeviceTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("token") or request.data.get("fcmToken") or request.data.get("fcm_token") or request.data.get("device_token")
        if not token:
            return Response({"error": "Token is required. Please provide it as 'token', 'fcmToken', 'fcm_token', or 'device_token'."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.account.models import FCMDeviceToken
        try:
            fcm_token, created = FCMDeviceToken.objects.update_or_create(
                token=token,
                defaults={"user": request.user}
            )
            return Response({"message": "FCM token registered successfully."}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class CompanyContactsView(APIView):
    """
    GET /api/account/contacts/
    Unified, organization-scoped phonebook of all registered contacts in the active
    company: Clients, Suppliers, Employees, Hired Services, Drivers, and Finance Parties.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        import re

        active_org = get_active_organization(request.user, request=request)
        contacts = []
        seen_keys = set()

        def _add_contact(
            cid,
            name,
            phone,
            role_label,
            category,
            alternate_phone="",
            detail="",
            email="",
        ):
            clean_phone = str(phone or "").strip()
            clean_alt = str(alternate_phone or "").strip()
            if not clean_phone and not clean_alt:
                return
            primary_phone = clean_phone or clean_alt
            clean_name = str(name or "").strip() or primary_phone
            digits = re.sub(r"\D+", "", primary_phone)
            dedup_key = (clean_name.lower(), digits or primary_phone.lower(), category)
            if dedup_key in seen_keys:
                return
            seen_keys.add(dedup_key)
            contacts.append(
                {
                    "id": str(cid),
                    "name": clean_name,
                    "phone": primary_phone,
                    "alternate_phone": clean_alt if clean_alt and clean_alt != primary_phone else "",
                    "role_label": str(role_label),
                    "category": str(category),
                    "detail": str(detail or "").strip(),
                    "email": str(email or "").strip(),
                }
            )

        # 1. Sales Clients
        try:
            from apps.organization.sales.models import Client

            clients_qs = (
                Client.objects.filter(organization=active_org)
                if active_org
                else Client.objects.filter(user=request.user)
            )
            for c in clients_qs.only(
                "id",
                "client_name",
                "contact_no",
                "alternate_phone",
                "contact_person",
                "address_line_1",
                "email_address",
            ):
                detail = c.contact_person or c.address_line_1 or ""
                _add_contact(
                    f"client-{c.id}",
                    c.client_name,
                    c.contact_no,
                    "Client",
                    "client",
                    alternate_phone=c.alternate_phone or "",
                    detail=detail,
                    email=c.email_address or "",
                )
        except Exception:
            pass

        # 2. Purchase Suppliers
        try:
            from apps.organization.purchase.models import Supplier

            suppliers_qs = (
                Supplier.objects.filter(organization=active_org)
                if active_org
                else Supplier.objects.filter(user=request.user)
            )
            for s in suppliers_qs.only(
                "id", "supplier_name", "contact_no", "address_line_1", "email_address"
            ):
                _add_contact(
                    f"supplier-{s.id}",
                    s.supplier_name,
                    s.contact_no,
                    "Supplier",
                    "supplier",
                    detail=getattr(s, "address_line_1", "") or "",
                    email=getattr(s, "email_address", "") or "",
                )
        except Exception:
            pass

        # 3. HRM Employees & Hired Services / Drivers (org-scoped)
        if active_org:
            try:
                from apps.organization.hrm.models import (
                    Employee,
                    ServiceProvider,
                    ServiceVehicle,
                )

                for emp in Employee.objects.filter(organization=active_org).only(
                    "id",
                    "name",
                    "phone",
                    "email",
                    "emergency_contact_name",
                    "emergency_contact_phone",
                ):
                    if emp.phone:
                        _add_contact(
                            f"employee-{emp.id}",
                            emp.name,
                            emp.phone,
                            "Employee",
                            "employee",
                            email=emp.email or "",
                        )
                    if emp.emergency_contact_phone:
                        _add_contact(
                            f"employee-emg-{emp.id}",
                            emp.emergency_contact_name or f"{emp.name} (Emergency)",
                            emp.emergency_contact_phone,
                            "Emergency Contact",
                            "employee",
                            detail=f"For {emp.name}",
                        )

                for sp in ServiceProvider.objects.filter(organization=active_org).only(
                    "id", "name", "service_type", "contact_person", "phone", "email"
                ):
                    svc_type = ""
                    try:
                        svc_type = sp.get_service_type_display() or ""
                    except Exception:
                        svc_type = ""
                    role_lbl = f"Hired Service · {svc_type}" if svc_type else "Hired Service"
                    _add_contact(
                        f"service-{sp.id}",
                        sp.name,
                        sp.phone,
                        role_lbl,
                        "hired_service",
                        detail=sp.contact_person or "",
                        email=sp.email or "",
                    )

                for veh in ServiceVehicle.objects.filter(
                    provider__organization=active_org
                ).select_related("provider").only(
                    "id", "driver_name", "driver_phone", "vehicle_number", "provider__name"
                ):
                    if veh.driver_phone:
                        driver_label = veh.driver_name or f"Driver ({veh.vehicle_number or veh.provider.name})"
                        role_lbl = (
                            f"Hired Service · Driver ({veh.vehicle_number})"
                            if veh.vehicle_number
                            else "Hired Service · Driver"
                        )
                        _add_contact(
                            f"driver-{veh.id}",
                            driver_label,
                            veh.driver_phone,
                            role_lbl,
                            "hired_service",
                            detail=veh.provider.name if veh.provider else "",
                        )
            except Exception:
                pass

        # 4. Finance Parties (Banks, Lenders, Customers, Suppliers)
        try:
            from apps.organization.finance.models import Party

            parties_qs = (
                Party.objects.filter(organization=active_org)
                if active_org
                else Party.objects.filter(user=request.user)
            )
            for p in parties_qs.only(
                "id", "name", "phone", "email", "address", "is_bank", "is_customer", "is_supplier"
            ):
                if p.is_bank:
                    role_lbl = "Bank / Finance"
                elif p.is_supplier:
                    role_lbl = "Supplier (Finance)"
                elif p.is_customer:
                    role_lbl = "Client (Finance)"
                else:
                    role_lbl = "Finance Party"
                _add_contact(
                    f"party-{p.id}",
                    p.name,
                    p.phone,
                    role_lbl,
                    "other",
                    detail=p.address or "",
                    email=p.email or "",
                )
        except Exception:
            pass

        contacts.sort(key=lambda item: (item["name"].lower(), item["role_label"].lower()))

        return Response(
            {
                "organization_name": active_org.name if active_org else "",
                "total": len(contacts),
                "contacts": contacts,
            },
            status=status.HTTP_200_OK,
        )
