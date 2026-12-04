from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0015_alter_egreso_cliente'),
    ]

    operations = [
        migrations.AddField(
            model_name='egreso',
            name='metodo_pago',
            field=models.CharField(
                choices=[
                    ('efectivo', 'Efectivo'),
                    ('tarjeta', 'Tarjeta'),
                    ('transferencia', 'Transferencia'),
                    ('otro', 'Otro')
                ],
                default='efectivo',
                max_length=20
            ),
        ),
        migrations.AlterField(
            model_name='productosegreso',
            name='cantidad',
            field=models.IntegerField(),
        ),
        migrations.RemoveField(
            model_name='egreso',
            name='pagado',
        ),
    ]
