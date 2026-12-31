from decimal import Decimal
from rest_framework import serializers

from .models import Product


class ProductSerializer(serializers.ModelSerializer):
    price_per_kg = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=False, min_value=Decimal('0.01'))
    image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Product
        fields = ['id', 'key', 'name', 'name_ml', 'name_hi', 'description', 'description_ml', 'description_hi',
                  'price_per_kg', 'unit', 'active', 'image']
        read_only_fields = ['id', 'key', 'unit']


class PublicProductSerializer(ProductSerializer):
    """Without the price: the website says "Ask for prices"."""

    class Meta(ProductSerializer.Meta):
        fields = [f for f in ProductSerializer.Meta.fields if f != 'price_per_kg']
