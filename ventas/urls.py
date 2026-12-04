from django.contrib.auth.decorators import login_required
from django.urls import path
from . import views
from django.conf import settings
from django.conf.urls.static import static
urlpatterns = [
    path('', login_required(views.ventas_view), name='ventas'),
    path('clientes/', login_required(views.clientes_view), name='clientes'),
    path('add_cliente/', login_required(views.add_cliente_view), name='AddCliente'),
    path('edit_cliente/', login_required(views.edit_cliente_view), name='EditCliente'),
    path('delete_cliente/', login_required(views.delete_cliente_view), name='DeleteCliente'),
    path('productos/', login_required(views.productos_view), name='productos'),
    path('add_producto/', login_required(views.add_producto_view), name='AddProducto'),
    path('edit_producto/', login_required(views.edit_producto_view), name='EditProducto'),
    path('delete_producto/', login_required(views.delete_producto_view), name='DeleteProducto'),
    path('add_venta/', login_required(views.add_venta.as_view()), name='AddVenta'),
    path('export/', login_required(views.export_pdf_view), name="ExportPDF"),
    path('export/<id>/<iva>', login_required(views.export_pdf_view), name="ExportVentaPDF"), # URL con parámetros, captura id e iva y los pasa a la vista
    path('delete_venta/', login_required(views.delete_venta_view), name='DeleteVenta'),
    path('proveedores/', login_required(views.proveedores_view), name='proveedores'),
    path('add_proveedor/', login_required(views.add_proveedor_view), name='AddProveedor'),
    path('edit_proveedor/', login_required(views.edit_proveedor_view), name='EditProveedor'),
    path('delete_proveedor/', login_required(views.delete_proveedor_view), name='DeleteProveedor'),
    path('ingresos/', login_required(views.ingresos_view), name='ingresos'),
    path('add_ingreso/', login_required(views.add_ingreso.as_view()), name='AddIngreso'),
    path('delete_ingreso/', login_required(views.delete_ingreso_view), name='DeleteIngreso'),
    path('dashboard/', login_required(views.dashboard_view), name='dashboard'),
    path('dashboard/api/', login_required(views.dashboard_api), name='dashboard_api'),
    path('reportes/ventas/', login_required(views.reportes_ventas), name='reportes_ventas'),
    path('reportes/exportar-excel/', login_required(views.exportar_reporte_excel), name='exportar_reporte_excel'),
    path('reportes/exportar-pdf/', login_required(views.exportar_reporte_pdf), name='exportar_reporte_pdf'),
    path("informacion/", login_required(views.informacion_empresa), name="informacion"),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('verificar-pregunta/', views.verificar_pregunta_view, name='verificar_pregunta'),
    path('chatbot/', views.chatbot_view, name='chatbot'),
    path('api/chatbot/', views.chatbot_api, name='chatbot_api'),

] 

#Solo en modo debug sirve para cargar las imagenes
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


