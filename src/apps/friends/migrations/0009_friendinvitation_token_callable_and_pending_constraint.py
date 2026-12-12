from django.db import migrations, models

import apps.friends.models


def _update_invitation_constraints_forwards(apps, schema_editor):
    """Safely replace the old (group_id, email, status) unique constraint with a
    partial unique index on PENDING invitations.

    Uses pg_catalog directly on PostgreSQL because Django's AlterUniqueTogether
    cannot introspect constraints on schema-qualified db_table names
    ('"friends_data"."friend_invitation"').
    """
    vendor = schema_editor.connection.vendor
    if vendor == "postgresql":
        with schema_editor.connection.cursor() as cursor:
            # Drop any existing UNIQUE constraint on (group_id, email, status)
            cursor.execute(
                """
                DO $$
                DECLARE
                    r RECORD;
                BEGIN
                    FOR r IN
                        SELECT con.conname
                        FROM pg_constraint con
                        JOIN pg_class rel ON rel.oid = con.conrelid
                        JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                        WHERE nsp.nspname = 'friends_data'
                          AND rel.relname = 'friend_invitation'
                          AND con.contype = 'u'
                          AND (
                              SELECT array_agg(att.attname::text ORDER BY att.attname)
                              FROM unnest(con.conkey) AS k(attnum)
                              JOIN pg_attribute att
                                ON att.attrelid = rel.oid AND att.attnum = k.attnum
                          ) = ARRAY['email', 'group_id', 'status']
                    LOOP
                        EXECUTE format(
                            'ALTER TABLE "friends_data"."friend_invitation" DROP CONSTRAINT IF EXISTS %I',
                            r.conname
                        );
                    END LOOP;
                END
                $$;
                """
            )
            # Create the partial unique index idempotently
            cursor.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uniq_pending_friend_invitation
                ON "friends_data"."friend_invitation" (group_id, email)
                WHERE status = 'PENDING';
                """
            )
    else:
        # SQLite / other test backends
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uniq_pending_friend_invitation
                ON "friends_data"."friend_invitation" (group_id, email)
                WHERE status = 'PENDING';
                """
            )


def _update_invitation_constraints_backwards(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        if schema_editor.connection.vendor == "postgresql":
            cursor.execute(
                'DROP INDEX IF EXISTS "friends_data".uniq_pending_friend_invitation;'
            )
        else:
            cursor.execute("DROP INDEX IF EXISTS uniq_pending_friend_invitation;")


class Migration(migrations.Migration):
    """
    * Give every invitation a unique, random token (the previous literal default
      made every invitation after the first one fail the unique constraint).
    * Replace unique_together(group, email, status) with a constraint that only
      covers PENDING invitations, so people can be re-invited after an
      invitation has expired / been accepted / rejected.
    """

    dependencies = [
        ("friends", "0008_alter_friendinvitation_token"),
    ]

    operations = [
        migrations.AlterField(
            model_name="friendinvitation",
            name="token",
            field=models.CharField(
                default=apps.friends.models.generate_invitation_token,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    _update_invitation_constraints_forwards,
                    _update_invitation_constraints_backwards,
                ),
            ],
            state_operations=[
                migrations.AlterUniqueTogether(
                    name="friendinvitation",
                    unique_together=set(),
                ),
                migrations.AddConstraint(
                    model_name="friendinvitation",
                    constraint=models.UniqueConstraint(
                        condition=models.Q(status="PENDING"),
                        fields=("group", "email"),
                        name="uniq_pending_friend_invitation",
                    ),
                ),
            ],
        ),
    ]
