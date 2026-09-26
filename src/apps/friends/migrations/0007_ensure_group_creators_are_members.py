from django.db import migrations


def ensure_group_creators_are_members(apps, schema_editor):
    FriendGroup = apps.get_model("friends", "FriendGroup")
    FriendMember = apps.get_model("friends", "FriendMember")

    for group in FriendGroup.objects.all():
        creator = group.user or group.created_by
        if not creator:
            continue

        # 1. Check if member_user already exists for creator
        member = FriendMember.objects.filter(group=group, member_user=creator).first()
        if member:
            if not member.is_active:
                member.is_active = True
                member.save()
            continue

        # 2. Check if an unlinked member exists with creator's email
        creator_email = getattr(creator, "email", None)
        if creator_email:
            member = FriendMember.objects.filter(group=group, email__iexact=creator_email.strip()).first()
            if member:
                member.member_user = creator
                member.is_active = True
                member.save()
                continue

        # 3. Create FriendMember row for the creator
        name = getattr(creator, "name", "") or getattr(creator, "first_name", "") or getattr(creator, "username", "Creator")
        FriendMember.objects.create(
            group=group,
            user=creator,
            member_user=creator,
            created_by=creator,
            name=name,
            email=creator_email,
            is_active=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("friends", "0006_remove_friendinvitation_unique_pending_invitation_per_group_email_and_more"),
    ]

    operations = [
        migrations.RunPython(ensure_group_creators_are_members, migrations.RunPython.noop),
    ]
