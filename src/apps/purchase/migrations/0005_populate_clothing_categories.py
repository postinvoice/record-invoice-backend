# Data migration - populates purchase Category table with detailed Clothing categories & types

from django.db import migrations

CLOTHING_CATEGORIES = [
    # Length Categories
    {"name": "Maxi", "description": "Hits the floor.", "category_type": "Clothing"},
    {"name": "Long", "description": "Long full-length dress or garment.", "category_type": "Clothing"},
    {"name": "Ankle-Length", "description": "Hits the ankles.", "category_type": "Clothing"},
    {"name": "Midi", "description": "Hits mid-calf.", "category_type": "Clothing"},
    {"name": "Tea-Length", "description": "Hits below the knee.", "category_type": "Clothing"},
    {"name": "Knee-Length", "description": "Hits the knee.", "category_type": "Clothing"},
    {"name": "Mini", "description": "Hits mid-thigh.", "category_type": "Clothing"},
    {"name": "Micro", "description": "Hits upper thigh.", "category_type": "Clothing"},

    # Silhouette & Fit
    {"name": "A-Line", "description": "Fitted waist, flares out.", "category_type": "Clothing"},
    {"name": "Bodycon", "description": "Tight, form-fitting throughout.", "category_type": "Clothing"},
    {"name": "Shift", "description": "Straight cut, hangs loose.", "category_type": "Clothing"},
    {"name": "Sheath", "description": "Fitted, straight-cut silhouette.", "category_type": "Clothing"},
    {"name": "Slip", "description": "Minimalist, spaghetti straps.", "category_type": "Clothing"},
    {"name": "Tiered", "description": "Layered, ruffled skirt sections.", "category_type": "Clothing"},
    {"name": "Fit and Flare", "description": "Cinched waist, wide skirt.", "category_type": "Clothing"},
    {"name": "Column", "description": "Straight, narrow drop.", "category_type": "Clothing"},
    {"name": "Mermaid", "description": "Fitted, flares at knees.", "category_type": "Clothing"},
    {"name": "Drop-Waist", "description": "Low skirt seam.", "category_type": "Clothing"},
    {"name": "Asymmetrical", "description": "Uneven, high-low hemline.", "category_type": "Clothing"},

    # Top & Bodice Styles
    {"name": "T-Shirt", "description": "Casual t-shirt and short-sleeve tops.", "category_type": "Clothing"},
    {"name": "Wrap", "description": "Front closes across body.", "category_type": "Clothing"},
    {"name": "Shirt Dress", "description": "Button-down front with collar.", "category_type": "Clothing"},
    {"name": "Blazer", "description": "Tailored jacket style.", "category_type": "Clothing"},
    {"name": "Tunic", "description": "Loose, pullover style.", "category_type": "Clothing"},
    {"name": "Smocked", "description": "Elastic, cinched bodice.", "category_type": "Clothing"},
    {"name": "Corset", "description": "Structured, lace-up style bodice.", "category_type": "Clothing"},
    {"name": "Peplum", "description": "Flared fabric at waist.", "category_type": "Clothing"},
    {"name": "Cut-Out", "description": "Exposed waist or ribs.", "category_type": "Clothing"},

    # Occasion Categories & When to Wear
    {"name": "Casual", "description": "Everyday, comfortable wear.", "category_type": "Clothing"},
    {"name": "Formal", "description": "Evening gowns, gala wear.", "category_type": "Clothing"},
    {"name": "Cocktail", "description": "Party, semi-formal wear.", "category_type": "Clothing"},
    {"name": "Athletic", "description": "Sporty, built-in shorts.", "category_type": "Clothing"},
    {"name": "Utility", "description": "Cargo, structured workwear.", "category_type": "Clothing"},
    {"name": "Sun Dress", "description": "Light, warm-weather wear.", "category_type": "Clothing"},
    {"name": "Bridal", "description": "Weddings, white dresses.", "category_type": "Clothing"},
    {"name": "Night Dress", "description": "Sleepwear, nightgowns, and comfortable evening wear.", "category_type": "Clothing"},
    {"name": "Party Wear", "description": "Vibrant, festive dresses and outfits for parties and celebrations.", "category_type": "Clothing"},

    # Aesthetic Trends
    {"name": "Cottagecore", "description": "Flowy, puff-sleeved, floral.", "category_type": "Clothing"},
    {"name": "Minimalist", "description": "Clean lines, solid colors.", "category_type": "Clothing"},
    {"name": "Boho", "description": "Fringe, crochet, earthy prints.", "category_type": "Clothing"},
    {"name": "Gothic", "description": "Dark, lace, structured.", "category_type": "Clothing"},
    {"name": "Streetwear", "description": "Edgy, oversized, t-shirt style.", "category_type": "Clothing"},
]


def populate_clothing_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    for cat in CLOTHING_CATEGORIES:
        obj, created = Category.objects.using(db_alias).get_or_create(
            name=cat["name"],
            defaults={
                "description": cat["description"],
                "category_type": cat["category_type"],
            },
        )
        if not created:
            obj.description = cat["description"]
            obj.category_type = cat["category_type"]
            obj.save(using=db_alias)


def reverse_populate_clothing_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    names = [cat["name"] for cat in CLOTHING_CATEGORIES]
    Category.objects.using(db_alias).filter(name__in=names).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0004_category_add_type"),
    ]

    operations = [
        migrations.RunPython(
            populate_clothing_categories,
            reverse_code=reverse_populate_clothing_categories,
        ),
    ]
