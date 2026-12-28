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
from aplicaciones.turnos.models import Turno


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueos reales de PostgreSQL.")
class CobrosCajaPostgreSQLTests(TransactionTestCase):
    def setUp(self):
        self.propietaria = get_user_model().objects.create_user(
            email="concurrencia@example.com", password="Clave-segura-123"
        )
        clienta = Clienta.objects.create(propietaria=self.propietaria, nombre="Ana")
        inicio = timezone.now() - timedelta(hours=2)
        turno = Turno.objects.create(
            propietaria=self.propietaria, clienta=clienta, inicio=inicio,
            fin=inicio + timedelta(hours=1), estado=Turno.Estado.REALIZADO,
            duracion_total_minutos=60, precio_estimado=Decimal("150.00"),
        )
        self.caja = Caja.objects.create(
            propietaria=self.propietaria, saldo_inicial=Decimal("0.00"),
        )
        self.client = APIClient()
        self.client.force_authenticate(self.propietaria)
        respuesta = self.client.post(
            "/api/cobros/", {"turno_id": turno.pk, "metodo_pago": "efectivo"},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 201)
        self.cobro = Cobro.objects.get(pk=respuesta.data["id"])
        self.anular_url = f"/api/cobros/{self.cobro.pk}/anular/"
        self.cerrar_url = f"/api/cajas/{self.caja.pk}/cerrar/"

    def _post_en_otra_conexion(self, url, datos, pids):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                client = APIClient()
                client.force_authenticate(
                    get_user_model().objects.get(pk=self.propietaria.pk)
                )
                respuesta = client.post(url, datos, format="json")
                return respuesta.status_code
        finally:
            connections.close_all()

    def _esperar_bloqueo(self, pids, futuro):
        pid = pids.get(timeout=5)
        limite = monotonic() + 5
        while monotonic() < limite:
            if futuro.done():
                self.fail(f"La segunda operación terminó sin esperar: {futuro.result()}")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid]
                )
                if cursor.fetchone()[0]:
                    return
            sleep(0.02)
        self.fail("No se observó la espera del bloqueo de la transacción principal.")

    def test_cierre_primero_impide_anulacion_concurrente(self):
        pids = Queue()
        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                cierre = self.client.post(
                    self.cerrar_url, {"saldo_contado": "150.00"}, format="json"
                )
                self.assertEqual(cierre.status_code, 200)
                futuro = executor.submit(
                    self._post_en_otra_conexion, self.anular_url,
                    {"motivo": "Corrección concurrente"}, pids,
                )
                self._esperar_bloqueo(pids, futuro)
            self.assertEqual(futuro.result(timeout=15), 400)
        self.cobro.refresh_from_db()
        self.caja.refresh_from_db()
        self.assertEqual(self.cobro.estado, Cobro.Estado.REGISTRADO)
        self.assertEqual(self.caja.estado, Caja.Estado.CERRADA)
        self.assertEqual(self.caja.resumen_cierre["total_cobros"], "150.00")
        self.assertEqual(self.caja.saldo_teorico_cierre, Decimal("150.00"))

    def test_anulacion_primero_recalcula_cierre_concurrente(self):
        pids = Queue()
        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                anulacion = self.client.post(
                    self.anular_url, {"motivo": "Corrección concurrente"}, format="json"
                )
                self.assertEqual(anulacion.status_code, 200)
                futuro = executor.submit(
                    self._post_en_otra_conexion, self.cerrar_url,
                    {"saldo_contado": "0.00"}, pids,
                )
                self._esperar_bloqueo(pids, futuro)
            self.assertEqual(futuro.result(timeout=15), 200)
        self.cobro.refresh_from_db()
        self.caja.refresh_from_db()
        self.assertEqual(self.cobro.estado, Cobro.Estado.ANULADO)
        self.assertEqual(self.caja.estado, Caja.Estado.CERRADA)
        self.assertEqual(self.caja.resumen_cierre["total_cobros"], "0.00")
        self.assertEqual(self.caja.saldo_teorico_cierre, Decimal("0.00"))
