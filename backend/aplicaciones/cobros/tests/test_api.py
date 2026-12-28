from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from aplicaciones.clientas.models import Clienta
from aplicaciones.caja.models import Caja
from aplicaciones.cobros.models import Cobro
from aplicaciones.servicios.models import Servicio
from aplicaciones.turnos.models import Turno, TurnoServicio


Usuario = get_user_model()


class CobrosApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.propietaria = Usuario.objects.create_user(email="luz@example.com", password="Clave-segura-123")
        self.otra_propietaria = Usuario.objects.create_user(email="ana@example.com", password="Clave-segura-123")
        self.clienta = Clienta.objects.create(propietaria=self.propietaria, nombre="Ana", apellido="García")
        self.servicio = Servicio.objects.create(
            propietaria=self.propietaria,
            nombre="Kapping",
            duracion_minutos=60,
            precio=Decimal("150.00"),
        )
        self.client.force_authenticate(self.propietaria)

    def crear_turno(self, estado=Turno.Estado.REALIZADO, precio="150.00", clienta=None, propietaria=None):
        propietaria = propietaria or self.propietaria
        clienta = clienta or self.clienta
        inicio = timezone.now() - timedelta(hours=2)
        turno = Turno.objects.create(
            propietaria=propietaria,
            clienta=clienta,
            inicio=inicio,
            fin=inicio + timedelta(minutes=60),
            estado=estado,
            duracion_total_minutos=60,
            precio_estimado=precio,
        )
        if propietaria == self.propietaria:
            TurnoServicio.objects.create(
                turno=turno,
                servicio=self.servicio,
                nombre_servicio="Kapping histórico",
                duracion_minutos=60,
                precio="150.00",
            )
        return turno

    @staticmethod
    def payload(turno, **overrides):
        return {"turno_id": turno.id, "metodo_pago": "efectivo", **overrides}

    def abrir_caja(self):
        return Caja.objects.create(propietaria=self.propietaria, saldo_inicial="0.00")

    def crear_cobro(self, turno, **overrides):
        if not Caja.objects.filter(propietaria=self.propietaria, estado=Caja.Estado.ABIERTA).exists():
            self.abrir_caja()
        response = self.client.post("/api/cobros/", self.payload(turno, **overrides), format="json")
        self.assertEqual(response.status_code, 201)
        return response

    def test_crea_cobro_desde_turno_realizado_y_copia_snapshot(self):
        turno = self.crear_turno()
        response = self.crear_cobro(turno, importe="1.00", estado="anulado")

        cobro = Cobro.objects.get(pk=response.data["id"])
        self.assertEqual(cobro.propietaria, self.propietaria)
        self.assertEqual(cobro.turno, turno)
        self.assertIsNotNone(cobro.caja_id)
        self.assertEqual(response.data["caja_id"], cobro.caja_id)
        self.assertEqual(cobro.importe, Decimal("150.00"))
        self.assertEqual(cobro.clienta_nombre_historica, "Ana García")
        self.assertEqual(cobro.estado, Cobro.Estado.REGISTRADO)
        self.assertEqual(response.data["servicios"][0]["nombre"], "Kapping histórico")
        self.assertTrue(response.data["puede_anularse"])

    def test_rechaza_turnos_no_realizados_e_importe_historico_invalido(self):
        for estado in (
            Turno.Estado.PENDIENTE,
            Turno.Estado.CONFIRMADO,
            Turno.Estado.REPROGRAMADO,
            Turno.Estado.CANCELADO,
            Turno.Estado.NO_VINO,
        ):
            response = self.client.post("/api/cobros/", self.payload(self.crear_turno(estado=estado)), format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("turno_id", response.data)

        invalido = self.client.post("/api/cobros/", self.payload(self.crear_turno(precio="0.00")), format="json")
        self.assertEqual(invalido.status_code, 400)
        self.assertIn("turno_id", invalido.data)

    def test_requiere_autenticacion_y_oculta_turnos_ajenos(self):
        turno = self.crear_turno()
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post("/api/cobros/", self.payload(turno), format="json").status_code, 401)

        clienta_ajena = Clienta.objects.create(propietaria=self.otra_propietaria, nombre="Bea")
        turno_ajeno = self.crear_turno(clienta=clienta_ajena, propietaria=self.otra_propietaria)
        self.client.force_authenticate(self.propietaria)
        self.assertEqual(self.client.post("/api/cobros/", self.payload(turno_ajeno), format="json").status_code, 404)

    def test_requiere_caja_abierta_y_asocia_automaticamente_la_propia(self):
        turno = self.crear_turno()
        sin_caja = self.client.post("/api/cobros/", self.payload(turno), format="json")
        self.assertEqual(sin_caja.status_code, 400)
        self.assertEqual(sin_caja.data["detail"], "Debés abrir la caja antes de registrar un cobro.")

        caja = self.abrir_caja()
        creado = self.client.post("/api/cobros/", self.payload(turno), format="json")
        self.assertEqual(creado.status_code, 201)
        self.assertEqual(Cobro.objects.get(pk=creado.data["id"]).caja, caja)

    def test_no_permite_elegir_caja_ajena_ni_cerrada(self):
        caja_ajena = Caja.objects.create(propietaria=self.otra_propietaria, saldo_inicial="10.00")
        turno = self.crear_turno()
        sin_caja_propia = self.client.post("/api/cobros/", self.payload(turno, caja_id=caja_ajena.id), format="json")
        self.assertEqual(sin_caja_propia.status_code, 400)
        self.assertEqual(sin_caja_propia.data["detail"], "Debés abrir la caja antes de registrar un cobro.")

        caja_propia = self.abrir_caja()
        creado = self.client.post("/api/cobros/", self.payload(turno, caja_id=caja_ajena.id), format="json")
        self.assertEqual(creado.status_code, 201)
        self.assertEqual(Cobro.objects.get(pk=creado.data["id"]).caja, caja_propia)

        Caja.objects.filter(pk=caja_propia.pk).update(estado=Caja.Estado.CERRADA)
        otro_turno = self.crear_turno()
        caja_cerrada = self.client.post("/api/cobros/", self.payload(otro_turno, caja_id=caja_propia.id), format="json")
        self.assertEqual(caja_cerrada.status_code, 400)
        self.assertEqual(caja_cerrada.data["detail"], "Debés abrir la caja antes de registrar un cobro.")

    def test_bloquea_duplicados_y_permite_nuevo_cobro_despues_de_anular(self):
        turno = self.crear_turno()
        primero = self.crear_cobro(turno).data
        duplicado = self.client.post("/api/cobros/", self.payload(turno), format="json")
        self.assertEqual(duplicado.status_code, 400)
        self.assertIn("turno_id", duplicado.data)

        sin_motivo = self.client.post(f"/api/cobros/{primero['id']}/anular/", {}, format="json")
        self.assertEqual(sin_motivo.status_code, 400)
        anulado = self.client.post(
            f"/api/cobros/{primero['id']}/anular/",
            {"motivo": "La clienta eligió otro medio."},
            format="json",
        )
        self.assertEqual(anulado.status_code, 200)
        self.assertEqual(anulado.data["estado"], Cobro.Estado.ANULADO)
        self.assertFalse(anulado.data["puede_anularse"])
        self.assertIsNotNone(anulado.data["anulado_en"])

        doble_anulacion = self.client.post(f"/api/cobros/{primero['id']}/anular/", {"motivo": "Reintento"}, format="json")
        self.assertEqual(doble_anulacion.status_code, 400)
        self.assertEqual(self.crear_cobro(turno).status_code, 201)

    def test_constraint_impide_dos_cobros_registrados_para_un_turno(self):
        turno = self.crear_turno()
        Cobro.objects.create(
            propietaria=self.propietaria,
            turno=turno,
            importe="150.00",
            clienta_nombre_historica="Ana García",
            metodo_pago=Cobro.MetodoPago.EFECTIVO,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cobro.objects.create(
                    propietaria=self.propietaria,
                    turno=turno,
                    importe="150.00",
                    clienta_nombre_historica="Ana García",
                    metodo_pago=Cobro.MetodoPago.TARJETA,
                )

    def test_valida_metodos_de_pago_y_detalle_para_otro(self):
        turno = self.crear_turno()
        invalido = self.client.post("/api/cobros/", self.payload(turno, metodo_pago="criptomoneda"), format="json")
        self.assertEqual(invalido.status_code, 400)
        self.assertIn("metodo_pago", invalido.data)

        sin_detalle = self.client.post("/api/cobros/", self.payload(turno, metodo_pago="otro"), format="json")
        self.assertEqual(sin_detalle.status_code, 400)
        self.assertIn("detalle_metodo", sin_detalle.data)

        turno_transferencia = self.crear_turno()
        self.assertEqual(self.crear_cobro(turno_transferencia, metodo_pago="transferencia").status_code, 201)
        turno_otro = self.crear_turno()
        self.assertEqual(self.crear_cobro(turno_otro, metodo_pago="otro", detalle_metodo="Billetera virtual").status_code, 201)

    def test_lista_global_filtros_y_aislamiento(self):
        primero = self.crear_cobro(self.crear_turno())
        segunda_clienta = Clienta.objects.create(propietaria=self.propietaria, nombre="Belén")
        segundo = self.crear_cobro(self.crear_turno(clienta=segunda_clienta), metodo_pago="tarjeta")
        Cobro.objects.filter(pk=primero.data["id"]).update(creado_en=timezone.now() - timedelta(days=1))

        clienta_ajena = Clienta.objects.create(propietaria=self.otra_propietaria, nombre="Ajena")
        turno_ajeno = self.crear_turno(clienta=clienta_ajena, propietaria=self.otra_propietaria)
        Cobro.objects.create(
            propietaria=self.otra_propietaria,
            turno=turno_ajeno,
            importe="80.00",
            clienta_nombre_historica="Ajena",
            metodo_pago=Cobro.MetodoPago.EFECTIVO,
        )

        listado = self.client.get("/api/cobros/")
        self.assertEqual([cobro["id"] for cobro in listado.data], [segundo.data["id"], primero.data["id"]])
        self.assertEqual(len(self.client.get("/api/cobros/", {"search": "anA"}).data), 1)
        self.assertEqual(len(self.client.get("/api/cobros/", {"metodo_pago": "tarjeta"}).data), 1)
        self.assertEqual(len(self.client.get("/api/cobros/", {"estado": "registrado", "search": "bel"}).data), 1)
        self.assertEqual(len(self.client.get("/api/cobros/", {"fecha": timezone.localdate().isoformat()}).data), 1)

    def test_detalle_anulacion_y_recursos_ajenos(self):
        cobro = self.crear_cobro(self.crear_turno()).data
        detalle = self.client.get(f"/api/cobros/{cobro['id']}/")
        self.assertEqual(detalle.status_code, 200)
        self.assertEqual(detalle.data["turno"]["duracion_total_minutos"], 60)
        self.assertEqual(detalle.data["importe"], "150.00")

        clienta_ajena = Clienta.objects.create(propietaria=self.otra_propietaria, nombre="Bea")
        cobro_ajeno = Cobro.objects.create(
            propietaria=self.otra_propietaria,
            turno=self.crear_turno(clienta=clienta_ajena, propietaria=self.otra_propietaria),
            importe="80.00",
            clienta_nombre_historica="Bea",
            metodo_pago=Cobro.MetodoPago.EFECTIVO,
        )
        self.assertEqual(self.client.get(f"/api/cobros/{cobro_ajeno.id}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/cobros/{cobro_ajeno.id}/anular/", {"motivo": "No corresponde"}, format="json").status_code, 404)

    def test_no_expone_edicion_generica_ni_eliminacion(self):
        cobro = self.crear_cobro(self.crear_turno()).data
        self.assertEqual(self.client.patch(f"/api/cobros/{cobro['id']}/", {"importe": "1.00"}, format="json").status_code, 405)
        self.assertEqual(self.client.put(f"/api/cobros/{cobro['id']}/", {}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(f"/api/cobros/{cobro['id']}/").status_code, 405)

    def test_anulacion_rechazada_en_caja_cerrada_y_protege_integridad(self):
        turno = self.crear_turno()
        cobro_data = self.crear_cobro(turno).data
        cobro = Cobro.objects.get(pk=cobro_data["id"])
        caja = cobro.caja
        self.assertIsNotNone(caja)

        # Cerrar la caja asociada
        cierre = self.client.post(
            f"/api/cajas/{caja.id}/cerrar/",
            {"saldo_contado": "150.00"},
            format="json",
        )
        self.assertEqual(cierre.status_code, 200)
        caja.refresh_from_db()
        self.assertEqual(caja.estado, Caja.Estado.CERRADA)
        resumen_original = dict(caja.resumen_cierre)

        # 1. El detalle refleja que no puede anularse
        detalle = self.client.get(f"/api/cobros/{cobro.id}/")
        self.assertEqual(detalle.status_code, 200)
        self.assertFalse(detalle.data["puede_anularse"])

        # 2. El intento de anulación es rechazado
        intento = self.client.post(
            f"/api/cobros/{cobro.id}/anular/",
            {"motivo": "Intento de anulación en caja cerrada"},
            format="json",
        )
        self.assertEqual(intento.status_code, 400)
        self.assertEqual(
            intento.data["detail"],
            "No podés anular un cobro perteneciente a una caja cerrada.",
        )

        # 3. El estado del cobro permanece intacto en base de datos
        cobro.refresh_from_db()
        self.assertEqual(cobro.estado, Cobro.Estado.REGISTRADO)
        self.assertIsNone(cobro.anulado_en)
        self.assertEqual(cobro.motivo_anulacion, "")

        # 4. El resumen de la caja cerrada permanece intacto
        caja.refresh_from_db()
        self.assertEqual(caja.resumen_cierre, resumen_original)

        # 5. El turno NO queda disponible para nuevo cobro (recobro bloqueado)
        nuevo_intento = self.client.post("/api/cobros/", self.payload(turno), format="json")
        self.assertEqual(nuevo_intento.status_code, 400)
        self.assertIn("turno_id", nuevo_intento.data)

        # 6. Otra usuaria no puede anular el cobro de la caja cerrada (responde 404)
        self.client.force_authenticate(self.otra_propietaria)
        ajena = self.client.post(
            f"/api/cobros/{cobro.id}/anular/",
            {"motivo": "Intento ajeno"},
            format="json",
        )
        self.assertEqual(ajena.status_code, 404)


    def test_anula_cobro_historico_sin_caja_sin_reasignarlo(self):
        turno = self.crear_turno()
        cobro = Cobro.objects.create(
            propietaria=self.propietaria,
            turno=turno,
            importe="150.00",
            clienta_nombre_historica="Ana García",
            metodo_pago=Cobro.MetodoPago.EFECTIVO,
        )
        caja = self.abrir_caja()
        self.assertIsNone(cobro.caja_id)
        detalle = self.client.get(f"/api/cobros/{cobro.pk}/")
        self.assertTrue(detalle.data["puede_anularse"])
        self.client.force_authenticate(self.otra_propietaria)
        ajeno = self.client.post(
            f"/api/cobros/{cobro.pk}/anular/",
            {"motivo": "Intento ajeno"}, format="json",
        )
        self.assertEqual(ajeno.status_code, 404)
        self.client.force_authenticate(self.propietaria)
        respuesta = self.client.post(
            f"/api/cobros/{cobro.pk}/anular/",
            {"motivo": "Corrección histórica"}, format="json",
        )
        self.assertEqual(respuesta.status_code, 200)
        cobro.refresh_from_db()
        self.assertEqual(cobro.estado, Cobro.Estado.ANULADO)
        self.assertIsNone(cobro.caja_id)
        self.assertEqual(cobro.anulado_por, self.propietaria)
        self.assertFalse(caja.cobros.exists())
