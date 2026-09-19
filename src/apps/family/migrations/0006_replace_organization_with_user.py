import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def drop_old_familybudget_unique_together(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(
            """
            DO $$
            DECLARE
                r RECORD;
            BEGIN
                FOR r IN (
                    SELECT tc.constraint_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.table_schema = kcu.table_schema
                    WHERE tc.table_name = 'family_budget'
                      AND tc.constraint_type = 'UNIQUE'
                      AND kcu.column_name = 'organization_id'
                ) LOOP
                    EXECUTE 'ALTER TABLE "family_data"."family_budget" DROP CONSTRAINT IF EXISTS ' || quote_ident(r.constraint_name);
                END LOOP;

                FOR r IN (
                    SELECT indexname
                    FROM pg_indexes
                    WHERE tablename = 'family_budget'
                      AND indexdef LIKE '%%organization_id%%'
                ) LOOP
                    EXECUTE 'DROP INDEX IF EXISTS "family_data".' || quote_ident(r.indexname);
                END LOOP;
            END $$;
            """
        )


def add_new_familybudget_unique_together(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.table_schema = kcu.table_schema
                    WHERE tc.table_name = 'family_budget'
                      AND tc.constraint_type = 'UNIQUE'
                      AND kcu.column_name = 'user_id'
                ) THEN
                    ALTER TABLE "family_data"."family_budget"
                    ADD CONSTRAINT "family_budget_user_id_month_category_uniq"
                    UNIQUE ("user_id", "month", "category");
                END IF;
            END $$;
            """
        )


def drop_organization_columns(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(
            """
            ALTER TABLE "family_data"."family_member" DROP COLUMN IF EXISTS "organization_id" CASCADE;
            ALTER TABLE "family_data"."family_transaction" DROP COLUMN IF EXISTS "organization_id" CASCADE;
            ALTER TABLE "family_data"."family_investment" DROP COLUMN IF EXISTS "organization_id" CASCADE;
            ALTER TABLE "family_data"."family_budget" DROP COLUMN IF EXISTS "organization_id" CASCADE;
            ALTER TABLE "family_data"."family_category" DROP COLUMN IF EXISTS "organization_id" CASCADE;
            """
        )


def populate_user_from_created_by(apps, schema_editor):
    """
    Copy created_by → user for models that have it.
    Rows with created_by=None get the first superuser as a fallback.
    FamilyCategory has no created_by, so its rows remain user=None (global defaults).
    """
    User = apps.get_model(settings.AUTH_USER_MODEL)
    fallback_user = User.objects.filter(is_superuser=True).first()

    for model_name in ("FamilyMember", "FamilyTransaction", "FamilyInvestment", "FamilyBudget"):
        Model = apps.get_model("family", model_name)
        for obj in Model.objects.filter(user__isnull=True):
            obj.user = obj.created_by or fallback_user
            if obj.user:
                obj.save(update_fields=["user"])


class Migration(migrations.Migration):

    dependencies = [
        ("family", "0005_reorganize_family_schema"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ----------------------------------------------------------------
        # Step 1: Remove old unique_together that references organization
        # ----------------------------------------------------------------
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(drop_old_familybudget_unique_together, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AlterUniqueTogether(
                    name="familybudget",
                    unique_together=set(),
                ),
            ],
        ),

        # ----------------------------------------------------------------
        # Step 2: Add nullable user FK to all models
        # ----------------------------------------------------------------
        migrations.AddField(
            model_name="familymember",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_members",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="familytransaction",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_transactions",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="familyinvestment",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_investments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="familybudget",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_budgets",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        # FamilyCategory: user stays nullable (global defaults have user=None)
        migrations.AddField(
            model_name="familycategory",
            name="user",
            field=models.ForeignKey(
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_categories",
                to=settings.AUTH_USER_MODEL,
            ),
        ),

        # ----------------------------------------------------------------
        # Step 3: Data migration — populate user from created_by
        # ----------------------------------------------------------------
        migrations.RunPython(populate_user_from_created_by, migrations.RunPython.noop),

        # ----------------------------------------------------------------
        # Step 4: Remove organization FK from all models
        # ----------------------------------------------------------------
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(drop_organization_columns, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.RemoveField(model_name="familymember", name="organization"),
                migrations.RemoveField(model_name="familytransaction", name="organization"),
                migrations.RemoveField(model_name="familyinvestment", name="organization"),
                migrations.RemoveField(model_name="familybudget", name="organization"),
                migrations.RemoveField(model_name="familycategory", name="organization"),
            ],
        ),

        # ----------------------------------------------------------------
        # Step 5: Make user non-nullable where required
        #         (FamilyCategory stays nullable for global defaults)
        # ----------------------------------------------------------------
        migrations.AlterField(
            model_name="familymember",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_members",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="familytransaction",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_transactions",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="familyinvestment",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_investments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="familybudget",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="family_budgets",
                to=settings.AUTH_USER_MODEL,
            ),
        ),

        # ----------------------------------------------------------------
        # Step 6: Restore unique_together using user instead of organization
        # ----------------------------------------------------------------
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(add_new_familybudget_unique_together, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AlterUniqueTogether(
                    name="familybudget",
                    unique_together={("user", "month", "category")},
                ),
            ],
        ),
    ]


