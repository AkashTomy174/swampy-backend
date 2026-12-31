from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .models import Enquiry, SaleEntry


class SaleSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField()
    partner_id = serializers.IntegerField(required=False, allow_null=True)
    qty_kg = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=False, min_value=Decimal('0.01'))
    rate_per_kg = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=False, min_value=Decimal('0.01'))
    amount = serializers.SerializerMethodField()
    commission_pct = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True, coerce_to_string=False)
    commission = serializers.SerializerMethodField()
    product_name = serializers.CharField(source='product.name', read_only=True)
    partner_name = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = SaleEntry
        fields = ['id', 'date', 'product_id', 'partner_id', 'buyer', 'channel', 'qty_kg', 'rate_per_kg', 'destination',
                  'note', 'amount', 'commission_pct', 'commission', 'product_name', 'partner_name', 'created_by', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_amount(self, o):
        return float(o.qty_kg * o.rate_per_kg)

    def get_commission(self, o):
        return float(o.commission)

    def get_partner_name(self, o):
        return o.partner.company if o.partner_id else ''

    def get_created_by(self, o):
        return o.created_by.email if o.created_by_id else ''

    def validate_date(self, v):
        if v > timezone.localdate():
            raise serializers.ValidationError('The sale date cannot be in the future.')
        return v

    def validate(self, data):
        from accounts.models import PartnerProfile
        from catalog.models import Product
        # An old sale may keep a product or partner that has since been deleted or rejected.
        old = self.instance
        if 'product_id' in data and data['product_id'] != getattr(old, 'product_id', None) and not Product.objects.filter(pk=data['product_id'], deleted=False).exists():
            raise serializers.ValidationError({'product_id': 'Unknown product.'})
        pid = data.get('partner_id')
        if pid and pid != getattr(old, 'partner_id', None) and not PartnerProfile.objects.filter(pk=pid, status='approved').exists():
            raise serializers.ValidationError({'partner_id': 'Pick an accepted partner.'})
        return data


class EnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = ['id', 'product', 'quantity', 'destination', 'contact', 'language', 'created_at']
        read_only_fields = ['id', 'created_at']
