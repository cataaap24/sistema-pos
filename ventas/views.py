from django.shortcuts import render, redirect
from django.shortcuts import get_object_or_404
from .forms import AddClienteForm, EditarClienteForm, AddProductoForm, EditarProductoForm, AddProveedorForm, EditarProveedorForm
from django.contrib import messages
from .models import Cliente, Producto, Egreso, ProductosEgreso, Proveedor, Ingreso, ProductosIngreso, MetodoPago, ChatbotQuery
from django.views.generic import ListView
from django.http import JsonResponse, HttpResponse, Http404
from django.views.decorators.csrf import ensure_csrf_cookie
from .templatetags.formato import moneda
from django.template.loader import get_template
from django.conf import settings
from datetime import datetime
import json
from io import BytesIO
from xhtml2pdf import pisa
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from django.db.models import Sum, F, ExpressionWrapper, DecimalField, Count, Avg
from datetime import timedelta
from django.db import transaction
from decimal import Decimal
import base64
import os
import locale
import logging

logger = logging.getLogger(__name__)

# Nombres de meses/días en español. 'Spanish_Spain' es el nombre en Windows;
# los otros sirven en Linux/macOS. Si ninguno existe, se usa el locale por defecto.
for _loc in ('Spanish_Spain', 'es_ES.UTF-8', 'es_CO.UTF-8', 'es_ES', 'es'):
    try:
        locale.setlocale(locale.LC_TIME, _loc)
        break
    except locale.Error:
        continue
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.contrib.auth.models import User
from django.views.decorators.csrf import csrf_protect
import requests
# ----------------------------------------------------------- 
# Este archivo contiene las vistas (views) de la app 
# - Define vistas basadas en funciones (function-based views) y
#   una vista basada en clase (ListView llamada add_venta).
# - Maneja CRUD de clientes, productos, proveedores, ingresos y ventas.
# - Proporciona endpoints AJAX (POST con 'action') para operaciones
#   como autocompletar, obtener detalles, guardar ventas/ingresos.
# - Genera reportes y exportaciones (PDF, Excel).
# - Usa transacciones para operaciones críticas (guardar venta).
# ------------------------------------------------------------

EMPRESA_CONFIG = {
    'nombre': 'Nombre de tu Empresa',
    'telefono': '1234567890',
    'domicilio': 'Dirección de tu empresa 123',
    'NIT': '123456789',
    'email': 'empresa@ejemplo.com',
    'logo': 'index/img/logo.png',
    'moneda': '$',
}


# Obtener configuraciones de settings.py o usar valores por defecto
PIN_EXPIRATION_TIME = getattr(settings, 'PIN_EXPIRATION_TIME', 10)
MAX_LOGIN_ATTEMPTS = getattr(settings, 'MAX_LOGIN_ATTEMPTS', 3)
ACCOUNT_LOCKOUT_TIME = getattr(settings, 'ACCOUNT_LOCKOUT_TIME', 5)

def enviar_pin_email(user, pin):
    """Envía el PIN al correo del usuario"""
    subject = 'Código de Verificación - Sistema POS'
    message = f'''
    Hola {user.get_full_name() or user.username},

    Tu código de verificación es: {pin}

    Este código expirará en {PIN_EXPIRATION_TIME} minutos.

    Si no solicitaste este código, ignora este mensaje.

    Saludos,
    Sistema POS
    '''

    try:
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
        return True
    except Exception as e:
        logger.error(f"Error al enviar email: {e}")
        return False

@csrf_protect
def verificar_pregunta_view(request):
    """
    Vista para verificar la pregunta de seguridad
    """
    logger.debug("=== INICIANDO verificar_pregunta_view ===")

    # Verificar que venimos del flujo de login
    if 'usuario_seguridad' not in request.session:
        logger.debug("DEBUG: No hay usuario_seguridad en sesión")
        messages.error(request, 'Acceso no autorizado')
        return redirect('login')

    if request.method == 'POST':
        logger.debug("DEBUG: Método POST recibido")
        respuesta = request.POST.get('respuesta', '').lower().strip()
        username = request.session.get('usuario_seguridad')
        logger.debug(f"DEBUG: Usuario en sesión: {username}")

        try:
            user = User.objects.get(username=username)
            profile = user.profile

            # DEBUG: Estado ANTES del reset
            logger.debug("DEBUG ANTES RESET:")
            logger.debug(f"  - Usuario: {username}")
            logger.debug(f"  - Intentos fallidos: {profile.failed_login_attempts}")
            logger.debug(f"  - Last failed login: {profile.last_failed_login}")

            if respuesta == profile.respuesta_seguridad.strip().lower():
                logger.debug("DEBUG: Respuesta CORRECTA - Procediendo a resetear y enviar PIN")

                # Reset completo del usuario
                profile.desbloquear_usuario()
                profile.refresh_from_db()

                logger.debug("DEBUG: Estado después del reset:")
                logger.debug(f"  - Intentos: {profile.failed_login_attempts}")
                logger.debug(f"  - Last failed login: {profile.last_failed_login}")

                # Limpiar sesión de pregunta de seguridad
                request.session.pop('usuario_seguridad', None)
                request.session.pop('pregunta_seguridad', None)

                messages.success(request, '✅ Validación correcta. Ahora puedes iniciar sesión normalmente.')
                return redirect('login')

            else:
                logger.debug("DEBUG: Respuesta INCORRECTA - Activando bloqueo")
                # Respuesta incorrecta - activar bloqueo
                profile.last_failed_login = timezone.now()
                profile.save()
                profile.refresh_from_db()

                logger.debug("DEBUG: Estado después de respuesta incorrecta:")
                logger.debug(f"  - Intentos: {profile.failed_login_attempts}")
                logger.debug(f"  - Last failed login: {profile.last_failed_login}")

                messages.error(request, f'Respuesta incorrecta. Tu cuenta ha sido bloqueada por {getattr(settings, "ACCOUNT_LOCKOUT_TIME", 5)} minutos.')

                # Limpiar sesión
                request.session.pop('usuario_seguridad', None)
                request.session.pop('pregunta_seguridad', None)
                return redirect('login')

        except User.DoesNotExist as e:
            logger.error(f"DEBUG: Error - Usuario no existe: {e}")
            messages.error(request, 'Error en la validación.')
            # Limpiar sesión
            request.session.pop('usuario_seguridad', None)
            request.session.pop('pregunta_seguridad', None)
            return redirect('login')

    # GET request
    pregunta = request.session.get('pregunta_seguridad')
    if not pregunta:
        messages.error(request, 'Sesión inválida')
        return redirect('login')

    logger.debug(f"DEBUG: Mostrando pregunta: {pregunta}")
    return render(request, 'pregunta_seguridad.html', {
        'pregunta': pregunta
    })

@csrf_protect
def login_view(request):
    """
    Vista simplificada para iniciar sesión con PIN
    """
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    # limpiar sesiones de PIN residuales al cargar la página
    if request.method == 'GET':
        if 'etapa_pin' in request.session:
            del request.session['etapa_pin']
        if 'user_id_pendiente' in request.session:
            del request.session['user_id_pendiente']

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        pin_code = request.POST.get('pin_code', '')

        # ETAPA 2: Verificación de PIN
        if 'etapa_pin' in request.session:
            try:
                user = User.objects.get(id=request.session['user_id_pendiente'])
                profile = user.profile

                if pin_code == profile.pin_code and not profile.pin_expirado():
                    # Login exitoso
                    login(request, user)
                    profile.failed_login_attempts = 0
                    profile.last_failed_login = None
                    profile.pin_code = None
                    profile.save()

                    # Limpiar sesión
                    if 'etapa_pin' in request.session:
                        del request.session['etapa_pin']
                    if 'user_id_pendiente' in request.session:
                        del request.session['user_id_pendiente']

                    messages.success(request, f'¡Bienvenido {user.username}!')
                    next_url = request.GET.get('next', settings.LOGIN_REDIRECT_URL)
                    return redirect(next_url)
                else:
                    messages.error(request, 'PIN incorrecto o expirado')
                    return render(request, 'login.html', {'mostrar_pin': True})

            except User.DoesNotExist:
                messages.error(request, 'Error en la verificación')
                # Limpiar sesión de PIN
                if 'etapa_pin' in request.session:
                    del request.session['etapa_pin']
                if 'user_id_pendiente' in request.session:
                    del request.session['user_id_pendiente']
                return render(request, 'login.html')

        # ETAPA 1: Verificación de credenciales
        else:
            user = authenticate(request, username=username, password=password)

            if user is not None:
                # Forzar recarga del perfil desde DB
                user.profile.refresh_from_db()

                logger.debug(f"DEBUG: Usuario {username} autenticado correctamente")
                logger.debug("DEBUG: Estado del usuario:")
                logger.debug(f"  - Intentos: {user.profile.failed_login_attempts}")
                logger.debug(f"  - Last failed: {user.profile.last_failed_login}")
                logger.debug(f"  - Está bloqueado: {user.profile.esta_bloqueado()}")

                # Verificar si el usuario tiene email
                if not user.email:
                    messages.error(request, 'Tu usuario no tiene email configurado. Contacta al administrador.')
                    # Limpiar sesión de PIN por si acaso
                    if 'etapa_pin' in request.session:
                        del request.session['etapa_pin']
                    if 'user_id_pendiente' in request.session:
                        del request.session['user_id_pendiente']
                    return redirect('login')

                # Verificar bloqueo PRIMERO, antes de la pregunta de seguridad
                if user.profile.esta_bloqueado():
                    tiempo_restante = user.profile.tiempo_restante_bloqueo()
                    logger.debug(f"DEBUG: Usuario BLOQUEADO - {tiempo_restante} minutos restantes")
                    messages.error(request, f'Cuenta bloqueada. Intenta en {tiempo_restante} minutos.')
                    # Limpiar sesión de PIN por si acaso
                    if 'etapa_pin' in request.session:
                        del request.session['etapa_pin']
                    if 'user_id_pendiente' in request.session:
                        del request.session['user_id_pendiente']
                    return redirect('login')

                # Verificar si necesita pregunta de seguridad (después de 3 fallos)
                if user.profile.failed_login_attempts >= getattr(settings, 'MAX_LOGIN_ATTEMPTS', 3):
                    logger.debug(f"DEBUG: Mostrando pregunta de seguridad para {username}")
                    request.session['pregunta_seguridad'] = user.profile.pregunta_seguridad
                    request.session['usuario_seguridad'] = user.username
                    # Limpiar sesión de PIN por si acaso
                    if 'etapa_pin' in request.session:
                        del request.session['etapa_pin']
                    if 'user_id_pendiente' in request.session:
                        del request.session['user_id_pendiente']
                    return render(request, 'pregunta_seguridad.html', {
                        'pregunta': user.profile.pregunta_seguridad
                    })

                # Si llegamos aquí, todo está bien - generar PIN
                pin = user.profile.generar_pin()

                try:
                    enviar_pin_email(user, pin)

                    # Preparar para etapa de PIN
                    request.session['etapa_pin'] = True
                    request.session['user_id_pendiente'] = user.id

                    # Ocultar email
                    email_partes = user.email.split('@')
                    email_oculto = f"{email_partes[0][:2]}***@{email_partes[1]}"

                    messages.info(request, f'Se ha enviado un PIN a {email_oculto}')
                    return render(request, 'login.html', {'mostrar_pin': True})

                except Exception as e:
                    messages.error(request, f'Error al enviar el PIN: {str(e)}')
                    # Limpiar sesión de PIN
                    if 'etapa_pin' in request.session:
                        del request.session['etapa_pin']
                    if 'user_id_pendiente' in request.session:
                        del request.session['user_id_pendiente']
                    return redirect('login')

            else:
                # Credenciales incorrectas
                try:
                    user_obj = User.objects.get(username=username)
                    profile = user_obj.profile

                    # Solo incrementar si no está bloqueado
                    if not profile.esta_bloqueado():
                        profile.failed_login_attempts += 1
                        profile.save()
                        logger.debug(f"DEBUG: Incrementado intentos a {profile.failed_login_attempts}")
                    else:
                        tiempo_restante = profile.tiempo_restante_bloqueo()
                        messages.error(request, f'Cuenta bloqueada. Intenta en {tiempo_restante} minutos.')
                        # Limpiar sesión de PIN
                        if 'etapa_pin' in request.session:
                            del request.session['etapa_pin']
                        if 'user_id_pendiente' in request.session:
                            del request.session['user_id_pendiente']
                        return redirect('login')

                    # Mostrar pregunta solo después de MAX intentos
                    if profile.failed_login_attempts >= getattr(settings, 'MAX_LOGIN_ATTEMPTS', 3):
                        logger.debug(f"DEBUG: Mostrando pregunta de seguridad para {username} (credenciales incorrectas)")
                        request.session['pregunta_seguridad'] = profile.pregunta_seguridad
                        request.session['usuario_seguridad'] = user_obj.username
                        # Limpiar sesión de PIN
                        if 'etapa_pin' in request.session:
                            del request.session['etapa_pin']
                        if 'user_id_pendiente' in request.session:
                            del request.session['user_id_pendiente']
                        return render(request, 'pregunta_seguridad.html', {
                            'pregunta': profile.pregunta_seguridad
                        })
                    else:
                        intentos_restantes = getattr(settings, 'MAX_LOGIN_ATTEMPTS', 3) - profile.failed_login_attempts
                        messages.error(request, f'Usuario o contraseña incorrectos. Te quedan {intentos_restantes} intentos.')

                except User.DoesNotExist:
                    messages.error(request, 'Usuario o contraseña incorrectos')

                # limpiar sesión de PIN en caso de credenciales incorrectas
                if 'etapa_pin' in request.session:
                    del request.session['etapa_pin']
                if 'user_id_pendiente' in request.session:
                    del request.session['user_id_pendiente']

                return render(request, 'login.html')

    return render(request, 'login.html')

def logout_view(request):
    """
    Vista para cerrar sesión
    """
    logout(request)
    messages.success(request, 'Has cerrado sesión correctamente.')
    return redirect('login')

