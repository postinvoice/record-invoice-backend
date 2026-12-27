from rest_framework import serializers
from django.contrib.auth import authenticate
from apps.account.models import User
from django.utils.encoding import smart_str, force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db.models import Q

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from django.db import transaction
from rest_framework_simplejwt.tokens import RefreshToken
import jwt
from django.conf import settings
from datetime import datetime, timezone
from rest_framework import serializers


"""
The password2 field in your UserRegistationSerializer should be a serializers.CharField instead of a models.CharField. The serializers.CharField is used to define how the field should be serialized, whereas models.CharField is used to define how the field should be stored in the database.
"""

from rest_framework import serializers
from .models import User, Draft, Feedback


import re
import random
import string


def generate_unique_username(email):
    base = ""
    if email and "@" in email:
        base = email.split("@")[0].lower()
    base = re.sub(r"[^a-zA-Z0-9_]", "", base)
    if not base:
        base = "user"

    candidate = base
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = "".join(random.choices(string.digits, k=4))
        candidate = f"{base}_{suffix}"
    return candidate


class UserRegistationSerializer(serializers.ModelSerializer):
    username = serializers.CharField(required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True)
    password2 = serializers.CharField(style={"input_type": "password"}, write_only=True, required=False, allow_blank=True)
    account_type = serializers.CharField(required=False, default="BUSINESS")

    class Meta:
        model = User
        fields = [
            "username",
            "password",
            "email",
            "name",
            "password2",
            "account_type",
        ]
        extra_kwargs = {"password": {"write_only": True}}

    def validate(self, attrs):
        password = attrs.get("password")
        password2 = attrs.get("password2")
        email = attrs.get("email")
        username = attrs.get("username")

        if not email:
            raise serializers.ValidationError({"email": "Email address is required."})

        email = email.strip()
        attrs["email"] = email
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})

        if password2 and password != password2:
            raise serializers.ValidationError({"password": "Password and Confirm password do not match."})

        if username and str(username).strip():
            username = str(username).strip()
            if User.objects.filter(username__iexact=username).exists():
                raise serializers.ValidationError({"username": "A user with this username already exists."})
            attrs["username"] = username
        else:
            attrs["username"] = generate_unique_username(email)

        if not attrs.get("name") or not str(attrs.get("name")).strip():
            attrs["name"] = attrs.get("username") or email.split("@")[0]

        return attrs

    def create(self, validated_data):
        validated_data.pop("password2", None)
        username = validated_data.get("username") or generate_unique_username(validated_data.get("email"))
        name = validated_data.get("name") or username

        # Create user with is_varified=False (email verification required for manual registration)
        user = User.objects.create_user(
            username=username,
            password=validated_data.get("password"),
            email=validated_data.get("email"),
            name=name,
            is_varified=False,
        )

        from apps.account.models import Organization, OrganizationMember
        org_name = f"{user.name or user.username}'s Organization"
        org = Organization.objects.create(
            user=user,
            created_by=user,
            name=org_name,
            organization_name=org_name,
            email=user.email,
            is_initial_default=True,
            is_default=True,
            is_varified=False,
        )
        OrganizationMember.objects.create(organization=org, user=user, role="OWNER")
        user.active_organization = org
        user.save(update_fields=["active_organization"])

        # Auto-link existing FamilyMember records matching email to this user
        if user.email:
            try:
                from django.db.models import Q
                from apps.family.models import FamilyMember
                user_email = user.email.strip().lower()
                FamilyMember.objects.filter(
                    Q(email__iexact=user_email)
                    | Q(email__iexact=" " + user_email)
                    | Q(email__iexact=user_email + " ")
                ).exclude(user=user).update(user=user)
            except Exception as link_err:
                print("FamilyMember link on registration notice:", link_err)

        return user


class UserProfileSerializer(serializers.ModelSerializer):
    """Serializer for displaying decrypted user data"""

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "name",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "username", "created_at", "updated_at"]


