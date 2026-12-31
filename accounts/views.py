from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework_simplejwt.tokens import RefreshToken

from saamvy import notify
from saamvy.params import int_param

from .models import ActivityLog, PartnerProfile, User, log
from .permissions import IsAdminRole
from .serializers import AlreadyApplied, PartnerAdminSerializer, PartnerRequestSerializer, user_payload


class LoginView(APIView):
    """Email + password. Explains why a partner cannot sign in (pending, rejected, disabled)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'login'

    def post(self, request):
        email = str(request.data.get('email', '')).strip().lower()
        password = str(request.data.get('password', ''))
        user = User.objects.filter(email__iexact=email).first()
        if not user:
            User().set_password(password)  # take as long as a real check, so timing does not reveal who has an account
        if not user or not user.check_password(password):
            return Response({'code': 'invalid', 'detail': 'Email and password do not match.'}, status=400)
        if user.role == 'partner':
            p = getattr(user, 'partner', None)
            if not p:
                return Response({'code': 'invalid'}, status=400)
            if p.status == PartnerProfile.Status.PENDING:
                return Response({'code': 'pending'}, status=403)
            if p.status == PartnerProfile.Status.REJECTED:
                return Response({'code': 'rejected'}, status=403)
            if not p.enabled:
                return Response({'code': 'disabled'}, status=403)
        if not user.is_active:
            return Response({'code': 'disabled'}, status=403)
        refresh = RefreshToken.for_user(user)
        user.last_login = timezone.now()
        user.save(update_fields=['last_login'])
        return Response({'access': str(refresh.access_token), 'refresh': str(refresh), 'user': user_payload(user)})


@api_view(['GET'])
def me(request):
    return Response(user_payload(request.user))


class PasswordResetView(APIView):
    """Emails a link to choose a new password. Answers the same whether or not the email has an
    account, so the form cannot be used to find out who is registered."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'password_reset'

    def post(self, request):
        # Only accounts that can sign in (is_active follows a partner's status), as Django's own form does.
        user = User.objects.filter(email__iexact=str(request.data.get('email', '')).strip(), is_active=True).first()
        if user:
            # The token goes after the #, so browsers never send it to a server or put it in a log.
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            link = f'{settings.SITE_URL}/#reset-password/{uid}/{default_token_generator.make_token(user)}'
            notify.password_reset(user, link)
        return Response({'status': 'sent'})


class PasswordResetConfirmView(APIView):
    """Sets the new password. Django's token stops working once the password changes, so a link works once."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'login'

    def post(self, request):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(str(request.data.get('uid', '')))))
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            user = None
        if not user or not default_token_generator.check_token(user, str(request.data.get('token', ''))):
            return Response({'code': 'invalid_link', 'detail': 'This link has expired or was already used.'}, status=400)
        password = str(request.data.get('password', ''))
        try:
            validate_password(password, user)
        except ValidationError as e:
            return Response({'code': 'weak', 'detail': ' '.join(e.messages)}, status=400)
        user.set_password(password)
        user.save(update_fields=['password'])
        log(user, 'Reset password', user.email)
        return Response({'status': 'changed'})


class PartnerRequestView(APIView):
    """Public form: someone asks to become a partner. Creates an inactive login."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'partner_request'

    def post(self, request):
        s = PartnerRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            profile = s.save()
        except AlreadyApplied:
            return Response({'code': 'exists', 'detail': 'A request with this email already exists.'}, status=409)
        notify.partner_requested(profile)
        return Response({'status': 'pending'}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([AllowAny])
@authentication_classes([])
def partner_request_status(request):
    email = str(request.query_params.get('email', '')).strip()
    p = PartnerProfile.objects.filter(user__email__iexact=email).first()
    if not p:
        return Response({'status': 'none'})
    st = 'disabled' if p.status == 'approved' and not p.enabled else p.status
    return Response({'status': st, 'reason': p.reject_reason})


partner_request_status.cls.throttle_scope = 'request_status'


class PartnerAdminViewSet(ReadOnlyModelViewSet):
    """List partner requests and accounts; accept, reject, enable, disable."""

    permission_classes = [IsAdminRole]
    serializer_class = PartnerAdminSerializer

    def get_queryset(self):
        money = DecimalField(max_digits=20, decimal_places=4)
        amount = ExpressionWrapper(F('sales__qty_kg') * F('sales__rate_per_kg'), output_field=money)
        # amount x rate, divided by 100 in the serializer: SQLite would round an integer division down.
        commission = ExpressionWrapper(amount * F('sales__commission_pct'), output_field=money)
        return (PartnerProfile.objects.select_related('user')
                .annotate(sales_count=Count('sales'),
                          sales_amount=Coalesce(Sum(amount), Value(0), output_field=money),
                          commission_x100=Coalesce(Sum(commission), Value(0), output_field=money)))

    def partial_update(self, request, pk=None):
        """Set the commission rate. Sales already recorded keep the rate they were saved with."""
        s = self.get_serializer(self.get_object(), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        p = s.save()
        log(request.user, f'Set commission to {float(p.commission_pct):g}%', p.company)
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    def _change(self, request, pk, action_name, mail=None, **fields):
        p = get_object_or_404(PartnerProfile.objects.select_related('user'), pk=pk)
        for k, v in fields.items():
            setattr(p, k, v)
        p.reviewed_at = timezone.now()
        p.reviewed_by = request.user
        p.save()
        p.sync_user()
        log(request.user, action_name, p.company)
        if mail:
            mail(p)
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        return self._change(request, pk, 'Accepted partner request', mail=notify.partner_approved,
                            status='approved', enabled=True, reject_reason='')

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        reason = str(request.data.get('reason', ''))[:300].strip()
        return self._change(request, pk, 'Rejected partner request', mail=notify.partner_rejected,
                            status='rejected', reject_reason=reason)

    @action(detail=True, methods=['post'])
    def enable(self, request, pk=None):
        return self._change(request, pk, 'Enabled partner', enabled=True)

    @action(detail=True, methods=['post'])
    def disable(self, request, pk=None):
        return self._change(request, pk, 'Disabled partner', enabled=False)


@api_view(['GET'])
@permission_classes([IsAdminRole])
def activity(request):
    limit = int_param(request.query_params, 'limit', 200, 1000)
    rows = ActivityLog.objects.all()[:limit]
    return Response([{'id': a.id, 'at': a.at, 'actor': a.actor, 'action': a.action, 'detail': a.detail} for a in rows])
