import base64
from datetime import timedelta
from django.db import models
from django.contrib.auth import authenticate
from django.contrib.auth.models import BaseUserManager, AbstractBaseUser
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers


# THINGS TO UNDERSTAND !!!
# Django implicitly creates the objects attribute as an instance of Manager.
# Behind the scenes, it's equivalent to:from django.db import models

# class Manager(models.Manager):
#     pass

# class MyModel(models.Model):
#     name = models.CharField(max_length=100)

#     objects = Manager()

# We will use AbstractBaseUser to make our own model.
# We will use BaseUserManager to make user manager.

# Custom User Manager


class UserManager(BaseUserManager):
    def create_user(
        self,
        username,
        password=None,
        email=None,
        name=None,
        first_name=None,
        last_name=None,
        **kwargs,
    ):
        """Creates and saves the NORMAL user with the given email, name and password"""
        if not name:
            if first_name or last_name:
                name = f"{first_name or ''} {last_name or ''}".strip()
            elif username:
                name = username
        user = self.model(
            username=username,
            password=password,
            email=email,
            name=name or username,
            first_name=first_name,
            last_name=last_name,
            **kwargs,
        )

        # Best Practice
        user.set_password(password)
        user.save(using=self._db, password=password)
        return user

    # To use this method. i.e custome super user we have to add AUTH_USER_MODEL = 'accounts.User
    def create_superuser(self, username, name, password=None):
        if not username:
            raise ValueError("Username is required")
        user = self.create_user(
            password=password,
            name=name,
            username=username,
            email=username,
        )
        """We will set it to true"""
        user.is_admin = True
        user.is_superuser = True
        user.save(using=self._db)
        return user


class OTP(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="user_otps"
    )
    otp = models.IntegerField(null=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)


