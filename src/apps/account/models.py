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
    def create_user(self, username, password=None, email=None, name=None, **kwargs):
        """Creates and saves the NORMAL user with the given email, name and password"""
        # user = self.model(
        #     username=self.normalize_email(email),
        #     name=name,
        # )
        # user = User(username=username)
        user = self.model(
            username=username, password=password, email=email, name=name, **kwargs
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
        ("Food", "Food"),
        ("Clothing", "Clothing"),
        ("Food/Grains", "Food / Grains"),
        ("Clothing/Dress", "Clothing / Dress"),
        ("General Retail", "General Retail"),
        ("Services", "Services"),
        ("Other", "Other"),
    ]

    username = models.TextField(unique=True)
    email = models.EmailField(null=True, blank=True)
    name = models.TextField()
    address = models.TextField(null=True, blank=True)
    organization_name = models.TextField(null=True, blank=True)
    business_category = models.CharField(
        max_length=50,
        choices=BUSINESS_CATEGORY_CHOICES,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    is_admin = models.BooleanField(default=False)
    created_at = models.DateField(auto_now_add=True)
    is_varified = models.BooleanField(default=False)
    otp = models.IntegerField(null=True)
    updated_at = models.DateField(auto_now=True)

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
            models.UniqueConstraint(fields=["email", "username"], name="unique_email_username")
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
        user = authenticate(username=username, password=password)
        if not user:
            raise serializers.ValidationError("Invalid credentials.")

        attrs["user"] = user
        return attrs


class UserToken(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tokens"
    )
    token = models.CharField(max_length=255)
    access_token = models.CharField(max_length=255, null=True, blank=True)
    refresh_token = models.CharField(max_length=255, null=True, blank=True)
    device_info = models.CharField(max_length=255, blank=True, null=True)
    expiry_time = models.DateTimeField(null=True, blank=True, unique=True)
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


class UserPortfolio(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="portfolios",
    )
    name = models.CharField(max_length=255, default="Default Portfolio")
    organization_name = models.TextField(null=True, blank=True)
    business_category = models.CharField(
        max_length=50,
        choices=User.BUSINESS_CATEGORY_CHOICES,
        null=True,
        blank=True,
    )
    email = models.EmailField(null=True, blank=True)
    pin = models.CharField(max_length=4, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    is_initial_default = models.BooleanField(default=False)
    is_varified = models.BooleanField(default=False)
    archive = models.BooleanField(default=False)

    class Meta:
        db_table = '"account_data"."user_protfolio"'

    def __str__(self):
        return f"{self.name} ({self.user.username})"


def get_active_portfolio(user):
    portfolio = UserPortfolio.objects.filter(user=user, is_default=True, archive=False).first()
    if not portfolio:
        portfolio = UserPortfolio.objects.filter(user=user, archive=False).first()
        if portfolio:
            portfolio.is_default = True
            portfolio.save()
        else:
            portfolio = None
    return portfolio



class Draft(models.Model):
    FORM_TYPE_CHOICES = [
        ('invoice', 'Invoice'),
        ('order', 'Order'),
        ('expense', 'Expense'),
        ('purchase', 'Purchase'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='drafts',
    )
    port = models.ForeignKey(
        "UserPortfolio",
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
        unique_together = [('user', 'port', 'form_type')]

    def __str__(self):
        return f"Draft({self.form_type}) - {self.user}"


class Feedback(models.Model):
    FEEDBACK_TYPES = [
        ("question", "Question"),
        ("feedback", "Feedback"),
    ]
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="user_feedbacks", null=True, blank=True
    )
    feedback_type = models.CharField(max_length=20, choices=FEEDBACK_TYPES)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"public"."feedback"'
        verbose_name = "Feedback"
        verbose_name_plural = "Feedbacks"

    def __str__(self):
        return f"{self.feedback_type} by {self.user or 'Anonymous'} at {self.created_at}"