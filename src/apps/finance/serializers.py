from rest_framework import serializers
from apps.finance.models import Party


class PartySerializer(serializers.ModelSerializer):
    class Meta:
        model = Party
        fields = "__all__"
        read_only_fields = ["user", "port"]
