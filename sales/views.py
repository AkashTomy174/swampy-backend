from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import PartnerProfile, log
from accounts.permissions import IsActivePartner, IsAdminRole
from saamvy import notify
from saamvy.params import int_param

from . import reports
from .models import SaleEntry
from .serializers import EnquirySerializer, SaleSerializer


def _label(e):
    return f'#{e.id} · {e.product.name} · {e.qty_kg:,.0f} kg'


def _report_args(params):
    partner = 'direct' if params.get('partner_id') == 'direct' else int_param(params, 'partner_id')
    return dict(partner=partner, product=int_param(params, 'product_id'), channel=params.get('channel') or None)


class SaleAdminViewSet(viewsets.ModelViewSet):
    """Manual sales entries. The list, newest entry first, is the entry log."""

    permission_classes = [IsAdminRole]
    serializer_class = SaleSerializer
    pagination_class = None

    def get_queryset(self):
        return SaleEntry.objects.select_related('product', 'partner', 'created_by')

    def list(self, request):
        limit = int_param(request.query_params, 'limit', 200, 2000)
        rows = self.get_queryset().order_by('-created_at', '-id')[:limit]
        return Response(self.get_serializer(rows, many=True).data)

    def perform_create(self, serializer):
        e = serializer.save(created_by=self.request.user)
        log(self.request.user, 'Added sales entry', _label(e))

    def perform_update(self, serializer):
        e = serializer.save(updated_by=self.request.user, updated_at=timezone.now())
        log(self.request.user, 'Edited sales entry', _label(e))

    def perform_destroy(self, instance):
        label = _label(instance)
        instance.delete()
        log(self.request.user, 'Deleted sales entry', label)

    @action(detail=False, methods=['get'])
    def report(self, request):
        frm, to = reports.parse_range(request.query_params, 30)
        rows = list(reports.filtered(frm, to, **_report_args(request.query_params)))
        return Response({'rows': self.get_serializer(rows, many=True).data, 'totals': reports.totals(rows)})

    @action(detail=False, methods=['get'], url_path='report-pdf')
    def report_pdf(self, request):
        frm, to = reports.parse_range(request.query_params, 30)
        args = _report_args(request.query_params)
        rows = list(reports.filtered(frm, to, **args))
        scope = 'All partners, products and channels'
        if args['partner'] and args['partner'] != 'direct':
            scope = f"Partner: {get_object_or_404(PartnerProfile, pk=args['partner']).company}"
        pdf = reports.sales_pdf('Sales report', scope, frm, to, rows, reports.totals(rows))
        res = HttpResponse(pdf, content_type='application/pdf')
        res['Content-Disposition'] = f'attachment; filename="saamvy-sales-{frm}-to-{to}.pdf"'
        return res


@api_view(['GET'])
@permission_classes([IsAdminRole])
def analytics(request):
    frm, to = reports.parse_range(request.query_params, 7)
    pf, pt = reports.previous(frm, to)
    rows = list(reports.filtered(frm, to))
    prev = list(reports.filtered(pf, pt))
    return Response({
        'from': frm, 'to': to, 'prev_from': pf, 'prev_to': pt,
        'totals': reports.totals(rows), 'prev_totals': reports.totals(prev),
        'pending': PartnerProfile.objects.filter(status='pending').count(),
        'active_partners': PartnerProfile.objects.filter(status='approved', enabled=True).count(),
        **reports.summary(rows, frm, to),
    })


class PartnerSalesView(APIView):
    """The signed-in partner's own sales."""

    permission_classes = [IsActivePartner]

    def get(self, request):
        frm, to = reports.parse_range(request.query_params, 30)
        pf, pt = reports.previous(frm, to)
        p = request.user.partner
        rows = list(reports.filtered(frm, to, partner=p.id))
        prev = list(reports.filtered(pf, pt, partner=p.id))
        return Response({'from': frm, 'to': to, 'rows': SaleSerializer(rows, many=True).data, 'totals': reports.totals(rows),
                         'prev_totals': reports.totals(prev), 'commission_pct': float(p.commission_pct), **reports.summary(rows, frm, to)})


@api_view(['GET'])
@permission_classes([IsActivePartner])
def partner_sales_pdf(request):
    frm, to = reports.parse_range(request.query_params, 30)
    p = request.user.partner
    rows = list(reports.filtered(frm, to, partner=p.id))
    pdf = reports.sales_pdf('Partner sales report', p.company, frm, to, rows, reports.totals(rows), partner_view=True)
    res = HttpResponse(pdf, content_type='application/pdf')
    res['Content-Disposition'] = f'attachment; filename="saamvy-{frm}-to-{to}.pdf"'
    return res


class EnquiryCreate(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = 'enquiry'

    def post(self, request):
        s = EnquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        notify.enquiry_received(s.save())
        return Response(s.data, status=201)
