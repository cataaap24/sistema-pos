"""Rutas principales del proyecto PVenta."""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('ventas.urls')),
]

# Sirve las imágenes subidas (media/) solo en desarrollo; static() no hace nada si DEBUG=False
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