class UserRegistrationView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, format=None):
        serializer = UserRegistationSerializer(data=request.data)

        if serializer.is_valid():
            try:
                with transaction.atomic():
                    print("Starting user registration...")
                    user = (
                        serializer.save()
                    )  # This calls create() -> create_user() -> save()

                    print(f"User {user.username} created successfully")

                    # Generate tokens
                    refresh = RefreshToken.for_user(user)
                    token = {
                        "refresh": str(refresh),
                        "access": str(refresh.access_token),
                    }

                    # Store token info if needed
                    device_info = request.META.get("HTTP_USER_AGENT", "") + str(
                        request.data.get("screen_size", "")
                    )

                    # Decode token for expiry time
                    decoded_token = jwt.decode(
                        str(refresh.access_token),
                        settings.SECRET_KEY,
                        algorithms=["HS256"],
                    )
                    expiry_time = datetime.fromtimestamp(
                        decoded_token.get("exp"), timezone.utc
                    )

                    # Create user token record (assuming you have this model)
                    # UserToken.objects.create(
                    #     user=user,
                    #     token=token["access"],
                    #     device_info=device_info,
                    #     expiry_time=expiry_time,
                    # )

                    return Response(
                        {
                            "token": token,
                            "message": "Registration Successful",
                            "user_id": user.id,
                            "username": user.username,
                        },
                        status=status.HTTP_201_CREATED,
                    )

            except Exception as e:
                print(f"Registration failed: {e}")
                return Response(
                    {"error": "Registration failed", "details": str(e)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get decrypted user profile data"""
        password = request.GET.get("password")

        if not password:
            return Response(
                {"error": "Password required for decryption"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            decrypted_data = request.user.decrypt_for_user(password)
            return Response(decrypted_data, status=status.HTTP_200_OK)

        except Exception as e:
            return Response(
                {"error": f"Failed to decrypt user data: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def patch(self, request):
        """Update user profile with encryption"""
        password = request.data.get("password")

        if not password:
            return Response(
                {"error": "Password required for encryption"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # Verify password first
            if not request.user.check_password(password):
                return Response(
                    {"error": "Invalid password"}, status=status.HTTP_400_BAD_REQUEST
                )

            # Get encryption key
            if settings.ENABLE_ENCRYPTION:
                key_record = UserEncryptionKey.objects.get(user=request.user)
                actual_key = unwrap_key(
                    key_record.wrapped_key, password, key_record.salt
                )

                # Update fields
                fields_to_update = []

                if "email" in request.data:
                    request.user.email = encrypt_text(request.data["email"], actual_key)
                    fields_to_update.append("email")

                if "name" in request.data:
                    request.user.name = encrypt_text(request.data["name"], actual_key)
                    fields_to_update.append("name")

                if fields_to_update:
                    request.user.save(update_fields=fields_to_update)

            return Response(
                {"message": "Profile updated successfully"}, status=status.HTTP_200_OK
            )

        except Exception as e:
            return Response(
                {"error": f"Update failed: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class UserLoginSerializer(serializers.Serializer):
    # ❌ Don't use ModelSerializer for login.
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        username = attrs.get("username")
        password = attrs.get("password")

        if not username or not password:
            raise serializers.ValidationError(
                "Both username and password are required."
            )

        return attrs


"""The reason you need to define email in the serializer even though it's already in the User model is that the serializer defines the structure of the data that is being sent to the server.
In this case, the UserLoginSerializer is used to serialize and validate the data sent from the client-side to the server-side during login. It expects the data to have an email field and a password field.
If you don't define the email field in the serializer, the serializer won't be able to validate the email field in the incoming data, and hence the validation fails, and it throws the error "user with this email already exists."
However, when you define the email field in the serializer, the serializer is able to validate the email field in the incoming data, and if it's valid, the authentication process happens, and you get the response "Login Successful."
So, even though the email field is already defined in the User model, you still need to define it in the serializer as well to ensure that the incoming data is validated correctly."""

import base64
from django.db import transaction


class UserProfileViewSerializer(serializers.ModelSerializer):
    organization_id = serializers.SerializerMethodField()
    organization_name = serializers.SerializerMethodField()
    account_type = serializers.SerializerMethodField()
    business_category = serializers.SerializerMethodField()
    system_type = serializers.SerializerMethodField()
    invoice_template = serializers.SerializerMethodField()
    organization_logo = serializers.SerializerMethodField()
    organization_pan_number = serializers.SerializerMethodField()
    organization_vat_number = serializers.SerializerMethodField()
    organization_registration_number = serializers.SerializerMethodField()
    organization_address = serializers.SerializerMethodField()
    organization_phone = serializers.SerializerMethodField()
    organization_email = serializers.SerializerMethodField()
    organization_email_verified = serializers.SerializerMethodField()
    user_email_verified = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()
    prompt_pin_creation = serializers.SerializerMethodField()
    organization_set = serializers.SerializerMethodField()
    active_organization_role = serializers.SerializerMethodField()
    organizations = serializers.SerializerMethodField()
    has_family = serializers.SerializerMethodField()
    family_count = serializers.SerializerMethodField()
    has_friends = serializers.SerializerMethodField()
    friends_count = serializers.SerializerMethodField()
    has_tourism = serializers.SerializerMethodField()
    tourism_count = serializers.SerializerMethodField()
    tourism_accounts = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "name",
            "first_name",
            "last_name",
            "email",
            "profile_picture",
            "organization_name",
            "account_type",
            "business_category",
            "system_type",
            "invoice_template",
            "organization_logo",
            "organization_pan_number",
            "organization_vat_number",
            "organization_registration_number",
            "organization_address",
            "organization_phone",
            "address",
            "country",
            "organization_id",
            "organization_email",
            "organization_email_verified",
            "user_email_verified",
            "prompt_pin_creation",
            "organization_set",
            "email_verified",
            "is_varified",
            "is_superuser",
            "active_organization_role",
            "organizations",
            "has_family",
            "family_count",
            "has_friends",
            "friends_count",
            "has_tourism",
            "tourism_count",
            "tourism_accounts",
        ]

    def validate_email(self, value):
        if value:
            value = value.strip()
            user = self.instance
            qs = User.objects.filter(email__iexact=value)
            if user:
                qs = qs.exclude(id=user.id)
            if qs.exists():
                raise serializers.ValidationError("A user with this email already exists.")
        return value

    def _get_active_org(self, obj):
        if not hasattr(self, "_cached_active_org"):
            from apps.account.models import get_active_organization
            request = self.context.get("request") if self.context else None
            self._cached_active_org = get_active_organization(obj, request=request)
        return self._cached_active_org

    def get_organization_id(self, obj):
        org = self._get_active_org(obj)
        return org.id if org else None

    def get_organization_name(self, obj):
        org = self._get_active_org(obj)
        return org.name if org else None

    def get_account_type(self, obj):
        return "BUSINESS"

    def get_business_category(self, obj):
        org = self._get_active_org(obj)
        return org.business_category if org else None

    def get_system_type(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "system_type", None) or "PRODUCTION_SALES" if org else "PRODUCTION_SALES"

    def get_invoice_template(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "invoice_template", None) or "ird_classic" if org else "ird_classic"

    def get_organization_logo(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "logo", None) or "" if org else ""

    def get_organization_pan_number(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "pan_number", None) or "" if org else ""

    def get_organization_vat_number(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "vat_number", None) or "" if org else ""

    def get_organization_registration_number(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "registration_number", None) or "" if org else ""

    def get_organization_address(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "address", None) or "" if org else ""

    def get_organization_phone(self, obj):
        org = self._get_active_org(obj)
        return getattr(org, "phone", None) or "" if org else ""

    def get_organization_email(self, obj):
        org = self._get_active_org(obj)
        if org and org.email:
            return org.email
        return obj.email if obj.email else None

    def get_organization_email_verified(self, obj):
        org = self._get_active_org(obj)
        if org and org.email:
            return bool(org.is_varified)
        return bool(obj.is_varified)

    def get_user_email_verified(self, obj):
        return bool(obj.is_varified and obj.email)

    def get_email_verified(self, obj):
        org = self._get_active_org(obj)
        if org and org.email:
            return bool(org.is_varified)
        return bool(obj.is_varified and obj.email)

    def get_prompt_pin_creation(self, obj):
        return False

    def get_organization_set(self, obj):
        from apps.account.models import Organization
        return Organization.objects.filter(user=obj, archive=False).exists()

    def get_active_organization_role(self, obj):
        from apps.account.models import OrganizationMember
        org = self._get_active_org(obj)
        if not org:
            return "OWNER"
        member = OrganizationMember.objects.filter(organization=org, user=obj).first()
        return member.role if member else ("OWNER" if org.user_id == obj.id else "VIEWER")

    def get_organizations(self, obj):
        from apps.account.models import OrganizationMember, Organization
        from django.db.models import Count
        # Auto-bind owned organizations
        owned_orgs = Organization.objects.filter(user=obj, archive=False)
        for org in owned_orgs:
            OrganizationMember.objects.get_or_create(organization=org, user=obj, defaults={"role": "OWNER"})

        memberships = list(OrganizationMember.objects.filter(user=obj).select_related("organization"))
        active_org = self._get_active_org(obj)
        active_org_id = obj.active_organization_id or (active_org.id if active_org else None)

        org_ids = [m.organization_id for m in memberships if m.organization and not m.organization.archive]
        member_counts = {
            row["organization_id"]: row["count"]
            for row in OrganizationMember.objects.filter(organization_id__in=org_ids)
            .values("organization_id")
            .annotate(count=Count("id"))
        }

        result = []
        for m in memberships:
            org = m.organization
            if not org or org.archive:
                continue
            org_email = org.email if org.email else obj.email
            org_verified = bool(org.is_varified) if org.email else bool(obj.is_varified)
            result.append({
                "id": org.id,
                "name": org.name,
                "country": getattr(org, "country", "Nepal") or "Nepal",
                "fiscal_year_start_month": getattr(org, "fiscal_year_start_month", 4) or 4,
                "email": org_email,
                "is_varified": org_verified,
                "is_verified": org_verified,
                "role": m.role,
                "is_active": org.id == active_org_id,
                "is_default": bool(org.id == active_org_id),
                "member_count": member_counts.get(org.id, 1),
                "invoice_template": getattr(org, "invoice_template", None) or "ird_classic",
                "logo": getattr(org, "logo", None) or "",
                "pan_number": getattr(org, "pan_number", None) or "",
                "vat_number": getattr(org, "vat_number", None) or "",
                "registration_number": getattr(org, "registration_number", None) or "",
                "address": getattr(org, "address", None) or "",
                "phone": getattr(org, "phone", None) or "",
            })
        return result

    def get_has_family(self, obj):
        from apps.family.models import FamilyMember
        # Check actual membership via user, member_user, or created_by (not email matching)
        return FamilyMember.objects.filter(
            Q(user=obj) | Q(member_user=obj)
        ).exists()

    def get_family_count(self, obj):
        from apps.family.models import FamilyMember
        # Count distinct families where user is an actual member
        return FamilyMember.objects.filter(
            Q(user=obj) | Q(member_user=obj)
        ).values('family').distinct().count()

    def get_has_friends(self, obj):
        from apps.friends.views import get_user_groups
        return get_user_groups(obj).exists()

    def get_friends_count(self, obj):
        from apps.friends.views import get_user_groups
        return get_user_groups(obj).count()

    def get_has_tourism(self, obj):
        from apps.tourism.models import TourismMember
        return TourismMember.objects.filter(
            user=obj,
            tourism_account__archive=False,
            tourism_account__is_active=True,
        ).exists()

    def get_tourism_count(self, obj):
        from apps.tourism.models import TourismMember
        return TourismMember.objects.filter(
            user=obj,
            tourism_account__archive=False,
            tourism_account__is_active=True,
        ).count()

    def get_tourism_accounts(self, obj):
        from apps.tourism.models import TourismMember
        from apps.tourism.serializers import TourismAccountMiniSerializer
        memberships = TourismMember.objects.filter(
            user=obj,
            tourism_account__archive=False,
            tourism_account__is_active=True,
        ).select_related("tourism_account")
        accounts = [m.tourism_account for m in memberships]
        return TourismAccountMiniSerializer(
            accounts,
            many=True,
            context=self.context,
        ).data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["is_verified"] = bool(instance.is_varified)
        return data


class UserChangePasswordViewSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        max_length=255, style={"input_type": "password"}, write_only=True
    )
    password = serializers.CharField(
        max_length=255, style={"input_type": "password"}, write_only=True
    )
    password2 = serializers.CharField(
        max_length=255, style={"input_type": "password"}, write_only=True
    )

    class Meta:
        fields = ["old_password", "password", "password2"]

    def validate(self, attrs):
        old_password = attrs.get("old_password")
        password = attrs.get("password")
        password2 = attrs.get("password2")
        user = self.context.get("user")

        if password != password2:
            raise serializers.ValidationError(
                "Password and Confirm Password don't match"
            )

        # Check if the old password matches the user's current password
        if not authenticate(username=user.email, password=old_password):
            raise serializers.ValidationError("Old password is incorrect")

        # CRITICAL: Re-wrap encryption key with new password
        try:
            with transaction.atomic():
                # Now it's safe to change the user's password
                user.set_password(password)
                user.save()

        except Exception as e:
            raise serializers.ValidationError(
                f"Failed to re-wrap encryption key: {str(e)}"
            )

        return attrs


class SendResetPasswordEmailViewSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)

    class Meta:
        fields = ["email"]

    def validate(self, attrs):
        email = attrs.get("email")
        if User.objects.filter(email=email).exists():
            user = User.objects.filter(email=email).first()
            uid = urlsafe_base64_encode(force_bytes(user.id))
            print("encoded uid", uid)
            token = PasswordResetTokenGenerator().make_token(user)
            print("password Reset Token", token)
            link = "http://localhost:8080/api/account/reset/" + uid + "/" + token
            print("Password reset link", link)
            # Send Email
            return attrs

        else:
            raise ValidationError("you are Registered User")


class UserPasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(
        max_length=255, style={"input_type": "password"}, write_only=True
    )
    password2 = serializers.CharField(
        max_length=255, style={"input_type": "password"}, write_only=True
    )

    class Meta:
        fields = ["password", "password2"]

    def validate(self, attrs):
        password = attrs.get("password")
        password2 = attrs.get("password2")
        # user = self.context.get('user')
        uid = self.context.get("uid")
        token = self.context.get("token")
        if password != password2:
            raise serializers.ValidationError(
                "password and conform Password doesn't match"
            )
        id = smart_str(urlsafe_base64_decode(uid))
        user = User.objects.get(id=id)
        if not PasswordResetTokenGenerator().check_token(user, token):
            raise ValidationError("Token is not valid or exprired.")
        user.set_password(password)
        user.save()
        return attrs


class OTPVerificationSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    otp = serializers.CharField(max_length=4)
    username = serializers.CharField()
    password = serializers.CharField()
    screen_size = serializers.CharField(required=False, allow_blank=True)


class DraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = Draft
        fields = ['id', 'form_type', 'form_data', 'updated_at', 'created_at']
        read_only_fields = ['id', 'updated_at', 'created_at']


class FeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = ['id', 'feedback_type', 'message', 'created_at']
        read_only_fields = ['id', 'created_at']


class ForgotUsernameSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)

    class Meta:
        fields = ["email"]


class SendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)

    def validate_email(self, value):
        from apps.account.models import User
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

class EmailValidationSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)

    def validate_email(self, value):
        from apps.account.models import User
        # Exclude the current user? 
        # Wait, the serializer will be used in SendOtpView which is an APIView, so we can pass context={'user': request.user}
        user = self.context.get("user")
        
        qs = User.objects.filter(email__iexact=value)
        if user and user.is_authenticated:
            qs = qs.exclude(id=user.id)
            
        if qs.exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value
