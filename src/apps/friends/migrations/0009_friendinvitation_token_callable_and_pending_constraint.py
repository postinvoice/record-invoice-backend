from django.db import migrations, models

import apps.friends.models


class Migration(migrations.Migration):
    """
    * Give every invitation a unique, random token (the previous literal default
      made every invitation after the first one fail the unique constraint).
    * Replace unique_together(group, email, status) with a constraint that only
      covers PENDING invitations, so people can be re-invited after an
      invitation has expired / been accepted / rejected.
    """

    dependencies = [
        ("friends", "0008_alter_friendinvitation_token"),
    ]

    operations = [
        migrations.AlterField(
            model_name="friendinvitation",
            name="token",
            field=models.CharField(
                default=apps.friends.models.generate_invitation_token,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.AlterUniqueTogether(
            name="friendinvitation",
            unique_together=set(),
        ),
        migrations.AddConstraint(
            model_name="friendinvitation",
            constraint=models.UniqueConstraint(
                condition=models.Q(status="PENDING"),
                fields=("group", "email"),
                name="uniq_pending_friend_invitation",
            ),
        ),
    ]
