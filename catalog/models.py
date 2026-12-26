from django.db import models


class ProductQuerySet(models.QuerySet):
    def live(self):
        return self.filter(deleted=False)


class Product(models.Model):
    """A product line. Names and descriptions in English, Malayalam and Hindi.
    Deleting is soft, so past sales keep their product."""

    key = models.SlugField(max_length=40, blank=True, help_text='Set for the four starting products, so the site can use their artwork.')
    name = models.CharField(max_length=120)
    name_ml = models.CharField(max_length=120, blank=True)
    name_hi = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    description_ml = models.TextField(blank=True)
    description_hi = models.TextField(blank=True)
    price_per_kg = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=10, default='kg')
    image = models.ImageField(upload_to='products/', blank=True)
    active = models.BooleanField(default=True, help_text='Shown on the website')
    deleted = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return self.name
