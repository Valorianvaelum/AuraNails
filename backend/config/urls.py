from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path


def health_check(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "error", "project": "AuraNails"}, status=503)

    return JsonResponse({"status": "ok", "project": "AuraNails"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/auth/", include("aplicaciones.usuarios.urls")),
    path("api/clientas/", include("aplicaciones.clientas.urls")),
    path("api/servicios/", include("aplicaciones.servicios.urls")),
    path("api/turnos/", include("aplicaciones.turnos.urls")),
    path("api/cobros/", include("aplicaciones.cobros.urls")),
    path("api/cajas/", include("aplicaciones.caja.urls")),
]
