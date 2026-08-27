from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0008_alter_user_email_user_unique_email_username'),
    ]

    operations = [
        migrations.RunSQL(
            sql='ALTER TABLE "account_data"."user" DROP CONSTRAINT IF EXISTS "user_email_54dc62b2_uniq";',
            reverse_sql='ALTER TABLE "account_data"."user" ADD CONSTRAINT "user_email_54dc62b2_uniq" UNIQUE ("email");'
        ),
    ]
