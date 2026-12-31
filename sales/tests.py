import io
import json
import os
import re
import subprocess
import sys
import threading
from datetime import date, timedelta
from unittest import mock
from urllib.error import HTTPError

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.management import CommandError, call_command
from rest_framework.test import APITestCase

from accounts.models import ActivityLog, PartnerProfile
from catalog.models import Product
from sales.models import SaleEntry


class FlowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', verbosity=0)

    def setUp(self):
        cache.clear()  # the login rate limit must not carry over between tests
        self.addCleanup(self.sent)  # nor may a late email

    def login(self, email, pw):
        r = self.client.post('/api/auth/login/', {'email': email, 'password': pw}, format='json')
        if r.status_code == 200:
            self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + r.data['access'])
        return r

    def sent(self):
        """Waits for emails sent in the background."""
        for t in threading.enumerate():
            if t.name == 'notify':
                t.join()

    def admin(self):
        self.assertEqual(self.login('admin@saamvy.example', 'admin-demo').status_code, 200)

    def test_request_approve_and_partner_report(self):
        r = self.client.post('/api/partners/request/', {'company': 'Kayal Traders', 'contact': 'Meera', 'email': 'kayal@example.com',
                                                         'phone': '+91 9', 'city': 'Alappuzha', 'country': 'India', 'type': 'agent',
                                                         'password': 'kayal-pass-2026'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.get('/api/partners/request-status/', {'email': 'kayal@example.com'}).data['status'], 'pending')
        self.sent()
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
        self.sent()
        self.client.post('/api/enquiries/', {'product': 'Tuna', 'quantity': '5 t', 'destination': 'Dubai', 'contact': 'buyer@example.com'}, format='json')
        self.sent()
        self.admin()
        pid = PartnerProfile.objects.get(user__email='kayal@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/approve/')
        self.sent()
        pid = PartnerProfile.objects.get(user__email='alnoor@example.com').id
        self.client.post(f'/api/admin/partners/{pid}/reject/', {'reason': 'Need a trade licence copy.'}, format='json')
        self.sent()
        sent = [(m.subject, m.to) for m in mail.outbox]
        self.assertEqual(sent, [
            ('New partner request: Kayal Traders', ['admin@saamvy.example']),
            ('New enquiry: Tuna', ['admin@saamvy.example']),
            ('Your Saamvy partner request is accepted', ['kayal@example.com']),
            ('Your Saamvy partner request', ['alnoor@example.com']),
        ])
        self.assertIn('Need a trade licence copy.', mail.outbox[3].body)

        with self.settings(NOTIFY_EMAILS=['sales@example.com']), mock.patch('saamvy.notify.send_mail', side_effect=OSError('mail service down')):
            r = self.client.post('/api/enquiries/', {'product': 'Mass', 'quantity': '1 t', 'destination': 'Kochi', 'contact': '+91 9000000000'}, format='json')
            self.sent()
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

    def test_commission_saved_on_each_sale(self):
        self.admin()
        gulf = PartnerProfile.objects.get(user__email='gulffresh@example.com')
        bharat = PartnerProfile.objects.get(user__email='bharatsea@example.com')
        partner = lambda: next(p for p in self.client.get('/api/admin/partners/').data if p['id'] == gulf.id)
        before = partner()
        self.assertEqual(before['commission_pct'], 3)
        self.assertAlmostEqual(before['commission_amount'], before['sales_amount'] * 0.03, places=1)

        url = f'/api/admin/partners/{gulf.id}/'
        self.assertEqual(self.client.patch(url, {'commission_pct': 120}, format='json').status_code, 400)
        self.assertEqual(self.client.put(url, {'commission_pct': 5}, format='json').status_code, 405)
        self.assertEqual(self.client.patch(url, {'commission_pct': 5, 'status': 'rejected'}, format='json').data['commission_pct'], 5)
        gulf.refresh_from_db()
        self.assertEqual(gulf.status, 'approved')  # only the rate can be changed this way
        self.assertTrue(ActivityLog.objects.filter(action='Set commission to 5%', detail=gulf.company).exists())

        sale = {'date': date.today().isoformat(), 'product_id': Product.objects.first().id, 'partner_id': gulf.id, 'buyer': 'Test',
                'channel': 'export', 'qty_kg': 10, 'rate_per_kg': 100}
        made = self.client.post('/api/admin/sales/', sale, format='json').data
        self.assertEqual((made['commission_pct'], made['commission']), (5, 50.0))
        edited = self.client.patch(f"/api/admin/sales/{made['id']}/", {'qty_kg': 20}, format='json').data
        self.client.patch(url, {'commission_pct': 9}, format='json')
        self.assertEqual(edited['commission'], 100.0)
        # Old sales stay at 3% and the new one at 5%, though the rate is now 9%.
        self.assertAlmostEqual(partner()['commission_amount'], before['commission_amount'] + 100, places=1)

        moved = self.client.patch(f"/api/admin/sales/{made['id']}/", {'partner_id': bharat.id}, format='json').data
        self.assertEqual((moved['commission_pct'], moved['commission']), (2.5, 50.0))  # takes the new partner's rate

        self.client.credentials()
        self.login('gulffresh@example.com', 'partner-demo')
        mine = self.client.get('/api/partner/sales/').data
        self.assertEqual(mine['commission_pct'], 9)
        self.assertAlmostEqual(mine['totals']['commission'], sum(r['commission'] for r in mine['rows']), places=2)

    def test_password_reset(self):
        reset, confirm = '/api/auth/password-reset/', '/api/auth/password-reset/confirm/'
        old = self.login('gulffresh@example.com', 'partner-demo').data  # a sign-in from before the reset
        self.client.credentials()
        for email in ('nobody@example.com', 'alnoor@example.com'):  # no account; a pending request that cannot sign in
            r = self.client.post(reset, {'email': email}, format='json')
            self.sent()
            self.assertEqual((r.status_code, r.data, len(mail.outbox)), (200, {'status': 'sent'}, 0))  # same answer, no mail

        self.assertEqual(self.client.post(reset, {'email': 'GulfFresh@example.com'}, format='json').data, {'status': 'sent'})
        self.sent()
        self.assertEqual((mail.outbox[0].subject, mail.outbox[0].to), ('Reset your Saamvy password', ['gulffresh@example.com']))
        uid, token = re.search(r'#reset-password/([^/\s]+)/(\S+)', mail.outbox[0].body).groups()

        bad = self.client.post(confirm, {'uid': uid, 'token': token + 'x', 'password': 'new-pass-2026!'}, format='json')
        self.assertEqual((bad.status_code, bad.data['code']), (400, 'invalid_link'))
        self.assertEqual(self.client.post(confirm, {'uid': 'nonsense', 'token': token, 'password': 'x'}, format='json').data['code'], 'invalid_link')
        weak = self.client.post(confirm, {'uid': uid, 'token': token, 'password': '12345678'}, format='json')
        self.assertEqual((weak.status_code, weak.data['code']), (400, 'weak'))

        ok = self.client.post(confirm, {'uid': uid, 'token': token, 'password': 'new-pass-2026!'}, format='json')
        self.assertEqual((ok.status_code, ok.data), (200, {'status': 'changed'}))
        self.assertEqual(self.login('gulffresh@example.com', 'partner-demo').status_code, 400)  # old password gone
        self.assertEqual(self.login('gulffresh@example.com', 'new-pass-2026!').status_code, 200)
        self.assertEqual(self.client.get('/api/partner/sales/').status_code, 200)

        # The sign-in from before the reset no longer works, for requests or refreshes.
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + old['access'])
        self.assertEqual(self.client.get('/api/partner/sales/').status_code, 401)
        self.client.credentials()
        refreshed = self.client.post('/api/auth/refresh/', {'refresh': old['refresh']}, format='json')
        self.assertEqual((refreshed.status_code, refreshed.data['detail'].code), (401, 'password_changed'))
        again = self.client.post(confirm, {'uid': uid, 'token': token, 'password': 'other-pass-2026!'}, format='json')
        self.assertEqual(again.data['code'], 'invalid_link')  # a link works once
        self.assertTrue(ActivityLog.objects.filter(action='Reset password', actor='gulffresh@example.com').exists())

    def test_bad_input_is_an_error_not_a_crash(self):
        self.admin()
        for url, code in [('/api/admin/sales/?limit=abc', 400), ('/api/admin/activity/?limit=-1', 400), ('/api/admin/sales/report/?partner_id=abc', 400),
                          ('/api/admin/sales/report/?partner_id=direct', 200), ('/api/admin/sales/report.pdf?partner_id=9999', 404)]:
            self.assertEqual(self.client.get(url).status_code, code, url)
        self.assertEqual(self.client.post('/api/admin/partners/9999/approve/').status_code, 404)
        p = PartnerProfile.objects.get(user__email='gulffresh@example.com')
        PartnerProfile.objects.filter(pk=p.pk).update(company='Fish <b & Co')
        self.assertTrue(self.client.get(f'/api/admin/sales/report.pdf?partner_id={p.id}').content.startswith(b'%PDF'))

    def test_old_sale_of_deleted_product_can_be_corrected(self):
        self.admin()
        e = SaleEntry.objects.first()
        Product.objects.filter(pk=e.product_id).update(deleted=True)
        url = f'/api/admin/sales/{e.id}/'
        self.assertEqual(self.client.patch(url, {'product_id': e.product_id, 'qty_kg': 3}, format='json').status_code, 200)
        other = SaleEntry.objects.exclude(product_id=e.product_id).first()
        self.assertEqual(self.client.patch(f'/api/admin/sales/{other.id}/', {'product_id': e.product_id}, format='json').status_code, 400)

    def test_public_products_hide_the_price(self):
        self.assertNotIn('price_per_kg', self.client.get('/api/products/').data[0])

    def test_quote_form_limit_is_per_visitor(self):
        body = {'product': 'Tuna', 'quantity': '1 t', 'destination': 'Kochi', 'contact': 'a@example.com'}
        post = lambda ip: self.client.post('/api/enquiries/', body, format='json', HTTP_X_REAL_IP=ip).status_code
        self.assertEqual([post('1.1.1.1') for _ in range(11)], [201] * 10 + [429])
        self.assertEqual(post('2.2.2.2'), 201)
        self.sent()

    def test_seed_demo_refused_on_a_server(self):
        with self.settings(ALLOW_DEMO_DATA=False):
            self.assertRaises(CommandError, call_command, 'seed_demo')
            call_command('seed_demo', products_only=True, verbosity=0)

    def test_server_refuses_to_start_half_configured(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('DJANGO_', 'POSTGRES_'))}
        run = lambda **extra: subprocess.run([sys.executable, '-c', 'import saamvy.settings'], cwd=settings.BASE_DIR, env={**env, **extra}, capture_output=True, text=True)
        self.assertIn('Set DJANGO_SECRET_KEY and POSTGRES_DB', run().stderr)
        self.assertEqual(run(DJANGO_SECRET_KEY='x', POSTGRES_DB='x').returncode, 0)

    def test_resend_backend(self):
        with self.settings(EMAIL_BACKEND='saamvy.resend.EmailBackend', RESEND_API_KEY='re_test'), mock.patch('saamvy.resend.urlopen') as urlopen:
            mail.send_mail('Hi', 'Body', 'Saamvy <noreply@example.com>', ['a@example.com'])
            req = urlopen.call_args.args[0]
            self.assertEqual(json.loads(req.data), {'from': 'Saamvy <noreply@example.com>', 'to': ['a@example.com'], 'subject': 'Hi', 'text': 'Body'})
            self.assertEqual((req.get_header('Authorization'), req.get_header('User-agent')), ('Bearer re_test', 'saamvy-api/1.0'))
            urlopen.side_effect = HTTPError(req.full_url, 403, 'Forbidden', {}, io.BytesIO(b'domain is not verified'))
            with self.assertRaisesRegex(OSError, '403: domain is not verified'):
                mail.send_mail('Hi', 'Body', None, ['a@example.com'])

    def test_future_date_refused(self):
        self.admin()
        prod = Product.objects.first()
        r = self.client.post('/api/admin/sales/', {'date': (date.today() + timedelta(days=2)).isoformat(), 'product_id': prod.id, 'buyer': 'x',
                                                    'channel': 'export', 'qty_kg': 1, 'rate_per_kg': 1}, format='json')
        self.assertEqual(r.status_code, 400)
