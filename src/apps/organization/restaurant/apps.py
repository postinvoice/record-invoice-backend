from django.apps import AppConfig


class RestaurantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.organization.restaurant"
    label = "restaurant"
    verbose_name = "Restaurant Order Management"
