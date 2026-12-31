"""Fill an empty database with SAMPLE DATA so the panels can be shown.

    python manage.py seed_demo            # admin + sample partners, products, 120 days of sales
    python manage.py seed_demo --admin-only
    python manage.py seed_demo --products-only   # just the four products; safe on the live database

Every partner, price and sale it creates is made up. Only --products-only runs on a
live database; its prices are samples too, so correct them in the admin panel.
"""
import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import PartnerProfile, User
from catalog.models import Product
from sales.models import SaleEntry

PRODUCTS = [
    ('tuna', 'Tuna Fish', 'ട്യൂണ', 'टूना मछली', 'Whole and cut tuna, graded and packed chilled or frozen.', 320),
    ('ayakoora', 'Ayakoora', 'അയക്കൂറ', 'अयकूरा (सुरमई)', 'A prized Kerala table fish, graded by size and packed for trade.', 620),
    ('lobster', 'Lobster', 'ലോബ്സ്റ്റർ', 'लॉबस्टर', 'Premium lobster for export and high-end buyers.', 1850),
    ('mass', 'Mass', 'മാസ്', 'मास', 'Quality Mass, packed for trade and export.', 280),
]
# The last value is the sample commission rate (% of sale value).
PARTNERS = [
    ('Gulf Fresh Imports LLC', 'Rashid Al Mansoori', 'gulffresh@example.com', 'Dubai', 'United Arab Emirates', 'importer', 'approved', True, 'export', '3'),
    ('Bharat Sea Traders', 'Anil Kumar', 'bharatsea@example.com', 'Kollam', 'India', 'agent', 'approved', True, 'wholesale', '2.5'),
    ('Malabar Hotels Supply', 'Fathima Riyas', 'malabarhotels@example.com', 'Kozhikode', 'India', 'hotel', 'approved', True, 'distribution', '2'),
    ('Coastline Brokers', 'George Mathew', 'coastline@example.com', 'Kochi', 'India', 'broker', 'approved', False, 'export', '3'),
    ('Thrissur Fish Mart', 'Priya Menon', 'thrissurmart@example.com', 'Thrissur', 'India', 'retailer', 'pending', True, None, '0'),
    ('Al Noor Foods', 'Salim Hamdan', 'alnoor@example.com', 'Muscat', 'Oman', 'importer', 'pending', True, None, '0'),
    ('Quick Catch Agencies', 'Rahul Das', 'quickcatch@example.com', 'Mangaluru', 'India', 'agent', 'rejected', True, None, '0'),
]


class Command(BaseCommand):
    help = 'Create the demo admin and SAMPLE partners, products and sales.'

    def add_arguments(self, parser):
        parser.add_argument('--admin-only', action='store_true')
        parser.add_argument('--products-only', action='store_true')

    def products(self):
        return [Product.objects.get_or_create(key=key, defaults=dict(name=name, name_ml=ml, name_hi=hi, description=desc, price_per_kg=price, sort_order=i))[0]
                for i, (key, name, ml, hi, desc, price) in enumerate(PRODUCTS)]

    @transaction.atomic
    def handle(self, *args, admin_only=False, products_only=False, **kw):
        if products_only:
            return self.stdout.write(f'{len(self.products())} products ready. Their prices are samples: set the real ones in the admin panel.')
        if not settings.ALLOW_DEMO_DATA:
            raise CommandError('This makes logins with public passwords, so it only runs in local work. Use createsuperuser.')
        admin, made = User.objects.get_or_create(email='admin@saamvy.example', defaults={'role': 'admin', 'is_staff': True, 'is_superuser': True})
        if made:
            admin.set_password('admin-demo')
            admin.save()
        if admin_only:
            return self.stdout.write('Admin ready: admin@saamvy.example / admin-demo')
        if SaleEntry.objects.exists():
            return self.stdout.write(self.style.WARNING('Sales already exist, nothing seeded.'))

        prods = self.products()

        partners = []
        for company, contact, email, city, country, typ, status, enabled, channel, pct in PARTNERS:
            u = User.objects.create_user(email=email, password='partner-demo', role='partner')
            p = PartnerProfile.objects.create(user=u, company=company, contact=contact, phone='+91 90000 00000', city=city,
                                              country=country, type=typ, status=status, enabled=enabled, commission_pct=Decimal(pct),
                                              reject_reason='Could not verify the trade licence.' if status == 'rejected' else '')
            p.sync_user()
            if channel:
                partners.append((p, channel))

        r = random.Random(20261219)
        direct = ['Walk-in trade buyer', 'Kerala Seafood Retail', 'Harbour Kitchen', 'Lakeside Resort']
        dests = {'export': ['Dubai', 'Muscat', 'Singapore'], 'wholesale': ['Ernakulam', 'Kollam', 'Kozhikode'], 'distribution': ['Aluva', 'Kakkanad', 'Vyttila']}
        rows = []
        for back in range(120, -1, -1):
            d = date.today() - timedelta(days=back)
            for _ in range(r.randint(1, 3)):
                prod = r.choice(prods)
                partner, channel = r.choice(partners) if r.random() < 0.62 else (None, r.choice(list(dests)))
                if partner and not partner.enabled and back < 30:
                    partner, channel = partners[1]
                base = {'export': 900, 'wholesale': 400, 'distribution': 120}[channel]
                qty = max(5, round(base * (0.4 + r.random() * 1.2) / (6 if prod.price_per_kg > 1000 else 1) / 5) * 5)
                rate = (prod.price_per_kg * Decimal(str(round(0.92 + r.random() * 0.16, 3)))).quantize(Decimal('1'))
                rows.append(SaleEntry(date=d, product=prod, partner=partner, buyer=partner.company if partner else r.choice(direct),
                                      channel=channel, qty_kg=qty, rate_per_kg=rate, destination=r.choice(dests[channel]), created_by=admin,
                                      # bulk_create skips save(), so the rate is set here
                                      commission_pct=partner.commission_pct if partner else 0))
        SaleEntry.objects.bulk_create(rows)
        self.stdout.write(self.style.SUCCESS(f'Seeded {len(prods)} products, {len(PARTNERS)} partners, {len(rows)} sales entries.'))
        self.stdout.write('Admin: admin@saamvy.example / admin-demo · Partners: <email> / partner-demo')
