from django.contrib import admin
from config.admin_site import SoloConsulta

from .models import Caja, GastoCaja, MovimientoCaja


@admin.register(Caja)
class CajaAdmin(SoloConsulta, admin.ModelAdmin):
    list_display = ("id", "propietaria", "estado", "saldo_inicial", "abierta_en", "cerrada_en")
    list_filter = ("estado",)
    search_fields = ("propietaria__email",)
    readonly_fields = ("abierta_en", "cerrada_en", "creado_en", "actualizado_en")


@admin.register(GastoCaja)
class GastoCajaAdmin(SoloConsulta, admin.ModelAdmin):
    list_display = ("id", "caja", "concepto", "importe", "metodo_pago", "estado", "registrado_en")
    list_filter = ("estado", "metodo_pago")


@admin.register(MovimientoCaja)
class MovimientoCajaAdmin(SoloConsulta, admin.ModelAdmin):
    list_display = ("id", "caja", "tipo", "importe", "estado", "registrado_en")
    list_filter = ("tipo", "estado")
