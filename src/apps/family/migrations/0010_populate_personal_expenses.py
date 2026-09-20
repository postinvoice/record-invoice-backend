from django.db import migrations

def populate_personal_expenses(apps, schema_editor):
    FamilyTransaction = apps.get_model('family', 'FamilyTransaction')
    
    # Get all shared expenses that have paid_by set
    shared_expenses = FamilyTransaction.objects.filter(
        scope='SHARED',
        transaction_type='EXPENSE',
        paid_by__isnull=False
    )
    
    new_transactions = []
    for tx in shared_expenses:
        # Check if we already created a personal expense for this transaction
        # to avoid duplicates if migration is re-run
        notes = f"{tx.notes} (Auto-added from shared expense)" if tx.notes else "(Auto-added from shared expense)"
        notes = notes.strip()
        
        exists = FamilyTransaction.objects.filter(
            scope='PERSONAL',
            transaction_type='EXPENSE',
            member=tx.paid_by,
            paid_by=tx.paid_by,
            amount=tx.amount,
            transaction_date=tx.transaction_date,
            notes=notes
        ).exists()
        
        if not exists:
            new_tx = FamilyTransaction(
                user=tx.user,
                member=tx.paid_by,
                paid_by=tx.paid_by,
                transaction_type='EXPENSE',
                category=tx.category,
                amount=tx.amount,
                transaction_date=tx.transaction_date,
                payment_method=tx.payment_method,
                scope='PERSONAL',
                is_private=tx.is_private,
                notes=notes,
                created_by=tx.created_by
            )
            new_transactions.append(new_tx)
            
    if new_transactions:
        FamilyTransaction.objects.bulk_create(new_transactions)

def reverse_populate(apps, schema_editor):
    FamilyTransaction = apps.get_model('family', 'FamilyTransaction')
    FamilyTransaction.objects.filter(
        scope='PERSONAL',
        notes__endswith='(Auto-added from shared expense)'
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('family', '0009_familytransaction_paid_by'),
    ]

    operations = [
        migrations.RunPython(populate_personal_expenses, reverse_populate),
    ]
