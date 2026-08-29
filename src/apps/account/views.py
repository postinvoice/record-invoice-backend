import os
import base64
import jwt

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

from apps.account.email import send_otp, forgot_password_send_otp, send_forgot_username_email
from apps.account.models import User, OTP, UserToken, BlacklistedToken, Draft, Feedback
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


def get_tokens_for_user(refresh):
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class UserRegistrationView(APIView):
    permission_classes = [AllowAny]
    print("HERE I AM at registration view...........")

    def post(self, request, format=None):
        print("HERE I AM at registration view...........POST")
        serializer = UserRegistationSerializer(data=request.data)
        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size")
        )
        print("HERE I AM at registration view")
        if serializer.is_valid():
            try:
                with transaction.atomic():
                    # password = serializer.validated_data.get("password")
                    # username = serializer.validated_data.get("username")
                    # email = serializer.validated_data.get("email")
                    # name = serializer.validated_data.get("name")
                    # name = serializer.validated_data.get("organization_name")
                    user = serializer.save()  # This calls the create() method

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
                            access_token=(token["access"]),
                            refresh_token=(refresh),
                            device_info=device_info,
                            expiry_time=expiry_time,
                        )
                    except Exception as e:
                        print("ERRR>>>>>>>>>>>>", e)
                    return Response(
                        {
                            "token": token,
                            "message": "Registration Successful",
                            "status": status.HTTP_201_CREATED,
                        },
                        status=status.HTTP_201_CREATED,
                    )

            except Exception as e:
                print("HERE I AM at registration error")
                import traceback

                traceback.print_exc()
                return Response(
                    {"error": str(e)},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserLoginView(APIView):
    def post(self, request, format=None):
        print("Request Origin:", request.headers.get("Origin"))
        print("Request Host:", request.get_host())

        try:
            serializer = UserLoginSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            username = serializer.validated_data.get("username")
            password = serializer.validated_data.get("password")
            user = authenticate(username=username, password=password)

            if user is None:
                raise ValidationError("Password or Username did not match")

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
                UserToken.objects.create(
                    user=User.objects.get(id=user.id),
                    token=refresh_token,
                    access_token=access_token,
                    refresh_token=refresh_token,
                    device_info=device_info,
                    expiry_time=expiry_time,
                )

            from apps.account.models import get_active_portfolio
            active_port = get_active_portfolio(user)
            prompt_pin_creation = False

            return Response(
                {
                    "token": {
                        "refresh": refresh_token,
                        "access": access_token,
                    },
                    "message": "Login Successful",
                    "portfolio_id": active_port.id if active_port else None,
                    "portfolio_name": active_port.name if active_port else None,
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
    def post(self, request):
        user = request.user
        password = request.query_params.get("password")

        if not password:
            raise ValidationError("Password is required")
        if not user.check_password(password):
            raise ValidationError("Wrong Password")

        return Response(status=status.HTTP_200_OK)


class UserProfileView(APIView):
    renderer_classes = [UserRenderer]

    def get(self, request, format=None):
        user = request.user
        serializer = UserProfileViewSerializer(user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, format=None):
        user = request.user
        if not user or not user.is_authenticated:
            return Response({"error": "Not authenticated"}, status=status.HTTP_401_UNAUTHORIZED)
        
        serializer = UserProfileViewSerializer(user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TriggerInvoiceDueStatusView(APIView):
    def post(self, request, format=None):
        user = request.user
        if user and user.is_authenticated:
            try:
                from apps.sales.tasks import invoice_due_status
                try:
                    invoice_due_status.delay(user_id=user.id)
                except Exception:
                    import threading
                    threading.Thread(target=invoice_due_status, args=(user.id,), daemon=True).start()
            except Exception as e:
                logger.error(f"Error triggering invoice_due_status in API: {e}")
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


@api_view(["POST"])
def reset_profile(request):
    user = request.user
    if not user or not user.is_authenticated:
        return Response({"error": "Authentication required"}, status=status.HTTP_401_UNAUTHORIZED)

    password = request.data.get("password") if isinstance(request.data, dict) else None
    if not password:
        password = request.query_params.get("password")

    if password and not user.check_password(password):
        return Response({"error": "Wrong Password"}, status=status.HTTP_400_BAD_REQUEST)

    from apps.account.models import get_active_portfolio
    active_port = get_active_portfolio(user)
    email = (active_port.email if active_port and active_port.email else user.email)

    otp = request.data.get("otp") if isinstance(request.data, dict) else None

    if not otp:
        if not email:
            return Response(
                {"error": "No email found associated with this account or portfolio."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from apps.account.email import send_otp
        success, error = send_otp(email, user)
        if error:
            return Response(
                {"error": "Failed to send verification code to email", "detail": str(error)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {
                "message": f"Verification code sent to {email}",
                "otp_required": True,
                "email": email,
                "portfolio_name": active_port.name if active_port else "Active Portfolio",
            },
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
            from apps.account.models import UserPortfolio
            with transaction.atomic():
                if active_port:
                    active_port.archive = True
                    active_port.is_default = False
                    active_port.save()

                    next_port = UserPortfolio.objects.filter(user=user, archive=False).first()
                    if next_port:
                        next_port.is_default = True
                        next_port.save()

                return Response(
                    {
                        "detail": "Active portfolio deleted successfully.",
                        "portfolio_archived": True,
                    },
                    status=status.HTTP_200_OK,
                )
        except Exception as e:
            return Response(
                {"error": f"Reset failed: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class UserChangePasswordView(APIView):
    def post(self, request):
        """
        Change password without touching ANY data records!
        Only the key wrapping changes, not the data!
        """

        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")
        if not new_password or not old_password:
            raise ValidationError("Old Password and New Password is required")

        # Get the user's key record
        # key_record = UserEncryptionKey.objects.get(user=request.user)

        # Unwrap the encryption key using OLD password
        # orginal_encryption_key = unwrap_key(
        #     key_record.wrapped_key,
        #     old_password,  # "oldpass123"
        #     key_record.salt,
        # )

        # Generate new salt for new password
        # new_salt_bytes = os.urandom(16)  # This returns raw bytes
        # new_salt = base64.b64encode(new_salt_bytes).decode()  # base64 string

        # Re-wrap the SAME encryption key with NEW password
        # new_wrapped_key = wrap_key(
        #     orginal_encryption_key,  # Same key!
        #     new_password,  # "newpass456"
        #     new_salt,
        # )
        # Update ONLY the key record - NO data records touched!
        # key_record.wrapped_key = new_wrapped_key
        # key_record.salt = new_salt
        # try:
        # key_record.save()
        request.user.set_password(new_password)
        request.user.save()
        # update_session_auth_hash(request, request.user)
        # return Response("DONE")
        # except Exception as e:
        # return Response({"detail": e}, status=status.HTTP_200_OK)


class SendResetPasswordEmailView(APIView):
    renderer_classes = [UserRenderer]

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

    def post(self, request):
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)

        registered_email = active_port.email if (active_port and active_port.email) else request.user.email

        # Check if the registered email of that portfolio is verified
        is_registered_verified = False
        if active_port and active_port.email:
            if active_port.email == request.user.email and request.user.is_varified:
                is_registered_verified = True
            else:
                is_registered_verified = bool(active_port.is_varified)
        else:
            is_registered_verified = bool(request.user.is_varified)

        frontend_email = request.data.get("email") if isinstance(request.data, dict) else None
        if frontend_email:
            frontend_email = frontend_email.strip()

        # If email registered is verified for that portfolio, send OTP to registered email.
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

        success, error = send_otp(target_email, request.user)

        if error:
            return Response(
                {
                    "detail": "OTP generated but failed to send email",
                    "error": str(error),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if success:
            return Response(
                {
                    "message": f"Otp has been successfully sent to {target_email}",
                    "email": target_email,
                    "is_registered_verified": is_registered_verified,
                },
                status=status.HTTP_200_OK,
            )


class SendResetPasswordOtpView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get("email", None)
        username = request.data.get("username", None)
        if email is None or username is None:
            return ValidationError("Email and Username is required")

        forgot_password_send_otp(email, username)
        return Response(
            {"message": f"Otp has been successfully send to {email}"},
            status=status.HTTP_200_OK,
        )


class ForgotUsernameView(APIView):
    permission_classes = [AllowAny]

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
        otp_created_at = last_otp.created_at
        time_difference = current_time - otp_created_at
        device_info = request.META.get("HTTP_USER_AGENT", "") + str(
            request.data.get("screen_size")
        )

        if time_difference < timedelta(minutes=5):
            if int(last_otp.otp) == int(otp):
                submitted_email = request.data.get("email") if isinstance(request.data, dict) else None
                if submitted_email and str(submitted_email).strip():
                    user.email = str(submitted_email).strip()
                user.is_varified = True
                user.save()

                from apps.account.models import get_active_portfolio
                active_port = get_active_portfolio(user)
                if active_port:
                    if submitted_email and str(submitted_email).strip():
                        active_port.email = str(submitted_email).strip()
                    active_port.is_varified = True
                    active_port.save()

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


@api_view(["POST"])
def reset_profile(request):
    user = request.user
    password = request.query_params.get("password")

    if not password:
        raise ValidationError("Password is required")
    if not user.check_password(password):
        raise ValidationError("Wrong Password")
    try:
        from apps.account.models import get_active_portfolio
        with transaction.atomic():
            active_port = get_active_portfolio(user)
            if active_port:
                active_port.archive = True
                active_port.is_default = False
                active_port.save()

            return Response(
                {
                    "detail": "Profile reset successful.",
                    "portfolio_archived": True,
                },
                status=status.HTTP_200_OK
            )

    except Exception as e:
        return Response(
            {
                "detail": f"Profile reset failed: {e}",
            },
            status=status.HTTP_400_BAD_REQUEST,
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
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        form_type = request.query_params.get('form_type')
        qs = Draft.objects.filter(user=request.user, port=active_port)
        if form_type:
            qs = qs.filter(form_type=form_type)
        serializer = DraftSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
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
            port=active_port,
            form_type=form_type,
            defaults={'form_data': form_data},
        )
        return Response(DraftSerializer(draft).data, status=status.HTTP_200_OK)

    def delete(self, request):
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        form_type = request.query_params.get('form_type')
        if not form_type:
            return Response(
                {'detail': 'form_type query param is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        Draft.objects.filter(user=request.user, port=active_port, form_type=form_type).delete()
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
        from apps.sales.models import Invoice
        from apps.purchase.models import PurchaseOrder
        from apps.expense.models import Expense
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
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        client_id = request.query_params.get("client")

        # Sales (Invoice)
        sales_filter_curr = Q(user=request.user, port=active_port, date__date__gte=current_start, date__date__lte=current_end)
        sales_filter_prev = Q(user=request.user, port=active_port, date__date__gte=previous_start, date__date__lte=previous_end)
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
            purchase_curr = float(PurchaseOrder.objects.filter(
                user=request.user, port=active_port, date__date__gte=current_start, date__date__lte=current_end
            ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

            purchase_prev = float(PurchaseOrder.objects.filter(
                user=request.user, port=active_port, date__date__gte=previous_start, date__date__lte=previous_end
            ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

        # Expense (Expense)
        if client_id:
            expense_curr = 0.0
            expense_prev = 0.0
        else:
            expense_curr = float(Expense.objects.filter(
                user=request.user, port=active_port, date__date__gte=current_start, date__date__lte=current_end
            ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

            expense_prev = float(Expense.objects.filter(
                user=request.user, port=active_port, date__date__gte=previous_start, date__date__lte=previous_end
            ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0)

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
        from apps.sales.models import Invoice, Payment, CreditNote
        from apps.purchase.models import PurchaseOrder
        from apps.expense.models import Expense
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
        from apps.account.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        start_datetime = timezone.make_aware(datetime.combine(start_date, time.min))
        end_datetime = timezone.make_aware(datetime.combine(end_date, time.max))
        client_id = request.query_params.get("client")
        
        invoice_filter = Q(user=request.user, port=active_port, date__gte=start_datetime, date__lte=end_datetime)
        if client_id:
            invoice_filter &= Q(client_id=client_id)

        sales_total = float(
            Invoice.objects.filter(invoice_filter).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        if client_id:
            purchase_total = 0.0
            expense_total = 0.0
        else:
            purchase_total = float(
                PurchaseOrder.objects.filter(
                    user=request.user, port=active_port, date__gte=start_datetime, date__lte=end_datetime
                ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
            )

            expense_total = float(
                Expense.objects.filter(
                    user=request.user, port=active_port, date__gte=start_datetime, date__lte=end_datetime
                ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
            )

        receipt_filter = Q(invoice__user=request.user, invoice__port=active_port, invoice__date__gte=start_datetime, invoice__date__lte=end_datetime)
        if client_id:
            receipt_filter &= Q(invoice__client_id=client_id)
            
        receipts_total = float(
            Payment.objects.filter(receipt_filter).aggregate(Sum("amount_paid"))["amount_paid__sum"] or 0
        )

        dues_total = float(
            Invoice.objects.filter(invoice_filter & Q(invoice_status__in=["DUE", "PARTIALLY_PAID"])).aggregate(Sum("due_amount"))["due_amount__sum"] or 0
        )

        overdues_total = float(
            Invoice.objects.filter(invoice_filter & Q(invoice_status="OVERDUE")).aggregate(Sum("due_amount"))["due_amount__sum"] or 0
        )

        credit_note_filter = Q(user=request.user, port=active_port, date_issued__gte=start_date, date_issued__lte=end_date)
        if client_id:
            credit_note_filter &= Q(client_id=client_id)

        credit_notes_total = float(
            CreditNote.objects.filter(credit_note_filter).exclude(status="cancelled").aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        period_days = max(1, (end_date - start_date).days)
        prev_start = start_date - timedelta(days=period_days)
        prev_end = start_date - timedelta(days=1)
        prev_start_dt = timezone.make_aware(datetime.combine(prev_start, time.min))
        prev_end_dt = timezone.make_aware(datetime.combine(prev_end, time.max))

        prev_sales_total = float(
            Invoice.objects.filter(
                user=request.user, port=active_port, date__gte=prev_start_dt, date__lte=prev_end_dt
            ).aggregate(Sum("total_amount"))["total_amount__sum"] or 0
        )

        if prev_sales_total > 0:
            sales_percentage = round(((sales_total - prev_sales_total) / prev_sales_total) * 100, 1)
        elif sales_total > 0:
            sales_percentage = 100.0
        else:
            sales_percentage = 0.0

        net_earnings = receipts_total - purchase_total - expense_total - credit_notes_total
        net_percentage = round((net_earnings / sales_total * 100), 1) if sales_total > 0 else 0.0
        purchase_percentage = round((purchase_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        expense_percentage = round((expense_total / sales_total * 100), 1) if sales_total > 0 else 0.0
        credit_note_percentage = round((credit_notes_total / sales_total * 100), 1) if sales_total > 0 else 0.0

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
                "net_earnings": round(net_earnings, 2),
                "net_cashflow": round(net_earnings, 2),
                "sales_percentage": sales_percentage,
                "net_percentage": net_percentage,
                "purchase_percentage": purchase_percentage,
                "expense_percentage": expense_percentage,
                "credit_notes_total": round(credit_notes_total, 2),
                "credit_note_percentage": credit_note_percentage,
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


