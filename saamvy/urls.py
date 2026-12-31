from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path
from django.views.static import serve

urlpatterns = [
    path('healthz', lambda request: HttpResponse('ok')),
    path('django-admin/', admin.site.urls),
    path('api/', include('accounts.urls')),
    path('api/', include('catalog.urls')),
    path('api/', include('sales.urls')),
    # ponytail: Django serves the few product photos itself; use a bucket or CDN if traffic grows.
    path('media/<path:path>', serve, {'document_root': settings.MEDIA_ROOT}),
]
