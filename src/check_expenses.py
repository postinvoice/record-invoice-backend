import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'record_invoice.settings')
django.setup()

from apps.organization.expense.models import Expense

for e in Expense.objects.all().order_by('-id')[:5]:
    print(f"ID: {e.id}, Name: '{e.name}', Title: '{e.title}', Items: ?, Price: {e.price}")
