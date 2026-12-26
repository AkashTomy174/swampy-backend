from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register('admin/products', views.ProductAdminViewSet, basename='admin-products')
urlpatterns = [path('products/', views.PublicProductList.as_view())] + router.urls
