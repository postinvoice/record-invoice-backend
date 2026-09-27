from django.db import migrations

def populate_scraped_hotels(apps, schema_editor):
    pass

def reverse_populate(apps, schema_editor):
    pass

class Migration(migrations.Migration):

    dependencies = [
        ('tourism', '0002_tourismplace_userlocationtrack'),
    ]

    operations = [
        migrations.RunPython(populate_scraped_hotels, reverse_code=reverse_populate),
    ]
