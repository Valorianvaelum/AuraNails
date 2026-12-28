from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from queue import Queue
from time import monotonic, sleep
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from aplicaciones.caja.models import Caja
from aplicaciones.clientas.models import Clienta
from aplicaciones.cobros.models import Cobro
from aplicaciones.servicios.models import Servicio
from aplicaciones.turnos.models import Turno


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueos reales de PostgreSQL.")
class TurnosPostgreSQLTests(TransactionTestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(email="agenda@example.com")
        self.otra = get_user_model().objects.create_user(email="otra-agenda@example.com")
        self.clienta = Clienta.objects.create(propietaria=self.usuario, nombre="Ana")
        self.servicio = Servicio.objects.create(
            propietaria=self.usuario, nombre="Kapping", duracion_minutos=60, precio="100.00",
        )
        self.largo = Servicio.objects.create(
            propietaria=self.usuario, nombre="Esculpidas", duracion_minutos=120, precio="200.00",
        )
        self.inicio = timezone.now() + timedelta(days=2)
        self.client = APIClient()
        self.client.force_authenticate(self.usuario)

    def datos(self, inicio=None, servicio=None):
        return {
            "clienta_id": self.clienta.pk,
            "inicio": (inicio or self.inicio).isoformat(),
            "servicios_ids": [(servicio or self.servicio).pk],
        }

    def crear(self, inicio=None):
        respuesta = self.client.post("/api/turnos/", self.datos(inicio), format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data["id"]

    @staticmethod
    def url(pk, accion=""):
        return f"/api/turnos/{pk}/{accion + '/' if accion else ''}"

    def _otra_conexion(self, metodo, url, datos, pids, usuario_id):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                client = APIClient()
                client.force_authenticate(get_user_model().objects.get(pk=usuario_id))
                respuesta = getattr(client, metodo)(url, datos, format="json")
                return respuesta.status_code, respuesta.data
        finally:
            connections.close_all()

    def _esperar_bloqueo(self, pids, futuro):
        pid = pids.get(timeout=5)
        limite = monotonic() + 5
        while monotonic() < limite:
            if futuro.done():
                self.fail(f"La segunda operación terminó sin esperar: {futuro.result()}")
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                if cursor.fetchone()[0]:
                    return
            sleep(0.02)
        self.fail("No se observó el bloqueo de la segunda operación.")

    def competir(self, primero, segundo, esperado, *, otra_propietaria=False):
        pids = Queue()
        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                metodo, url, datos = primero
                respuesta = getattr(self.client, metodo)(url, datos, format="json")
                self.assertIn(respuesta.status_code, (200, 201), respuesta.data)
                futuro = executor.submit(
                    self._otra_conexion, *segundo, pids,
                    self.otra.pk if otra_propietaria else self.usuario.pk,
                )
                if otra_propietaria:
                    # La otra agenda debe completar aun sin liberar la primera.
                    codigo, datos = futuro.result(timeout=5)
                    self.assertEqual(codigo, esperado, datos)
                else:
                    self._esperar_bloqueo(pids, futuro)
            codigo, datos = futuro.result(timeout=15)
            self.assertEqual(codigo, esperado, datos)
            return datos

    def test_dos_altas_en_agenda_vacia(self):
        datos = self.competir(
            ("post", "/api/turnos/", self.datos()),
            ("post", "/api/turnos/", self.datos(self.inicio + timedelta(minutes=30))),
            400,
        )
        self.assertEqual(datos["inicio"], "Ese horario se superpone con otro turno.")
        self.assertEqual(Turno.objects.filter(propietaria=self.usuario).count(), 1)

    def test_alta_primero_impide_reprogramacion_superpuesta(self):
        pk = self.crear(self.inicio + timedelta(hours=3))
        self.competir(
            ("post", "/api/turnos/", self.datos()),
            ("post", self.url(pk, "reprogramar"), {"inicio": self.inicio.isoformat()}),
            400,
        )
        turno = Turno.objects.get(pk=pk)
        self.assertEqual(turno.inicio, self.inicio + timedelta(hours=3))
        self.assertEqual(turno.estado, Turno.Estado.PENDIENTE)

    def test_reprogramacion_primero_impide_alta_superpuesta(self):
        pk = self.crear(self.inicio + timedelta(hours=3))
        self.competir(
            ("post", self.url(pk, "reprogramar"), {"inicio": self.inicio.isoformat()}),
            ("post", "/api/turnos/", self.datos()),
            400,
        )
        turno = Turno.objects.get(pk=pk)
        self.assertEqual(turno.inicio, self.inicio)
        self.assertEqual(turno.estado, Turno.Estado.REPROGRAMADO)
        self.assertEqual(turno.precio_estimado, Decimal("100.00"))
        self.assertEqual(turno.turno_servicios.get().servicio_id, self.servicio.pk)
        self.assertEqual(Turno.objects.filter(propietaria=self.usuario).count(), 1)

    def test_edicion_de_duracion_impide_alta_superpuesta(self):
        pk = self.crear()
        self.competir(
            ("patch", self.url(pk), {"servicios_ids": [self.largo.pk]}),
            ("post", "/api/turnos/", self.datos(self.inicio + timedelta(minutes=90))),
            400,
        )
        turno = Turno.objects.get(pk=pk)
        self.assertEqual(turno.fin, self.inicio + timedelta(hours=2))
        self.assertEqual(turno.precio_estimado, Decimal("200.00"))
        self.assertEqual(turno.turno_servicios.get().servicio_id, self.largo.pk)

    def test_cancelacion_impide_reprogramar_y_libera_horario(self):
        pk = self.crear()
        self.competir(
            ("post", self.url(pk, "cancelar"), {}),
            ("post", self.url(pk, "reprogramar"), {"inicio": (self.inicio + timedelta(hours=2)).isoformat()}),
            400,
        )
        self.assertEqual(Turno.objects.get(pk=pk).estado, Turno.Estado.CANCELADO)
        self.crear()

    def test_cancelacion_concurrente_libera_horario(self):
        pk = self.crear()
        self.competir(
            ("post", self.url(pk, "cancelar"), {}),
            ("post", "/api/turnos/", self.datos()),
            201,
        )
        self.assertEqual(Turno.objects.exclude(estado=Turno.Estado.CANCELADO).count(), 1)

    def test_turnos_consecutivos_concurrentes(self):
        self.competir(
            ("post", "/api/turnos/", self.datos()),
            ("post", "/api/turnos/", self.datos(self.inicio + timedelta(hours=1))),
            201,
        )
        self.assertEqual(Turno.objects.count(), 2)

    def test_agendas_independientes_no_se_bloquean(self):
        clienta = Clienta.objects.create(propietaria=self.otra, nombre="Bea")
        servicio = Servicio.objects.create(
            propietaria=self.otra, nombre="Kapping", duracion_minutos=60, precio="100.00",
        )
        self.competir(
            ("post", "/api/turnos/", self.datos()),
            ("post", "/api/turnos/", {
                "clienta_id": clienta.pk, "inicio": self.inicio.isoformat(),
                "servicios_ids": [servicio.pk],
            }),
            201, otra_propietaria=True,
        )
        self.assertEqual(Turno.objects.filter(propietaria=self.usuario).count(), 1)
        self.assertEqual(Turno.objects.filter(propietaria=self.otra).count(), 1)

    def _turno_confirmado_pasado(self):
        pk = self.crear()
        self.assertEqual(self.client.post(self.url(pk, "confirmar")).status_code, 200)
        inicio = timezone.now() - timedelta(hours=2)
        Turno.objects.filter(pk=pk).update(inicio=inicio, fin=inicio + timedelta(hours=1))
        return pk

    def test_realizar_impide_edicion_tardia_y_preserva_importe_cobrable(self):
        pk = self._turno_confirmado_pasado()
        self.competir(
            ("post", self.url(pk, "realizar"), {}),
            ("patch", self.url(pk), {"servicios_ids": [self.largo.pk]}),
            400,
        )
        turno = Turno.objects.get(pk=pk)
        self.assertEqual(turno.estado, Turno.Estado.REALIZADO)
        self.assertEqual(turno.precio_estimado, Decimal("100.00"))
        self.assertEqual(turno.turno_servicios.get().servicio_id, self.servicio.pk)
        Caja.objects.create(propietaria=self.usuario, saldo_inicial=Decimal("0.00"))
        respuesta = self.client.post(
            "/api/cobros/", {"turno_id": pk, "metodo_pago": "efectivo"}, format="json",
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(Cobro.objects.get(turno_id=pk).importe, Decimal("100.00"))

    def test_realizar_y_cobrar_concurrentemente(self):
        pk = self._turno_confirmado_pasado()
        caja = Caja.objects.create(propietaria=self.usuario, saldo_inicial=Decimal("0.00"))
        self.competir(
            ("post", self.url(pk, "realizar"), {}),
            ("post", "/api/cobros/", {"turno_id": pk, "metodo_pago": "efectivo"}),
            201,
        )
        cobro = Cobro.objects.get(turno_id=pk)
        self.assertEqual(cobro.caja_id, caja.pk)
        self.assertEqual(cobro.importe, Decimal("100.00"))

    def test_no_vino_impide_realizar_concurrentemente(self):
        pk = self._turno_confirmado_pasado()
        self.competir(
            ("post", self.url(pk, "no-vino"), {}),
            ("post", self.url(pk, "realizar"), {}),
            400,
        )
        self.assertEqual(Turno.objects.get(pk=pk).estado, Turno.Estado.NO_VINO)

    def test_propietaria_ajena_no_puede_mutar_turno(self):
        pk = self.crear()
        self.client.force_authenticate(self.otra)
        self.assertEqual(self.client.patch(self.url(pk), {"notas": "Ajeno"}, format="json").status_code, 404)
        for accion in ("confirmar", "cancelar", "realizar", "no-vino", "reprogramar"):
            self.assertEqual(
                self.client.post(self.url(pk, accion), {"inicio": self.inicio.isoformat()}, format="json").status_code,
                404,
            )
        turno = Turno.objects.get(pk=pk)
        self.assertEqual(turno.estado, Turno.Estado.PENDIENTE)
        self.assertEqual(turno.notas, "")
