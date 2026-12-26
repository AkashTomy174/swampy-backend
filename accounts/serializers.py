from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .models import PartnerProfile, User, log


class AlreadyApplied(Exception):
    pass


def user_payload(user):
    data = {'role': user.role, 'email': user.email, 'name': user.get_full_name() or user.email}
    if user.role == 'partner' and hasattr(user, 'partner'):
        p = user.partner
        data.update(name=p.contact, partner_id=p.id, company=p.company)
    return data


class PartnerRequestSerializer(serializers.Serializer):
    company = serializers.CharField(max_length=160)
    contact = serializers.CharField(max_length=120)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=40)
    city = serializers.CharField(max_length=80)
    country = serializers.CharField(max_length=80)
    type = serializers.ChoiceField(choices=PartnerProfile.Type.choices)
    message = serializers.CharField(allow_blank=True, required=False, default='')
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_password(self, value):
        validate_password(value)
        return value

    @transaction.atomic
    def save(self):
        d = self.validated_data
        email = d['email'].lower()
        user = User.objects.filter(email__iexact=email).first()
        if user:
            profile = getattr(user, 'partner', None)
            # Only a rejected applicant may apply again with the same email.
            if user.role != 'partner' or not profile or profile.status != PartnerProfile.Status.REJECTED:
                raise AlreadyApplied()
        else:
            user = User.objects.create_user(email=email, password=d['password'], role='partner', is_active=False)
            profile = PartnerProfile(user=user)
        user.set_password(d['password'])
        user.is_active = False
        user.save()
        for f in ('company', 'contact', 'phone', 'city', 'country', 'type', 'message'):
            setattr(profile, f, d[f].strip() if isinstance(d[f], str) else d[f])
        profile.status = PartnerProfile.Status.PENDING
        profile.reject_reason = ''
        profile.reviewed_at = None
        profile.save()
        log('system', 'Partner request received', profile.company)
        return profile


class PartnerAdminSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    sales_count = serializers.IntegerField(read_only=True)
    sales_amount = serializers.FloatField(read_only=True)

    class Meta:
        model = PartnerProfile
        fields = ['id', 'company', 'contact', 'email', 'phone', 'city', 'country', 'type', 'message', 'status',
                  'enabled', 'reject_reason', 'requested_at', 'reviewed_at', 'sales_count', 'sales_amount']
        read_only_fields = fields
