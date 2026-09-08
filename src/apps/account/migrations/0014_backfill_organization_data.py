from django.db import migrations


def backfill_organization_data(apps, schema_editor):
    Organization = apps.get_model('account', 'Organization')
    OrganizationMember = apps.get_model('account', 'OrganizationMember')
    User = apps.get_model('account', 'User')

    # 1. Backfill created_by and OrganizationMember for existing organizations
    for org in Organization.objects.all():
        if not org.created_by_id and org.user_id:
            org.created_by_id = org.user_id
            org.save(update_fields=['created_by'])

        if org.user_id:
            OrganizationMember.objects.get_or_create(
                organization=org,
                user_id=org.user_id,
                defaults={'role': 'OWNER'}
            )

    # 2. Backfill active_organization for existing users
    for user in User.objects.all():
        if not user.active_organization_id:
            membership = OrganizationMember.objects.filter(user=user).first()
            if membership:
                user.active_organization_id = membership.organization_id
                user.save(update_fields=['active_organization'])
            else:
                org = Organization.objects.filter(user=user).first()
                if org:
                    OrganizationMember.objects.get_or_create(
                        organization=org,
                        user=user,
                        defaults={'role': 'OWNER'}
                    )
                    user.active_organization_id = org.id
                    user.save(update_fields=['active_organization'])


def reverse_backfill(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0013_rename_userportfolio_to_organization'),
    ]

    operations = [
        migrations.RunPython(backfill_organization_data, reverse_backfill),
    ]
