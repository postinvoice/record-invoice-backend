from django.db import migrations

def populate_trek_routes(apps, schema_editor):
    pass

def reverse_populate(apps, schema_editor):
    pass

class Migration(migrations.Migration):

    dependencies = [
        ('tourism', '0003_populate_scraped_hotels'),
    ]

    operations = [
        migrations.RunPython(populate_trek_routes, reverse_code=reverse_populate),
    ]
