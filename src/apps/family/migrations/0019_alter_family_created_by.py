import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('family', '0018_familymember_member_user'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='family',
            name='created_by',
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='families_created',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