def clientes_view(request):
    """
    VISTA PRINCIPAL DE CLIENTES
    - Lista todos los clientes existentes en la base de datos
    - Prepara formularios vacíos para agregar y editar clientes
    - Renderiza la plantilla clientes.html con el contexto
    """
    # CONSULTA: Obtiene todos los clientes de la base de datos
    clientes = Cliente.objects.all() # SELECT * FROM cliente;
    
    # Crea instancias de formularios vacíos
    form_personal = AddClienteForm()
    form_editar = EditarClienteForm()
    
    # Prepara el contexto para la plantilla
    context = {
        'clientes': clientes,           # Lista de clientes para mostrar en tabla
        'form_personal': form_personal, # Formulario para agregar clientes
        'form_editar': form_editar      # Formulario para editar clientes
    }
    # Renderiza la plantilla 'clientes.html' con el contexto.
    return render(request, 'clientes.html', context)

def add_cliente_view(request):
    """
    VISTA PARA AGREGAR NUEVO CLIENTE
    - Procesa solicitudes POST del formulario de agregar cliente
    - Valida los datos con AddClienteForm
    - Guarda el cliente en la base de datos si es válido
    - Muestra mensajes de éxito o error
    """
    # Solo procesa solicitudes POST
    if request.method == 'POST':
        # Crea el formulario con los datos recibidos
        form = AddClienteForm(request.POST, request.FILES)
        
        # Verifica si el formulario es válido
        if form.is_valid():   # validación correcta
            # GUARDA: Inserta el nuevo cliente en la base de datos
            form.save()
            messages.success(request, "Cliente agregado correctamente.")
        else:  # manejar y mostrar errores de formulario
            # Recorre todos los errores del formulario
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    # Redirige siempre a la lista de clientes (POST-redirect-GET)
    return redirect('clientes')

def edit_cliente_view(request):
    """
    VISTA PARA EDITAR CLIENTE EXISTENTE
    - Procesa solicitudes POST para actualizar cliente
    - Obtiene el cliente específico por ID
    - Actualiza los datos en la base de datos
    - Muestra mensajes de éxito o error
    """
    if request.POST:
        # Obtiene el ID del cliente a editar desde el formulario
        cliente_id = request.POST.get('id_personal_editar')
        
        # CONSULTA: Obtiene el cliente específico de la base de datos
        cliente = Cliente.objects.get(id=cliente_id) # SELECT * FROM cliente WHERE id = X
        
        # Crea formulario con datos nuevos y instancia existente
        form = EditarClienteForm(request.POST, instance=cliente)
        
        if form.is_valid():
            # ACTUALIZA: Guarda los cambios en el cliente existente
            form.save()
            messages.success(request, "Cliente actualizado correctamente.")
        else:
            # Muestra errores de validación
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")

    return redirect('clientes')

def delete_cliente_view(request):
    """
    VISTA PARA ELIMINAR CLIENTE
    - Procesa solicitudes POST para eliminar cliente
    - Obtiene el cliente por ID y lo elimina
    - Redirige a la lista de clientes
    """
    if request.POST:
        # Obtiene y elimina el cliente específico
        cliente = Cliente.objects.get(id=request.POST.get('id_personal_eliminar'))
        cliente.delete()  # DELETE FROM cliente WHERE id=...
    return redirect('clientes')

def productos_view(request):
    """
    VISTA PRINCIPAL DE PRODUCTOS
    - Lista todos los productos existentes
    - Prepara formularios para agregar y editar productos
    - Renderiza la plantilla productos.html
    """
    # CONSULTA: Obtiene todos los productos
    productos = Producto.objects.all()
    
    # Crea formularios vacíos
    form_add = AddProductoForm()
    form_editar = EditarProductoForm()
    
    context = {
        'productos': productos,  # Lista de productos para la tabla
        'form_add': form_add,    # Formulario agregar producto
        'form_editar': form_editar  # Formulario editar producto
    }
    return render(request, 'productos.html', context)

def add_producto_view(request):
    """
    VISTA PARA AGREGAR NUEVO PRODUCTO
    - Procesa formulario POST de agregar producto
    - Valida y guarda el producto en la base de datos
    """
    if request.POST:
        # Crea formulario con datos recibidos
        form = AddProductoForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                form.save()  # INSERT: Guarda nuevo producto en BD
            except:
                messages(request, "Error al guardar el producto.")
                return redirect('productos')
    return redirect('productos')


def edit_producto_view(request):
    """
    VISTA PARA EDITAR PRODUCTO EXISTENTE
    - Procesa POST para actualizar producto
    - Obtiene producto por ID y aplica cambios
    """
    if request.method == "POST":
        # Obtiene ID del producto a editar
        producto_id = request.POST.get('id_producto_editar')
        
        # CONSULTA: Obtiene producto específico
        producto = Producto.objects.get(id=producto_id)
        
        # Crea formulario con datos nuevos e instancia existente
        form = EditarProductoForm(request.POST, request.FILES, instance=producto)
        
        if form.is_valid():
            # UPDATE: Guarda cambios en el producto
            form.save()
            messages.success(request, "Producto actualizado correctamente.")
        else:
            messages.error(request, "Error al actualizar el producto. Verifique los campos.")
    return redirect('productos')


def delete_producto_view(request):
    """
    VISTA PARA ELIMINAR PRODUCTO
    - Procesa POST para eliminar producto
    - Obtiene producto por ID y lo elimina
    """
    if request.POST:
        # Obtiene y elimina producto específico
        producto = Producto.objects.get(id=request.POST.get('id_producto_eliminar'))
        producto.delete()  # DELETE FROM producto WHERE id=...
    return redirect('productos')

def ventas_view(request):
    """
    VISTA PRINCIPAL DE VENTAS (EGRESOS)
    - Maneja dos tipos de solicitudes: AJAX POST y GET normal
    - POST: Devuelve detalles específicos de una venta en JSON
    - GET: Muestra lista general de todas las ventas
    """
    # Petición AJAX para obtener detalles específicos de venta
    if request.method == 'POST' and request.POST.get('action') == 'get_venta_detalle':
        venta_id = request.POST.get('venta_id')
        try:
            # CONSULTA: Obtiene venta específica y sus productos
            venta = Egreso.objects.get(id=venta_id)
            productos = ProductosEgreso.objects.filter(egreso=venta)

            # Construir lista de productos incluyendo el Tipo de Producto
            productos_lista = [
                {
                    "nombre": p.producto.nombre,
                    "descripcion": getattr(p.producto, 'descripcion', ''),
                    "tipo": p.producto.tipo.nombre if p.producto.tipo else 'N/A',
                    "cantidad": p.cantidad,
                    "precio": float(p.precio),
                    "subtotal": float(p.subtotal),
                    "iva": float(getattr(p, 'iva', 0))
                }
                for p in productos
            ]

            # Serializar venta utilizando el nombre del método de pago
            # data --> diccionario de Python que se usa para construir la respuesta JSON
            data = {
                "success": True,
                "venta": {
                    "id": venta.id,
                    "fecha": venta.fecha.strftime('%d/%m/%Y'),
                    "cliente": venta.cliente.nombre if venta.cliente else 'N/A',
                    "metodo_pago": venta.metodo_pago.nombre if venta.metodo_pago else 'N/A',
                    "desglosar": getattr(venta, 'desglosar', False),
                    "comentarios": getattr(venta, 'comentarios', ''),
                    "total": float(venta.total),
                    "productos": productos_lista
                }
            }
            return JsonResponse(data)  # Respuesta JSON para AJAX
        except Egreso.DoesNotExist:
            return JsonResponse({"success": False, "error": "Venta no encontrada"})
    
    # Petición normal GET - mostrar lista de ventas
    # CONSULTA: Obtiene todas las ventas
    ventas = Egreso.objects.all()
    num_ventas = ventas.count()

    # Prepara datos JSON para cada venta (para mostrar en frontend)
    for v in ventas:
        v.detalle_json = json.dumps([
            {
                "producto": pe.producto.nombre,
                "cantidad": pe.cantidad,
                "precio": pe.precio,
                "subtotal": pe.subtotal
            }
            for pe in ProductosEgreso.objects.filter(egreso=v)
        ], cls=DjangoJSONEncoder)

    context = {
        'ventas': ventas,        # Lista de todas las ventas
        'num_ventas': num_ventas # Conteo total de ventas
    }
    return render(request, 'ventas.html', context)

class add_venta(ListView):
    """
    VISTA BASADA EN CLASE PARA AGREGAR VENTAS
    - Hereda de ListView pero principalmente maneja POST
    - Procesa múltiples acciones AJAX: autocomplete, save, get_venta_detalle
    - Usa transacciones para garantizar integridad de datos
    """
    template_name = 'add_ventas.html'
    model = Egreso
    # Vista basada en clases (por ejemplo una ListView) recibe una solicitud HTTP POST.
    # *args y **kwargs se pasan para manejar cualquier argumento adicional; tupla (f(1,2,3)), diccionario (f(a=1,b=2))
    def post(self, request, *args, **kwargs):
        """
        MANEJA SOLICITUDES POST CON DIFERENTES ACCIONES
        - get_venta_detalle: Obtiene detalles de venta específica
        - autocomplete: Búsqueda en tiempo real de productos
        - save: Guarda nueva venta con transacción
        """
        data = {}
        try:
            action = request.POST['action']
            
            if action == 'add_cliente':
                # NUEVA ACCIÓN: Agregar cliente desde el modal
                try:
                    form = AddClienteForm(request.POST)
                    if form.is_valid():
                        nuevo_cliente = form.save()
                        data = {
                            'success': True,
                            'cliente': {
                                'id': nuevo_cliente.id,
                                'cedula': nuevo_cliente.cedula if nuevo_cliente.cedula else 'N/A',
                                'nombre': nuevo_cliente.nombre,
                                'telefono': nuevo_cliente.telefono if nuevo_cliente.telefono else 'N/A',
                                'email': nuevo_cliente.email if nuevo_cliente.email else 'N/A'
                            },
                            'message': 'Cliente agregado exitosamente'
                        }
                    else:
                        data = {
                            'success': False,
                            'error': 'Datos del cliente inválidos',
                            'errors': form.errors
                        }
                except Exception as e:
                    data = {'success': False, 'error': f'Error al crear cliente: {str(e)}'}
            
            elif action == 'get_venta_detalle':
                # Obtiene detalles completos de una venta específica
                venta_id = request.POST.get('venta_id')
                try:
                    # CONSULTA: Obtiene venta y sus productos
                    venta = Egreso.objects.get(pk=venta_id)
                    productos_venta = ProductosEgreso.objects.filter(egreso=venta)
                    
                    # Construye lista de productos con todos los datos
                    # productos_data = [] comienza vacío, Luego, dentro de un ciclo for, se agregan (append = “añadir”) (append() es un método de las listas de Python que sirve para agregar un nuevo elemento al final).
                    productos_data = []
                    for producto_venta in productos_venta:
                        cantidad = float(producto_venta.cantidad) if producto_venta.cantidad else 0
                        precio = float(producto_venta.precio) if producto_venta.precio else 0
                        subtotal = float(producto_venta.subtotal) if producto_venta.subtotal else 0
                        iva = float(producto_venta.iva) if producto_venta.iva else 0
                        total = float(producto_venta.total) if producto_venta.total else (subtotal + iva)
                        
                        productos_data.append({
                            'nombre': producto_venta.producto.nombre or 'Producto sin nombre',
                            'descripcion': producto_venta.producto.descripcion or '',
                            'tipo': producto_venta.producto.tipo.nombre if producto_venta.producto.tipo else 'N/A',
                            'cantidad': cantidad,
                            'precio': precio,
                            'subtotal': subtotal,
                            'iva': iva,
                            'total': total
                        })
                    
                    # Prepara respuesta JSON con todos los datos
                    data = {
                        'success': True,
                        'venta': {
                            'id': venta.id,
                            'fecha': venta.fecha.strftime('%d/%m/%Y') if venta.fecha else 'N/A',
                            'cliente': venta.cliente.nombre if venta.cliente else 'N/A',
                            'metodo_pago': venta.metodo_pago.nombre if venta.metodo_pago else 'N/A',
                            'desglosar': venta.desglosar if hasattr(venta, 'desglosar') else False,
                            'comentarios': venta.comentarios or '',
                            'total': float(venta.total) if venta.total else 0,
                            'productos': productos_data
                        }
                    }
                except Egreso.DoesNotExist:
                    data = {'success': False, 'error': 'Venta no encontrada'}
                except Exception as e:
                    data = {'success': False, 'error': f'Error al cargar detalles: {str(e)}'}

            elif action == 'autocomplete':
                # BÚSQUEDA EN TIEMPO REAL de productos con stock > 0
                data = []
                for i in Producto.objects.filter(descripcion__icontains=request.POST["term"], stock__gt=0)[0:10]:
                    item = i.toJSON()  # Convierte producto a JSON JavaScript Object Notation
                    item['value'] = i.descripcion
                    data.append(item)
                return JsonResponse(data, safe=False)

            elif action == 'save':
                """
                GUARDAR NUEVA VENTA CON TRANSACCIÓN
                - Procesa todos los datos de la venta
                - Valida stock antes de guardar
                - Usa transacción atómica para evitar inconsistencia
                """
                # Obtiene datos del formulario
                fecha = request.POST['fecha']
                id_cliente = int(request.POST['id_cliente'])
                cliente_obj = Cliente.objects.get(pk=id_cliente)

                # Parsea datos JSON de productos
                datos = json.loads(request.POST['verts'])

                # Determina si desglosar IVA
                desglosar_iva_num = int(request.POST.get('desglosar', 0))
                desglosar_iva = True if desglosar_iva_num == 1 else False

                comentarios = request.POST['comentarios']
                metodo_pago_id = request.POST['metodo_pago']
                metodo_pago_obj = MetodoPago.objects.get(pk=metodo_pago_id)

                try:
                    # TRANSACCIÓN ATÓMICA: Todo o nada
                    with transaction.atomic():
                        # 1) BLOQUEAR Y VALIDAR STOCK de productos
                        productos_cache = {}
                        for p in datos['productos']:
                            # Bloquea el producto para evitar race conditions
                            prod = Producto.objects.select_for_update().get(pk=p['id'])
                            cantidad = int(float(p['cantidad']))
                            
                            # Valida que haya stock suficiente
                            if prod.stock < cantidad:
                                raise ValueError(f'Stock insuficiente para {prod.nombre}. Stock disponible: {prod.stock}')
                            productos_cache[p['id']] = prod

                        # 2) CREAR LA VENTA (egreso)
                        new_venta = Egreso.objects.create(
                            fecha=fecha if fecha else None,
                            cliente=cliente_obj,
                            comentarios=comentarios,
                            desglosar=desglosar_iva,
                            metodo_pago=metodo_pago_obj
                        )

                        # 3) CREAR DETALLES DE PRODUCTOS VENDIDOS
                        for p in datos['productos']:
                            prod = productos_cache[p['id']]
                            cantidad = int(float(p['cantidad']))
                            precio = Decimal(str(p['precio']))

                            # Crea registro en ProductosEgreso (automáticamente actualiza stock)
                            ProductosEgreso.objects.create(
                                egreso=new_venta,
                                producto=prod,
                                cantidad=cantidad,
                                precio=precio
                            )

                        # 4) RECALCULAR TOTAL de la venta
                        new_venta.calcular_total()

                except ValueError as ve:
                    # Error conocido (stock insuficiente)
                    return JsonResponse({'error': str(ve)}, safe=False)
                except Exception as e:
                    # Cualquier otro error
                    return JsonResponse({'error': f'Error al guardar la venta: {str(e)}'}, safe=False)

                # Respuesta de éxito
                data = {
                    'id': new_venta.id,
                    'success': True,
                    'desglosar_iva': desglosar_iva_num,
                    'message': 'Venta registrada correctamente'
                }

            else:
                data['error'] = "Acción no válida"

        except Exception as e:
            if not isinstance(data, dict):
                data = {}
            data['error'] = str(e)

        return JsonResponse(data, safe=False)

    def get_context_data(self, **kwargs):
        """
        PREPARA CONTEXTO PARA LA PLANTILLA
        - Proporciona listas de productos, clientes, ventas y métodos de pago
        - Incluye formulario de cliente para el modal
        """
        context = super().get_context_data(**kwargs)
        context['productos_lista'] = Producto.objects.filter(stock__gt=0)  # Solo productos con stock
        context['clientes_lista'] = Cliente.objects.all()  # Todos los clientes
        context['ventas'] = Egreso.objects.all().order_by('-id')  # Ventas ordenadas por ID descendente
        context['metodos_pago'] = MetodoPago.objects.all()  # Todos los métodos de pago
        context['add_cliente_form'] = AddClienteForm()  # Nuevo formulario de cliente
        context['empresa'] = EMPRESA_CONFIG
        context['HOY'] = timezone.localdate()  # Fecha por defecto del formulario
        # Cliente por defecto: el mismo id que el formulario envía si no se elige otro,
        # para que el nombre que se ve coincida con el cliente que se guarda
        context['cliente'] = Cliente.objects.filter(pk=1).first()
        return context

