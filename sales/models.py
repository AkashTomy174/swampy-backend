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
    destination = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date', '-id']

    @property
    def amount(self):
        return self.qty_kg * self.rate_per_kg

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
