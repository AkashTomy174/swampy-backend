from datetime import date, timedelta
from unittest import mock

from django.core import mail
from django.core.management import call_command
from rest_framework.test import APITestCase

from accounts.models import ActivityLog, PartnerProfile
from catalog.models import Product
from sales.models import SaleEntry


class FlowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', verbosity=0)

    def login(self, email, pw):
        r = self.client.post('/api/auth/login/', {'email': email, 'password': pw}, format='json')
        if r.status_code == 200:
            self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + r.data['access'])
        return r

    def admin(self):
        self.assertEqual(self.login('admin@saamvy.example', 'admin-demo').status_code, 200)

    def test_request_approve_and_partner_report(self):
        r = self.client.post('/api/partners/request/', {'company': 'Kayal Traders', 'contact': 'Meera', 'email': 'kayal@example.com',
                                                         'phone': '+91 9', 'city': 'Alappuzha', 'country': 'India', 'type': 'agent',
                                                         'password': 'kayal-pass-2026'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.get('/api/partners/request-status/', {'email': 'kayal@example.com'}).data['status'], 'pending')
        r = self.client.post('/api/partners/request/', {'company': 'X', 'contact': 'X', 'email': 'kayal@example.com', 'phone': '1', 'city': 'a',
                                                         'country': 'b', 'type': 'agent', 'password': 'kayal-pass-2026'}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (409, 'exists'))
        self.assertEqual(self.login('kayal@example.com', 'kayal-pass-2026').data['code'], 'pending')

        self.admin()
        pid = PartnerProfile.objects.get(user__email='kayal@example.com').id
        self.assertEqual(self.client.post(f'/api/admin/partners/{pid}/approve/').data['status'], 'approved')
        prod = Product.objects.get(key='tuna')
        r = self.client.post('/api/admin/sales/', {'date': date.today().isoformat(), 'product_id': prod.id, 'partner_id': pid, 'buyer': 'Kayal Traders',
                                                    'channel': 'wholesale', 'qty_kg': 250, 'rate_per_kg': 320}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['amount'], 80000.0)

        self.client.credentials()
        self.assertEqual(self.login('kayal@example.com', 'kayal-pass-2026').status_code, 200)
        r = self.client.get('/api/partner/sales/', {'from': (date.today() - timedelta(days=29)).isoformat(), 'to': date.today().isoformat()})
        self.assertEqual(r.data['totals']['count'], 1)
        self.assertEqual(len(r.data['by_day']), 30)
        self.assertEqual(self.client.get('/api/admin/analytics/').status_code, 403)
        pdf = self.client.get('/api/partner/sales/report.pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def test_disable_blocks_login_and_tokens(self):
        self.assertEqual(self.login('gulffresh@example.com', 'partner-demo').status_code, 200)
        partner_auth = self.client._credentials
        self.client.credentials()
        self.admin()
        pid = PartnerProfile.objects.get(user__email='gulffresh@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/disable/')
        self.client.credentials(**partner_auth)
        self.assertEqual(self.client.get('/api/partner/sales/').status_code, 401)
        self.client.credentials()
        self.assertEqual(self.login('gulffresh@example.com', 'partner-demo').data['code'], 'disabled')

    def test_reject_reason_shown_in_status(self):
        self.admin()
        pid = PartnerProfile.objects.get(user__email='alnoor@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/reject/', {'reason': 'Need a trade licence copy.'}, format='json')
        st = self.client.get('/api/partners/request-status/', {'email': 'alnoor@example.com'}).data
        self.assertEqual(st, {'status': 'rejected', 'reason': 'Need a trade licence copy.'})

    def test_notification_emails(self):
        self.client.post('/api/partners/request/', {'company': 'Kayal Traders', 'contact': 'Meera', 'email': 'kayal@example.com', 'phone': '+91 9',
                                                    'city': 'Alappuzha', 'country': 'India', 'type': 'agent', 'password': 'kayal-pass-2026'}, format='json')
        self.client.post('/api/enquiries/', {'product': 'Tuna', 'quantity': '5 t', 'destination': 'Dubai', 'contact': 'buyer@example.com'}, format='json')
        self.admin()
        pid = PartnerProfile.objects.get(user__email='kayal@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/approve/')
        pid = PartnerProfile.objects.get(user__email='alnoor@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/reject/', {'reason': 'Need a trade licence copy.'}, format='json')
        sent = [(m.subject, m.to) for m in mail.outbox]
        self.assertEqual(sent, [
            ('New partner request: Kayal Traders', ['admin@saamvy.example']),
            ('New enquiry: Tuna', ['admin@saamvy.example']),
            ('Your Saamvy partner request is accepted', ['kayal@example.com']),
            ('Your Saamvy partner request', ['alnoor@example.com']),
        ])
        self.assertIn('Need a trade licence copy.', mail.outbox[3].body)

        with self.settings(NOTIFY_EMAILS=['sales@example.com']), mock.patch('saamvy.notify.send_mail', side_effect=OSError('smtp down')):
            r = self.client.post('/api/enquiries/', {'product': 'Mass', 'quantity': '1 t', 'destination': 'Kochi', 'contact': '+91 9000000000'}, format='json')
        self.assertEqual(r.status_code, 201)  # a failed send does not lose the enquiry

    def test_report_analytics_pdf_and_products(self):
        self.admin()
        frm = (date.today() - timedelta(days=6)).isoformat()
        to = date.today().isoformat()
        rep = self.client.get('/api/admin/sales/report/', {'from': frm, 'to': to}).data
        an = self.client.get('/api/admin/analytics/', {'from': frm, 'to': to}).data
        self.assertAlmostEqual(rep['totals']['amount'], an['totals']['amount'], places=2)
        self.assertEqual(len(an['by_day']), 7)
        self.assertEqual(an['pending'], 2)
        self.assertTrue(self.client.get('/api/admin/sales/report.pdf', {'from': frm, 'to': to}).content.startswith(b'%PDF'))

        r = self.client.post('/api/admin/products/', {'name': 'Squid', 'price_per_kg': '410', 'active': 'true'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn('Squid', [p['name'] for p in self.client.get('/api/products/').data])
        self.client.delete(f"/api/admin/products/{r.data['id']}/")
        self.assertNotIn('Squid', [p['name'] for p in self.client.get('/api/products/').data])
        tuna = Product.objects.get(key='tuna')
        self.assertEqual(self.client.delete(f'/api/admin/products/{tuna.id}/').status_code, 204)
        self.assertTrue(SaleEntry.objects.filter(product=tuna).exists())  # history kept

        log = self.client.get('/api/admin/activity/').data
        self.assertEqual(log[0]['action'], 'Deleted product')
        entries = self.client.get('/api/admin/sales/', {'limit': 5}).data
        self.assertEqual(len(entries), 5)
        e = entries[0]
        self.client.patch(f"/api/admin/sales/{e['id']}/", {'qty_kg': 10}, format='json')
        self.assertTrue(ActivityLog.objects.filter(action='Edited sales entry').exists())

    def test_future_date_refused(self):
        self.admin()
        prod = Product.objects.first()
        r = self.client.post('/api/admin/sales/', {'date': (date.today() + timedelta(days=2)).isoformat(), 'product_id': prod.id, 'buyer': 'x',
                                                    'channel': 'export', 'qty_kg': 1, 'rate_per_kg': 1}, format='json')
        self.assertEqual(r.status_code, 400)
