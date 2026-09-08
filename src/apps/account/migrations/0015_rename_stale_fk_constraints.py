"""
Migration: Rename stale FK constraint names left over from the
user_protfolio → organization table rename.

After renaming the table the PostgreSQL constraint names still contained
"user_prot" / "user_protfolio". This migration renames them to names that
reflect the current "organization" table so that:
  - The constraints are self-documenting.
  - Tools / ORMs that auto-derive constraint names from the model won't
    trip over the mismatched names.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0014_backfill_organization_data"),
    ]

    operations = [
        # 1. organization.created_by → user
        #    old: user_protfolio_created_by_id_4717dc05_fk_user_id
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization"
                        RENAME CONSTRAINT "user_protfolio_created_by_id_4717dc05_fk_user_id"
                        TO "organization_created_by_id_fk_user_id";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
            reverse_sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization"
                        RENAME CONSTRAINT "organization_created_by_id_fk_user_id"
                        TO "user_protfolio_created_by_id_4717dc05_fk_user_id";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
        ),

        # 2. organization_invite.organization_id → organization
        #    old: organization_invite_organization_id_7524c85c_fk_user_prot
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization_invite"
                        RENAME CONSTRAINT "organization_invite_organization_id_7524c85c_fk_user_prot"
                        TO "organization_invite_organization_id_fk_organization_id";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
            reverse_sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization_invite"
                        RENAME CONSTRAINT "organization_invite_organization_id_fk_organization_id"
                        TO "organization_invite_organization_id_7524c85c_fk_user_prot";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
        ),

        # 3. organization_member.organization_id → organization
        #    old: organization_member_organization_id_ca7d3ea8_fk_user_prot
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization_member"
                        RENAME CONSTRAINT "organization_member_organization_id_ca7d3ea8_fk_user_prot"
                        TO "organization_member_organization_id_fk_organization_id";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
            reverse_sql="""
                DO $$
                BEGIN
                    ALTER TABLE "account_data"."organization_member"
                        RENAME CONSTRAINT "organization_member_organization_id_fk_organization_id"
                        TO "organization_member_organization_id_ca7d3ea8_fk_user_prot";
                EXCEPTION
                    WHEN undefined_object THEN NULL;
                END $$;
            """,
        ),
    ]
