from django.contrib import admin
from ventas.models import Cliente, Producto, Proveedor, TipoProducto, MetodoPago, Profile
from django.contrib import admin
   
# Register your models here.
class ClienteAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'email', 'telefono', 'cedula')
    search_fields = ('nombre', 'cedula')
    filter_horizontal = ()
    list_filter = ()
    fieldsets = ()
    
admin.site.register(Cliente, ClienteAdmin)

class ProductoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'descripcion', 'stock', 'precio')
    search_fields = ('nombre', 'descripcion')
    filter_horizontal = ()
    list_filter = ()
    fieldsets = ()
    
admin.site.register(Producto, ProductoAdmin)

class TipoProductoAdmin(admin.ModelAdmin):
    list_display = ('id', 'nombre')
    search_fields = ('nombre',)

admin.site.register(TipoProducto, TipoProductoAdmin)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ['id', 'nombre_proveedor', 'telefono', 'email']
    list_filter = []  # Se quita referencia a 'fecha_creacion'
    search_fields = ['nombre_proveedor', 'email', 'telefono']
    ordering = ['-id']  # Se usa 'id' en lugar de 'fecha_creacion'
    
admin.site.register(Proveedor, ProveedorAdmin)

class MetodoPagoAdmin(admin.ModelAdmin):
    list_display = ('id', 'nombre')
    search_fields = ('nombre',)

admin.site.register(MetodoPago, MetodoPagoAdmin)

"""
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'telefono', 'domicilio', 'NIT')
    search_fields = ('nombre', 'NIT')
    readonly_fields = ('created', 'updated')
    filter_horizontal = ()
    list_filter = ()
    fieldsets = ()
    
admin.site.register(Empresa, EmpresaAdmin)
"""



@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
       list_display = ['user']
       search_fields = ['user__username', 'user__email']