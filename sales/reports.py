"""Sales report, analytics and PDF, shared by the admin and partner endpoints."""
from collections import defaultdict
from datetime import date, timedelta
from io import BytesIO
from xml.sax.saxutils import escape

from django.db.models import DecimalField, ExpressionWrapper, F
from django.utils import timezone

from .models import SaleEntry

CHANNELS = dict(SaleEntry.Channel.choices)


def parse_range(params, default_days=7):
    today = timezone.localdate()
    try:
        to = date.fromisoformat(params.get('to')) if params.get('to') else today
        frm = date.fromisoformat(params.get('from')) if params.get('from') else to - timedelta(days=default_days - 1)
    except ValueError:
        to, frm = today, today - timedelta(days=default_days - 1)
    if frm > to:
        frm, to = to, frm
    if (to - frm).days > 731:  # two years is plenty for one screen
        frm = to - timedelta(days=731)
    return frm, to


def previous(frm, to):
    n = (to - frm).days + 1
    return frm - timedelta(days=n), frm - timedelta(days=1)


def filtered(frm, to, partner=None, product=None, channel=None):
    qs = SaleEntry.objects.select_related('product', 'partner', 'created_by').filter(date__gte=frm, date__lte=to)
    if partner == 'direct':
        qs = qs.filter(partner__isnull=True)
    elif partner:
        qs = qs.filter(partner_id=partner)
    if product:
        qs = qs.filter(product_id=product)
    if channel:
        qs = qs.filter(channel=channel)
    return qs.annotate(line=ExpressionWrapper(F('qty_kg') * F('rate_per_kg'), output_field=DecimalField(max_digits=16, decimal_places=2)))


def totals(rows):
    amount = sum(float(r.line) for r in rows)
    qty = sum(float(r.qty_kg) for r in rows)
    commission = sum(float(r.commission) for r in rows)
    return {'amount': amount, 'qty_kg': qty, 'count': len(rows), 'avg_rate': amount / qty if qty else 0, 'commission': commission}


def summary(rows, frm, to):
    days = [frm + timedelta(days=i) for i in range((to - frm).days + 1)]
    by_day = {d: {'date': d.isoformat(), 'amount': 0.0, 'qty_kg': 0.0} for d in days}
    prod = defaultdict(lambda: {'amount': 0.0, 'qty_kg': 0.0})
    chan = defaultdict(float)
    part = defaultdict(float)
    for r in rows:
        a, q = float(r.line), float(r.qty_kg)
        by_day[r.date]['amount'] += a
        by_day[r.date]['qty_kg'] += q
        prod[r.product.name]['amount'] += a
        prod[r.product.name]['qty_kg'] += q
        chan[r.channel] += a
        part[r.partner.company if r.partner_id else 'Direct buyers'] += a
    return {
        'by_day': list(by_day.values()),
        'by_product': sorted(({'name': k, **v} for k, v in prod.items()), key=lambda x: -x['amount']),
        'by_channel': [{'channel': c, 'amount': chan[c]} for c in CHANNELS],
        'by_partner': sorted(({'name': k, 'amount': v} for k, v in part.items()), key=lambda x: -x['amount']),
    }


def sales_pdf(title, scope, frm, to, rows, tots, partner_view=False):
    """A4 PDF with a header, the totals (plus commission for a partner) and the entries table (reportlab)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    navy, gold = colors.HexColor('#071a3d'), colors.HexColor('#e9ad45')
    rs = lambda n: 'Rs ' + f'{n:,.0f}'
    buf = BytesIO()
    page = A4 if partner_view else landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=title, author='Saamvy Marine Export International LLP')
    st = getSampleStyleSheet()
    story = [
        Paragraph('<font color="#071a3d" size="20"><b>SAAMVY</b></font>  <font size="8" color="#5d6b84">MARINE EXPORT INTERNATIONAL LLP · Ernakulam, Kerala</font>', st['Normal']),
        Spacer(1, 6 * mm),
        Paragraph(f'<b>{title}</b> · {frm.strftime("%d %b %Y")} to {to.strftime("%d %b %Y")}', st['Heading3']),
        Paragraph(escape(scope), st['Normal']),  # company names are typed by the public
        Spacer(1, 4 * mm),
    ]
    labels = ['Sales value', 'Quantity', 'Entries', 'Average rate']
    values = [rs(tots['amount']), f"{tots['qty_kg']:,.0f} kg", str(tots['count']), rs(tots['avg_rate']) + ' / kg']
    if partner_view:
        labels.append('Commission')
        values.append(rs(tots['commission']))
    tiles = Table([labels, values])
    tiles.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f0f5f9')), ('FONTSIZE', (0, 0), (-1, 0), 8),
                               ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#5d6b84')), ('FONTSIZE', (0, 1), (-1, 1), 12),
                               ('FONTNAME', (0, 1), (-1, 1), 'Helvetica-Bold'), ('LINEABOVE', (0, 0), (-1, 0), 2, gold)]))
    story += [tiles, Spacer(1, 5 * mm)]
    if partner_view:
        head = ['Date', 'Product', 'Destination', 'Qty (kg)', 'Rate / kg', 'Amount']
        body = [[r.date.strftime('%d %b %Y'), r.product.name, r.destination, f'{r.qty_kg:,.0f}', rs(r.rate_per_kg), rs(r.line)] for r in rows]
    else:
        head = ['Date', 'Product', 'Buyer', 'Partner', 'Channel', 'Qty (kg)', 'Rate / kg', 'Amount']
        body = [[r.date.strftime('%d %b %Y'), r.product.name, r.buyer, r.partner.company if r.partner_id else 'Direct',
                 CHANNELS[r.channel], f'{r.qty_kg:,.0f}', rs(r.rate_per_kg), rs(r.line)] for r in rows]
    foot = ['Total'] + [''] * (len(head) - 4) + [f"{tots['qty_kg']:,.0f}", '', rs(tots['amount'])]
    t = Table([head] + body + [foot], repeatRows=1)
    n = len(head)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), navy), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8), ('ALIGN', (n - 3, 0), (-1, -1), 'RIGHT'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#f8fafc')]),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#fdf0d2')), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.HexColor('#dee5ee')),
    ]))
    story.append(t)
    doc.build(story)
    return buf.getvalue()
