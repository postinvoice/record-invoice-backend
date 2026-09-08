import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0017_rename_port_draft_organization_and_more'),
        ('finance', '0007_add_default_liability_categories'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='liabilitycategory',
            name='unique_liability_category_per_port',
        ),
        migrations.RemoveConstraint(
            model_name='party',
            name='unique_party',
        ),
        migrations.RenameField(
            model_name='liability',
            old_name='port',
            new_name='organization',
        ),
        migrations.RenameField(
            model_name='liabilitycategory',
            old_name='port',
            new_name='organization',
        ),
        migrations.RenameField(
            model_name='party',
            old_name='port',
            new_name='organization',
        ),
        migrations.AlterField(
            model_name='liability',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='finance_liabilities', to='account.organization'),
        ),
        migrations.AlterField(
            model_name='liabilitycategory',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='liability_categories', to='account.organization'),
        ),
        migrations.AlterField(
            model_name='party',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='finance_parties', to='account.organization'),
        ),
        migrations.AddConstraint(
            model_name='liabilitycategory',
            constraint=models.UniqueConstraint(fields=('user', 'organization', 'name'), name='unique_liability_category_per_port'),
        ),
        migrations.AddConstraint(
            model_name='party',
            constraint=models.UniqueConstraint(fields=('name', 'email', 'phone', 'address', 'organization'), name='unique_party'),
        ),
    ]
