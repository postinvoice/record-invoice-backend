"""
apps/tourism/models.py

Tourism shared-account models for HimalayaPass / Record Invoice platform.

A "Tourism" account is a shared workspace that family members, friends, or
organisation members can all belong to together.  It extends the existing
`Organization` concept with tourism-specific metadata and its own membership
+ invitation tables, keeping the same email-based (Gmail / Resend) invite
pattern that the rest of the platform uses.
"""

import uuid
from django.db import models
from django.conf import settings
from django.utils import timezone


# ---------------------------------------------------------------------------
# Choices
# ---------------------------------------------------------------------------

class TourismAccountType(models.TextChoices):
    INDIVIDUAL   = "INDIVIDUAL",   "Individual Traveller"
    FAMILY       = "FAMILY",       "Family Group"
    FRIENDS      = "FRIENDS",      "Friends / Travel Circle"
    ORGANIZATION = "ORGANIZATION", "Organization / Agency"
    MIXED        = "MIXED",        "Mixed (Family + Friends + Org)"


class TourismMemberRole(models.TextChoices):
    OWNER   = "OWNER",   "Owner / Organizer"
    ADMIN   = "ADMIN",   "Admin"
    MEMBER  = "MEMBER",  "Member"
    VIEWER  = "VIEWER",  "Viewer (Read-only)"


class TrekSpecialization(models.TextChoices):
    EBC      = "EBC",      "Everest Base Camp & Kala Patthar"
    ABC      = "ABC",      "Annapurna Base Camp"
    TILICHO  = "TILICHO",  "Tilicho Lake & Thorong La"
    MARDI    = "MARDI",    "Mardi Himal Ridge Trek"
    LANGTANG = "LANGTANG", "Langtang Valley & Kyanjin Gompa"
    MANASLU  = "MANASLU",  "Manaslu Circuit"
    GENERAL  = "GENERAL",  "General Trekking / Multi-Region"


# ---------------------------------------------------------------------------
# TourismAccount  –  the shared workspace
# ---------------------------------------------------------------------------