class User(AbstractBaseUser):
    BUSINESS_CATEGORY_CHOICES = [
        ("Manufacturing / Production", "Manufacturing / Production"),
        ("Department Store", "Department Store"),
        ("Wholesale / Distribution", "Wholesale / Distribution"),
        ("Restaurant / Cafe", "Restaurant / Cafe"),
        ("Hotel / Lodge", "Hotel / Lodge"),
        ("Bakery / Sweets", "Bakery / Sweets"),
        ("Bar / Lounge", "Bar / Lounge"),
        ("Food", "Food"),
        ("Clothing", "Clothing"),
        ("Food/Grains", "Food / Grains"),
        ("Clothing/Dress", "Clothing / Dress"),
        ("Electronics / Gadgets", "Electronics / Gadgets"),
        ("Cosmetics / Pharmacy", "Cosmetics / Pharmacy"),
        ("General Retail", "General Retail"),
        ("Services", "Services"),
        ("Other", "Other"),
    ]

    username = models.TextField(unique=True)
    email = models.EmailField(null=True, blank=True)
    name = models.TextField()
    first_name = models.TextField(null=True, blank=True)
    last_name = models.TextField(null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    country = models.CharField(max_length=100, default="Nepal", null=True, blank=True)
    active_organization = models.ForeignKey(
        "Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="active_users",
    )
    is_active = models.BooleanField(default=True)
    is_admin = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    created_at = models.DateField(auto_now_add=True)
    is_varified = models.BooleanField(default=False)
    updated_at = models.DateField(auto_now=True)
    profile_picture = models.URLField(max_length=1024, null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "username"

    def save(self, *args, **kwargs):
        # Get the raw password if provided
        raw_password = kwargs.pop("password", None)
        is_new_user = self.pk is None

        # For new users with raw password, handle encryption
        if is_new_user and raw_password:
            # First save to get a PK (password is already hashed by set_password)
            super().save(*args, **kwargs)

        else:
            # Regular save for existing users or users without encryption
            super().save(*args, **kwargs)

    def has_perm(self, perm, obj=None):
        return self.is_admin

    def has_module_perms(self, app_label):
        return True

    def get_full_name(self):
        return self.name

    @property
    def is_staff(self):
        return self.is_admin

    def __str__(self):
        return self.username

    class Meta:
        db_table = '"account_data"."user"'
        constraints = [
            models.UniqueConstraint(
                fields=["email"],
                name="unique_user_email",
                condition=models.Q(email__isnull=False) & ~models.Q(email=""),
            )
        ]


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


class UserToken(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tokens"
    )
    token = models.CharField(max_length=255)
    access_token = models.CharField(max_length=255, null=True, blank=True)
    refresh_token = models.CharField(max_length=255, null=True, blank=True)
    device_info = models.CharField(max_length=255, blank=True, null=True)
    expiry_time = models.DateTimeField(null=True, blank=True)
    is_valid = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_expired(self):
        expiration_time = self.created_at + timedelta(
            hours=1
        )  # Adjust timedelta as needed
        return timezone.now() > expiration_time

    class Meta:
        db_table = '"account_data"."user_token"'


class BlacklistedToken(models.Model):
    token = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.token

    class Meta:
        db_table = '"account_data"."blacklisted_token"'


class Organization(models.Model):
    ACCOUNT_TYPE_CHOICES = [
        ("BUSINESS", "Business"),
        ("TOURISM", "Tourism / Travel Group"),
    ]

    SYSTEM_PRODUCTION_SALES = "PRODUCTION_SALES"
    SYSTEM_RESTAURANT = "RESTAURANT"
    SYSTEM_TYPE_CHOICES = [
        (SYSTEM_PRODUCTION_SALES, "Production & Sales Management"),
        (SYSTEM_RESTAURANT, "Restaurant Order Management"),
    ]

    INVOICE_TEMPLATE_DEFAULT = "ird_classic"
    INVOICE_TEMPLATE_CHOICES = [
        ("ird_classic", "IRD Classic Official"),
        ("modern_slate", "Modern Corporate Slate"),
        ("emerald_ledger", "Emerald Ledger"),
        ("royal_indigo", "Royal Indigo"),
        ("warm_amber", "Warm Trade Amber"),
        ("minimal_mono", "Minimal Monochrome"),
        ("crimson_executive", "Crimson Executive"),
        ("compact_retail", "Compact Retail A4"),
        ("sidebar_accent", "Left Accent Modern"),
        ("heritage_bordered", "Heritage Framed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organizations",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_organizations",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255, default="Default Organization")
    organization_name = models.TextField(null=True, blank=True)
    # account_type distinguishes a regular business workspace from a tourism/travel group
    account_type = models.CharField(
        max_length=20,
        choices=ACCOUNT_TYPE_CHOICES,
        default="BUSINESS",
    )
    business_category = models.CharField(
        max_length=50,
        choices=User.BUSINESS_CATEGORY_CHOICES,
        null=True,
        blank=True,
    )
    # system_type selects which management system (dashboard, menus, modules)
    # the organization uses. Existing organizations default to production/sales.
    system_type = models.CharField(
        max_length=30,
        choices=SYSTEM_TYPE_CHOICES,
        default=SYSTEM_PRODUCTION_SALES,
    )
    email = models.EmailField(null=True, blank=True)
    pin = models.CharField(max_length=4, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    is_initial_default = models.BooleanField(default=False)
    is_varified = models.BooleanField(default=False)
    country = models.CharField(max_length=100, default="Nepal", null=True, blank=True)
    currency = models.CharField(max_length=10, default="NPR", null=True, blank=True)
    fiscal_year_start_month = models.IntegerField(default=4, null=True, blank=True)
    require_otp_for_switch = models.BooleanField(default=False)
    invoice_template = models.CharField(
        max_length=50,
        choices=INVOICE_TEMPLATE_CHOICES,
        default=INVOICE_TEMPLATE_DEFAULT,
    )
    logo = models.TextField(null=True, blank=True)
    pan_number = models.CharField(max_length=50, null=True, blank=True)
    vat_number = models.CharField(max_length=50, null=True, blank=True)
    registration_number = models.CharField(max_length=100, null=True, blank=True)
    address = models.CharField(max_length=255, null=True, blank=True)
    phone = models.CharField(max_length=50, null=True, blank=True)
    archive = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = '"account_data"."organization"'

    def __str__(self):
        return f"{self.name} ({self.user.username if self.user else 'No Owner'})"

    @property
    def is_restaurant(self):
        return self.system_type == self.SYSTEM_RESTAURANT


def normalize_system_type(value):
    """Return a valid Organization.system_type (defaults to production/sales)."""
    valid = {choice for choice, _ in Organization.SYSTEM_TYPE_CHOICES}
    if isinstance(value, str) and value.strip().upper() in valid:
        return value.strip().upper()
    return Organization.SYSTEM_PRODUCTION_SALES


VALID_INVOICE_TEMPLATE_IDS = {choice for choice, _ in Organization.INVOICE_TEMPLATE_CHOICES}
MAX_ORG_LOGO_RAW_BYTES = 250 * 1024
MAX_ORG_LOGO_DATA_URL_LEN = 360_000


def is_valid_invoice_template(value):
    return isinstance(value, str) and value.strip() in VALID_INVOICE_TEMPLATE_IDS


def normalize_invoice_template(value):
    """Return a valid Organization.invoice_template ID (defaults to ird_classic)."""
    if isinstance(value, str) and value.strip() in VALID_INVOICE_TEMPLATE_IDS:
        return value.strip()
    return Organization.INVOICE_TEMPLATE_DEFAULT


def _detect_safe_image_mime(raw_bytes):
    """Inspect magic bytes to strictly allow PNG, JPEG, or WebP images only."""
    if not raw_bytes or len(raw_bytes) < 12:
        return None
    if raw_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw_bytes[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_organization_logo_data(value):
    """
    Validate an organization logo supplied as an empty value (clear) or a
    safe raster image data URL (PNG/JPEG/WebP, max 250 KB decoded).
    Rejects SVG/HTML/arbitrary protocols to prevent stored XSS.
    """
    # TODO(security): Integrate antivirus/CDR scanning for uploaded company logos in production.
    if value is None or str(value).strip() == "":
        return ""
    val = str(value).strip()
    allowed_prefixes = (
        "data:image/png;base64,",
        "data:image/jpeg;base64,",
        "data:image/jpg;base64,",
        "data:image/webp;base64,",
    )
    matched_prefix = next((p for p in allowed_prefixes if val.startswith(p)), None)
    if not matched_prefix:
        raise ValueError("Invalid logo format. Please upload a PNG, JPG, or WebP image.")
    if len(val) > MAX_ORG_LOGO_DATA_URL_LEN:
        raise ValueError("Logo image is too large. Please upload an image under 250 KB.")
    b64_payload = val[len(matched_prefix):]
    try:
        raw_bytes = base64.b64decode(b64_payload, validate=True)
    except Exception as exc:
        raise ValueError("Logo image data is corrupted or invalid.") from exc
    if len(raw_bytes) > MAX_ORG_LOGO_RAW_BYTES:
        raise ValueError("Logo image exceeds the 250 KB size limit.")
    detected_mime = _detect_safe_image_mime(raw_bytes)
    if not detected_mime:
        raise ValueError("Unsupported or spoofed image file. Only PNG, JPEG, and WebP are allowed.")
    clean_b64 = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{detected_mime};base64,{clean_b64}"


def uploaded_logo_file_to_data_url(uploaded_file):
    """Read and validate an uploaded Django file and return a safe raster data URL."""
    # TODO(security): Integrate antivirus/CDR scanning for uploaded company logos in production.
    if uploaded_file is None:
        return ""
    if getattr(uploaded_file, "size", 0) > MAX_ORG_LOGO_RAW_BYTES:
        raise ValueError("Logo image exceeds the 250 KB size limit.")
    raw_bytes = uploaded_file.read(MAX_ORG_LOGO_RAW_BYTES + 1)
    if len(raw_bytes) > MAX_ORG_LOGO_RAW_BYTES:
        raise ValueError("Logo image exceeds the 250 KB size limit.")
    detected_mime = _detect_safe_image_mime(raw_bytes)
    if not detected_mime:
        raise ValueError("Invalid logo file. Only PNG, JPEG, and WebP images are allowed.")
    clean_b64 = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{detected_mime};base64,{clean_b64}"


class CeleryTaskLog(models.Model):
    task_name = models.CharField(max_length=255)
    status = models.CharField(max_length=50)  # e.g., 'SUCCESS', 'FAILED', 'STARTED'
    message = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"public"."celery_task_log"'
        verbose_name = "Celery Task Log"
        verbose_name_plural = "Celery Task Logs"


class OrganizationMember(models.Model):
    ROLE_CHOICES = [
        ("OWNER", "Owner"),
        ("ADMIN", "Admin"),
        ("WAITER", "Waiter"),
        ("EDITOR", "Editor"),
        ("VIEWER", "Viewer"),
    ]

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="members"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="OWNER")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"account_data"."organization_member"'
        unique_together = [("organization", "user")]

    def __str__(self):
        return f"{self.user.username} ({self.role}) - {self.organization.name}"


class OrganizationInvite(models.Model):
    ROLE_CHOICES = [
        ("OWNER", "Owner"),
        ("ADMIN", "Admin"),
        ("WAITER", "Waiter"),
        ("EDITOR", "Editor"),
        ("VIEWER", "Viewer"),
    ]

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="invites"
    )
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="EDITOR")
    token = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_invites",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = '"account_data"."organization_invite"'

    def is_expired(self):
        return timezone.now() > self.expires_at

    def is_pending(self):
        return self.accepted_at is None and not self.is_expired()

    def __str__(self):
        return f"Invite for {self.email} to {self.organization.name} ({self.role})"


def get_active_organization(user, request=None, require_header=False):
    if not user or not user.is_authenticated:
        return None

    from django.db.models import Q

    # 1. Header or query param lookup
    org_id = None
    if request:
        org_id = request.META.get("HTTP_X_ORGINAZATION_ID") or request.META.get(
            "HTTP_X_ORGANIZATION_ID"
        )
        if not org_id and hasattr(request, "headers"):
            org_id = request.headers.get("x-orginazation-id") or request.headers.get(
                "x-organization-id"
            )
        if not org_id and hasattr(request, "query_params"):
            org_id = request.query_params.get("organization_id")

    if org_id:
        try:
            org_id_int = int(org_id)
            member = (
                OrganizationMember.objects.filter(
                    organization_id=org_id_int,
                    organization__archive=False,
                    user=user,
                )
                .select_related("organization")
                .first()
            )
            if member:
                return member.organization
            return None
        except (ValueError, TypeError):
            return None

    if require_header:
        return None

    # 2. Check user.active_organization (must NOT be archived)
    if (
        getattr(user, "active_organization", None)
        and not user.active_organization.archive
    ):
        if OrganizationMember.objects.filter(
            organization=user.active_organization, user=user
        ).exists():
            return user.active_organization
        if (
            user.active_organization.user_id == user.id
            or user.active_organization.created_by_id == user.id
        ):
            OrganizationMember.objects.get_or_create(
                organization=user.active_organization,
                user=user,
                defaults={"role": "OWNER"},
            )
            return user.active_organization

    # 3. Check membership records with non-archived organizations
    membership = (
        OrganizationMember.objects.filter(
            user=user,
            organization__archive=False,
        )
        .select_related("organization")
        .first()
    )
    if membership:
        user.active_organization = membership.organization
        user.save(update_fields=["active_organization"])
        return membership.organization

    # 4. Check owned / created non-archived organizations
    org = Organization.objects.filter(
        Q(user=user) | Q(created_by=user),
        archive=False,
    ).first()
    if org:
        OrganizationMember.objects.get_or_create(
            organization=org, user=user, defaults={"role": "OWNER"}
        )
        user.active_organization = org
        user.save(update_fields=["active_organization"])
        return org

    # If all organizations are archived / none exist
    if getattr(user, "active_organization", None):
        user.active_organization = None
        user.save(update_fields=["active_organization"])
    return None


def get_organization_associated_emails(organization):
    """
    Returns a deduplicated list of all valid email addresses associated with an organization:
    - Organization's direct email (organization.email)
    - Organization owner's account email (organization.user.email)
    - Organization creator's account email (organization.created_by.email)
    - All active organization members' account emails (member.user.email)
    - All accepted invitation emails (invite.email for accepted invites)
    """
    emails = []
    if not organization:
        return emails

    # 1. Direct email on Organization model
    if organization.email and "@" in str(organization.email):
        emails.append(str(organization.email).strip())

    # 2. Organization owner's email
    if (
        organization.user
        and organization.user.email
        and "@" in str(organization.user.email)
    ):
        emails.append(str(organization.user.email).strip())

    # 3. Organization creator's email
    if (
        organization.created_by
        and organization.created_by.email
        and "@" in str(organization.created_by.email)
    ):
        emails.append(str(organization.created_by.email).strip())

    # 4. Organization members' emails
    try:
        members = organization.members.select_related("user").all()
        for member in members:
            if member.user and member.user.email and "@" in str(member.user.email):
                emails.append(str(member.user.email).strip())
    except Exception:
        pass

    # 5. Accepted invitation emails (specifically including invitation accepted emails)
    try:
        accepted_invites = organization.invites.filter(accepted_at__isnull=False)
        for invite in accepted_invites:
            if invite.email and "@" in str(invite.email):
                emails.append(str(invite.email).strip())
    except Exception:
        pass

    # Deduplicate while preserving case-insensitive uniqueness and original casing
    seen = set()
    unique_emails = []
    for email in emails:
        norm = email.lower()
        if norm not in seen:
            seen.add(norm)
            unique_emails.append(email)

    return unique_emails


def get_organization_admin_emails(organization, fallback_email=None):
    """
    Returns a deduplicated list of all valid email addresses for every ADMIN / OWNER
    of the given organization (supporting 3+ admins per organization).
    Includes:
    - All OrganizationMember users with role in ("OWNER", "ADMIN")
    - Organization's direct email (organization.email)
    - Organization owner's account email (organization.user.email)
    - Organization creator's account email (organization.created_by.email)
    - Optional fallback_email (e.g., requesting user's email)
    """
    emails = []
    if organization:
        try:
            admin_members = (
                organization.members.filter(role__in=("OWNER", "ADMIN"))
                .select_related("user")
                .all()
            )
            for member in admin_members:
                if member.user and member.user.email and "@" in str(member.user.email):
                    emails.append(str(member.user.email).strip())
        except Exception:
            pass

        if organization.email and "@" in str(organization.email):
            emails.append(str(organization.email).strip())

        if (
            organization.user
            and organization.user.email
            and "@" in str(organization.user.email)
        ):
            emails.append(str(organization.user.email).strip())

        if (
            organization.created_by
            and organization.created_by.email
            and "@" in str(organization.created_by.email)
        ):
            emails.append(str(organization.created_by.email).strip())

    if fallback_email and "@" in str(fallback_email):
        emails.append(str(fallback_email).strip())

    seen = set()
    unique_emails = []
    for email in emails:
        norm = email.lower()
        if norm not in seen:
            seen.add(norm)
            unique_emails.append(email)
    return unique_emails


class Draft(models.Model):
    FORM_TYPE_CHOICES = [
        ("invoice", "Invoice"),
        ("order", "Order"),
        ("expense", "Expense"),
        ("purchase", "Purchase"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="drafts",
    )
    organization = models.ForeignKey(
        "Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="account_drafts",
    )
    form_type = models.CharField(max_length=20, choices=FORM_TYPE_CHOICES)
    form_data = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"account_data"."draft"'
        unique_together = [("user", "organization", "form_type")]

    def __str__(self):
        return f"Draft({self.form_type}) - {self.user}"


class Feedback(models.Model):
    FEEDBACK_TYPES = [
        ("question", "Question"),
        ("feedback", "Feedback"),
    ]
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="user_feedbacks",
        null=True,
        blank=True,
    )
    feedback_type = models.CharField(max_length=20, choices=FEEDBACK_TYPES)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"public"."feedback"'
        verbose_name = "Feedback"
        verbose_name_plural = "Feedbacks"

    def __str__(self):
        return (
            f"{self.feedback_type} by {self.user or 'Anonymous'} at {self.created_at}"
        )


class FCMDeviceToken(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fcm_tokens"
    )
    token = models.TextField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"public"."fcm_device_token"'
        verbose_name = "FCM Device Token"
        verbose_name_plural = "FCM Device Tokens"

    def __str__(self):
        return f"Token for {self.user.username}"