def delete_venta_view(request):
    """
    VISTA PARA ELIMINAR VENTA CON TRANSACCIÓN
    - Elimina venta y RESTAURA STOCK de productos de forma atómica
    """
    if request.POST:
        try:
            # TRANSACCIÓN ATÓMICA
            with transaction.atomic():
                # Obtiene venta a eliminar
                venta = Egreso.objects.get(id=request.POST.get('id_producto_eliminar'))
                
                # RESTAURAR STOCK de los productos
                productos_venta = ProductosEgreso.objects.filter(egreso=venta)
                for producto_venta in productos_venta:
                    producto = producto_venta.producto
                    producto.stock += producto_venta.cantidad # Devuelve stock
                    producto.save(update_fields=['stock'])  # UPDATE producto SET stock=..,
                
                # Eliminar la venta (CASCADE eliminará automáticamente ProductosEgreso)
                venta.delete()
                
            messages.success(request, 'Venta eliminada correctamente y stock restaurado.')
            
        except Egreso.DoesNotExist:
            messages.error(request, 'La venta no existe.')
        except Exception as e:
            messages.error(request, f'Error al eliminar la venta: {str(e)}')
            
    return redirect('ventas')

def export_pdf_view(request, id=None, iva=None):
    """
    GENERA TICKET/COMPROBANTE EN PDF
    - Crea PDF con detalles completos de la venta
    - Incluye cálculos de subtotal, IVA y total
    - Usa plantilla HTML convertida a PDF
    """
    if id is None:
        # /export/ solo se usa como prefijo desde JS; sin id no hay ticket que generar
        raise Http404("Venta no especificada")
    try:
        # Carga plantilla HTML para el ticket
        template = get_template("ticket.html")
        
        # CONSULTA: Obtiene venta y sus productos
        venta = Egreso.objects.get(pk=id)
        datos = ProductosEgreso.objects.filter(egreso=venta)

        # Calcula totales desde los datos guardados
        subtotal_general = sum(float(item.subtotal) for item in datos)
        iva_general = sum(float(item.iva) for item in datos)
        total_general = float(venta.total)

        # Usa datos de empresa desde configuración en código
        empresa = EMPRESA_CONFIG
        # Convertir logo a base64 para el PDF
        logo_base64 = None
        if empresa.get('logo'):
            try:
                logo_path = os.path.join(settings.BASE_DIR, 'ventas', 'static', empresa['logo'])
                if os.path.exists(logo_path):
                    with open(logo_path, "rb") as image_file:
                        logo_base64 = base64.b64encode(image_file.read()).decode()
            except Exception as e:
                logger.error(f"Error cargando logo: {e}")

        # Prepara contexto para la plantilla
        context = {
            'num_ticket': id,
            'desglosar': venta.desglosar,
            'fecha': venta.fecha.strftime('%d de %B de %Y'),
            'cliente': venta.cliente.nombre,
            'items': datos,
            'empresa': empresa,
            'subtotal': round(subtotal_general, 2),
            'iva_suma': round(iva_general, 2),
            'total': round(total_general, 2),
            'comentarios': venta.comentarios,
            'logo_base64': logo_base64, 
            'cedula_cliente': getattr(venta.cliente, 'cedula', None),
        }

        # Renderiza HTML y convierte a PDF
        html = template.render(context)
        result = BytesIO()

        pdf = pisa.pisaDocument(BytesIO(html.encode("UTF-8")), result)

        if not pdf.err:
            # Retorna PDF como respuesta
            response = HttpResponse(result.getvalue(), content_type='application/pdf')
            response['Content-Disposition'] = f'inline; filename=ticket_{id}.pdf'
            return response
        else:
            return HttpResponse("Error al generar PDF: %s" % pdf.err)
    except Exception as e:
        return HttpResponse(f"Error: {str(e)}")
    
def proveedores_view(request):
    """
    VISTA PRINCIPAL DE PROVEEDORES
    - Lista todos los proveedores
    - Prepara formularios para agregar y editar
    """
    # CONSULTA: Obtiene todos los proveedores
    proveedores = Proveedor.objects.all()
    
    # Crea formularios vacíos
    form_add = AddProveedorForm()
    form_editar = EditarProveedorForm()
    
    context = {
        'proveedores': proveedores,
        'form_add': form_add,
        'form_editar': form_editar
    }
    return render(request, 'proveedores.html', context)

def add_proveedor_view(request):
    """
    VISTA PARA AGREGAR NUEVO PROVEEDOR
    - Procesa formulario POST de proveedor
    - Valida y guarda en base de datos
    """
    if request.method == 'POST':
        form = AddProveedorForm(request.POST)
        if form.is_valid():
            try:
                form.save()  # INSERT: Guarda nuevo proveedor
                messages.success(request, "Proveedor agregado exitosamente.")
            except Exception as e:
                messages.error(request, f"Error al guardar el proveedor: {e}")
        else:
            # Muestra errores de validación
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    return redirect('proveedores')

def edit_proveedor_view(request):
    """
    VISTA PARA EDITAR PROVEEDOR EXISTENTE
    - Actualiza datos de proveedor existente
    """
    if request.POST:
        # Obtiene ID del proveedor a editar
        proveedor_id = request.POST.get('id_proveedor_editar')
        
        # CONSULTA: Obtiene proveedor específico
        proveedor = get_object_or_404(Proveedor, id=proveedor_id)
        
        # Crea formulario con datos nuevos
        form = EditarProveedorForm(request.POST, instance=proveedor)
        
        if form.is_valid():
            try:
                form.save()  # UPDATE: Actualiza proveedor
                messages.success(request, "Proveedor actualizado exitosamente.")
            except Exception:
                messages.error(request, "Error al actualizar el proveedor.")
        else:
            messages.error(request, "Error en los datos del formulario.")
    return redirect('proveedores')

def delete_proveedor_view(request):
    """
    VISTA PARA ELIMINAR PROVEEDOR
    - Elimina proveedor de la base de datos
    """
    if request.POST:
        # Obtiene ID del proveedor a eliminar
        proveedor_id = request.POST.get('id_proveedor_eliminar')
        
        # CONSULTA: Obtiene proveedor y lo elimina
        proveedor = get_object_or_404(Proveedor, id=proveedor_id)
        try:
            proveedor.delete()  # DELETE FROM proveedor WHERE id=...
            messages.success(request, "Proveedor eliminado exitosamente.")
        except Exception:
            messages.error(request, "Error al eliminar el proveedor.")
    return redirect('proveedores')


# En tu views.py, modifica la vista ingresos_view para manejar peticiones AJAX
def ingresos_view(request):
    """
    VISTA PRINCIPAL DE INGRESOS (COMPRAS)
    - Maneja AJAX POST para detalles y GET normal para lista
    - Similar a ventas_view pero para compras/ingresos
    """
    if request.method == 'POST':
        data = {}
        try:
            action = request.POST.get('action')
            
            if action == 'get_ingreso_detalle':
                # Obtiene detalles específicos de un ingreso
                ingreso_id = request.POST.get('ingreso_id')
                
                try:
                    # CONSULTA: Obtiene ingreso y productos relacionados
                    ingreso = Ingreso.objects.select_related('proveedor').get(id=ingreso_id)
                    productos_ingreso = ProductosIngreso.objects.select_related('producto').filter(ingreso=ingreso)
                    
                    # Construye lista de productos del ingreso
                    productos_lista = []
                    for p in productos_ingreso:
                        producto_data = {
                            "nombre": p.producto.nombre,
                            "descripcion": getattr(p.producto, "descripcion", ""),
                            "cantidad": float(p.cantidad),
                            "costo_unitario": float(p.costo_unitario),
                            "subtotal": float(p.subtotal),
                            "iva": float(p.iva),  # ← Usar el iva guardado en el modelo
                            "total": float(p.total),
                        }
                        productos_lista.append(producto_data)
                    
                    # Prepara datos del ingreso para JSON
                    ingreso_data = {
                        "id": ingreso.id,
                        "fecha_ingreso": ingreso.fecha_ingreso.strftime("%d/%m/%Y"),
                        "proveedor": ingreso.proveedor.nombre_proveedor if ingreso.proveedor else "N/A",
                        "comentarios": ingreso.comentarios or "",
                        "desglosar": ingreso.desglosar,
                        "total": float(ingreso.total),
                        "productos": productos_lista,
                    }
                    
                    data = {"success": True, "ingreso": ingreso_data}
                    
                except Ingreso.DoesNotExist:
                    data = {"success": False, "error": "El ingreso no existe o fue eliminado"}
                except Exception as e:
                    data = {"success": False, "error": f"Error al obtener los detalles: {str(e)}"}
                    
            else:
                data = {"success": False, "error": "Acción no válida"}
                
        except Exception as e:
            data = {"success": False, "error": str(e)}
        
        return JsonResponse(data)
    
    # Si es GET, mostrar la lista normal de ingresos
    # CONSULTA: Obtiene todos los ingresos ordenados por fecha
    ingresos = Ingreso.objects.all().order_by("-fecha_ingreso")
    num_ingresos = ingresos.count()

    # Prepara datos JSON para cada ingreso
    for ing in ingresos:
        ing.detalle_json = json.dumps([
            {
                "producto": pi.producto.nombre,
                "cantidad": float(pi.cantidad),
                "costo_unitario": float(pi.costo_unitario),
                "subtotal": float(pi.subtotal),
                "iva": float(getattr(pi, "iva", 0)),
                "total": float(pi.total),
            }
            for pi in ProductosIngreso.objects.filter(ingreso=ing)
        ], cls=DjangoJSONEncoder)

    context = {
        "ingresos": ingresos,
        "num_ingresos": num_ingresos,
    }
    return render(request, "ingreso.html", context)

