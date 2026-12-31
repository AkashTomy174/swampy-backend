"""Notification emails. A failed send is logged and never fails the request: the data is already saved."""
import logging
import threading

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def _send(subject, body, to):
    to = [a for a in to if a]
    if not to:
        return
    subject = ' '.join(subject.split())  # a line break in a company name would block the mail

    def run():
        try:
            send_mail(subject, body, None, to)
        except Exception:
            logger.exception('Could not send "%s" to %s', subject, to)

    # In a thread, so the response does not wait for the mail server.
    # ponytail: one thread per mail, lost if the process stops mid-send; use a task queue if volume grows.
    threading.Thread(target=run, name='notify', daemon=True).start()


def staff_emails():
    """NOTIFY_EMAILS if set, otherwise every active admin."""
    from accounts.models import User
    return settings.NOTIFY_EMAILS or list(User.objects.filter(role=User.Role.ADMIN, is_active=True).values_list('email', flat=True))


def partner_requested(p):
    _send(f'New partner request: {p.company}',
          f'{p.contact} from {p.company} ({p.get_type_display()}, {p.city}, {p.country}) asked to become a partner.\n\n'
          f'Email: {p.user.email}\nPhone: {p.phone}\nMessage: {p.message or "-"}\n\n'
          f'Review it in the admin panel: {settings.SITE_URL}/#admin-partners',
          staff_emails())


def enquiry_received(e):
    _send(f'New enquiry: {e.product}',
          f'Product: {e.product}\nQuantity: {e.quantity}\nDestination: {e.destination}\nContact: {e.contact}\nLanguage: {e.language}',
          staff_emails())


def partner_approved(p):
    _send('Your Saamvy partner request is accepted',
          f'Hello {p.contact},\n\nYour request to become a Saamvy partner for {p.company} has been accepted. '
          f'You can now sign in with your email and the password you chose:\n{settings.SITE_URL}/#login\n\n'
          'Saamvy Marine Export International LLP',
          [p.user.email])


def partner_rejected(p):
    reason = f'\n\nReason: {p.reject_reason}' if p.reject_reason else ''
    _send('Your Saamvy partner request',
          f'Hello {p.contact},\n\nThank you for your interest in becoming a Saamvy partner. '
          f'We are unable to accept the request for {p.company} at this time.{reason}\n\n'
          'Saamvy Marine Export International LLP',
          [p.user.email])


def password_reset(user, link):
    hours = settings.PASSWORD_RESET_TIMEOUT // 3600
    _send('Reset your Saamvy password',
          f'Someone asked to reset the password for {user.email}. To choose a new password, open this link:\n{link}\n\n'
          f'The link works once, for {hours} hours. If you did not ask for this, ignore this email: your password stays the same.\n\n'
          'Saamvy Marine Export International LLP',
          [user.email])
