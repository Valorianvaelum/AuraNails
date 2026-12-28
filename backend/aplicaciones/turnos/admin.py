from django.contrib import admin
from config.admin_site import SoloConsulta

from .models import Turno, TurnoServicio


class TurnoServicioInline(SoloConsulta, admin.TabularInline):
    model = TurnoServicio
    extra = 0


@admin.register(Turno)
class TurnoAdmin(SoloConsulta, admin.ModelAdmin):
    list_display = (
        "clienta",
        "propietaria",
        "inicio",
        "fin",
        "estado",
        "duracion_total_minutos",
        "precio_estimado",
    )
    list_filter = ("estado", "inicio")
    search_fields = (
        "clienta__nombre",
        "clienta__apellido",
        "clienta__telefono",
        "propietaria__email",
    )
    inlines = [TurnoServicioInline]
