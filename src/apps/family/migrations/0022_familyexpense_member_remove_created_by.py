from django.db import migrations, models
import django.db.models.deletion


def backfill_member(apps, schema_editor):
    FamilyExpense = apps.get_model("family", "FamilyExpense")
    FamilyMember = apps.get_model("family", "FamilyMember")
    for exp in FamilyExpense.objects.all():
        member_id = exp.paid_by_id
        if member_id is None and exp.created_by_id:
            fm = FamilyMember.objects.filter(
                family_id=exp.family_id, member_user_id=exp.created_by_id
            ).first() or FamilyMember.objects.filter(
                family_id=exp.family_id, user_id=exp.created_by_id, relation="HEAD"
            ).first()
            member_id = fm.id if fm else None
            if fm:
                exp.paid_by_id = fm.id
        if member_id:
            exp.member_id = member_id
            exp.save(update_fields=["member", "paid_by"])


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("family", "0021_familyinvestment_deduct_from_salary"),
    ]

    operations = [
        migrations.AddField(
            model_name="familyexpense",
            name="member",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="family_expenses",
                to="family.familymember",
            ),
        ),
        migrations.RunPython(backfill_member, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="familyexpense",
            name="created_by",
        ),
    ]