class add_ingreso(ListView):
    """
    VISTA BASADA EN CLASE PARA AGREGAR INGRESOS (COMPRAS)
    - Similar a add_venta pero para compras
    - Maneja autocomplete, búsqueda por proveedor, guardar ingresos
    """
    template_name = 'add_ingresos.html'
    model = Ingreso

    def post(self, request, *args, **kwargs):
        """
        MANEJA SOLICITUDES POST PARA INGRESOS
        - autocomplete: Búsqueda de productos por proveedor
        - get_productos_proveedor: Obtiene productos de proveedor específico
        - save: Guarda nuevo ingreso con sus productos
        """
        data = {}
        try:
            action = request.POST['action']
            
            if action == 'autocomplete':
                # BÚSQUEDA EN TIEMPO REAL de productos filtrados por proveedor
                data = []
                # Obtener el proveedor seleccionado
                proveedor_id = request.POST.get('proveedor_id')
                
                if proveedor_id:
                    # CONSULTA: Filtrar productos por proveedor y término de búsqueda
                    # SQL: SELECT * FROM producto 
                    #      WHERE proveedor_id = ? AND nombre LIKE '%?%' 
                    #      LIMIT 10;
                    productos_query = Producto.objects.filter(
                        proveedor_id=proveedor_id, # WHERE proveedor_id = ?
                        nombre__icontains=request.POST["term"]  # AND nombre LIKE '%ter
                    )[0:10] # LIMIT 10
                else:
                    # Si no hay proveedor, no devolver productos
                    productos_query = Producto.objects.none()
                
                # Convierte productos a JSON
                for i in productos_query:
                    item = i.toJSON() if hasattr(i, 'toJSON') else {
                        'id': i.id,
                        'nombre': i.nombre,
                        'costo': str(i.costo),
                        'precio': str(i.precio)
                    }
                    item['value'] = i.nombre
                    data.append(item)
            
            elif action == 'get_productos_proveedor':
                # Obtiene todos los productos de un proveedor específico
                proveedor_id = request.POST.get('proveedor_id')
                
                if proveedor_id:
                    try:
                        # CONSULTA: Obtener proveedor por ID
                        # SQL: SELECT * FROM proveedor WHERE id = ?;
                        proveedor = Proveedor.objects.get(id=proveedor_id)
                        
                        # CONSULTA: Obtener todos los productos del proveedor
                        # SQL: SELECT * FROM producto WHERE proveedor_id = ?;
                        productos = Producto.objects.filter(proveedor=proveedor)
                        
                        # Prepara lista de productos
                        productos_data = []
                        for producto in productos:
                            productos_data.append({
                                'id': producto.id,
                                'nombre': producto.nombre,
                                'stock': producto.stock,
                                'costo': str(producto.costo)
                            })
                        
                        data = {
                            'success': True, 
                            'productos': productos_data,
                            'proveedor': proveedor.nombre_proveedor
                        }
                    except Proveedor.DoesNotExist:
                        data = {'success': False, 'error': 'Proveedor no encontrado'}
                else:
                    data = {'success': False, 'error': 'ID de proveedor no proporcionado'}
                        
            elif action == 'save':
                """
                GUARDAR NUEVO INGRESO (COMPRA)
                - Crea registro de ingreso y sus productos
                - Actualiza automáticamente stock de productos
                """
                # Obtiene datos del formulario
                fecha = request.POST['fecha_ingreso']
                id_proveedor = int(request.POST['id_proveedor'])
                
                # CONSULTA: Obtener objeto proveedor por ID
                # SQL: SELECT * FROM proveedor WHERE id = ?;
                proveedor_obj = Proveedor.objects.get(pk=id_proveedor)
                
                comentarios = request.POST['comentarios']
                datos = json.loads(request.POST['productos_data'])

                # Determina si desglosar IVA
                desglosar_iva = True if int(request.POST.get('desglosar', 0)) == 1 else False
                try:
                    # TRANSACCIÓN ATÓMICA: Todo o nada
                    with transaction.atomic():
                        # TRANSACCIÓN: Crear ingreso principal
                        # SQL: INSERT INTO ingreso (fecha_ingreso, proveedor_id, comentarios, desglosar) 
                        #      VALUES (?, ?, ?, ?);
                        new_ingreso = Ingreso.objects.create(
                            fecha_ingreso=fecha if fecha else None,
                            proveedor=proveedor_obj,
                            comentarios=comentarios,
                            desglosar=desglosar_iva
                        )

                        # TRANSACCIÓN: Crear productos del ingreso (detalle de compra)
                        # SQL: INSERT INTO productos_ingreso (ingreso_id, producto_id, cantidad, costo_unitario)
                        #      VALUES (?, ?, ?, ?);
                        for p in datos['productos']:
                            pi = ProductosIngreso(
                                ingreso=new_ingreso,
                                producto_id=p['id'],
                                cantidad=p['cantidad'],
                                costo_unitario=p['costo']
                            )
                            pi.save() # Guarda y automáticamente actualiza stock (trigger/método save)

                        # CONSULTA: Recalcular el total desde el modelo
                        # SQL: UPDATE ingreso SET total = 
                        #      (SELECT SUM(cantidad * costo_unitario) FROM productos_ingreso WHERE ingreso_id = ?)
                        #      WHERE id = ?;
                        new_ingreso.calcular_total()

                    data = {'success': True, 'ingreso_id': new_ingreso.id}

                except Exception as e:
                    data = {'error': f'Error al guardar el ingreso: {str(e)}'}

            else:
                data['error'] = "Acción no válida"

        except Exception as e:
            data['error'] = str(e)

        return JsonResponse(data, safe=False)

    def get_context_data(self, **kwargs):
        """
        PREPARA CONTEXTO PARA PLANTILLA DE INGRESOS
        - Proporciona lista de proveedores y fecha actual
        """
        context = super().get_context_data(**kwargs)
        context['productos_lista'] = []  # Lista vacía inicialmente (se carga por AJAX)
        
        # CONSULTA: Obtener todos los proveedores para el dropdown
        # SQL: SELECT * FROM proveedor ORDER BY nombre_proveedor;
        context['proveedores_lista'] = Proveedor.objects.all()  # Todos los proveedores
        context['HOY'] = timezone.localdate()  # Fecha actual (zona horaria del proyecto)
        return context
 
def delete_ingreso_view(request):
    """
    VISTA PARA ELIMINAR INGRESO (COMPRA)
    - Elimina ingreso y REDUCE STOCK de productos
    - Evita inconsistencia en inventario al eliminar compras
    """
    if request.method == 'POST':
        ingreso_id = request.POST.get('id_ingreso_eliminar')
        
        try:
            # TRANSACCIÓN ATÓMICA
            with transaction.atomic():
                # CONSULTA: Obtiene ingreso específico
                ingreso = get_object_or_404(Ingreso, id=ingreso_id)
                
                # Obtener todos los productos del ingreso antes de eliminarlo
                productos_ingreso = ProductosIngreso.objects.filter(ingreso=ingreso)
                
                # REDUCIR STOCK de cada producto
                for producto_ingreso in productos_ingreso:
                    producto = producto_ingreso.producto
                    # Verificar que el stock no quede negativo
                    if producto.stock >= producto_ingreso.cantidad:
                        producto.stock -= producto_ingreso.cantidad
                    else:
                        # Si queda negativo, establecer en 0 y mostrar advertencia
                        producto.stock = 0
                        messages.warning(
                            request, 
                            f"Advertencia: El producto '{producto.nombre}' quedó con stock 0 al eliminar este ingreso."
                        )
                    producto.save(update_fields=['stock'])
                
                # Eliminar el ingreso (CASCADE elimina automáticamente ProductosIngreso)
                ingreso.delete()
                
            messages.success(request, "Ingreso eliminado exitosamente.")
            
        except Exception as e:
            messages.error(request, f"Error al eliminar el ingreso: {str(e)}")
    
    return redirect('ingresos')   

def dashboard_view(request):
    """
    VISTA PRINCIPAL DEL DASHBOARD
    - Página de inicio con estadísticas y gráficos
    - Maneja AJAX para cargar datos del dashboard
    """
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'get_dashboard_data':
            try:
                # Obtiene todos los datos del dashboard
                data = get_dashboard_data()
                return JsonResponse({'success': True, 'data': data})
            except Exception as e:
                return JsonResponse({'success': False, 'error': str(e)})

    return render(request, 'dashboard.html')

def get_dashboard_data():
    """
    OBTIENE TODOS LOS DATOS PARA EL DASHBOARD
    - Consultas complejas para estadísticas
    - Cálculos de ventas, compras, inventario, etc.
    - Datos para gráficos y métricas
    """
    hoy = timezone.now().date()
    # CONSULTA: Contar ventas del día actual
    # SQL: SELECT COUNT(*) FROM egreso WHERE fecha = CURDATE();
    ventas_hoy = Egreso.objects.filter(fecha=hoy).count()

    # --- VENTAS DESGLOSADAS (Subtotal, IVA, Total) desde ProductosEgreso ---
    # CONSULTA: Sumar subtotal, IVA y total de todas las ventas
    # SQL: SELECT SUM(subtotal), SUM(iva), SUM(total) FROM productos_egreso;
    ventas_totales = ProductosEgreso.objects.aggregate(
        total_subtotal=Sum('subtotal'),
        total_iva=Sum('iva'),
        total_general=Sum('total')
    )

    total_subtotal = ventas_totales['total_subtotal'] or 0
    total_iva = ventas_totales['total_iva'] or 0
    total_ventas = ventas_totales['total_general'] or 0

    # --- COMPRAS DESGLOSADAS (Subtotal, IVA, Total) ---
    try:
        # CONSULTA: Sumar subtotal, IVA y total de todas las compras
        # SQL: SELECT SUM(subtotal), SUM(iva), SUM(total) FROM productos_ingreso;
        compras_totales = ProductosIngreso.objects.aggregate(
            subtotal_compras=Sum('subtotal'),
            iva_compras=Sum('iva'),
            total_compras=Sum('total')
        )
        subtotal_compras = compras_totales['subtotal_compras'] or 0
        iva_compras = compras_totales['iva_compras'] or 0
        total_compras = compras_totales['total_compras'] or 0
    except NameError:
        # Si no existe el modelo, calcular desde Ingreso
        # CONSULTA: Sumar total de compras y calcular IVA
        # SQL: SELECT SUM(total) FROM ingreso;
        compras_totales = Ingreso.objects.aggregate(
            total_compras=Sum('total')
        )
        total_compras = compras_totales['total_compras'] or 0
        # Calcular IVA y subtotal (asumiendo 19% de IVA)
        subtotal_compras = total_compras / 1.19
        iva_compras = total_compras - subtotal_compras

    # CONSULTA: Contar total de productos
    # SQL: SELECT COUNT(*) FROM producto;
    total_productos = Producto.objects.count()
    try:
        # CONSULTA: Contar total de clientes
        # SQL: SELECT COUNT(*) FROM cliente;
        total_clientes = Cliente.objects.count()
    except NameError:
        total_clientes = 0  # Si no existe el modelo Cliente
        
    # CONSULTA: Contar productos con stock bajo (<= 10 unidades)
    # SQL: SELECT COUNT(*) FROM producto WHERE stock <= 10;
    productos_stock_bajo = Producto.objects.filter(stock__lte=10).count()

    # CONSULTA: Productos más vendidos en los últimos 30 días con GROUP BY
    # SQL: SELECT producto_id, SUM(cantidad) as total_vendido 
    #      FROM productos_egreso 
    #      WHERE fecha >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) 
    #      GROUP BY producto_id 
    #      ORDER BY total_vendido DESC 
    #      LIMIT 5;
    fecha_limite = hoy - timedelta(days=30)
    productos_mas_vendidos = (
        ProductosEgreso.objects
        .filter(egreso__fecha__gte=fecha_limite)
        .values(
            'producto__nombre',
            'producto__descripcion',
            'producto__precio'
        )
        .annotate(
            total_vendido=Sum('cantidad') # GROUP BY implícito con values()
        )
        .order_by('-total_vendido')[:5] # ORDER BY y LIMIT
    )

    # CONSULTA: Lista detallada de productos con stock bajo
    # SQL: SELECT nombre, descripcion, precio, stock, tipo 
    #      FROM producto 
    #      WHERE stock <= 10 
    #      ORDER BY stock ASC 
    #      LIMIT 5;
    lista_stock_bajo = (
        Producto.objects
        .filter(stock__lte=10)
        .values(
            'nombre',
            'descripcion',
            'precio',
            'stock',
            'tipo'
        )
        .order_by('stock')[:5]
    )

    # CONSULTA: Ventas de los últimos 7 días agrupadas por día
    # SQL: SELECT fecha, SUM(total) as total_dia 
    #      FROM productos_egreso 
    #      JOIN egreso ON productos_egreso.egreso_id = egreso.id 
    #      WHERE fecha BETWEEN DATE_SUB(CURDATE(), INTERVAL 6 DAY) AND CURDATE()
    #      GROUP BY fecha 
    #      ORDER BY fecha ASC;
    ventas_semana = []
    for i in range(7):
        fecha = hoy - timedelta(days=i)
        # CONSULTA por día individual:
        # SQL: SELECT SUM(total) FROM productos_egreso WHERE fecha = 'fecha_especifica';
        total_dia = (
            ProductosEgreso.objects
            .filter(egreso__fecha=fecha)
            .aggregate(total=Sum('total'))['total'] or 0
        )
        ventas_semana.append({
            'fecha': fecha.strftime('%Y-%m-%d'),
            'dia': fecha.strftime('%a'),
            'total': float(total_dia)
        })
    ventas_semana.reverse()  # Orden cronológico
    
    # --- Ganancias Totales (ventas - costo) ---
    # CONSULTA: Calcular ganancias (ingresos - costos) con JOIN y cálculos
    # SQL: SELECT 
    #        SUM(pe.cantidad * p.costo) as total_costos,
    #        SUM(pe.subtotal) as total_ingresos
    #      FROM productos_egreso pe
    #      JOIN producto p ON pe.producto_id = p.id;
    productos_vendidos = ProductosEgreso.objects.annotate(
        costo_total=ExpressionWrapper(
            F('cantidad') * F('producto__costo'), # JOIN implícito con producto
            output_field=DecimalField(max_digits=20, decimal_places=2)
        )
    ).aggregate(
        total_costos=Sum('costo_total'),
        total_ingresos=Sum('subtotal')
    )

    total_costos = productos_vendidos['total_costos'] or 0
    total_ingresos = productos_vendidos['total_ingresos'] or 0
    ganancias = total_ingresos - total_costos
    
    # --- Valor total del inventario (stock * precio) ---
    # CONSULTA: Calcular valor total del inventario
    # SQL: SELECT SUM(stock * precio) as total_valor FROM producto;
    inventario = Producto.objects.annotate(
        valor=ExpressionWrapper(
            F('stock') * F('precio'),
            output_field=DecimalField(max_digits=20, decimal_places=2)
        )
    ).aggregate(total_valor=Sum('valor'))
    valor_inventario = inventario['total_valor'] or 0

    # --- Productos vendidos hoy (para diagrama de torta) ---
    # CONSULTA: Productos vendidos hoy con GROUP BY producto
    # SQL: SELECT producto_id, SUM(cantidad) as total_vendido
    #      FROM productos_egreso 
    #      WHERE fecha = CURDATE() 
    #      GROUP BY producto_id 
    #      ORDER BY total_vendido DESC;
    productos_vendidos_hoy = (
        ProductosEgreso.objects
        .filter(egreso__fecha=hoy)
        .values('producto__nombre')
        .annotate(total_vendido=Sum('cantidad'))
        .order_by('-total_vendido')
    )

    # --- Métodos de pago (para diagrama de barras/torta) ---
    try:
        # CONSULTA: Métodos de pago más utilizados con GROUP BY
        # SQL: SELECT metodo_pago_id, COUNT(*) as cantidad, SUM(total) as total
        #      FROM egreso 
        #      WHERE metodo_pago_id IS NOT NULL 
        #      GROUP BY metodo_pago_id 
        #      ORDER BY total DESC;
        metodos_pago = (
            Egreso.objects
            .exclude(metodo_pago__isnull=True)
            .values('metodo_pago__nombre')
            .annotate(
                total=Sum('total'),
                cantidad=Count('id')
            )
            .order_by('-total')
        )
    except:
        metodos_pago = []

    return {
        'ventas_hoy': ventas_hoy,
        'total_subtotal': float(total_subtotal),
        'total_iva': float(total_iva),
        'total_ventas': float(total_ventas),
        'subtotal_compras': float(subtotal_compras),
        'iva_compras': float(iva_compras),
        'total_compras': float(total_compras),
        'total_productos': total_productos,
        'total_clientes': total_clientes,
        'productos_stock_bajo': productos_stock_bajo,
        'productos_mas_vendidos': list(productos_mas_vendidos),
        'lista_stock_bajo': list(lista_stock_bajo),
        'ventas_semana': ventas_semana,
        'ganancias': float(ganancias),
        'valor_inventario': float(valor_inventario),
        'productos_vendidos_hoy': list(productos_vendidos_hoy),
        'metodos_pago': list(metodos_pago),
    }

