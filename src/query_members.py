import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from apps.family.models import FamilyMember
for m in FamilyMember.objects.all():
    print(m.id, m.name, m.relation, m.user.email)
