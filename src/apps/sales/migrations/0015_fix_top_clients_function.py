import os
from django.db import migrations


def load_sql_file(filename):
    migration_dir = os.path.dirname(os.path.dirname(__file__))
    sql_path = os.path.join(migration_dir, 'functions', filename)
    with open(sql_path, 'r', encoding='utf-8') as f:
        return f.read()


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0014_rename_port_invoiceproduct_organization_and_more'),
    ]

    operations = [
        migrations.RunSQL(load_sql_file('top_clients.sql')),
    ]