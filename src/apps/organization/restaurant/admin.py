from django.contrib import admin

from apps.organization.restaurant.models import (
    KitchenOrder,
    KitchenOrderItem,
    MenuCategory,
    MenuItem,
    RestaurantTable,
    TableServiceRequest,
    TableSession,
)

admin.site.register(RestaurantTable)
admin.site.register(MenuCategory)
admin.site.register(MenuItem)
admin.site.register(TableSession)
admin.site.register(KitchenOrder)
admin.site.register(KitchenOrderItem)
admin.site.register(TableServiceRequest)