class TourismAccount(models.Model):
    """
    A shared tourism account that can be joined by family members, friends,
    or organisation staff.  Think of it like an `Organization` but scoped
    to travel / trekking activities.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Owner / creator
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tourism_accounts_created",
    )

    # Optionally linked to an existing Organisation record
    organization = models.OneToOneField(
        "account.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tourism_account",
        help_text="Link to existing organisation workspace (optional).",
    )

    # Core identity
    name          = models.CharField(max_length=255)
    description   = models.TextField(null=True, blank=True)
    account_type  = models.CharField(
        max_length=20,
        choices=TourismAccountType.choices,
        default=TourismAccountType.MIXED,
    )

    # NTB / agency details (for ORGANIZATION type)
    ntb_license_number   = models.CharField(max_length=80, null=True, blank=True)
    taan_registered      = models.BooleanField(default=False)
    agency_pan_number    = models.CharField(max_length=30, null=True, blank=True)

    # Contact
    email          = models.EmailField(null=True, blank=True)
    phone_primary  = models.CharField(max_length=30, null=True, blank=True)
    website        = models.URLField(null=True, blank=True)
    address        = models.CharField(max_length=255, null=True, blank=True)
    city           = models.CharField(max_length=100, null=True, blank=True)
    country        = models.CharField(max_length=100, default="Nepal")

    # Trekking specializations stored as a list of TrekSpecialization values
    specializations = models.JSONField(
        default=list,
        help_text='e.g. ["EBC", "ABC", "MANASLU"]',
    )

    # Visibility & status
    is_verified = models.BooleanField(default=False)
    is_active   = models.BooleanField(default=True)
    archive     = models.BooleanField(default=False)

    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"tourism_data"."tourism_account"'
        ordering = ["-created_at"]
        verbose_name = "Tourism Account"
        verbose_name_plural = "Tourism Accounts"

    def __str__(self):
        return f"{self.name} [{self.get_account_type_display()}]"


# ---------------------------------------------------------------------------
# TourismMember  –  who belongs to the shared account
# ---------------------------------------------------------------------------

class TourismMember(models.Model):
    """
    Represents a user's membership in a TourismAccount.
    The `source_type` field records how the member joined (family, friends,
    organisation, or directly invited).
    """

    SOURCE_CHOICES = [
        ("FAMILY",       "Family Member"),
        ("FRIENDS",      "Friend / Travel Buddy"),
        ("ORGANIZATION", "Organisation Staff"),
        ("DIRECT",       "Direct Invite"),
    ]

    tourism_account = models.ForeignKey(
        TourismAccount,
        on_delete=models.CASCADE,
        related_name="members",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tourism_memberships",
    )
    role = models.CharField(
        max_length=20,
        choices=TourismMemberRole.choices,
        default=TourismMemberRole.MEMBER,
    )
    source_type = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="DIRECT",
        help_text="How this member joined the tourism account.",
    )
    # Optional free-text nickname / display name within this account
    display_name  = models.CharField(max_length=120, null=True, blank=True)
    phone         = models.CharField(max_length=30, null=True, blank=True)
    # Travel-specific extras
    passport_number  = models.CharField(max_length=50, null=True, blank=True)
    nationality      = models.CharField(max_length=100, null=True, blank=True)
    insurance_policy = models.CharField(max_length=100, null=True, blank=True)
    notes            = models.TextField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"tourism_data"."tourism_member"'
        unique_together = [("tourism_account", "user")]
        ordering = ["-created_at"]
        verbose_name = "Tourism Member"
        verbose_name_plural = "Tourism Members"

    def __str__(self):
        return (
            f"{self.user.username} ({self.get_role_display()}) "
            f"→ {self.tourism_account.name}"
        )


# ---------------------------------------------------------------------------
# TourismInvite  –  email-based invite (uses Django send_mail / Gmail)
# ---------------------------------------------------------------------------

class TourismInvite(models.Model):
    """
    Email invitation to join a TourismAccount.
    Uses the same send_mail (Gmail / Resend) pattern as OrganizationInvite.
    """

    ROLE_CHOICES = TourismMemberRole.choices

    STATUS_CHOICES = [
        ("PENDING",  "Pending"),
        ("ACCEPTED", "Accepted"),
        ("EXPIRED",  "Expired"),
        ("REVOKED",  "Revoked"),
    ]

    tourism_account = models.ForeignKey(
        TourismAccount,
        on_delete=models.CASCADE,
        related_name="invites",
    )
    email       = models.EmailField()
    role        = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=TourismMemberRole.MEMBER,
    )
    token       = models.CharField(max_length=64, unique=True)
    invited_by  = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tourism_invites_sent",
    )
    status      = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )
    message     = models.TextField(null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    expires_at  = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = '"tourism_data"."tourism_invite"'
        ordering = ["-created_at"]
        verbose_name = "Tourism Invite"
        verbose_name_plural = "Tourism Invites"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def is_expired(self):
        return timezone.now() > self.expires_at

    def is_pending(self):
        return self.status == "PENDING" and not self.is_expired()

    def __str__(self):
        return (
            f"Invite for {self.email} → {self.tourism_account.name} "
            f"[{self.status}]"
        )


# ---------------------------------------------------------------------------
# TourismExpense  –  shared expense tracker for the group
# ---------------------------------------------------------------------------

class TourismExpense(models.Model):
    """
    A travel expense recorded against a TourismAccount so that members can
    track costs (flights, permits, gear rental, lodge fees, guide fees, etc.)
    """

    CATEGORY_CHOICES = [
        ("PERMIT",      "Trekking Permits"),
        ("GUIDE",       "Guide / Porter Fees"),
        ("LODGE",       "Tea House / Lodge"),
        ("FOOD",        "Food & Beverages"),
        ("GEAR",        "Gear Rental"),
        ("TRANSPORT",   "Transport / Flights"),
        ("INSURANCE",   "Travel Insurance"),
        ("FOREX",       "Currency Exchange"),
        ("MEDICAL",     "Medical / Emergency"),
        ("OTHER",       "Other"),
    ]

    tourism_account = models.ForeignKey(
        TourismAccount,
        on_delete=models.CASCADE,
        related_name="expenses",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tourism_expenses_recorded",
    )
    paid_by_member = models.ForeignKey(
        TourismMember,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="expenses_paid",
    )

    title       = models.CharField(max_length=255)
    category    = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default="OTHER",
    )
    amount      = models.DecimalField(max_digits=15, decimal_places=2)
    currency    = models.CharField(max_length=3, default="NPR")
    expense_date = models.DateField()
    receipt_url  = models.URLField(null=True, blank=True)
    notes        = models.TextField(null=True, blank=True)
    is_shared    = models.BooleanField(
        default=True,
        help_text="True = visible to all members; False = private.",
    )

    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"tourism_data"."tourism_expense"'
        ordering = ["-expense_date", "-created_at"]
        verbose_name = "Tourism Expense"
        verbose_name_plural = "Tourism Expenses"

    def __str__(self):
        return f"{self.title} – {self.amount} {self.currency}"


# ---------------------------------------------------------------------------
# TourismPlace  –  Hotels, Tea Houses, Destinations, Checkpoints & Viewpoints
# ---------------------------------------------------------------------------

class TourismPlaceType(models.TextChoices):
    HOTEL         = "HOTEL",         "Hotel / Resort"
    TEA_HOUSE     = "TEA_HOUSE",     "Tea House & Lodge"
    DESTINATION   = "DESTINATION",   "Upcoming Destination / Settlement"
    VIEWPOINT     = "VIEWPOINT",     "Scenic Viewpoint / Summit"
    MEDICAL_POST  = "MEDICAL_POST",  "High Altitude Medical Post / Clinic"
    WATER_POINT   = "WATER_POINT",   "Clean Water Station / Rest Stop"
    CHECKPOINT    = "CHECKPOINT",    "TIMS / Permit Checkpoint"
    HOSPITAL      = "HOSPITAL",      "Hospital"
    BANK          = "BANK",          "Bank"
    ATM           = "ATM",           "ATM"
    PHARMACY      = "PHARMACY",      "Pharmacy"
    POLICE        = "POLICE",        "Police Station"
    FUEL          = "FUEL",          "Fuel Station"
    RESTAURANT    = "RESTAURANT",    "Restaurant"


class TourismPlace(models.Model):
    """
    Points of interest along trekking routes and nearby services: Hotels, Tea Houses, Destinations,
    Viewpoints, Hospitals, ATMs, Banks, Pharmacies, Police, Fuel stations, and Emergency Centers.
    """

    name         = models.CharField(max_length=255)
    place_type   = models.CharField(
        max_length=30,
        choices=TourismPlaceType.choices,
        default=TourismPlaceType.TEA_HOUSE,
    )
    sub_type     = models.CharField(max_length=100, null=True, blank=True)
    region       = models.CharField(
        max_length=100,
        default="Nepal",
        help_text="e.g. Annapurna Base Camp, Everest Base Camp, Langtang Valley, Manaslu, Kathmandu, Pokhara",
    )
    settlement   = models.CharField(
        max_length=150,
        null=True,
        blank=True,
        help_text="Village or settlement e.g. Namche Bazaar, Chhomrong, Deurali, Kyanjin Gompa",
    )
    city         = models.CharField(max_length=100, null=True, blank=True)
    district     = models.CharField(max_length=100, null=True, blank=True)
    address      = models.CharField(max_length=255, null=True, blank=True)
    elevation    = models.CharField(max_length=50, default="1,400 m", null=True, blank=True)
    latitude     = models.FloatField()
    longitude    = models.FloatField()

    phone        = models.CharField(max_length=50, null=True, blank=True)
    emergency_phone = models.CharField(max_length=50, null=True, blank=True)
    email        = models.EmailField(null=True, blank=True)
    website      = models.URLField(null=True, blank=True)
    opening_hours = models.CharField(max_length=150, null=True, blank=True)
    operator     = models.CharField(max_length=150, null=True, blank=True)
    network      = models.CharField(max_length=150, null=True, blank=True)
    wheelchair   = models.BooleanField(default=False)
    emergency    = models.BooleanField(default=False)

    price_range  = models.CharField(max_length=100, default="Rs 800 - 2,500 / night", null=True, blank=True)
    rating       = models.FloatField(default=4.8)

    has_wifi       = models.BooleanField(default=True)
    has_hot_shower = models.BooleanField(default=True)
    has_heating    = models.BooleanField(default=False)
    has_charging   = models.BooleanField(default=True)

    description  = models.TextField(null=True, blank=True)
    image_url    = models.URLField(null=True, blank=True)
    source       = models.CharField(max_length=50, default="manual")
    osm_id       = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    raw_tags     = models.JSONField(default=dict, blank=True)
    is_active    = models.BooleanField(default=True)

    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"tourism_data"."tourism_place"'
        ordering = ["region", "settlement", "name"]
        verbose_name = "Tourism Place"
        verbose_name_plural = "Tourism Places"

    def __str__(self):
        return f"{self.name} [{self.get_place_type_display()}] – {self.settlement}"


# ---------------------------------------------------------------------------
# UserLocationTrack – Track user's walk path & GPS history
# ---------------------------------------------------------------------------

class UserLocationTrack(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="location_tracks",
    )
    tourism_account = models.ForeignKey(
        TourismAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="location_tracks",
    )
    latitude    = models.FloatField()
    longitude   = models.FloatField()
    altitude    = models.FloatField(null=True, blank=True)
    speed       = models.FloatField(null=True, blank=True, help_text="Walking speed in m/s")
    heading     = models.FloatField(null=True, blank=True, help_text="Compass direction in degrees")
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = '"tourism_data"."user_location_track"'
        ordering = ["-recorded_at"]
        verbose_name = "User Location Track"
        verbose_name_plural = "User Location Tracks"

    def __str__(self):
        return f"{self.user.username} @ ({self.latitude:.4f}, {self.longitude:.4f}) [{self.recorded_at}]"


# ---------------------------------------------------------------------------
# TrekRoute  –  Trek routes & destinations populated via weekly web scraper
# ---------------------------------------------------------------------------

class TrekRoute(models.Model):
    code                 = models.CharField(max_length=30, unique=True)
    name                 = models.CharField(max_length=255)
    region               = models.CharField(max_length=150)
    start_point_name     = models.CharField(max_length=255, default="Trailhead")
    start_latitude       = models.FloatField(default=27.7154)
    start_longitude      = models.FloatField(default=85.3123)
    destination_name     = models.CharField(max_length=255)
    destination_elevation = models.CharField(max_length=50, default="4,000m")
    icon                 = models.CharField(max_length=50, default="landscape")
    description          = models.TextField(null=True, blank=True)
    is_active            = models.BooleanField(default=True)
    created_at           = models.DateTimeField(auto_now_add=True)
    updated_at           = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"tourism_data"."trek_route"'
        ordering = ["code"]
        verbose_name = "Trek Route"
        verbose_name_plural = "Trek Routes"

    def __str__(self):
        return f"{self.name} [{self.code}]"
