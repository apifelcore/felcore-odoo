import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

from ..models.felcore_api import FelcoreError
from .common import FelComun


@tagged("post_install", "-at_install")
class TestFel(FelComun):
    def test_emite_una_sola_vez(self):
        move = self._factura()
        self.assertEqual(move.fel_estado, "pending")
        self.assertFalse(self.llamadas, "la SAT no se llama dentro de la publicación")
        self._cron()
        self._cron()
        move._fel_automatico("publicar")
        move._fel_automatico("pago")
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        self.assertEqual(len(self._emisiones()), 1)
        datos = self._emisiones()[0][2]
        self.assertEqual(datos["nit_receptor"], "7654321K")
        self.assertEqual(datos["items"][0]["precio"], 100.0)
        with self.assertRaises(UserError):
            move.button_draft()

    def test_toma_atomica(self):
        doc = self._factura().fel_document_id
        self.assertTrue(doc._pasar(["pending"], "processing"))
        self.assertFalse(doc._pasar(["pending"], "processing"))

    def test_limite_cf(self):
        self.assertEqual(self._factura(1249.995 / 1, self.final, [{"name": "A", "quantity": 1, "price_unit": 2499.99}]).fel_estado, "pending")
        bloqueada = self._factura(partner=self.final, lineas=[{"name": "A", "quantity": 1, "price_unit": 2500.0}])
        self.assertEqual(bloqueada.fel_estado, "failed")
        self.assertIn("2,500", bloqueada.fel_error)

    def test_descuentos_y_lineas_negativas(self):
        move = self._factura(lineas=[
            {"name": "A", "quantity": 3, "price_unit": 33.33, "discount": 10}, {"name": "B", "quantity": 1, "price_unit": 50.0},
            {"name": "Cupón", "quantity": 1, "price_unit": -20.0},
        ])
        datos = json.loads(move.fel_document_id.payload)
        self.assertEqual(len(datos["items"]), 2)
        self.assertAlmostEqual(sum(i["cantidad"] * i["precio"] - i["descuento"] for i in datos["items"]), move.amount_total, 2)

    def test_iva_y_moneda(self):
        self.assertIn("IVA", self._factura(lineas=[{"name": "A", "quantity": 1, "price_unit": 5.0, "tax_ids": [(5,)]}]).fel_error)
        usd = self.env.ref("base.USD")
        usd.active = True
        self.assertIn("USD", self._factura(currency_id=usd.id).fel_error)

    def test_incierto_se_verifica_con_la_misma_clave(self):
        move = self._factura()
        clave = move.fel_document_id.clave
        self.respuestas["/emitir"] = [FelcoreError("tiempo", 504, True)]
        self._cron()
        self.assertEqual(move.fel_estado, "uncertain")
        self.respuestas = {"/operaciones/": self._ok()}
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        self.assertEqual(len(self._emisiones()), 1)
        self.assertTrue(self.llamadas[-1][1].endswith("/pdf") or clave in self.llamadas[-1][1])

    def test_solicitud_perdida_se_reenvia_con_la_misma_clave(self):
        move = self._factura()
        self.respuestas = {"/emitir": [FelcoreError("tiempo", 504, True)], "/operaciones/": FelcoreError("no", 404)}
        self._cron()
        self._cron()
        self.assertEqual(move.fel_estado, "pending")
        self.respuestas = {}
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        claves = {x[3] for x in self._emisiones()}
        self.assertEqual(len(claves), 1)

    def test_reinicio_durante_la_emision(self):
        move = self._factura()
        doc = move.fel_document_id
        doc._pasar(["pending"], "processing")
        doc.estado_desde = fields.Datetime.now() - timedelta(minutes=11)
        self.respuestas = {"/operaciones/": self._ok()}
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        self.assertFalse(self._emisiones())

    def test_rechazo_y_reintento_con_otra_clave(self):
        move = self._factura()
        self.respuestas = {"/emitir": [FelcoreError("NIT inválido", 422)]}
        self._cron()
        self.assertEqual((move.fel_estado, move.fel_error), ("failed", "NIT inválido"))
        self.respuestas = {}
        move.action_fel_emitir()
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        a, b = self._emisiones()
        self.assertNotEqual(a[3], b[3])

    def test_nota_de_credito(self):
        move = self._factura()
        self._cron()
        nc = self._devolver(move, 1)
        self._cron()
        self.assertEqual((nc.fel_estado, nc.fel_document_id.tipo), ("issued", "NCRE"))
        datos = self._emisiones()[-1][2]
        self.assertEqual(datos["referencia"]["numero_autorizacion"], move.fel_autorizacion)
        self.assertEqual(datos["referencia"]["fecha_emision"], "2026-12-23")
        self.assertEqual(datos["items"][0]["cantidad"], 1)
        self.assertEqual(move.fel_estado, "issued")

    def test_devolucion_cf_anula_y_reemite(self):
        move = self._factura(partner=self.final)
        self._cron()
        nc = self._devolver(move, 1)
        self.assertEqual(move.fel_estado, "annulling")
        self._cron()
        self._cron()
        self.assertEqual(move.fel_document_ids.sorted("seq").mapped("estado"), ["annulled", "issued"])
        self.assertAlmostEqual(move.fel_document_id.total, 100.0)
        self.assertFalse(nc.fel_document_ids)
        with self.assertRaises(UserError):
            nc.button_draft()

    def test_devolucion_total_cf_solo_anula(self):
        move = self._factura(partner=self.final)
        self._cron()
        self._devolver(move)
        self._cron()
        self._cron()
        self.assertEqual(move.fel_document_ids.mapped("estado"), ["annulled"])
        self.assertEqual(len(self._emisiones()), 1)

    def test_devolucion_cf_se_puede_reintentar_si_falla_la_anulacion(self):
        move = self._factura(partner=self.final)
        self._cron()
        self.respuestas = {"/anular": [FelcoreError("rechazada", 422)]}
        nc = self._devolver(move, 1)
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        self.assertFalse(nc.fel_ajusta_id)
        self.respuestas = {}
        nc.action_fel_emitir()
        self._cron()
        self._cron()
        self.assertAlmostEqual(move.fel_document_id.total, 100.0)

    def test_devolucion_antes_de_emitirse_la_factura(self):
        move = self._factura()
        nc = self._devolver(move, 1)
        self.assertEqual(nc.fel_estado, "failed")
        self._cron()
        nc.action_fel_emitir()
        self._cron()
        self.assertEqual((move.fel_estado, nc.fel_estado), ("issued", "issued"))

    def test_facturar_con_nit(self):
        move = self._factura(partner=self.final)
        self._cron()
        w = self.env["felcore.receptor.wizard"].create({"move_id": move.id, "receptor": "1234567"})
        self.respuestas = {"/anular": [FelcoreError("rechazada", 422)]}
        w.action_facturar()
        self._cron()
        self.assertEqual(move.fel_estado, "issued")
        self.assertEqual(len(self._emisiones()), 1, "si la anulación falla no se emite otra")
        self.respuestas = {}
        w.action_facturar()
        self._cron()
        self._cron()
        self.assertEqual(move.fel_document_id.receptor, "1234567")
        self.assertEqual(len(self._emisiones()), 2)

    def test_plan_sin_funciones(self):
        self.respuestas["/v1/odoo/cuenta"] = {"data": {
            "cliente": {"nit": "1234567", "nombre": "Tienda"}, "regimen": 3, "establecimientos": [{"numero": 1}, {"numero": 7}],
            "plan": {"id": 1, "nombre": "ODOO FREE", "funciones": [], "solicitudes_disponibles": 15}, "url_planes": "https://x/planes",
        }}
        self.env["res.company"]._fel_cron_plan()
        self.assertEqual((self.company.fel_plan, self.company.fel_funciones), ("ODOO FREE", "facturas"))
        self.assertIn("resumen mensual", self.company.fel_no_incluye)
        self.company.write({"fel_cambiaria": True, "fel_correo": True})
        self.diario.fel_establecimiento = 7
        self.cliente.email = "ana@example.com"
        move = self._factura(invoice_payment_term_id=self.env.ref("account.account_payment_term_30days").id)
        self._cron()
        self.assertEqual(move.fel_estado, "manual")
        move.action_fel_emitir()
        with patch.object(type(move.fel_document_id), "_enviar_correo") as correo:
            self._cron()
            correo.assert_not_called()
        datos = self._emisiones()[-1][2]
        self.assertEqual((move.fel_estado, datos["tipo_dte"], datos["establecimiento"]), ("issued", "FACT", 1))
        with self.assertRaises(UserError):
            move.action_fel_correo()
        nc = self._devolver(move, 1)
        nc.action_fel_emitir()
        self.assertIn("notas de crédito", nc.fel_error)
        with self.assertRaises(UserError):
            self.env.ref("felcore_fel.action_reporte_plan").run()
        self.company.fel_funciones = "facturas,automatica,correo,otros_documentos,establecimientos,reportes"
        self.assertFalse(self.company.fel_no_incluye)
        self.assertEqual(self.env.ref("felcore_fel.action_reporte_plan").run()["res_model"], "felcore.document")

    def test_cambiaria(self):
        self.company.fel_cambiaria = True
        plazo = self.env.ref("account.account_payment_term_30days")
        sin_contacto = self._factura(invoice_payment_term_id=plazo.id)
        self.assertIn("aceptación", sin_contacto.fel_error)
        self.assertIn("NIT", self._factura(partner=self.final, invoice_payment_term_id=plazo.id).fel_error or "")
        self.cliente.phone = "55551234"
        self.company.fel_momento = "pago"
        move = self._factura(invoice_payment_term_id=plazo.id)
        self._cron()
        doc = move.fel_document_id
        self.assertEqual((doc.tipo, doc.estado), ("FCAM", "issued"))
        self.assertEqual(self._emisiones()[-1][2]["periodos"], 1)
        self.assertIn("/fel/aceptar/%s/" % doc.id, doc._enlace_aceptacion())
        self.assertTrue(doc._aceptar("ANA", "1" * 13, "aGk=", "1.1.1.1"))
        self.assertFalse(doc._aceptar("OTRA", "2" * 13, "aGk=", "1.1.1.1"))

    def test_conexion_por_token_no_reemite_a_ciegas(self):
        self.company.sudo().write({"fel_conexion": "token", "fel_sandbox": True})
        move = self._factura()
        doc = move.fel_document_id
        self.respuestas = {"/fel/emitir-factura": [FelcoreError("tiempo", 504, True)]}
        self._cron()
        self._cron()
        self.assertEqual(move.fel_estado, "uncertain")
        doc.estado_desde = fields.Datetime.now() - timedelta(minutes=16)
        self.respuestas = {"/fel/consultar-documentos": {"data": [], "completo": False}}
        self._cron()
        self.assertEqual(move.fel_estado, "uncertain")
        self.respuestas = {"/fel/consultar-documentos": {"data": [], "completo": True}}
        self._cron()
        self.assertEqual(move.fel_estado, "pending")

    def test_exportacion(self):
        self.company.sudo().write({"fel_conexion": "token", "fel_exportacion": True, "fel_lugar_expedicion": "Guatemala"})
        self.final.write({"country_id": self.env.ref("base.sv").id, "street": "Calle 1", "fel_identificacion": "A1234567"})
        datos = json.loads(self._factura(partner=self.final).fel_document_id.payload)
        self.assertEqual((datos["pais"], datos["id_extranjero_receptor"]), ("SV", "A1234567"))

    def test_nombre_receptor_en_cache(self):
        self.respuestas = {"/receptores/nombre": [{"data": {"nombre": "ANA"}}]}
        self.assertEqual(self.company._fel_nombre_receptor("7654321-k"), "ANA")
        self.assertEqual(self.company._fel_nombre_receptor("7654321K"), "ANA")
        self.assertEqual(len(self.llamadas), 1)
        with self.assertRaises(UserError):
            self.company._fel_nombre_receptor("ABC")

    def test_token_solo_para_administradores(self):
        usuario = self.env["res.users"].create({
            "name": "Conta", "login": "conta-fel", "company_id": self.company.id, "company_ids": [(6, 0, self.company.ids)],
            ("group_ids" if "group_ids" in self.env["res.users"]._fields else "groups_id"): [(6, 0, [self.env.ref("account.group_account_invoice").id])],
        })
        self.assertNotIn("fel_token", self.company.with_user(usuario).fields_get())
        move = self._factura()
        move.with_user(usuario).fel_document_id.with_user(usuario).action_factura()

    def test_reportes(self):
        move = self._factura()
        self._cron()
        for reporte in ("felcore_fel.report_ticket", "account.report_invoice"):
            html = self.env["ir.actions.report"]._render_qweb_html(reporte, move.ids)[0].decode()
            self.assertIn(move.fel_autorizacion, html)
        self.company.fel_cambiaria = True
        self.cliente.phone = "55551234"
        credito = self._factura(invoice_payment_term_id=self.env.ref("account.account_payment_term_30days").id)
        self._cron()
        credito.fel_document_id._aceptar("ANA", "1" * 13, False, "1.1.1.1")
        html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", credito.ids)[0].decode()
        self.assertIn("Firma del aceptante", html)


@tagged("post_install", "-at_install")
class TestPaginas(HttpCase):
    def test_enlace_de_aceptacion_invalido(self):
        r = self.url_open("/fel/aceptar/0/nada")
        self.assertEqual(r.status_code, 200)
        self.assertIn("ya no está disponible", r.text)
