from rest_framework import generics, viewsets
from rest_framework.permissions import AllowAny

from accounts.models import log
from accounts.permissions import IsAdminRole

from .models import Product
from .serializers import ProductSerializer, PublicProductSerializer


class PublicProductList(generics.ListAPIView):
    """Products shown on the website."""

    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = PublicProductSerializer
    pagination_class = None

    def get_queryset(self):
        return Product.objects.live().filter(active=True)


class ProductAdminViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = ProductSerializer
    pagination_class = None

    def get_queryset(self):
        return Product.objects.live()

    def perform_create(self, serializer):
        p = serializer.save()
        log(self.request.user, 'Added product', p.name)

    def perform_update(self, serializer):
        p = serializer.save()
        log(self.request.user, 'Edited product', p.name)

    def perform_destroy(self, instance):
        instance.deleted = True
        instance.active = False
        instance.save(update_fields=['deleted', 'active', 'updated_at'])
        log(self.request.user, 'Deleted product', instance.name)
