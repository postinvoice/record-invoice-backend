import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0016_remove_user_unique_email_username_and_more'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='ALTER TABLE IF EXISTS "account_data"."draft" RENAME COLUMN "port_id" TO "organization_id";',
                    reverse_sql='ALTER TABLE IF EXISTS "account_data"."draft" RENAME COLUMN "organization_id" TO "port_id";',
                ),
            ],
            state_operations=[
                migrations.RenameField(
                    model_name='draft',
                    old_name='port',
                    new_name='organization',
                ),
                migrations.AlterField(
                    model_name='draft',
                    name='organization',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='account_drafts', to='account.Organization'),
                ),
                migrations.AlterUniqueTogether(
                    name='draft',
                    unique_together={('user', 'organization', 'form_type')},
                ),
            ],
        ),
    ]
