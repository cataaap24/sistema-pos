from django import forms
from ventas.models import Cliente, Producto, Proveedor

class AddClienteForm(forms.ModelForm):
    class Meta: 
        model = Cliente
        fields = ('cedula', 'nombre', 'telefono', 'email')
        labels = {
        'cedula': 'Cédula',
        'telefono': 'Teléfono',
        'nombre': 'Nombre',
        'email': 'Email',
        }
        
    def clean_email(self):
        email = self.cleaned_data.get('email')
        if not email or '@' not in email:
            raise forms.ValidationError('El correo debe tener un formato válido.')
        return email

    def clean_cedula(self):  
        cedula = self.cleaned_data.get('cedula')
        if not cedula:
            raise forms.ValidationError('La cédula es obligatoria.')
        if Cliente.objects.filter(cedula=cedula).exists():
            raise forms.ValidationError('Ya existe un cliente con esta cédula.')
        return cedula
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        self.fields['nombre'].widget.attrs.update({
            'class': 'form-control text-dark',
            'required': 'required',
            'placeholder': 'Nombre completo'
        })

        self.fields['email'].widget.attrs.update({
            'class': 'form-control text-dark',
            'type': 'email',
            'required': 'required',
            'placeholder': 'ejemplo@correo.com'
        })

        self.fields['telefono'].widget.attrs.update({
            'class': 'form-control text-dark',
            'required': 'required',
            'pattern': r'\d{10}',
            'maxlength': '10',
            'placeholder': 'Ej: 3101234567',
            'title': 'Debe tener exactamente 10 dígitos numéricos'
        })

        self.fields['cedula'].widget.attrs.update({
            'class': 'form-control text-dark',
            'required': 'required',
            'maxlength': '10',
            'placeholder': 'Cédula',
            'title': 'La cédula es obligatoria y debe ser única'
        })
        
class EditarClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = ['cedula', 'nombre', 'telefono', 'email']
        widgets = {
            'cedula': forms.TextInput(attrs={
                'type': 'text', 
                'id': 'codigo_editar', 
                'class': 'form-control text-dark',
                'required': 'required',
                'maxlength': '10'
            }),
            'nombre': forms.TextInput(attrs={
                'type': 'text', 
                'id': 'nombre_editar', 
                'class': 'form-control text-dark',
                'required': 'required'
            }),
            'telefono': forms.TextInput(attrs={
                'type': 'text', 
                'id': 'telefono_editar', 
                'class': 'form-control text-dark',
                'maxlength': '10'
            }),
            'email': forms.EmailInput(attrs={
                'type': 'email', 
                'id': 'email_editar', 
                'class': 'form-control text-dark',
                'required': 'required'
            }),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if Cliente.objects.exclude(id=self.instance.id).filter(email=email).exists():
            raise forms.ValidationError('Ya existe un cliente con este correo.')
        return email

    def clean_cedula(self):
        cedula = self.cleaned_data.get('cedula')
        if not cedula:
            raise forms.ValidationError('La cédula es obligatoria.')
        if Cliente.objects.exclude(id=self.instance.id).filter(cedula=cedula).exists():
            raise forms.ValidationError('Ya existe un cliente con esta cédula.')
        return cedula

class AddProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ('nombre', 'tipo', 'descripcion', 'costo', 'precio', 'stock', 'imagen', 'proveedor')
        labels = {
            'nombre': 'Nombre:',
            'tipo': 'Tipo:',
            'descripcion': 'Descripción:',
            'costo': 'Costo $:',
            'precio': 'Precio $:',
            'stock': 'Stock:',
            'imagen': 'Imagen:',
            'proveedor': 'Proveedor:',  # 👈
        }
        widgets = {
            'proveedor': forms.Select(attrs={'class': 'form-control text-dark'})  # 👈 dropdown
        }
        
class EditarProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ['nombre', 'tipo', 'descripcion', 'costo', 'precio', 'stock', 'imagen', 'proveedor']
        widgets = {
            'nombre': forms.TextInput(attrs={'id': 'nombre_editar', 'class': 'form-control text-dark'}),
            'tipo': forms.Select(attrs={'id': 'tipo_editar', 'class': 'form-control text-dark'}),
            'descripcion': forms.Textarea(attrs={'id': 'descripcion_editar', 'class': 'form-control text-dark'}),
            'costo': forms.NumberInput(attrs={'id': 'costo_editar', 'class': 'form-control text-dark'}),
            'precio': forms.NumberInput(attrs={'id': 'precio_editar', 'class': 'form-control text-dark'}),
            'stock': forms.NumberInput(attrs={'id': 'stock_editar', 'class': 'form-control text-dark'}),
            'imagen': forms.ClearableFileInput(attrs={'id': 'imagen_editar', 'class': 'form-control text-dark'}),
            'proveedor': forms.Select(attrs={'id': 'proveedor_editar', 'class': 'form-control text-dark'})  # 👈
        }
    
class AddProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ['nombre_proveedor', 'telefono', 'email', 'direccion']
        widgets = {
            'nombre_proveedor': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'nombre_proveedor': 'Nombre del Proveedor',
            'telefono': 'Teléfono',
            'email': 'Email',
            'direccion': 'Dirección',
        }

class EditarProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ['nombre_proveedor', 'telefono', 'email', 'direccion']
        widgets = {
            'nombre_proveedor': forms.TextInput(attrs={'class': 'form-control', 'required': True}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'nombre_proveedor': 'Nombre del Proveedor',
            'telefono': 'Teléfono',
            'email': 'Email',
            'direccion': 'Dirección',
        }