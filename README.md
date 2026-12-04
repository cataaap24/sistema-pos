# Sistema POS (Punto de Venta)

Sistema de punto de venta hecho con Django para gestionar ventas, compras (ingresos de mercancía), inventario, clientes y proveedores.

## Funcionalidades

- Ventas con generación de ticket en PDF
- Ingresos de mercancía (compras a proveedores)
- Gestión de productos, clientes y proveedores
- Dashboard con indicadores de ventas, compras, inventario y stock bajo
- Reportes de ventas por rango de fechas, exportables a Excel y PDF
- Inicio de sesión con PIN enviado por correo y pregunta de seguridad tras varios intentos fallidos
- Asistente (chatbot) que responde preguntas sobre los datos del negocio

## Tecnologías

- Backend: Python, Django 5.2, SQLite
- Frontend: plantilla AdminLTE (Bootstrap 4), jQuery, DataTables, SweetAlert, Chart.js
- Reportes: openpyxl (Excel), ReportLab y xhtml2pdf (PDF)
- Predicciones del chatbot: scikit-learn

## Estructura

```
sistema-pos/
├── manage.py
├── requirements.txt
├── .env.example          # Plantilla de variables de entorno
├── .gitattributes        # Saltos de línea consistentes entre sistemas
├── PVenta/               # Configuración del proyecto Django (settings, urls)
└── ventas/               # App principal
    ├── models.py
    ├── views.py
    ├── forms.py
    ├── urls.py
    ├── migrations/
    ├── templates/        # Plantillas HTML
    └── static/           # CSS, JS e imágenes (solo lo que usa la app)
```

## Instalación

1. Clonar el repositorio y entrar a la carpeta:

   ```bash
   git clone <url-del-repo>
   cd sistema-pos
   ```

2. Crear y activar un entorno virtual:

   ```bash
   python -m venv venv
   # Windows
   venv\Scripts\activate
   # Linux / macOS
   source venv/bin/activate
   ```

3. Instalar dependencias:

   ```bash
   pip install -r requirements.txt
   ```

4. Configurar variables de entorno: copiar `.env.example` como `.env` y completar los valores (clave secreta, correo Gmail con contraseña de aplicación, token de Hugging Face opcional).

5. Crear la base de datos y un usuario administrador:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

6. Ejecutar el servidor:

   ```bash
   python manage.py runserver
   ```

   La app queda en http://127.0.0.1:8000/

## Pruebas

```bash
python manage.py test
```

Las pruebas usan una base de datos temporal y verifican que las páginas privadas exijan sesión, que carguen con sesión iniciada y que el chatbot funcione con la protección CSRF activa.

## Notas

- El archivo `.env`, la base de datos (`db.sqlite3`), los respaldos (`backup.json`) y las imágenes subidas (`media/`) no se suben al repositorio.
- El inicio de sesión envía un PIN por correo, así que el correo del `.env` debe estar configurado. Para probar sin enviar correos, agrega `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` al `.env` y el PIN aparecerá en la consola.
- Para producción: `DEBUG=False`, una `SECRET_KEY` propia, tu dominio en `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`, y `python manage.py collectstatic`.

## Autora

Catalina Pineda Posada
