import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0016_remove_user_unique_email_username_and_more'),
    ]

    operations = [
        migrations.RenameField(
            model_name='draft',
            old_name='port',
            new_name='organization',
        ),
        migrations.AlterField(
            model_name='draft',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='account_drafts', to='account.organization'),
        ),
        migrations.AlterUniqueTogether(
            name='draft',
            unique_together={('user', 'organization', 'form_type')},
        ),
    ]
