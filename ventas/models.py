from django.db import models
from django.forms import model_to_dict
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Sum
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings
from datetime import timedelta
# Create your models here.

IVA_RATE = Decimal('0.19')

# MODELO: Cliente
# Propósito: Gestionar información de clientes del sistema
# Relaciones: Uno a muchos con Egreso (ventas)
class Cliente(models.Model):
    nombre = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    telefono = models.CharField(max_length=10, blank=True, null=True)
    cedula = models.CharField(max_length=10, unique=True)
    
    class Meta:
        verbose_name = 'cliente'               # Nombre singular en admin
        verbose_name_plural = 'clientes'       # Nombre plural en admin

    def __str__(self):
        return self.nombre  # Representación legible en admin y consultas
"""
Meta: Configuración "tras bambalinas" del modelo
verbose_name: En el admin de Django, en lugar de decir "Egreso" dirá "egreso"
verbose_name_plural: En listas dirá "egresos" en lugar de "Egresos"
ordering: Cuando hagas Egreso.objects.all(), vendrán ordenados por fecha
__str__: Cuando Django necesite mostrar el objeto, usará este formato  -  Muestra: "Egreso 1 - 2024-01-15"
"""
# MODELO: Proveedor
# Propósito: Administrar proveedores de productos del inventario
# Relaciones: Uno a muchos con Producto e Ingreso
class Proveedor(models.Model):
    nombre_proveedor = models.CharField(max_length=255)
    telefono = models.CharField(max_length=20, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    direccion = models.TextField(blank=True, null=True)
    
    class Meta:
        verbose_name = 'proveedor'
        verbose_name_plural = 'proveedores'
    
    def __str__(self):
        return self.nombre_proveedor
    
# MODELO: TipoProducto
# Propósito: Clasificar productos (bisutería o joyería)
class TipoProducto(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
   
    class Meta:
        verbose_name = 'tipo de producto'
        verbose_name_plural = 'tipos de productos'

    def __str__(self):
        return self.nombre

# MODELO: Producto
# Propósito: Gestionar el inventario de productos con información comercial
# Relaciones: Muchos a uno con TipoProducto y Proveedor
class Producto(models.Model):
    
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    costo = models.PositiveIntegerField()
    precio = models.PositiveIntegerField()
    imagen = models.ImageField(upload_to='productos', null=True, blank=True)
    tipo = models.ForeignKey(TipoProducto, on_delete=models.SET_NULL, null=True, blank=True)
    stock = models.PositiveIntegerField(default=0)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.SET_NULL, null=True, blank=True, related_name='productos')
    class Meta:
        verbose_name = 'producto'
        verbose_name_plural = 'productos'

    def __str__(self):
        return self.nombre
    
    def toJSON(self):
        """
        Serializa el producto a formato JSON para APIs y respuestas AJAX
        Excluye el campo 'created'
        Resultado: {'id': 1, 'nombre': 'Laptop', 'precio': 1000, ...} --> diccionario
        """
        item = model_to_dict(self, exclude=['created'])
        return item

# MODELO: MetodoPago
# Propósito: Catalogar diferentes formas de pago aceptadas (efectivo, tarjeta, transferencia)   
class MetodoPago(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
    descripcion = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'método de pago'
        verbose_name_plural = 'métodos de pago'

    def __str__(self):
        return self.nombre

# MODELO: Egreso
# Propósito: Registrar ventas o salidas de inventario (facturas de venta)
# Representa una transacción completa de venta con múltiples productos
class Egreso(models.Model):
    fecha = models.DateField(default=timezone.now, null=True, blank=True)
    cliente = models.ForeignKey('Cliente', on_delete=models.SET_NULL, null=True, related_name='egresos')
    total = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    comentarios = models.TextField(blank=True, null=True)
    desglosar = models.BooleanField(default=True)
    metodo_pago = models.ForeignKey('MetodoPago', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'egreso'
        verbose_name_plural = 'egresos'
        ordering = ['fecha'] # Ordenamiento por fecha ascendente

    def __str__(self):
        return f"Egreso {self.id} - {self.fecha}" # Identificador legible

    def calcular_total(self):
        """
        Calcula el total sumando todos los ProductosEgreso asociados
        Actualiza el campo total del egreso con redondeo preciso
        """
        # Aggregate Sum para obtener total eficientemente desde la BD
        total = ProductosEgreso.objects.filter(egreso=self).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
        # Redondeo bancario (half-up) para precisión monetaria
        total = Decimal(total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        # Actualización atómica del total
        self.total = total
        self.save(update_fields=['total'])
        return self.total

# MODELO: ProductosEgreso
# Propósito: Detalle de productos en una venta (líneas de factura)
# Cada instancia representa un producto vendido en una venta específica
class ProductosEgreso(models.Model):
    egreso = models.ForeignKey(Egreso, on_delete=models.CASCADE, related_name='productos_egreso')
    producto = models.ForeignKey('Producto', on_delete=models.CASCADE)
    cantidad = models.IntegerField(null=False)
    precio = models.DecimalField(max_digits=20, decimal_places=2, null=False, default=0)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2, null=False, default=0)
    iva = models.DecimalField(max_digits=20, decimal_places=2, null=False, default=0)
    total = models.DecimalField(max_digits=20, decimal_places=2, null=False, default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'producto egreso'
        verbose_name_plural = 'productos egreso'
        ordering = ['created']

    def __str__(self):
        return self.producto.nombre if self.producto else "Producto"  # Nombre seguro

    def toJSON(self):
        """Serialización para APIs incluyendo nombre del producto"""
        item = model_to_dict(self, exclude=['created'])
        item['producto'] = self.producto.nombre
        return item

    def save(self, *args, **kwargs):
        """
        OVERRIDE: Calcula automáticamente valores financieros y actualiza stock
        Lógica crítica que requiere precisión decimal y manejo de stock
        """
        # Conversión a tipos apropiados para cálculos
        cantidad_int = int(self.cantidad)
        precio_dec = Decimal(self.precio)

        # Calcular subtotal (precio * cantidad)
        self.subtotal = (Decimal(cantidad_int) * precio_dec).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        # Decidir si aplica IVA según el egreso
        desglosar = getattr(self.egreso, 'desglosar', False) # Obtener el atributo 'desglosar' de self.egreso, si no existe, usa False
        
        if desglosar:
            #  subtotal = total / 1.19, iva = total - subtotal
            self.subtotal = (self.subtotal / Decimal('1.19')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            self.iva = (Decimal(cantidad_int) * precio_dec - self.subtotal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        else:
            self.iva = Decimal('0.00')

        # Total (siempre el valor original: precio * cantidad)
        self.total = (Decimal(cantidad_int) * precio_dec).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        # Calcular diferencia para stock (si ya existía el registro)
        if self.pk:
            old = ProductosEgreso.objects.get(pk=self.pk)
            diferencia = int(self.cantidad) - int(old.cantidad)
        else:
            diferencia = int(self.cantidad)
        # Guardar el registro - Llama al método save() ORIGINAL de la clase padre (models.Model)
        super().save(*args, **kwargs)

        # Actualizar stock del producto: para un EGRESO (venta) restamos la diferencia
        #      diferencia > 0 => restar más stock, diferencia < 0 => devolver stock
        prod = self.producto
        prod.stock = int(prod.stock) - int(diferencia)
        prod.save(update_fields=['stock'])

# MODELO: Ingreso  
# Propósito: Registrar compras o entradas de inventario desde proveedores
# Similar a Egreso pero para compras en lugar de ventas     
class Ingreso(models.Model):
    fecha_ingreso = models.DateField(default=timezone.now, null=True, blank=True)
    proveedor = models.ForeignKey('Proveedor', on_delete=models.SET_NULL, null=True, related_name='ingresos')
    total = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    desglosar = models.BooleanField(default=True)
    comentarios = models.TextField(blank=True, null=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta: 
        verbose_name = 'ingreso'
        verbose_name_plural = 'ingresos'
        ordering = ['-fecha_ingreso']
    
    def __str__(self):
        return f"Ingreso #{self.id} - {self.proveedor}"

    def calcular_total(self):
        """Suma los totales de los productos asociados y actualiza el ingreso"""
        total = sum([p.total for p in self.productos_ingreso.all()])
        self.total = total
        self.save(update_fields=['total'])
        return total

class ProductosIngreso(models.Model):
    ingreso = models.ForeignKey('Ingreso', on_delete=models.CASCADE, related_name='productos_ingreso')
    producto = models.ForeignKey('Producto', on_delete=models.CASCADE)
    cantidad = models.IntegerField(null=False)  # Cambiado de DecimalField a IntegerField
    costo_unitario = models.DecimalField(max_digits=20, decimal_places=2)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    iva = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'producto ingreso'
        verbose_name_plural = 'productos ingreso'
        ordering = ['created']

    def save(self, *args, **kwargs):
        # Convertir cantidad a Decimal para los cálculos
        cantidad_dec = Decimal(str(self.cantidad))
        costo_unitario_dec = Decimal(str(self.costo_unitario))

        # Calcular el total bruto (costo * cantidad)
        total_bruto = cantidad_dec * costo_unitario_dec

        # Verificar si el ingreso desglosa IVA
        desglosar = getattr(self.ingreso, "desglosar", False)
        
        if desglosar:
            # Cálculo consistente: subtotal = total_bruto / 1.19, iva = total_bruto - subtotal
            self.subtotal = (total_bruto / Decimal('1.19')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            self.iva = (total_bruto - self.subtotal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        else:
            self.subtotal = total_bruto.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            self.iva = Decimal('0.00')

        # Total siempre es el valor original (costo * cantidad)
        self.total = total_bruto.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        # Guardar producto primero para obtener PK
        super().save(*args, **kwargs)

        # Actualizar stock del producto - ahora es directo porque cantidad es int
        self.producto.stock += self.cantidad
        self.producto.save()

        # Actualizar total del ingreso
        self.ingreso.calcular_total()

    def __str__(self):
        return f"{self.producto.nombre} - {self.cantidad}" # Representación descriptiva

    def toJSON(self):
        item = model_to_dict(self, exclude=['created'])
        item['producto'] = self.producto.nombre
        return item

# MODELO: Profile (Extensión de Usuario)
# Propósito: Extender el modelo User de Django con campos de seguridad adicionales
#  Usa OneToOne para relación 1:1 con User model nativo
class Profile(models.Model):
    """
    Modelo extendido de usuario para almacenar información adicional
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    pregunta_seguridad = models.CharField(
        max_length=200,
        default="¿Cuál es el nombre de tu mascota?",
        help_text="Pregunta de seguridad"
    )
    respuesta_seguridad = models.CharField(
        max_length=100,
        help_text="Respuesta a la pregunta de seguridad (se guarda en minúsculas)"
    )
    
    # Campos para autenticación de dos factores (2FA)
    pin_code = models.CharField(max_length=4, blank=True, null=True)
    pin_created_at = models.DateTimeField(blank=True, null=True)
    failed_login_attempts = models.IntegerField(default=0)
    last_failed_login = models.DateTimeField(blank=True, null=True)
    
    def save(self, *args, **kwargs):
        """
        OVERRIDE: Normaliza respuesta de seguridad para comparación case-insensitive
        """
        if self.respuesta_seguridad:
            self.respuesta_seguridad = self.respuesta_seguridad.lower().strip()
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"Profile de {self.user.username}"
    
    def generar_pin(self):
        import random
        """
        Genera un PIN numérico de 4 dígitos para autenticación temporal
        Retorna: String con PIN de 4 dígitos
        """
        self.pin_code = str(random.randint(1000, 9999))
        self.pin_created_at = timezone.now()
        self.save()
        return self.pin_code
    
    def pin_expirado(self):
        """
        Verifica si el PIN ha expirado según tiempo configurado
        Retorna: Boolean (True si expirado)
        """
        if not self.pin_created_at:
            return True  # Sin PIN creado = expirado
            
        # Calcular expiración (default 10 minutos desde settings)
        expiracion = self.pin_created_at + timedelta(
            minutes=getattr(settings, 'PIN_EXPIRATION_TIME', 10)
        )
        return timezone.now() > expiracion
    
    def esta_bloqueado(self):
        """
        Verifica si el usuario está bloqueado por intentos fallidos
        Lógica: Bloquea por 5 minutos después de intentos fallidos
        Retorna: Boolean (True si bloqueado)
        """
        # Solo bloquear si last_failed_login no es None (indicando fallo en pregunta) y el tiempo no ha pasado
        if not self.last_failed_login:
            return False
            
        # Calcular cuándo termina el bloqueo
        bloqueo_hasta = self.last_failed_login + timedelta(
            minutes=getattr(settings, 'ACCOUNT_LOCKOUT_TIME', 5)
        )
        
        # Si ya pasó el tiempo de bloqueo, resetear automáticamente
        if timezone.now() >= bloqueo_hasta:
            self.failed_login_attempts = 0
            self.last_failed_login = None
            self.save()
            return False
            
        # Si todavía está dentro del período de bloqueo
        return True
    
    def tiempo_restante_bloqueo(self):
        """
        Calcula minutos restantes de bloqueo
        Retorna: Entero con minutos restantes (0 si no está bloqueado)
        """
        if not self.last_failed_login:
            return 0
            
        bloqueo_hasta = self.last_failed_login + timedelta(
            minutes=getattr(settings, 'ACCOUNT_LOCKOUT_TIME', 5)
        )
        
        tiempo_restante = (bloqueo_hasta - timezone.now()).total_seconds() / 60
        return max(0, int(tiempo_restante))
    
    def desbloquear_usuario(self):
        """Desbloquea al usuario completamente - MÉTODO CLAVE"""
        self.failed_login_attempts = 0
        self.last_failed_login = None
        try:
            self.save()
            print("DEBUG: Profile guardado exitosamente en desbloquear_usuario")
        except Exception as e:
            print(f"ERROR: No se pudo guardar profile en desbloquear_usuario: {e}")
    
# SEÑALES (SIGNALS) - PATRÓN OBSERVER
# Propósito: Automatizar creación de Profile cuando se crea un User
@receiver(post_save, sender=User)
def crear_profile_usuario(sender, instance, created, **kwargs):
    """
    SEÑAL: Crea un Profile automáticamente al crear un User
    Se ejecuta después de cada save() en User
    """
    if created: # Solo si es nuevo usuario (no update)
        Profile.objects.create(user=instance)

@receiver(post_save, sender=User)
def guardar_profile_usuario(sender, instance, **kwargs):
    """
    SEÑAL: Guarda el Profile cuando se guarda el User
    Asegura consistencia entre User y Profile
    """
    if hasattr(instance, 'profile'):
        instance.profile.save()
    
# MODELO: ChatbotQuery
# Propósito: Almacenar historial de consultas al chatbot para analytics y mejora 
class ChatbotQuery(models.Model):
    usuario = models.CharField(max_length=100, default='Anónimo')
    pregunta = models.TextField()  # Permite texto largo
    respuesta = models.TextField()  # Permite texto largo
    tipo_analisis = models.CharField(max_length=50, blank=True, null=True)
    fecha = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = 'consulta chatbot'
        verbose_name_plural = 'consultas chatbot'
        ordering = ['-fecha']
        db_table = 'chatbot_query'  # Nombre explícito de tabla
        
    def __str__(self):
        return f"{self.usuario} - {self.fecha.strftime('%d/%m/%Y %H:%M')}" # Formato legible
    
    def save(self, *args, **kwargs):
        """
        OVERRIDE: Limita longitudes para prevenir overflow en base de datos
        Medida de seguridad para datos de texto muy largos
        """
        # Truncar pregunta si excede 1000 caracteres
        if len(self.pregunta) > 1000:
            self.pregunta = self.pregunta[:1000]
        if len(self.respuesta) > 10000:
            self.respuesta = self.respuesta[:10000]
        if self.tipo_analisis and len(self.tipo_analisis) > 50:
            self.tipo_analisis = self.tipo_analisis[:50]
        
        super().save(*args, **kwargs)