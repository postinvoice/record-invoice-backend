from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0023_user_first_name_user_last_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="profile_picture",
            field=models.URLField(blank=True, max_length=1024, null=True),
        ),
    ]
