from django.urls import path
from rest_framework.routers import SimpleRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

router = SimpleRouter()
router.register('admin/partners', views.PartnerAdminViewSet, basename='admin-partners')

urlpatterns = [
    path('auth/login/', views.LoginView.as_view()),
    path('auth/refresh/', TokenRefreshView.as_view()),
    path('auth/me/', views.me),
    path('auth/password-reset/', views.PasswordResetView.as_view()),
    path('auth/password-reset/confirm/', views.PasswordResetConfirmView.as_view()),
    path('partners/request/', views.PartnerRequestView.as_view()),
    path('partners/request-status/', views.partner_request_status),
    path('admin/activity/', views.activity),
] + router.urls