def dashboard_api(request):
    """
    API ENDPOINT PARA DATOS DEL DASHBOARD
    - Proporciona datos en formato JSON para AJAX
    - Usado por gráficos y componentes dinámicos
    """
    try:
        data = get_dashboard_data()
        return JsonResponse({
            'success': True,
            'data': data
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)
        

def reportes_ventas(request):
    """
    VISTA DE REPORTES AVANZADOS DE VENTAS
    - Genera reportes con filtros por período y producto
    - Proporciona análisis detallados de ventas
    - Incluye resúmenes, tendencias y métricas
    """
    # Obtener parámetros de filtro
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    producto_id = request.GET.get('producto')
    periodo = request.GET.get('periodo', 'mes')  # dia, semana, mes, año, personalizado
    
    # Establecer fechas por defecto según el período
    hoy = timezone.now().date()
    
    if periodo == 'dia':
        fecha_inicio = hoy
        fecha_fin = hoy
    elif periodo == 'semana':
        fecha_inicio = hoy - timedelta(days=7)
        fecha_fin = hoy
    elif periodo == 'mes':
        fecha_inicio = hoy - timedelta(days=30)
        fecha_fin = hoy
    elif periodo == 'año':
        fecha_inicio = hoy - timedelta(days=365)
        fecha_fin = hoy
    elif periodo == 'personalizado' and fecha_inicio and fecha_fin:
        fecha_inicio = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
        fecha_fin = datetime.strptime(fecha_fin, '%Y-%m-%d').date()
    else:
        # Por defecto último mes
        fecha_inicio = hoy - timedelta(days=30)
        fecha_fin = hoy
    
    # CONSULTA BASE: Ventas filtradas por rango de fechas
    # SQL: SELECT * FROM productos_egreso 
    #      WHERE egreso_id IN (SELECT id FROM egreso WHERE fecha BETWEEN ? AND ?)
    ventas_query = ProductosEgreso.objects.filter(
        egreso__fecha__gte=fecha_inicio, # JOIN implícito con egreso
        egreso__fecha__lte=fecha_fin
    )
    
    # Filtrar por producto si se especifica
    if producto_id:
        # WHERE producto_id = ?
        ventas_query = ventas_query.filter(producto_id=producto_id)
    
    # CONSULTA: Resumen general con múltiples agregaciones
    # SQL: SELECT 
    #        SUM(total) as total_vendido,
    #        SUM(subtotal) as total_subtotal,
    #        SUM(iva) as total_iva,
    #        SUM(cantidad) as cantidad_productos,
    #        COUNT(DISTINCT egreso_id) as numero_ventas
    #      FROM productos_egreso
    #      WHERE condiciones_de_filtro;
    resumen = ventas_query.aggregate(
        total_vendido=Sum('total'),
        total_subtotal=Sum('subtotal'),
        total_iva=Sum('iva'),
        cantidad_productos=Sum('cantidad'),
        numero_ventas=Count('egreso', distinct=True)  # COUNT DISTINCT
    )
    
    # CONSULTA: Ventas agrupadas por producto con GROUP BY
    # SQL: SELECT 
    #        producto_id, 
    #        SUM(cantidad) as cantidad_vendida,
    #        SUM(subtotal) as subtotal_vendido,
    #        SUM(iva) as iva_vendido,
    #        SUM(total) as total_vendido,
    #        COUNT(DISTINCT egreso_id) as numero_transacciones
    #      FROM productos_egreso
    #      GROUP BY producto_id
    #      ORDER BY cantidad_vendida DESC;
    ventas_por_producto = (
        ventas_query
        .values('producto__nombre', 'producto__precio') # GROUP BY
        .annotate(
            cantidad_vendida=Sum('cantidad'),
            subtotal_vendido=Sum('subtotal'),
            iva_vendido=Sum('iva'),
            total_vendido=Sum('total'),
            numero_transacciones=Count('egreso', distinct=True)
        )
        .order_by('-cantidad_vendida')
    )
    
    # CONSULTA: Ventas agrupadas por día
    # SQL: SELECT 
    #        fecha,
    #        SUM(subtotal) as subtotal,
    #        SUM(iva) as iva,
    #        SUM(total) as total,
    #        SUM(cantidad) as cantidad,
    #        COUNT(DISTINCT egreso_id) as num_ventas
    #      FROM productos_egreso
    #      GROUP BY fecha
    #      ORDER BY fecha ASC;
    ventas_por_dia = (
        ventas_query
        .values('egreso__fecha') # GROUP BY fecha
        .annotate(
            subtotal=Sum('subtotal'),
            iva=Sum('iva'),
            total=Sum('total'),
            cantidad=Sum('cantidad'),
            num_ventas=Count('egreso', distinct=True)
        )
        .order_by('egreso__fecha')
    )
    
    # Top 10 productos más vendidos
    top_productos = ventas_por_producto[:10]
    
    # Productos con menos ventas (para identificar productos estancados)
    productos_lentos = ventas_por_producto.order_by('cantidad_vendida')[:10]
    
    # CONSULTA: Ventas por método de pago
    # SQL: SELECT 
    #        metodo_pago_id,
    #        SUM(subtotal) as subtotal,
    #        SUM(iva) as iva,
    #        SUM(total) as total,
    #        COUNT(*) as cantidad
    #      FROM egreso
    #      WHERE fecha BETWEEN ? AND ?
    #      GROUP BY metodo_pago_id
    #      ORDER BY total DESC;
    try:
        ventas_por_metodo = (
            Egreso.objects.filter(
                fecha__gte=fecha_inicio,
                fecha__lte=fecha_fin
            )
            .values('metodo_pago__nombre')
            .annotate(
                subtotal=Sum('subtotal'),
                iva=Sum('iva'),
                total=Sum('total'),
                cantidad=Count('id')
            )
            .order_by('-total')
        )
    except:
        ventas_por_metodo = []
    
    # CONSULTA: Lista de todos los productos para el filtro
    # SQL: SELECT id, nombre FROM producto ORDER BY nombre;
    todos_productos = Producto.objects.all().order_by('nombre')
    
    context = {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'periodo': periodo,
        'producto_id': producto_id,
        'resumen': resumen,
        'ventas_por_producto': ventas_por_producto,
        'ventas_por_dia': ventas_por_dia,
        'top_productos': top_productos,
        'productos_lentos': productos_lentos,
        'ventas_por_metodo': ventas_por_metodo,
        'todos_productos': todos_productos,
    }
    
    return render(request, 'reportes_ventas.html', context)


def exportar_reporte_excel(request):
    """
    EXPORTA REPORTE DE VENTAS A EXCEL
    - Genera archivo XLSX con datos de ventas
    - Incluye formato y estilos profesionales
    - Descargable por el usuario
    """
    import openpyxl
    from django.http import HttpResponse
    from openpyxl.styles import Font, PatternFill, Alignment
    
    # Obtener los mismos parámetros que la vista de reportes
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    producto_id = request.GET.get('producto')
    
    # Validar y limpiar el parámetro producto_id
    if producto_id == 'None' or producto_id == '' or producto_id is None:
        producto_id = None
    
    # Crear workbook de Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Reporte de Ventas"
    
    # Estilos para encabezados
    header_fill = PatternFill(start_color="667eea", end_color="667eea", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    # Encabezados actualizados con subtotal e IVA
    headers = ['Producto', 'Cantidad Vendida', 'Subtotal', 'IVA', 'Total', 'N° Transacciones']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center')
    
    # Obtener datos (actualizado para incluir subtotal e IVA)
    hoy = timezone.now().date()
    if not fecha_inicio:
        fecha_inicio = hoy - timedelta(days=30)
    if not fecha_fin:
        fecha_fin = hoy
    
    # CONSULTA: Misma consulta que en reportes_ventas para exportar
    ventas_query = ProductosEgreso.objects.filter(
        egreso__fecha__gte=fecha_inicio,
        egreso__fecha__lte=fecha_fin
    )
    
    # Filtrar por producto solo si tiene un valor válido
    if producto_id and producto_id != 'None':
        try:
            ventas_query = ventas_query.filter(producto_id=int(producto_id))
        except (ValueError, TypeError):
            # Si el ID no es válido, ignorar el filtro
            pass
 
    # CONSULTA: Datos agrupados por producto para exportar   
    ventas_por_producto = (
        ventas_query
        .values('producto__nombre', 'producto__precio')
        .annotate(
            cantidad_vendida=Sum('cantidad'),
            subtotal_vendido=Sum('subtotal'),
            iva_vendido=Sum('iva'),
            total_vendido=Sum('total'),
            numero_transacciones=Count('egreso', distinct=True)
        )
        .order_by('-cantidad_vendida')
    )
    
    # Llenar datos actualizados en Excel
    for row, venta in enumerate(ventas_por_producto, 2):
        ws.cell(row=row, column=1, value=venta['producto__nombre'])
        ws.cell(row=row, column=2, value=venta['cantidad_vendida'] or 0)
        ws.cell(row=row, column=3, value=float(venta['subtotal_vendido'] or 0))
        ws.cell(row=row, column=4, value=float(venta['iva_vendido'] or 0))
        ws.cell(row=row, column=5, value=float(venta['total_vendido'] or 0))
        ws.cell(row=row, column=6, value=venta['numero_transacciones'] or 0)
    
    # Ajustar ancho de columnas automáticamente
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[column].width = adjusted_width
    
    # Preparar respuesta HTTP con archivo Excel
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename=reporte_ventas_{fecha_inicio}_{fecha_fin}.xlsx'
    
    wb.save(response)
    return response

def exportar_reporte_pdf(request):
    """
    EXPORTA REPORTE DE VENTAS A PDF
    - Genera PDF profesional con ReportLab
    - Incluye tablas, estilos y formato
    - Descargable por el usuario
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from django.http import HttpResponse
    from io import BytesIO
    
    # Obtener parámetros
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    producto_id = request.GET.get('producto')
    
    # Validar y limpiar el parámetro producto_id
    if producto_id == 'None' or producto_id == '' or producto_id is None:
        producto_id = None
    
    hoy = timezone.now().date()
    if not fecha_inicio:
        fecha_inicio = hoy - timedelta(days=30)
    if not fecha_fin:
        fecha_fin = hoy
    
    # Crear PDF en memoria
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    elements = []
    styles = getSampleStyleSheet()
    
    # Estilo personalizado para título
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=colors.HexColor("#572f85"),
        spaceAfter=30,
        alignment=1  # Center
    )
    
    # Agregar título y información
    elements.append(Paragraph('Reporte de Ventas', title_style))
    elements.append(Paragraph(f'Período: {fecha_inicio} a {fecha_fin}', styles['Normal']))
    
    # Agregar información del filtro de producto si existe
    if producto_id:
        try:
            # CONSULTA: Obtener nombre del producto para mostrar en PDF
            # SQL: SELECT nombre FROM producto WHERE id = ?;
            producto = Producto.objects.get(id=int(producto_id))
            elements.append(Paragraph(f'Producto: {producto.nombre}', styles['Normal']))
        except (Producto.DoesNotExist, ValueError):
            pass
    
    elements.append(Spacer(1, 0.5*inch))
    
    # Obtener datos con subtotal e IVA
    ventas_query = ProductosEgreso.objects.filter(
        egreso__fecha__gte=fecha_inicio,
        egreso__fecha__lte=fecha_fin
    )
    
    # Filtrar por producto solo si tiene un valor válido
    if producto_id and producto_id != 'None':
        try:
            ventas_query = ventas_query.filter(producto_id=int(producto_id))
        except (ValueError, TypeError):
            # Si el ID no es válido, ignorar el filtro
            pass

    # CONSULTA: Datos agrupados por producto para PDF
    ventas_por_producto = (
        ventas_query
        .values('producto__nombre')
        .annotate(
            cantidad_vendida=Sum('cantidad'),
            subtotal_vendido=Sum('subtotal'),
            iva_vendido=Sum('iva'),
            total_vendido=Sum('total')
        )
        .order_by('-cantidad_vendida')
    )
    
    # CONSULTA: Resumen general para PDF
    # SQL: SELECT SUM(subtotal), SUM(iva), SUM(total), SUM(cantidad), COUNT(DISTINCT egreso_id)
    #      FROM productos_egreso WHERE condiciones;
    resumen = ventas_query.aggregate(
        total_subtotal=Sum('subtotal'),
        total_iva=Sum('iva'),
        total_vendido=Sum('total'),
        cantidad_productos=Sum('cantidad'),
        numero_ventas=Count('egreso', distinct=True)
    )
    
    # Agregar resumen al PDF
    elements.append(Paragraph('Resumen General', styles['Heading2']))
    resumen_data = [
        ['Concepto', 'Monto'],
        ['Subtotal Total', f"{moneda(resumen['total_subtotal'] or 0)}"],
        ['IVA Total', f"{moneda(resumen['total_iva'] or 0)}"],
        ['Total General', f"{moneda(resumen['total_vendido'] or 0)}"],
        ['Productos Vendidos', f"{resumen['cantidad_productos'] or 0}"],
        ['Número de Ventas', f"{resumen['numero_ventas'] or 0}"]
    ]
    
    resumen_table = Table(resumen_data)
    resumen_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#8766ea")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#f8f6ff")),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
    ]))
    
    elements.append(resumen_table)
    elements.append(Spacer(1, 0.3*inch))
    
    # Crear tabla de productos con subtotal e IVA
    elements.append(Paragraph('Detalle por Producto', styles['Heading2']))
    data = [['Producto', 'Cantidad', 'Subtotal', 'IVA', 'Total']]
    
    for venta in ventas_por_producto:
        data.append([
            venta['producto__nombre'],
            str(venta['cantidad_vendida'] or 0),
            f"{moneda((venta['subtotal_vendido'] or 0))}",
            f"{moneda((venta['iva_vendido'] or 0))}",
            f"{moneda((venta['total_vendido'] or 0))}"
        ])
    
    # Si no hay datos, agregar mensaje
    if len(data) == 1:
        data.append(['No hay datos disponibles', '', '', '', ''])
    
    table = Table(data)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#8766ea")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 11),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#f8f6ff")),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f0f0")]),
    ]))
    
    elements.append(table)
    
    # Agregar fecha de generación
    elements.append(Spacer(1, 0.3*inch))
    elements.append(Paragraph(f'Reporte generado el: {hoy}', styles['Italic']))
    
    # Generar PDF
    doc.build(elements)
    
    # Preparar respuesta HTTP con PDF
    buffer.seek(0)
    response = HttpResponse(buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename=reporte_ventas_{fecha_inicio}_{fecha_fin}.pdf'
    
    return response

def informacion_empresa(request):
    """
    VISTA DE INFORMACIÓN DE LA EMPRESA
    - Muestra datos de configuración de la empresa desde código
    """
    empresa = EMPRESA_CONFIG  # Datos desde configuración en código
    return render(request, "informacion.html", {"empresa": empresa})



@login_required(login_url='login')
@ensure_csrf_cookie  # el JS del chat necesita la cookie csrftoken para llamar a la API
def chatbot_view(request):
    """Vista principal del chatbot - Renderiza la página HTML del chat"""
    return render(request, 'chatbot.html')


@login_required(login_url='login')
def chatbot_api(request):
    """
    API del chatbot que procesa preguntas
    Usa Hugging Face para lenguaje natural + análisis de datos local
    
    Flujo:
    1. Recibe pregunta POST del frontend
    2. Procesa con IA + análisis de datos
    3. Guarda en BD de forma segura
    4. Retorna respuesta JSON
    """
    
    if request.method == 'POST':
        try:
            # Parsear datos JSON del request
            data = json.loads(request.body)
            pregunta = data.get('pregunta', '').strip()
            
            # Validar pregunta no vacía           
            if not pregunta:
                return JsonResponse({'error': 'Pregunta vacía'}, status=400)
            
            # Procesar pregunta con el sistema inteligente
            respuesta, tipo = procesar_pregunta_inteligente(pregunta)
            
            # ============================================
            # GUARDADO SEGURO EN BASE DE DATOS
            # ============================================

            try:
                # Truncar respuesta si es muy larga (max 5000 caracteres)
                respuesta_truncada = respuesta[:5000] if len(respuesta) > 5000 else respuesta
                
                # Limpiar caracteres problemáticos si es necesario
                respuesta_limpia = respuesta_truncada.encode('utf-8', errors='ignore').decode('utf-8')
                
                # Crear registro en la tabla ChatbotQuery
                # CONSULTA MySQL: INSERT INTO chatbot_query (usuario, pregunta, respuesta, tipo_analisis, fecha_creacion) 
                # VALUES ('usuario', 'pregunta', 'respuesta', 'tipo', NOW())
                ChatbotQuery.objects.create(
                    usuario=request.user.username if request.user.is_authenticated else 'Anónimo',
                    pregunta=pregunta[:1000],  # Limitar también la pregunta
                    respuesta=respuesta_limpia,
                    tipo_analisis=tipo[:50] if tipo else 'general'  # Limitar tipo
                )
                logger.debug("Consulta guardada en BD exitosamente")
                
            except Exception as db_error:
                # Si falla guardar en BD, loguear pero continuar
                logger.error(f"Error guardando en BD (no crítico): {db_error}")
                # No retornar error al usuario, la predicción funcionó
            
            # Retornar respuesta exitosa
            return JsonResponse({
                'respuesta': respuesta,
                'tipo': tipo
            })
        
        except Exception as e:
            # Manejo de errores críticos
            logger.error(f"Error crítico en chatbot_api: {e}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return JsonResponse({'error': str(e)}, status=500)
    
    return JsonResponse({'error': 'Método no permitido'}, status=405)

# ============================================
# INTEGRACIÓN CON HUGGING FACE 
# ============================================
def consultar_huggingface(texto, contexto=""):
    """
    Consulta el modelo 'google/gemma-2-2b-it' alojado en Nebius vía Hugging Face.
    Flujo:
    1. Prepara headers con token de autenticación
    2. Construye payload con mensajes en formato chat
    3. Envía solicitud POST a API de Hugging Face
    4. Procesa respuesta y extrae contenido
    
    CONSULTA MySQL: No hay consulta directa, es llamada a API externa
    """
    API_URL = "https://router.huggingface.co/v1/chat/completions"
    
    # Token desde settings o entorno
    HF_TOKEN = getattr(settings, "HUGGINGFACE_API_TOKEN", os.environ.get("HF_TOKEN", None))
    if not HF_TOKEN:
        logger.debug("No se encontró token de Hugging Face (HUGGINGFACE_API_TOKEN).")
        return "No se configuró el token de Hugging Face."

    headers = {
        "Authorization": f"Bearer {HF_TOKEN}",
        "Content-Type": "application/json"
    }

    # Armar el mensaje con posible contexto
    mensajes = []
    if contexto:
        mensajes.append({"role": "system", "content": contexto}) # Contexto del sistema
    mensajes.append({"role": "user", "content": texto}) # Mensaje del usuario

    payload = {
        "model": "google/gemma-2-2b-it:nebius",
        "messages": mensajes,
        "max_tokens": 200,
        "temperature": 0.7, # Control de creatividad (0-1)
    }

    try:
        # Enviar petición POST con timeout de 15 segundos
        response = requests.post(API_URL, headers=headers, json=payload, timeout=15)

        if response.status_code == 200:
            data = response.json()
            # Extraer texto de respuesta del modelo
            if "choices" in data and len(data["choices"]) > 0:
                return data["choices"][0]["message"]["content"].strip()
            else:
                return "No se recibió respuesta válida del modelo."
        else:
            logger.error(f"Error HTTP {response.status_code}: {response.text}")
            return f"Error {response.status_code} al contactar Hugging Face."

    except Exception as e:
        logger.error(f"Error en conexión con Hugging Face: {e}")
        return "Error al conectar con el servicio de IA."

def procesar_pregunta_inteligente(pregunta):
    """
    Con detección mejorada de comparación y marketing
    Sistema de clasificación inteligente que determina el tipo de pregunta
    y redirige a la función especializada correspondiente.
    
    Flujo de clasificación:
    1. Preguntas de comparación --> generar_comparacion_ventas()
    2. Preguntas de marketing --> generar_recomendaciones_marketing()
    3. Análisis de datos --> procesar_analisis_datos()
    4. Conversacional --> consultar_huggingface()
    
    CONSULTA MySQL: No hay consulta directa, solo lógica de clasificación
    """
    pregunta_lower = pregunta.lower()
    
    logger.debug(f"🔍 Procesando: '{pregunta}'")
    
    if any(phrase in pregunta_lower for phrase in ['más vendidos', 'mas vendidos', 'mas vendido', 'más vendido', 'productos más', 'top productos', 'mejores productos']):
        logger.debug("✅ Detectado: PRODUCTOS MÁS VENDIDOS")
        try:
            return obtener_productos_mas_vendidos(), 'ventas_top'
        except Exception as e:
            logger.error(f"Error en productos más vendidos: {e}")
            return f"Error obteniendo productos más vendidos: {str(e)}", 'error'
        
    # DETECCIÓN PRIORITARIA - COMPARACIÓN
    if any(palabra in pregunta_lower for palabra in ['compara', 'comparar', 'comparación', 'comparacion', 'vs', 'versus', 'diferencia', 'evolución', 'cambio']):
        logger.debug("Detectado: COMPARACIÓN")
        try:
            return generar_comparacion_ventas(), 'comparacion'
        except Exception as e:
            logger.error(f"Error en comparación: {e}")
            return f"Error en comparación: {str(e)}", 'error'
    
    # DETECCIÓN PRIORITARIA - RECOMENDACIONES DE MARKETING
    elif any(palabra in pregunta_lower for palabra in ['recomend', 'sugerir', 'consejo', 'estrategia', 'promocionar', 'aumentar ventas', 'incrementar', 'mejorar', 'optimizar']):
        logger.debug("Detectado: RECOMENDACIONES MARKETING")
        try:
            return generar_recomendaciones_marketing(), 'recomendacion_marketing'
        except Exception as e:
            logger.error(f"Error en recomendaciones: {e}")
            return f"Error en recomendaciones: {str(e)}", 'error'
    
    # DETECCIÓN NORMAL - CATEGORÍAS EXISTENTES
    keywords_analisis = {
        'prediccion': ['predice', 'predecir', 'prediccion', 'pronostica', 'pronostico', 'futuro', 'proximo', 'siguiente', 'semanas'],
        'ventas': ['ventas', 'vendido', 'total ventas', 'cuanto vend', 'resumen ventas'],
        'inventario': ['stock', 'inventario', 'producto', 'cuanto hay', 'cantidad', 'bajo', 'existencia'],
        'clientes': ['cliente', 'comprador', 'mejor cliente', 'quien compra'],
        'utilidad': ['ganancia', 'utilidad', 'margen', 'profit', 'rentabilidad'],
        'recomendacion': ['recomendacion', 'recomiendo', 'dame recomendaciones']
    }

    
    # Buscar palabras clave en la pregunta
    for categoria, palabras in keywords_analisis.items():
        for palabra in palabras:
            if palabra in pregunta_lower:
                logger.debug(f"Detectado: {categoria.upper()}")
                try:
                    # Redirigir a la función de análisis correspondiente
                    return procesar_analisis_datos(pregunta_lower, categoria)
                except Exception as e:
                    logger.error(f"Error en {categoria}: {e}")
                    return f"Error analizando datos: {str(e)}", 'error'
    
    # Pregunta conversacional
    logger.debug("Detectado: CONVERSACIONAL")
    contexto = generar_contexto_negocio_simple()
    respuesta_hf = consultar_huggingface(pregunta, contexto)
    
    if respuesta_hf:
        return respuesta_hf, 'conversacional'
    else:
        return "🤖 ¡Hola! ¿En qué puedo ayudarte con tu negocio de joyería?", 'general'
    
# ============================================
# FUNCIONES ESPECIALIZADAS
# ============================================
def generar_recomendaciones_marketing():
    """
    Genera recomendaciones específicas de marketing basadas en datos reales
    Analiza productos más vendidos y sugiere estrategias
    
    CONSULTA MySQL equivalente:
    SELECT producto__nombre, SUM(cantidad) as total_vendido, SUM(total) as ingresos
    FROM productos_egreso 
    JOIN egreso ON productos_egreso.egreso_id = egreso.id
    WHERE egreso.fecha >= DATE_SUB(NOW(), INTERVAL 30 DAY)
    GROUP BY producto__nombre
    ORDER BY total_vendido DESC
    LIMIT 3;
    """
    try:
        from datetime import datetime, timedelta
        from django.db.models import Sum
        
        hace_30_dias = datetime.now().date() - timedelta(days=30)
        
        # Obtener top 3 productos más vendidos en últimos 30 días
        top_productos = ProductosEgreso.objects.filter(
            egreso__fecha__gte=hace_30_dias
        ).values('producto__nombre').annotate(
            total_vendido=Sum('cantidad'), # Sumar cantidad vendida
            ingresos=Sum('total')    # Sumar ingresos totales
        ).order_by('-total_vendido')[:3]   # Ordenar por más vendido y limitar a 3
        
        # Construir respuesta formateada
        respuesta = "🎯 RECOMENDACIONES DE MARKETING\n\n"
        respuesta += "🔥 PRODUCTOS A PROMOCIONAR (más vendidos):\n"
        
        # Listar productos con sus métricas
        for i, prod in enumerate(top_productos, 1):
            respuesta += f"{i}. {prod['producto__nombre']}\n"
            respuesta += f"   • Vendidos: {prod['total_vendido']} unidades\n"
            respuesta += f"   • Ingresos: {moneda(prod['ingresos'])}\n"
        
        # Estrategias generales
        respuesta += "\n🚀 ESTRATEGIAS RECOMENDADAS:\n"
        respuesta += "• 📧 Contacta a clientes VIP con ofertas exclusivas\n"
        respuesta += "• 📱 Usa redes sociales para mostrar productos estrella\n"
        respuesta += "• 🎁 Crea paquetes con productos complementarios\n"
        respuesta += "• ⏰ Ofrece promociones por tiempo limitado\n"
        
        return respuesta
        
    except Exception as e:
        return f"❌ Error generando recomendaciones: {str(e)}"

def generar_comparacion_ventas():
    """
    Compara ventas entre el mes actual y el mes anterior
    Calcula variación porcentual y proporciona análisis
    
    CONSULTA MySQL equivalente:
    -- Mes actual
    SELECT SUM(total) as total, COUNT(id) as transacciones
    FROM egreso 
    WHERE fecha >= DATE_FORMAT(NOW(), '%Y-%m-01');
    
    -- Mes anterior  
    SELECT SUM(total) as total, COUNT(id) as transacciones
    FROM egreso 
    WHERE fecha >= DATE_FORMAT(DATE_SUB(NOW(), INTERVAL 1 MONTH), '%Y-%m-01')
    AND fecha < DATE_FORMAT(NOW(), '%Y-%m-01');
    """
    try:
        from datetime import datetime, timedelta
        from django.db.models import Sum, Count
        
        hoy = datetime.now().date()
        
        # Mes actual (incompleto)
        inicio_mes_actual = hoy.replace(day=1) # Primer día del mes actual
        ventas_mes_actual = Egreso.objects.filter(
            fecha__gte=inicio_mes_actual
        ).aggregate(
            total=Sum('total'),          # Suma total de ventas
            transacciones=Count('id')    # Conteo de transacciones
        )
        
        # Mes anterior (completo)
        if inicio_mes_actual.month == 1:
            # Si es enero, mes anterior es diciembre del año anterior
            inicio_mes_anterior = inicio_mes_actual.replace(year=inicio_mes_actual.year-1, month=12)
        else:
            # Mes anterior del mismo año
            inicio_mes_anterior = inicio_mes_actual.replace(month=inicio_mes_actual.month-1)
  
          # Último día del mes anterior      
        fin_mes_anterior = inicio_mes_actual - timedelta(days=1)
        
        ventas_mes_anterior = Egreso.objects.filter(
            fecha__gte=inicio_mes_anterior,
            fecha__lte=fin_mes_anterior
        ).aggregate(
            total=Sum('total'),
            transacciones=Count('id')
        )
        
        total_actual = ventas_mes_actual['total'] or 0
        total_anterior = ventas_mes_anterior['total'] or 0
        
       # Calcular variación porcentual
        if total_anterior > 0:
            variacion = ((total_actual - total_anterior) / total_anterior) * 100
        else:
            variacion = 0
        
        respuesta = "📊 COMPARACIÓN DE VENTAS MENSUALES\n\n"
        respuesta += f"📅 Mes Actual ({inicio_mes_actual.strftime('%B')} - parcial):\n"
        respuesta += f"   💰 {moneda(total_actual)} en {ventas_mes_actual['transacciones'] or 0} transacciones\n\n"
        
        respuesta += f"📅 Mes Anterior ({inicio_mes_anterior.strftime('%B')}):\n"
        respuesta += f"   💰 {moneda(total_anterior)} en {ventas_mes_anterior['transacciones'] or 0} transacciones\n\n"
        
        respuesta += f"📈 VARIACIÓN: {variacion:+.1f}%\n"
        # Análisis basado en la variación        
        if variacion > 0:
            respuesta += "✅ Tendencia positiva ¡Sigue así!"
        else:
            respuesta += "📉 Oportunidad de mejora detectada"
        
        return respuesta
        
    except Exception as e:
        return f"Error en comparación: {str(e)}"
 
def procesar_analisis_datos(pregunta, categoria):
    """
    Procesa consultas de análisis de datos según la categoría detectada
    Función router que redirige a funciones específicas según el tipo de análisis
    
    CONSULTA MySQL: Depende de la categoría, ver funciones específicas
    """
    try:
        pregunta_lower = pregunta.lower()

        # ============================================
        # PREDICCIÓN - MACHINE LEARNING
        # ============================================
        # DETECCIÓN MEJORADA PARA VENTAS
        if categoria == 'ventas':
            # Primero verificar productos más vendidos (mayor prioridad)
            if any(phrase in pregunta_lower for phrase in ['más vendidos', 'mas vendidos', 'productos más', 'top productos', 'mejores productos']):
                return obtener_productos_mas_vendidos(), 'ventas_top'
            elif 'hoy' in pregunta_lower:
                return obtener_ventas_hoy(), 'ventas_hoy'
            elif 'total' in pregunta_lower or 'resumen' in pregunta_lower:
                return obtener_total_ventas(), 'ventas_total'
            else:
                # Por defecto, mostrar productos más vendidos si hay palabras clave de productos
                if 'productos' in pregunta_lower:
                    return obtener_productos_mas_vendidos(), 'ventas_top'
                else:
                    return obtener_total_ventas(), 'ventas_general'
        
        # Resto de categorías sin cambios...
        elif categoria == 'prediccion':
            
             # Detectar período de predicción basado en palabras clave
            if 'semana' in pregunta_lower or 'siguiente' in pregunta_lower or 'proxima' in pregunta_lower:
                return predecir_ventas_ml(periodo=7)
            elif 'mes' in pregunta_lower:
                return predecir_ventas_ml(periodo=30)
            else:
                return predecir_ventas_ml(periodo=7)
            
        elif categoria == 'inventario':
            if 'bajo' in pregunta_lower or 'poco' in pregunta_lower or 'falta' in pregunta_lower:
                return obtener_productos_bajo_stock(), 'inventario_bajo'
            elif 'total' in pregunta_lower or 'cuanto' in pregunta_lower:
                return obtener_total_inventario(), 'inventario_total'
            else:
                return obtener_total_inventario(), 'inventario_general'

        elif categoria == 'clientes':
            return obtener_mejores_clientes(), 'clientes_top'

        elif categoria == 'utilidad':
            return calcular_margen_utilidad(), 'utilidad'

        elif categoria == 'recomendacion':
            return generar_recomendaciones_ia(), 'recomendacion_ia'
        
        else:
            return (
                "🤔 No entendí bien tu pregunta sobre análisis. ¿Podrías ser más específico?\n\n"
                "Por ejemplo:\n"
                "• 'Predice las ventas de la próxima semana'\n"
                "• '¿Cuáles son los productos más vendidos?'\n"
                "• 'Muéstrame el estado del inventario'\n"
                "• 'Dame recomendaciones'"
            ), 'desconocido'
    
    except Exception as e:
        logger.error(f"Error procesando tu consulta: {e}")
        import traceback
        traceback.print_exc()
        return f"Error procesando tu consulta: {str(e)}", 'error'
    
# ============================================
# FUNCIONES DE ANÁLISIS DE DATOS
# ============================================

def obtener_productos_mas_vendidos():
    """
    Obtiene el top 5 de productos más vendidos en los últimos 30 días
    Incluye unidades vendidas y ingresos generados
    
    CONSULTA MySQL equivalente:
    SELECT p.nombre, SUM(pe.cantidad) as total_vendido, SUM(pe.total) as ingresos
    FROM productos_egreso pe
    JOIN egreso e ON pe.egreso_id = e.id
    JOIN producto p ON pe.producto_id = p.id
    WHERE e.fecha >= DATE_SUB(NOW(), INTERVAL 30 DAY)
    GROUP BY p.nombre
    ORDER BY total_vendido DESC
    LIMIT 5;
    """
    # Calcular fecha de hace 30 días
    hace_30_dias = datetime.now().date() - timedelta(days=30)
    # Consulta para productos más vendidos
    top_productos = ProductosEgreso.objects.filter(
        egreso__fecha__gte=hace_30_dias
    ).values(
        'producto__nombre' # Agrupar por nombre de producto
    ).annotate(
        total_vendido=Sum('cantidad'),  # Sumar cantidades
        ingresos=Sum('total')           # Sumar totales
    ).order_by('-total_vendido')[:5]    # Ordenar descendente y limitar a 5
    
    if not top_productos:
        return "📊 No hay ventas registradas en los últimos 30 días."
    
    # Construir respuesta formateada
    respuesta = "🏆 TOP 5 Productos Más Vendidos (últimos 30 días):\n\n"
    for i, prod in enumerate(top_productos, 1):
        respuesta += f"{i}. {prod['producto__nombre']}\n"
        respuesta += f"   • Unidades: {prod['total_vendido']}\n"
        respuesta += f"   • Ingresos: {moneda(prod['ingresos'])}\n\n"
    
    return respuesta


def obtener_productos_bajo_stock():
    """
    Identifica productos con stock crítico (<= 10 unidades)
    Clasifica por nivel de urgencia: 🔴 Crítico, 🟡 Bajo, 🟢 Normal
    
    CONSULTA MySQL equivalente:
    SELECT nombre, stock 
    FROM producto 
    WHERE stock <= 10 AND stock > 0
    ORDER BY stock ASC
    LIMIT 5;
    """
    # Consultar productos con stock bajo pero mayor a 0

    productos = Producto.objects.filter(
        stock__lte=10,    # Stock menor o igual a 10
        stock__gt=0       # Stock mayor a 0 (excluir sin stock)
    ).order_by('stock')[:5]  # Ordenar por stock ascendente
    
    if not productos:
        return "✅ ¡Excelente! Todos los productos tienen stock suficiente."
    
    respuesta = "⚠️ Alerta de Stock Bajo:\n\n"
    for prod in productos:
        porcentaje = (prod.stock / 10) * 100 if prod.stock < 10 else 100
        emoji = "🔴" if prod.stock <= 3 else "🟡" if prod.stock <= 7 else "🟢"
        respuesta += f"{emoji} {prod.nombre}: {prod.stock} unidades\n"
    
    respuesta += "\n💡 Recomendación: Reabastecer productos en rojo urgentemente."
    return respuesta


def obtener_ventas_hoy():
    """
    Obtiene métricas de ventas del día actual
    Incluye total vendido, número de transacciones y ticket promedio
    
    CONSULTA MySQL equivalente:
    SELECT SUM(total) as total, COUNT(id) as cantidad
    FROM egreso
    WHERE fecha = CURDATE();
    """
    # Obtener fecha actual
    hoy = datetime.now().date()
     # Agregar ventas del día   
    ventas_hoy = Egreso.objects.filter(fecha=hoy).aggregate(
        total=Sum('total'),      # Suma total de ventas
        cantidad=Count('id')     # Conteo de transacciones
    )
    
    if not ventas_hoy['cantidad']:
        return "📅 Aún no hay ventas registradas hoy. ¡Vamos a vender! 💪"
    
    promedio = ventas_hoy['total'] / ventas_hoy['cantidad']
    
    respuesta = f"📊 Ventas de Hoy ({hoy.strftime('%d/%m/%Y')}):\n\n"
    respuesta += f"💰 Total vendido: {moneda(ventas_hoy['total'])}\n"
    respuesta += f"🛒 Transacciones: {ventas_hoy['cantidad']}\n"
    respuesta += f"📈 Ticket promedio: {moneda(promedio)}\n\n"
    
    # Comparar con promedio del mes para contexto
    hace_30_dias = hoy - timedelta(days=30)
    promedio_mes = Egreso.objects.filter(
        fecha__gte=hace_30_dias,
        fecha__lt=hoy
    ).aggregate(Avg('total'))['total__avg'] or 0

    # Análisis comparativo    
    if ventas_hoy['total'] > promedio_mes:
        respuesta += "🎉 ¡Día por encima del promedio!"
    elif ventas_hoy['total'] < promedio_mes * 0.7:
        respuesta += "📉 Día más bajo que el promedio. ¡Empujemos las ventas!"
    else:
        respuesta += "✅ Día dentro del promedio esperado."
    
    return respuesta


def obtener_total_ventas():
    """
    Resume las ventas totales de los últimos 30 días
    Incluye total vendido, transacciones y productos vendidos
    
    CONSULTA MySQL equivalente:
    SELECT 
        SUM(e.total) as total,
        COUNT(e.id) as cantidad,
        SUM(pe.cantidad) as productos
    FROM egreso e
    LEFT JOIN productos_egreso pe ON e.id = pe.egreso_id
    WHERE e.fecha >= DATE_SUB(NOW(), INTERVAL 30 DAY);
    """
    # Calcular fecha de hace 30 días
    hace_30_dias = datetime.now().date() - timedelta(days=30)
    
    ventas = Egreso.objects.filter(fecha__gte=hace_30_dias).aggregate(
        total=Sum('total'),                          # Total vendido
        cantidad=Count('id'),                        # Número de transacciones
        productos=Sum('productos_egreso__cantidad')  # Total productos vendidos
    )
    
    respuesta = "💰 Resumen de Ventas (últimos 30 días):\n\n"
    respuesta += f"💵 Total vendido: {moneda(ventas['total'] or 0)}\n"
    respuesta += f"🛒 Transacciones: {ventas['cantidad'] or 0}\n"
    respuesta += f"📦 Productos vendidos: {ventas['productos'] or 0} unidades\n"
    
    if ventas['cantidad'] and ventas['cantidad'] > 0:
        promedio_dia = ventas['total'] / 30
        respuesta += f"📊 Promedio diario: {moneda(promedio_dia)}\n"
    
    return respuesta


def obtener_mejores_clientes():
    """
    Identifica los top 5 clientes que más han comprado
    Incluye total gastado, número de compras y email
    
    CONSULTA MySQL equivalente:
    SELECT 
        c.nombre, 
        c.email,
        SUM(e.total) as total_gastado,
        COUNT(e.id) as num_compras
    FROM egreso e
    JOIN cliente c ON e.cliente_id = c.id
    WHERE c.nombre IS NOT NULL
    GROUP BY c.nombre, c.email
    ORDER BY total_gastado DESC
    LIMIT 5;
    """
    # Consultar mejores clientes
    top_clientes = Egreso.objects.filter(
        cliente__isnull=False # Excluir clientes nulos
    ).values(
         'cliente__nombre', 'cliente__email'  # Datos del cliente
    ).annotate(
        total_gastado=Sum('total'),  # Suma de compras
        num_compras=Count('id')      # Conteo de compras
    ).order_by('-total_gastado')[:5] # Ordenar por mayor gasto
    
    # Si no hay clientes con compras
    if not top_clientes:
        return "👥 No hay clientes registrados con compras aún."
    
    respuesta = "👑 TOP 5 Clientes VIP:\n\n"
    for i, cliente in enumerate(top_clientes, 1):
        medalla = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "⭐"
        respuesta += f"{medalla} {cliente['cliente__nombre']}\n"
        respuesta += f"   💰 Total gastado: {moneda(cliente['total_gastado'])}\n"
        respuesta += f"   🛍️ Compras: {cliente['num_compras']}\n"
        respuesta += f"   📧 {cliente['cliente__email']}\n\n"
    
    respuesta += "💡 Tip: Contacta a estos clientes con ofertas exclusivas."
    return respuesta


def calcular_margen_utilidad():
    """
    Calcula el margen de utilidad general del inventario
    Compara costo total vs valor de venta total
    
    CONSULTA MySQL equivalente:
    SELECT 
        SUM(costo * stock) as total_costo,
        SUM(precio * stock) as total_valor_venta
    FROM producto;
    """
    # Obtener todos los productos
    productos = Producto.objects.all()
    
    if not productos:
        return "📊 No hay productos registrados para calcular márgenes."
    
    total_costo = sum([p.costo * p.stock for p in productos])
    total_valor_venta = sum([p.precio * p.stock for p in productos])
    
    if total_costo == 0:
        return "⚠️ No se puede calcular el margen sin costos registrados."
    
    margen = ((total_valor_venta - total_costo) / total_costo) * 100
    utilidad_potencial = total_valor_venta - total_costo
    
    respuesta = "💰 Análisis de Rentabilidad:\n\n"
    respuesta += f"📊 Margen de utilidad: {margen:.1f}%\n"
    respuesta += f"💵 Costo de inventario: {moneda(total_costo)}\n"
    respuesta += f"💎 Valor de venta: {moneda(total_valor_venta)}\n"
    respuesta += f"✨ Utilidad potencial: {moneda(utilidad_potencial)}\n\n"
    
    if margen < 20:
        respuesta += "⚠️ Alerta: Margen bajo. Considera ajustar precios."
    elif margen > 50:
        respuesta += "🎉 Excelente: Muy buen margen de utilidad."
    else:
        respuesta += "✅ Saludable: Margen dentro del rango óptimo."
    
    return respuesta


def obtener_total_inventario():
    """
    Proporciona un resumen completo del estado del inventario
    Incluye conteo de productos, unidades en stock y valor total
    
    CONSULTA MySQL equivalente:
    SELECT 
        COUNT(*) as total_productos,
        SUM(stock) as total_stock,
        SUM(precio * stock) as valor_inventario,
        SUM(CASE WHEN stock = 0 THEN 1 ELSE 0 END) as productos_sin_stock
    FROM producto;
    """
    total_stock = Producto.objects.aggregate(total=Sum('stock'))['total'] or 0
    total_productos = Producto.objects.count()
    valor_inventario = sum([p.precio * p.stock for p in Producto.objects.all()])
    productos_sin_stock = Producto.objects.filter(stock=0).count()
    
    respuesta = "📦 Estado del Inventario:\n\n"
    respuesta += f"🏷️ Productos diferentes: {total_productos}\n"
    respuesta += f"📊 Unidades en stock: {total_stock}\n"
    respuesta += f"💰 Valor total: {moneda(valor_inventario)}\n"
    respuesta += f"⚠️ Sin stock: {productos_sin_stock}\n\n"
    
    if productos_sin_stock > 0:
        respuesta += f"💡 Hay {productos_sin_stock} productos que necesitan reabastecimiento."
    else:
        respuesta += "✅ Todos los productos tienen stock disponible."
    
    return respuesta


# ============================================
# PREDICCIÓN CON MACHINE LEARNING
# ============================================
def predecir_ventas_ml(periodo=7):
    """
    Predice ventas usando Machine Learning (Regresión Lineal)
    Analiza patrones históricos para predecir ventas futuras
    
    Flujo:
    1. Verificar datos históricos suficientes
    2. Preparar datos para el modelo
    3. Entrenar modelo de regresión lineal
    4. Generar predicciones
    5. Construir respuesta con análisis
    
    CONSULTA MySQL equivalente para datos:
    SELECT fecha, SUM(total) as total_dia
    FROM egreso
    WHERE fecha >= DATE_SUB(NOW(), INTERVAL 30 DAY) AND total > 0
    GROUP BY fecha
    ORDER BY fecha;
    """
    from decimal import Decimal
    import numpy as np
    from sklearn.linear_model import LinearRegression
    from datetime import datetime, timedelta
    from django.db.models import Sum
    
    try:
        logger.debug("🔍 Iniciando predicción de ventas...")
        
        # PASO 1: Verificar datos
        total_ventas = Egreso.objects.count()
        logger.debug(f"📊 Total de ventas en BD: {total_ventas}")
    
        # Validar datos mínimos para predicción
        if total_ventas < 3:
            return (
                f"📊 Necesito más datos históricos\n\n"
                f"Actualmente tengo {total_ventas} ventas registradas. "
                "¡Registra más ventas para habilitar las predicciones!"
            ), 'sin_datos'
        
        # PASO 2: Obtener ventas de últimos 30 días
        hace_30_dias = datetime.now().date() - timedelta(days=30)
        
        ventas_diarias = list(
            Egreso.objects.filter(
                fecha__gte=hace_30_dias,
                total__gt=0  # Solo ventas con monto positivo
            ).values('fecha').annotate(
                total_dia=Sum('total')  # Agrupar por día
            ).order_by('fecha')
        )
        
        logger.debug(f"🔍 Días con ventas (últimos 30 días): {len(ventas_diarias)}")
        
        # Validar días suficientes con ventas
        if len(ventas_diarias) < 3:
            return (
                f"📈 Datos insuficientes\n\n"
                f"Solo tengo {len(ventas_diarias)} días con ventas en el último mes. "
                "Necesito al menos 3 días."
            ), 'datos_insuficientes'
        
        # PASO 3: Preparar datos
        X = []  # Features: días consecutivos
        y = []  # Target: montos de venta
        
        for i, venta in enumerate(ventas_diarias):
            X.append([i])  # Día como feature   
            
            # Convertir monto a float (manejar Decimal y None)
            total_dia = venta['total_dia']
            if isinstance(total_dia, Decimal):
                monto = float(total_dia)
            elif total_dia is None:
                monto = 0.0
            else:
                monto = float(total_dia)
            
            y.append(monto)
         # Validar que hay montos positivos       
        if not y or all(v == 0 for v in y):
            return (
                "Error: Todos los montos son $0\n\n"
                "Verifica que las ventas tengan montos válidos."
            ), 'datos_invalidos'
      
        # Convertir a arrays numpy para ML  
        X_np = np.array(X, dtype=np.float64)
        y_np = np.array(y, dtype=np.float64)
        
        # PASO 4: Calcular métricas antes de entrenar
        total_historico = float(np.sum(y_np))
        promedio_dia_historico = float(np.mean(y_np))
        
        # Últimos 3 días para predicción base
        ultimos_3_dias = y_np[-3:] if len(y_np) >= 3 else y_np
        promedio_reciente = float(np.mean(ultimos_3_dias))
        
        logger.debug(f"📊 Total histórico (últimos 30d): {moneda(total_historico)}")
        logger.debug(f"📊 Promedio por día vendido: {moneda(promedio_dia_historico)}")
        logger.debug(f"📊 Promedio últimos 3 días: {moneda(promedio_reciente)}")
        
        # PASO 5: Entrenar modelo de regresión lineal
        modelo = LinearRegression()
        modelo.fit(X_np, y_np)  # Entrenar modelo
        score = float(modelo.score(X_np, y_np))  # Calcular score R²
        
        logger.debug(f"✅ Modelo entrenado - Score: {score:.2%}")
        
        # PASO 6: Generar predicciones
        inicio_pred = len(ventas_diarias)  # Empezar después de los datos históricos
        dias_futuros = np.array([[inicio_pred + i] for i in range(periodo)], dtype=np.float64)
        predicciones_raw = modelo.predict(dias_futuros)
        
        # Ajustar predicciones negativas usando promedio reciente
        predicciones = []
        for pred in predicciones_raw:
            if pred < 0:
                # Usar promedio reciente con variación
                pred_ajustado = promedio_reciente * np.random.uniform(0.85, 1.15)
            else:
                pred_ajustado = float(pred) * np.random.uniform(0.90, 1.10)
            
            predicciones.append(pred_ajustado)
        
        logger.debug(f"✅ Predicciones generadas: {len(predicciones)}")
        
        # PASO 7: Construir respuesta
        respuesta = "🔮 PREDICCIÓN DE VENTAS - PRÓXIMA SEMANA\n\n"
        
        fecha_actual = datetime.now().date()
        total_predicho = 0
        
        dias_espanol = [
            'Lunes', 'Martes', 'Miercoles', 'Jueves', 
            'Viernes', 'Sabado', 'Domingo'
        ]
        
        # Listar predicciones por día
        for i, prediccion in enumerate(predicciones, 1):
            fecha_pred = fecha_actual + timedelta(days=i)
            dia = dias_espanol[fecha_pred.weekday()]
            
            monto = max(float(prediccion), 0) # Asegurar monto no negativo
            total_predicho += monto
            
            respuesta += f"📅 {dia} {fecha_pred.strftime('%d/%m')}: {moneda(monto)}\n"
        
        # PASO 8: Métricas claras
        promedio_predicho = total_predicho / periodo
        
        respuesta += f"\n💰 TOTAL ESTIMADO SEMANA: {moneda(total_predicho)}\n"
        respuesta += f"📊 PROMEDIO DIARIO ESTIMADO: {moneda(promedio_predicho)}\n"
        respuesta += f"📈 PROMEDIO ÚLTIMOS 3 DÍAS: {moneda(promedio_reciente)}\n"
        
        # Comparación con datos recientes
        diferencia = promedio_predicho - promedio_reciente
        porcentaje = (diferencia / promedio_reciente * 100) if promedio_reciente > 0 else 0
        
        # Indicador de tendencia
        if abs(porcentaje) < 10:
            respuesta += f"📊 TENDENCIA: --> Estable ({porcentaje:+.1f}%)\n"
        elif porcentaje > 10:
            respuesta += f"📊 TENDENCIA: ↗️ Al alza (+{porcentaje:.1f}%)\n"
        else:
            respuesta += f"📊 TENDENCIA: ↘️ A la baja ({porcentaje:.1f}%)\n"
        
        respuesta += f"🎯 CONFIANZA DEL MODELO: {score*100:.1f}%\n\n"
        
        # PASO 9: Contexto e interpretación
        if score < 0.4:
            respuesta += "⚠️ IMPORTANTE:\n"
            respuesta += "• Tus ventas varían mucho día a día\n"
            respuesta += "• La predicción usa el promedio de días recientes\n"
            respuesta += "• Considera esto como una estimación orientativa\n\n"
        elif score < 0.7:
            respuesta += "ℹ️ NOTA:\n"
            respuesta += "• Predicción basada en patrones históricos\n"
            respuesta += "• Más datos mejorarán la precisión\n\n"
        else:
            respuesta += "✅ PREDICCIÓN CONFIABLE:\n"
            respuesta += "• Patrón de ventas claro y consistente\n\n"
        
        # PASO 10: Recomendaciones inteligentes
        dias_con_ventas = len(ventas_diarias)
        dias_sin_ventas = 30 - dias_con_ventas
        
        respuesta += "💡 RECOMENDACIONES:\n"
        
        if porcentaje < -15:
            respuesta += "• 🔴 Activa promociones urgentes\n"
            respuesta += "• Contacta clientes VIP con ofertas especiales\n"
        elif porcentaje < -5:
            respuesta += "• 🟡 Considera campañas de marketing\n"
            respuesta += "• Revisa productos más vendidos\n"
        elif porcentaje > 15:
            respuesta += "• 🟢 ¡Prepárate para alta demanda!\n"
            respuesta += "• Asegura stock de productos populares\n"
        else:
            respuesta += "• 🟢 Mantén el ritmo actual\n"
            respuesta += "• Todo marcha según lo esperado\n"
        
        if dias_sin_ventas > 20:
            respuesta += f"• ⚠️ Solo {dias_con_ventas} días con ventas en 30 días\n"
            respuesta += "• Aumenta frecuencia de ventas diarias\n"
        
        logger.debug("✅ Respuesta construida exitosamente")
        return respuesta, 'prediccion_exitosa'
        
    except Exception as e:
        import traceback
        error_detalle = traceback.format_exc()
        logger.error("Error en predicción:")
        logger.error(error_detalle)
        
        return (
            f"Error en predicción: {str(e)}\n\n"
            "Contacta al administrador para revisar los logs."
        ), 'error'

def generar_recomendaciones_ia():
    """
    Genera recomendaciones usando análisis de datos
    """
    recomendaciones = []
    hace_30_dias = datetime.now().date() - timedelta(days=30)
    
    # 1. Productos sin ventas recientes
    productos_sin_venta = Producto.objects.exclude(
        id__in=ProductosEgreso.objects.filter(
            egreso__fecha__gte=hace_30_dias
        ).values_list('producto_id', flat=True)
    ).filter(stock__gt=0)[:3]
    
    if productos_sin_venta.exists():
        recomendaciones.append("📌 Productos estancados (sin ventas 30 días):")
        for p in productos_sin_venta:
            recomendaciones.append(f"   • {p.nombre} - Considera promoción o descuento")
    
    # 2. Productos estrella (alto margen + ventas)
    productos_estrella = []
    for p in Producto.objects.all()[:50]:  # Limitar para performance
        if p.costo > 0:
            margen = ((p.precio - p.costo) / p.costo * 100)
            ventas = ProductosEgreso.objects.filter(
                producto=p,
                egreso__fecha__gte=hace_30_dias
            ).aggregate(total=Sum('cantidad'))['total'] or 0
            
            if margen > 40 and ventas > 5:
                productos_estrella.append((p.nombre, margen, ventas))
    
    if productos_estrella:
        recomendaciones.append("\n⭐ Productos estrella (impulsar más):")
        for nombre, margen, ventas in productos_estrella[:3]:
            recomendaciones.append(f"   • {nombre} - Margen: {margen:.0f}%, Ventas: {ventas}")
    
    # 3. Stock crítico
    stock_critico = Producto.objects.filter(stock__lte=5, stock__gt=0).count()
    if stock_critico > 0:
        recomendaciones.append(f"\n⚠️ Urgente: {stock_critico} productos con stock crítico")
        recomendaciones.append("   --> Prioriza reabastecimiento inmediato")
    
    # 4. Análisis de ventas
    ventas_semana = Egreso.objects.filter(
        fecha__gte=datetime.now().date() - timedelta(days=7)
    ).aggregate(total=Sum('total'))['total'] or 0
    
    ventas_mes_anterior = Egreso.objects.filter(
        fecha__gte=datetime.now().date() - timedelta(days=37),
        fecha__lt=datetime.now().date() - timedelta(days=7)
    ).aggregate(total=Sum('total'))['total'] or 0
    
    if ventas_mes_anterior > 0:
        cambio = ((ventas_semana * 4 - ventas_mes_anterior) / ventas_mes_anterior) * 100
        if cambio > 10:
            recomendaciones.append(f"\n📈 Tendencia positiva: Ventas subiendo {cambio:.1f}%")
        elif cambio < -10:
            recomendaciones.append(f"\n📉 Alerta: Ventas bajando {abs(cambio):.1f}%")
            recomendaciones.append("   --> Considera campañas de marketing")
    
    if not recomendaciones:
        return "✅ Todo está funcionando bien!\n\nNo hay recomendaciones urgentes en este momento."
    
    return "💡 Recomendaciones Inteligentes:\n\n" + "\n".join(recomendaciones)


def generar_contexto_negocio_simple():
    """Contexto breve del negocio para Hugging Face"""
    total_productos = Producto.objects.count()
    ventas_semana = Egreso.objects.filter(
        fecha__gte=datetime.now().date() - timedelta(days=7)
    ).count()
    
    return f"Eres un asistente de una tienda de joyería con {total_productos} productos y {ventas_semana} ventas esta semana."

