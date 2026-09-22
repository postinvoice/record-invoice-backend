from django.db import migrations


def migrate_family_and_friends_data(apps, schema_editor):
    Organization = apps.get_model("account", "Organization")
    OrganizationMember = apps.get_model("account", "OrganizationMember")
    Family = apps.get_model("family", "Family")
    FamilyMember = apps.get_model("family", "FamilyMember")
    FriendGroup = apps.get_model("friends", "FriendGroup")
    FriendMember = apps.get_model("friends", "FriendMember")

    # 1. Migrate Family organizations to family_data.family
    family_orgs = Organization.objects.filter(account_type="FAMILY")
    for org in family_orgs:
        creator = org.created_by or org.user
        if not creator:
            continue

        family = Family.objects.filter(created_by=creator, name=org.name).first()
        if not family:
            family = Family.objects.create(
                name=org.name or f"{getattr(creator, 'name', '') or getattr(creator, 'username', '')}'s Family",
                created_by=creator,
            )

        # Link members
        members = OrganizationMember.objects.filter(organization=org).select_related("user")
        for m in members:
            member_user = m.user
            if not member_user:
                continue
            if not FamilyMember.objects.filter(family=family, user=member_user).exists():
                member_name = getattr(member_user, "name", "") or getattr(member_user, "first_name", "") or getattr(member_user, "username", "Member")
                FamilyMember.objects.create(
                    family=family,
                    user=member_user,
                    created_by=creator,
                    name=member_name,
                    email=getattr(member_user, "email", None),
                    relation="HEAD" if m.role == "OWNER" else "OTHER",
                )

    # 2. Migrate Friend / Couples organizations to friends_data.friend_group
    friend_orgs = Organization.objects.filter(account_type__in=["FRIEND", "COUPLES"])
    for org in friend_orgs:
        creator = org.created_by or org.user
        if not creator:
            continue

        group = FriendGroup.objects.filter(user=creator, name=org.name).first()
        if not group:
            group = FriendGroup.objects.create(
                name=org.name or f"{getattr(creator, 'name', '') or getattr(creator, 'username', '')}'s Group",
                user=creator,
                created_by=creator,
            )

        # Link members
        members = OrganizationMember.objects.filter(organization=org).select_related("user")
        for m in members:
            member_user = m.user
            if not member_user:
                continue
            if not FriendMember.objects.filter(group=group, member_user=member_user).exists():
                member_name = getattr(member_user, "name", "") or getattr(member_user, "first_name", "") or getattr(member_user, "username", "Member")
                FriendMember.objects.create(
                    group=group,
                    user=creator,
                    member_user=member_user,
                    created_by=creator,
                    name=member_name,
                    email=getattr(member_user, "email", None),
                    is_active=True,
                )


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0032_user_is_superuser"),
        ("family", "0016_migrate_transactions_to_income_expense"),
        ("friends", "0005_add_friend_invitation_and_member_user"),
    ]

    operations = [
        migrations.RunPython(migrate_family_and_friends_data, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="organization",
            name="account_type",
        ),
    ]
