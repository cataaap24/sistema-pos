

function editarProducto(id, nombre, tipo, descripcion, costo, precio, stock, proveedor) {
  document.getElementById("id_producto_editar").value = id;
  document.getElementById("nombre_editar").value = nombre;
  document.getElementById("tipo_editar").value = tipo;
  document.getElementById("descripcion_editar").value = descripcion;
  document.getElementById("costo_editar").value = costo;
  document.getElementById("precio_editar").value = precio;
  document.getElementById("stock_editar").value = stock;
  document.getElementById("proveedor_editar").value = proveedor;
}

function eliminarProducto(id) {
  document.getElementById("id_producto_eliminar").value = id;
}

function editarPersonal(id, cedula, nombre, telefono, email) {
    document.getElementById("personal_editar").value = id;
    document.getElementById("cedula_editar").value = cedula;
    document.getElementById("nombre_editar").value = nombre;
    document.getElementById("telefono_editar").value = telefono;
    document.getElementById("email_editar").value = email;
}


function eliminarPersonal(id) {
  document.getElementById("id_personal_eliminar").value = id;
}
function editarProveedor(id, nombre, telefono, email, direccion) {
    document.getElementById('id_proveedor_editar').value = id;
    document.getElementById('nombre_proveedor_editar').value = nombre;
    document.getElementById('telefono_editar').value = telefono;
    document.getElementById('email_editar').value = email;
    document.getElementById('direccion_editar').value = direccion;
}

function eliminarProveedor(id) {
  document.getElementById("id_proveedor_eliminar").value = id;
}


function borrarContent(){
  document.getElementById("search").value = "";
}

function seleccionarCliente(id, nombre){
 document.getElementById("id_cliente").value = id;
 document.getElementById("cliente").value = nombre;
}

$(document).ready(function() {
    // Manejar envío del formulario de cliente via AJAX
    $('#formAgregarCliente').on('submit', function(e) {
        e.preventDefault(); // Prevenir envío normal
        
        var formData = new FormData(this);
        formData.append('action', 'add_cliente'); // Agregar acción
        
        $.ajax({
            url: window.location.href, // Enviar a la misma URL
            type: 'POST',
            data: formData,
            processData: false,
            contentType: false,
            success: function(response) {
                if (response.success) {
                    // Cerrar modal CORRECTAMENTE
                    $('#AgregarClienteModal').modal('hide');
                    
                    // REMOVER el backdrop (fondo gris)
                    $('body').removeClass('modal-open');
                    $('.modal-backdrop').remove();
                    
                    // Mostrar mensaje de éxito con SweetAlert (EN BLANCO)
                    Swal.fire({
                        icon: 'success',
                        title: '¡Éxito!',
                        text: response.message || 'Cliente agregado exitosamente',
                        timer: 3000,
                        showConfirmButton: false
                        // SIN configuraciones de color para que use el tema por defecto (blanco)
                    });
                    
                    // Limpiar formulario
                    $('#formAgregarCliente')[0].reset();
                    
                    // Actualizar select de clientes si existe
                    if (response.cliente && $('#id_cliente').length) {
                        var newOption = new Option(
                            response.cliente.nombre + ' - ' + response.cliente.cedula, 
                            response.cliente.id, 
                            false, 
                            true
                        );
                        $('#id_cliente').append(newOption).trigger('change');
                    }
                } else {
                    // Mostrar errores con SweetAlert (EN BLANCO)
                    Swal.fire({
                        icon: 'error',
                        title: 'Error',
                        text: response.error || 'Error al agregar cliente'
                        // SIN configuraciones de color
                    });
                }
            },
            error: function(xhr, status, error) {
                Swal.fire({
                    icon: 'error',
                    title: 'Error de conexión',
                    text: 'Error al procesar la solicitud: ' + error
                    // SIN configuraciones de color
                });
            }
        });
    });
    
    // Limpiar formulario y remover backdrop cuando se cierre el modal
    $('#AgregarClienteModal').on('hidden.bs.modal', function() {
        $('#formAgregarCliente')[0].reset();
        // Asegurarse de remover el backdrop
        $('body').removeClass('modal-open');
        $('.modal-backdrop').remove();
    });
    
    // Forzar cierre correcto si hay problemas
    $(document).on('click', '.close, .btn-secondary', function() {
        $('#AgregarClienteModal').modal('hide');
        $('body').removeClass('modal-open');
        $('.modal-backdrop').remove();
    });
});

function desactivarEspera() {
  const btn = document.getElementById("btn");
  if (btn) {
    btn.innerHTML = 'Agregar Venta <i class="fas fa-money-bill"></i>';
    btn.disabled = false;
  }
}
function activarEspera(){
  const btn = document.getElementById("btn");
  btn.innerHTML = 'Generando ... <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>';
  btn.disabled = true;
}
$(document).ready(function () {

  if (!$.fn.DataTable.isDataTable('#myTable')) {
    $('#myTable').DataTable({
      "language": { "url": "../static/index/js/idiom.json" },
      "lengthMenu": [[10, 25, 50], [10, 25, 50]],
      dom: 'Bfrtip',
      buttons: [
        { extend: 'csv' },
        { extend: 'print' }
      ]
    });
  }
  if (!$.fn.DataTable.isDataTable('#table2')) {
    $('#table2').DataTable({
      "language": { "url": "../static/index/js/idiom.json" },
      "lengthMenu": [[10, 25, 50], [10, 25, 50]],
      dom: 'Bfrtip',
      buttons: [
        { extend: 'csv' },
        { extend: 'print' }
      ]
    });
  }

  if (!$.fn.DataTable.isDataTable('#table3')) {
    $('#table3').DataTable({
      "language": { "url": "../static/index/js/idiom.json" },
      "lengthMenu": [[10, 25, 50], [10, 25, 50]],
      dom: 'Bfrtip',
      buttons: [
        { extend: 'csv' },
        { extend: 'print' }
      ]
    });
  }

});

