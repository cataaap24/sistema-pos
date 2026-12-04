"""Pruebas básicas del sistema POS.

Ejecutar con:  python manage.py test
Usan una base de datos temporal, así que no tocan db.sqlite3.
"""
import json

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

PAGINAS_PRIVADAS = [
    'ventas', 'clientes', 'productos', 'AddVenta', 'proveedores', 'ingresos',
    'AddIngreso', 'dashboard', 'reportes_ventas', 'informacion', 'chatbot',
]


class AccesoSinSesionTests(TestCase):
    """Sin iniciar sesión, ninguna página privada debe mostrarse."""

    def test_paginas_privadas_redirigen_al_login(self):
        for nombre in PAGINAS_PRIVADAS:
            with self.subTest(pagina=nombre):
                respuesta = self.client.get(reverse(nombre))
                self.assertEqual(respuesta.status_code, 302)
                self.assertIn(reverse('login'), respuesta['Location'])

    def test_api_chatbot_requiere_sesion(self):
        respuesta = self.client.post(
            reverse('chatbot_api'),
            data=json.dumps({'pregunta': '¿cuánto vendí hoy?'}),
            content_type='application/json',
        )
        self.assertEqual(respuesta.status_code, 302)

    def test_login_carga(self):
        self.assertEqual(self.client.get(reverse('login')).status_code, 200)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AccesoConSesionTests(TestCase):
    """Con sesión iniciada, todas las páginas cargan sin error."""

    def setUp(self):
        self.usuario = User.objects.create_user(username='prueba', password='clave-de-prueba-123')
        self.client.force_login(self.usuario)

    def test_paginas_privadas_cargan(self):
        for nombre in PAGINAS_PRIVADAS:
            with self.subTest(pagina=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_dashboard_api_devuelve_json(self):
        respuesta = self.client.get(reverse('dashboard_api'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/json')

    def test_export_sin_venta_da_404(self):
        self.assertEqual(self.client.get(reverse('ExportPDF')).status_code, 404)

    def test_usuario_nuevo_tiene_perfil(self):
        self.assertTrue(hasattr(self.usuario, 'profile'))

    def test_chatbot_funciona_con_proteccion_csrf(self):
        """La página del chat entrega la cookie CSRF y la API la acepta (como hace el navegador)."""
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        cliente.get(reverse('chatbot'))
        token = cliente.cookies['csrftoken'].value
        respuesta = cliente.post(
            reverse('chatbot_api'),
            data=json.dumps({'pregunta': 'productos más vendidos'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('respuesta', respuesta.json())
