import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def populate_income_user_and_email(apps, schema_editor):
    FamilyIncome = apps.get_model('family', 'FamilyIncome')
    FamilyMember = apps.get_model('family', 'FamilyMember')
    try:
        user_app, user_model = settings.AUTH_USER_MODEL.split('.')
        User = apps.get_model(user_app, user_model)
    except Exception:
        User = None

    for inc in FamilyIncome.objects.all():
        updated = False
        if getattr(inc, 'created_by_id', None):
            inc.user_id = inc.created_by_id
            if User:
                u = User.objects.filter(id=inc.created_by_id).first()
                if u and getattr(u, 'email', None):
                    inc.email = u.email.strip()
            updated = True
        elif getattr(inc, 'received_by_id', None):
            fm = FamilyMember.objects.filter(id=inc.received_by_id).first()
            if fm:
                if getattr(fm, 'user_id', None) and not getattr(inc, 'user_id', None):
                    inc.user_id = fm.user_id
                    updated = True
                elif getattr(fm, 'member_user_id', None) and not getattr(inc, 'user_id', None):
                    inc.user_id = fm.member_user_id
                    updated = True
                if getattr(fm, 'email', None) and not getattr(inc, 'email', None):
                    inc.email = fm.email.strip()
                    updated = True
        if updated:
            inc.save()


class Migration(migrations.Migration):

    dependencies = [
        ('family', '0019_alter_family_created_by'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='familyincome',
            name='email',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name='familyincome',
            name='user',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='family_incomes',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(populate_income_user_and_email, reverse_code=migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='familyincome',
            name='received_by',
        ),
    ]
