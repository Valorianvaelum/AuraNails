from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from unittest import skipUnless

from django.conf import settings
from django.contrib import admin
from django.test import RequestFactory
from aplicaciones.caja.models import GastoCaja, MovimientoCaja
from aplicaciones.turnos.models import TurnoServicio
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.models import Permission
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from aplicaciones.clientas.models import Clienta
from aplicaciones.servicios.models import Servicio
from django.utils import timezone
from datetime import timedelta
from aplicaciones.turnos.models import Turno
from aplicaciones.caja.models import Caja
from aplicaciones.cobros.models import Cobro
from aplicaciones.usuarios.models import SesionAuth

Usuario = get_user_model()


class SessionSecurityTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(email="owner@example.com", password="Clave-segura-123")
        self.client = APIClient()

    def login(self):
        response = self.client.post("/api/auth/login/", {
            "email": self.usuario.email, "password": "Clave-segura-123",
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def refresh(self, token):
        return self.client.post("/api/auth/refresh/", {"refresh": token}, format="json")

    def me(self, access):
        return self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {access}")

    def logout(self, refresh):
        return self.client.post("/api/auth/logout/", {"refresh": refresh}, format="json")

    def test_rotacion_un_solo_uso_y_vencimiento_absoluto(self):
        tokens = self.login()
        before = RefreshToken(tokens["refresh"])
        rotated = self.refresh(tokens["refresh"])
        self.assertEqual(rotated.status_code, 200, rotated.data)
        after = RefreshToken(rotated.data["refresh"])
        self.assertEqual(before["sid"], after["sid"])
        self.assertEqual(before["exp"], after["exp"])
        self.assertNotEqual(before["jti"], after["jti"])
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, 401)
        self.assertEqual(self.me(rotated.data["access"]).status_code, 200)

    def test_logout_revoca_access_y_refresh_solo_de_esa_sesion(self):
        first = self.login()
        second = self.login()
        rotated = self.refresh(first["refresh"]).data
        self.assertEqual(self.logout(first["refresh"]).status_code, 204)
        self.assertEqual(self.logout(first["refresh"]).status_code, 204)
        self.assertEqual(self.me(first["access"]).status_code, 401)
        self.assertEqual(self.me(rotated["access"]).status_code, 401)
        self.assertEqual(self.refresh(rotated["refresh"]).status_code, 401)
        self.assertEqual(self.me(second["access"]).status_code, 200)
        self.assertEqual(self.refresh(second["refresh"]).status_code, 200)

    def test_jwt_real_aisla_todos_los_modulos(self):
        other = Usuario.objects.create_user(email="other@example.com", password="Otra-Clave-123")
        clienta = Clienta.objects.create(propietaria=other, nombre="Otra")
        servicio = Servicio.objects.create(propietaria=other, nombre="Kapping", duracion_minutos=60, precio="100.00")
        inicio = timezone.now() - timedelta(hours=2)
        turno = Turno.objects.create(propietaria=other, clienta=clienta, inicio=inicio,
            fin=inicio + timedelta(hours=1), estado=Turno.Estado.REALIZADO,
            duracion_total_minutos=60, precio_estimado="100.00")
        caja = Caja.objects.create(propietaria=other, saldo_inicial="0.00")
        cobro = Cobro.objects.create(propietaria=other, turno=turno, caja=caja, importe="100.00",
            clienta_nombre_historica="Otra", metodo_pago="efectivo")
        tokens = self.login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        for endpoint, obj in (("clientas", clienta), ("servicios", servicio), ("turnos", turno),
                              ("cajas", caja), ("cobros", cobro)):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(len(self.client.get(f"/api/{endpoint}/").data), 0)
                self.assertEqual(self.client.get(f"/api/{endpoint}/{obj.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/cobros/{cobro.pk}/anular/", {"motivo": "Motivo válido"}, format="json").status_code, 404)

        cobro.refresh_from_db()
        self.assertEqual(cobro.estado, Cobro.Estado.REGISTRADO)

    def test_tokens_legados_sin_sesion_no_autorizan(self):
        refresh = RefreshToken.for_user(self.usuario)
        self.assertEqual(self.me(str(refresh.access_token)).status_code, 401)
        self.assertEqual(self.refresh(str(refresh)).status_code, 401)

    def test_usuario_inactivo_no_puede_renovar_ni_usar_access(self):
        tokens = self.login()
        self.usuario.is_active = False
        self.usuario.save(update_fields=["is_active"])
        self.assertEqual(self.me(tokens["access"]).status_code, 401)
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, 401)

    def test_cambio_de_password_invalida_tokens(self):
        tokens = self.login()
        self.usuario.set_password("Otra-Clave-2026")
        self.usuario.save(update_fields=["password"])
        self.assertEqual(self.me(tokens["access"]).status_code, 401)
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, 401)

    def test_recuperacion_revoca_sesiones_y_enlace_no_reutilizable(self):
        first = self.login()
        second = self.login()
        data = {
            "uid": urlsafe_base64_encode(force_bytes(self.usuario.pk)),
            "token": default_token_generator.make_token(self.usuario),
            "new_password": "Nueva-Clave-segura-2026",
            "new_password_confirm": "Nueva-Clave-segura-2026",
        }
        response = self.client.post("/api/auth/password-reset/confirm/", data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(SesionAuth.objects.filter(usuario=self.usuario, revoked_at__isnull=True).count(), 0)
        self.assertEqual(self.me(first["access"]).status_code, 401)
        self.assertEqual(self.refresh(second["refresh"]).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/password-reset/confirm/", data, format="json").status_code, 400)

    @override_settings(REST_FRAMEWORK={
        **settings.REST_FRAMEWORK,
        "NUM_PROXIES": 0,
        "DEFAULT_THROTTLE_RATES": {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "login": "2/min"},
    })
    def test_limite_login_compartido_no_confia_en_x_forwarded_for_directo(self):
        data = {"email": self.usuario.email, "password": "incorrecta"}
        for _ in range(2):
            self.assertEqual(self.client.post("/api/auth/login/", data, format="json").status_code, 401)
        blocked = APIClient().post("/api/auth/login/", data, format="json", HTTP_X_FORWARDED_FOR="198.51.100.10")
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked)
        other = APIClient().post("/api/auth/login/", data, format="json", REMOTE_ADDR="198.51.100.11")
        self.assertEqual(other.status_code, 401)


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class AdminSecurityTests(TestCase):
    def setUp(self):
        self.superuser = Usuario.objects.create_superuser(email="admin@example.com", password="Clave-segura-123")
        self.staff = Usuario.objects.create_user(email="staff@example.com", password="Clave-segura-123", is_staff=True)
        self.clienta = Clienta.objects.create(propietaria=self.staff, nombre="Ana")

    def test_staff_con_permiso_individual_no_entra_al_admin(self):
        self.staff.user_permissions.add(Permission.objects.get(codename="view_clienta"))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("admin:clientas_clienta_changelist")).status_code, 302)

    def test_superadmin_consulta_pero_no_edita_datos_operativos(self):
        self.client.force_login(self.superuser)
        url = reverse("admin:clientas_clienta_change", args=[self.clienta.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"nombre": "Alterado"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("admin:clientas_clienta_delete", args=[self.clienta.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("admin:clientas_clienta_add"), {"nombre": "Ajena"}).status_code, 403)
        self.clienta.refresh_from_db()
        self.assertEqual(self.clienta.nombre, "Ana")

    def test_todos_los_modelos_operativos_son_solo_lectura(self):
        request = RequestFactory().get("/admin/")
        request.user = self.superuser
        for model in (Clienta, Servicio, Turno, Caja, GastoCaja, MovimientoCaja, Cobro):
            with self.subTest(model=model.__name__):
                registered = admin.site._registry[model]
                self.assertTrue(registered.has_view_permission(request))
                self.assertFalse(registered.has_add_permission(request))
                self.assertFalse(registered.has_change_permission(request))
                self.assertFalse(registered.has_delete_permission(request))
        inline = admin.site._registry[Turno].inlines[0](Turno, admin.site)
        self.assertEqual(inline.model, TurnoServicio)
        self.assertFalse(inline.has_add_permission(request))
        self.assertFalse(inline.has_change_permission(request))
        self.assertFalse(inline.has_delete_permission(request))

    def test_superadmin_crea_cuenta_ordinaria(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse("admin:usuarios_usuario_add"), {
            "email": "nueva@example.com", "nombre": "Nueva",
            "password1": "Clave-segura-2026", "password2": "Clave-segura-2026",
            "usable_password": "true",
            "_save": "Guardar",
        })
        self.assertEqual(response.status_code, 302)
        user = Usuario.objects.get(email="nueva@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password("Clave-segura-2026"))

    def test_admin_no_puede_borrar_propietaria_en_cascada(self):
        self.client.force_login(self.superuser)
        url = reverse("admin:usuarios_usuario_delete", args=[self.staff.pk])
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(Clienta.objects.filter(pk=self.clienta.pk).exists())


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueo real PostgreSQL")
class RefreshConcurrencyTests(TransactionTestCase):
    def test_refresh_concurrente_solo_un_ganador(self):
        user = Usuario.objects.create_user(email="race@example.com", password="Clave-segura-123")
        client = APIClient()
        login = client.post("/api/auth/login/", {"email": user.email, "password": "Clave-segura-123"}, format="json")
        data = {"refresh": login.data["refresh"]}
        pids = Queue()

        def second():
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL statement_timeout = '15s'")
                        cursor.execute("SELECT pg_backend_pid()")
                        pids.put(cursor.fetchone()[0])
                    return APIClient().post("/api/auth/refresh/", data, format="json", REMOTE_ADDR="198.51.100.12").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                first = client.post("/api/auth/refresh/", data, format="json")
                self.assertEqual(first.status_code, 200, first.data)
                future = executor.submit(second)
                pid = pids.get(timeout=5)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.02)
                else:
                    self.fail("No se observó espera real de la segunda renovación")
            self.assertEqual(future.result(timeout=15), 401)


    @override_settings(REST_FRAMEWORK={
        **settings.REST_FRAMEWORK,
        "NUM_PROXIES": 0,
        "DEFAULT_THROTTLE_RATES": {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "login": "1/min"},
    })
    def test_limite_login_concurrente_compartido(self):
        data = {"email": "unknown@example.com", "password": "incorrecta"}
        pids = Queue()

        def second():
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL statement_timeout = '15s'")
                        cursor.execute("SELECT pg_backend_pid()")
                        pids.put(cursor.fetchone()[0])
                    return APIClient().post("/api/auth/login/", data, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                first = APIClient().post("/api/auth/login/", data, format="json")
                self.assertEqual(first.status_code, 401)
                future = executor.submit(second)
                pid = pids.get(timeout=5)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.02)
                else:
                    self.fail("No se observó la espera del contador compartido")
            self.assertEqual(future.result(timeout=15), 429)
