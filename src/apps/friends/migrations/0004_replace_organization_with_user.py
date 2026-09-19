from typing import ClassVar

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def populate_user_from_created_by(apps, schema_editor):
    """
    Copy created_by → user for all friends models.
    Rows with created_by=None fall back to the first superuser.
    """
    User = apps.get_model(settings.AUTH_USER_MODEL)
    fallback_user = User.objects.filter(is_superuser=True).first()

    for model_name in ("FriendGroup", "FriendMember", "FriendExpense", "FriendSettlement"):
        Model = apps.get_model("friends", model_name)
        for obj in Model.objects.filter(user__isnull=True):
            obj.user = obj.created_by or fallback_user
            if obj.user:
                obj.save(update_fields=["user"])


class Migration(migrations.Migration):

    dependencies: ClassVar[list] = [
        ("friends", "0003_alter_friendexpense_group"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations: ClassVar[list] = [
        # ----------------------------------------------------------------
        # Step 1: Add nullable user FK to all models
        # ----------------------------------------------------------------
        migrations.AddField(
            model_name="friendgroup",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_groups",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="friendmember",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_members",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="friendexpense",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_expenses",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="friendsettlement",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_settlements",
                to=settings.AUTH_USER_MODEL,
            ),
        ),

        # ----------------------------------------------------------------
        # Step 2: Data migration — populate user from created_by
        # ----------------------------------------------------------------
        migrations.RunPython(populate_user_from_created_by, migrations.RunPython.noop),

        # ----------------------------------------------------------------
        # Step 3: Remove organization FK from all models
        # ----------------------------------------------------------------
        migrations.RemoveField(model_name="friendgroup", name="organization"),
        migrations.RemoveField(model_name="friendmember", name="organization"),
        migrations.RemoveField(model_name="friendexpense", name="organization"),
        migrations.RemoveField(model_name="friendsettlement", name="organization"),

        # ----------------------------------------------------------------
        # Step 4: Make user non-nullable
        # ----------------------------------------------------------------
        migrations.AlterField(
            model_name="friendgroup",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_groups",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="friendmember",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_members",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="friendexpense",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_expenses",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="friendsettlement",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="friend_settlements",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
