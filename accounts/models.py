from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError('Email is required')
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, role=User.Role.ADMIN)
        return self.create_user(email, password, **extra)


class User(AbstractUser):
    """Signs in with email. Admins run the panel; partners see their own sales."""

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        PARTNER = 'partner', 'Partner'

    username = None
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.PARTNER)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = UserManager()

    def __str__(self):
        return self.email


class PartnerProfile(models.Model):
    """A partner request and, once accepted, the partner account's details."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    class Type(models.TextChoices):
        AGENT = 'agent', 'Agent'
        BROKER = 'broker', 'Broker'
        IMPORTER = 'importer', 'Overseas importer'
        HOTEL = 'hotel', 'Hotel or restaurant'
        RETAILER = 'retailer', 'Retailer or market'

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='partner')
    company = models.CharField(max_length=160)
    contact = models.CharField(max_length=120)
    phone = models.CharField(max_length=40)
    city = models.CharField(max_length=80)
    country = models.CharField(max_length=80)
    type = models.CharField(max_length=12, choices=Type.choices)
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    enabled = models.BooleanField(default=True)
    reject_reason = models.CharField(max_length=300, blank=True)
    # The partner's share of each sale they bring, as a % of the sale value. Each sale saves
    # the rate it was made at (SaleEntry.commission_pct), so changing this only affects new sales.
    commission_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0,
                                         validators=[MinValueValidator(0), MaxValueValidator(100)])
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-requested_at']

    def __str__(self):
        return self.company

    @property
    def can_sign_in(self):
        return self.status == self.Status.APPROVED and self.enabled

    def sync_user(self):
        """The login works only for approved, enabled partners."""
        self.user.is_active = self.can_sign_in
        self.user.save(update_fields=['is_active'])


class ActivityLog(models.Model):
    """Who did what in the admin panel, newest first."""

    at = models.DateTimeField(auto_now_add=True)
    actor = models.CharField(max_length=254)
    action = models.CharField(max_length=80)
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-at', '-id']


def log(actor, action, detail=''):
    name = actor if isinstance(actor, str) else getattr(actor, 'email', 'system')
    return ActivityLog.objects.create(actor=name, action=action, detail=detail[:300])
