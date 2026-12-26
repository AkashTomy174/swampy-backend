from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register('admin/sales', views.SaleAdminViewSet, basename='admin-sales')
urlpatterns = [
    path('admin/sales/report.pdf', views.SaleAdminViewSet.as_view({'get': 'report_pdf'})),
    path('admin/analytics/', views.analytics),
    path('partner/sales/', views.PartnerSalesView.as_view()),
    path('partner/sales/report.pdf', views.partner_sales_pdf),
    path('enquiries/', views.EnquiryCreate.as_view()),
] + router.urls
