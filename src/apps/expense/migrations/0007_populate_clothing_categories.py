# Data migration - populates expense Category table with detailed Clothing categories & types under Lifestyle

from django.db import migrations

CLOTHING_CATEGORIES = [
    # Length Categories
    {"name": "Maxi", "description": "Hits the floor.", "category_type": "Lifestyle"},
    {"name": "Long", "description": "Long full-length dress or garment.", "category_type": "Lifestyle"},
    {"name": "Ankle-Length", "description": "Hits the ankles.", "category_type": "Lifestyle"},
    {"name": "Midi", "description": "Hits mid-calf.", "category_type": "Lifestyle"},
    {"name": "Tea-Length", "description": "Hits below the knee.", "category_type": "Lifestyle"},
    {"name": "Knee-Length", "description": "Hits the knee.", "category_type": "Lifestyle"},
    {"name": "Mini", "description": "Hits mid-thigh.", "category_type": "Lifestyle"},
    {"name": "Micro", "description": "Hits upper thigh.", "category_type": "Lifestyle"},

    # Silhouette & Fit
    {"name": "A-Line", "description": "Fitted waist, flares out.", "category_type": "Lifestyle"},
    {"name": "Bodycon", "description": "Tight, form-fitting throughout.", "category_type": "Lifestyle"},
    {"name": "Shift", "description": "Straight cut, hangs loose.", "category_type": "Lifestyle"},
    {"name": "Sheath", "description": "Fitted, straight-cut silhouette.", "category_type": "Lifestyle"},
    {"name": "Slip", "description": "Minimalist, spaghetti straps.", "category_type": "Lifestyle"},
    {"name": "Tiered", "description": "Layered, ruffled skirt sections.", "category_type": "Lifestyle"},
    {"name": "Fit and Flare", "description": "Cinched waist, wide skirt.", "category_type": "Lifestyle"},
    {"name": "Column", "description": "Straight, narrow drop.", "category_type": "Lifestyle"},
    {"name": "Mermaid", "description": "Fitted, flares at knees.", "category_type": "Lifestyle"},
    {"name": "Drop-Waist", "description": "Low skirt seam.", "category_type": "Lifestyle"},
    {"name": "Asymmetrical", "description": "Uneven, high-low hemline.", "category_type": "Lifestyle"},

    # Top & Bodice Styles
    {"name": "T-Shirt", "description": "Casual t-shirt and short-sleeve tops.", "category_type": "Lifestyle"},
    {"name": "Wrap", "description": "Front closes across body.", "category_type": "Lifestyle"},
    {"name": "Shirt Dress", "description": "Button-down front with collar.", "category_type": "Lifestyle"},
    {"name": "Blazer", "description": "Tailored jacket style.", "category_type": "Lifestyle"},
    {"name": "Tunic", "description": "Loose, pullover style.", "category_type": "Lifestyle"},
    {"name": "Smocked", "description": "Elastic, cinched bodice.", "category_type": "Lifestyle"},
    {"name": "Corset", "description": "Structured, lace-up style bodice.", "category_type": "Lifestyle"},
    {"name": "Peplum", "description": "Flared fabric at waist.", "category_type": "Lifestyle"},
    {"name": "Cut-Out", "description": "Exposed waist or ribs.", "category_type": "Lifestyle"},

    # Occasion Categories & When to Wear
    {"name": "Casual", "description": "Everyday, comfortable wear.", "category_type": "Lifestyle"},
    {"name": "Formal", "description": "Evening gowns, gala wear.", "category_type": "Lifestyle"},
    {"name": "Cocktail", "description": "Party, semi-formal wear.", "category_type": "Lifestyle"},
    {"name": "Athletic", "description": "Sporty, built-in shorts.", "category_type": "Lifestyle"},
    {"name": "Utility", "description": "Cargo, structured workwear.", "category_type": "Lifestyle"},
    {"name": "Sun Dress", "description": "Light, warm-weather wear.", "category_type": "Lifestyle"},
    {"name": "Bridal", "description": "Weddings, white dresses.", "category_type": "Lifestyle"},
    {"name": "Night Dress", "description": "Sleepwear, nightgowns, and comfortable evening wear.", "category_type": "Lifestyle"},
    {"name": "Party Wear", "description": "Vibrant, festive dresses and outfits for parties and celebrations.", "category_type": "Lifestyle"},

    # Aesthetic Trends
    {"name": "Cottagecore", "description": "Flowy, puff-sleeved, floral.", "category_type": "Lifestyle"},
    {"name": "Minimalist", "description": "Clean lines, solid colors.", "category_type": "Lifestyle"},
    {"name": "Boho", "description": "Fringe, crochet, earthy prints.", "category_type": "Lifestyle"},
    {"name": "Gothic", "description": "Dark, lace, structured.", "category_type": "Lifestyle"},
    {"name": "Streetwear", "description": "Edgy, oversized, t-shirt style.", "category_type": "Lifestyle"},
]


def populate_clothing_categories(apps, schema_editor):
    Category = apps.get_model("expense", "Category")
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
    Category = apps.get_model("expense", "Category")
    db_alias = schema_editor.connection.alias
    names = [cat["name"] for cat in CLOTHING_CATEGORIES]
    Category.objects.using(db_alias).filter(name__in=names).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("expense", "0006_category_add_type"),
    ]

    operations = [
        migrations.RunPython(
            populate_clothing_categories,
            reverse_code=reverse_populate_clothing_categories,
        ),
    ]
