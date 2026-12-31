from django.conf import settings
from django.db import models


class SaleEntry(models.Model):
    """One sale, keyed in by an admin. A partner sees the entries linked to them."""

    class Channel(models.TextChoices):
        EXPORT = 'export', 'Export'
        WHOLESALE = 'wholesale', 'Wholesale'
        DISTRIBUTION = 'distribution', 'Distribution'

    date = models.DateField(db_index=True)
    product = models.ForeignKey('catalog.Product', on_delete=models.PROTECT, related_name='sales')
    partner = models.ForeignKey('accounts.PartnerProfile', null=True, blank=True, on_delete=models.PROTECT, related_name='sales')
    buyer = models.CharField(max_length=160)
    channel = models.CharField(max_length=12, choices=Channel.choices)
    qty_kg = models.DecimalField(max_digits=12, decimal_places=2)
    rate_per_kg = models.DecimalField(max_digits=10, decimal_places=2)
    commission_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0, editable=False)
    destination = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date', '-id']

    @classmethod
    def from_db(cls, db, field_names, values):
        obj = super().from_db(db, field_names, values)
        obj._saved_partner_id = obj.partner_id
        return obj

    def save(self, *args, **kwargs):
        # A sale keeps the partner's rate from when it was recorded. It takes the current
        # rate only when it is new or moves to a different partner.
        if self._state.adding or self.partner_id != getattr(self, '_saved_partner_id', None):
            self.commission_pct = self.partner.commission_pct if self.partner_id else 0
        super().save(*args, **kwargs)
        self._saved_partner_id = self.partner_id

    @property
    def amount(self):
        return self.qty_kg * self.rate_per_kg

    @property
    def commission(self):
        return self.amount * self.commission_pct / 100

    def __str__(self):
        return f'#{self.id} {self.product} {self.qty_kg} kg'


class Enquiry(models.Model):
    """The quote form on the public site."""

    product = models.CharField(max_length=160)
    quantity = models.CharField(max_length=120)
    destination = models.CharField(max_length=120)
    contact = models.CharField(max_length=160)
    language = models.CharField(max_length=5, default='en')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'enquiries'
