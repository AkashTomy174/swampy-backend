from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework_simplejwt.tokens import RefreshToken

from saamvy import notify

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
def partner_request_status(request):
    email = str(request.query_params.get('email', '')).strip()
    p = PartnerProfile.objects.filter(user__email__iexact=email).first()
    if not p:
        return Response({'status': 'none'})
    st = 'disabled' if p.status == 'approved' and not p.enabled else p.status
    return Response({'status': st, 'reason': p.reject_reason})


class PartnerAdminViewSet(ReadOnlyModelViewSet):
    """List partner requests and accounts; accept, reject, enable, disable."""

    permission_classes = [IsAdminRole]
    serializer_class = PartnerAdminSerializer

    def get_queryset(self):
        amount = ExpressionWrapper(F('sales__qty_kg') * F('sales__rate_per_kg'), output_field=DecimalField(max_digits=16, decimal_places=2))
        return (PartnerProfile.objects.select_related('user')
                .annotate(sales_count=Count('sales'), sales_amount=Coalesce(Sum(amount), Value(0), output_field=DecimalField(max_digits=16, decimal_places=2))))

    def _change(self, request, pk, action_name, mail=None, **fields):
        p = PartnerProfile.objects.select_related('user').get(pk=pk)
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
    limit = min(int(request.query_params.get('limit', 200)), 1000)
    rows = ActivityLog.objects.all()[:limit]
    return Response([{'id': a.id, 'at': a.at, 'actor': a.actor, 'action': a.action, 'detail': a.detail} for a in rows])
