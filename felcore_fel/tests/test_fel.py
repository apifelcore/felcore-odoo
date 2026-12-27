import base64
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

from ..models import felcore_api, res_company
from ..models.felcore_api import FelcoreError
from ..wizard import felcore_conectar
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
        self.assertIn("monthly summary", self.company.fel_no_incluye)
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
        self.assertIn("credit notes", nc.fel_error)
        with self.assertRaises(UserError):
            self.env.ref("felcore_fel.action_reporte_plan").run()
        self.company.fel_funciones = "facturas,automatica,correo,otros_documentos,establecimientos,reportes"
        self.assertFalse(self.company.fel_no_incluye)
        self.assertEqual(self.env.ref("felcore_fel.action_reporte_plan").run()["res_model"], "felcore.document")

    def test_establecimiento_por_diario(self):
        self.company.fel_establecimiento = 1
        otro = self.env["account.journal"].create({
            "name": "Zona 10", "code": "VZ10", "type": "sale", "company_id": self.company.id,
            "default_account_id": self.ingreso.id, "fel_establecimiento": 7,
        })
        for diario, numero in ((self.diario, 1), (otro, 7)):
            self._factura(journal_id=diario.id)
            self._cron()
            self.assertEqual(self._emisiones()[-1][2]["establecimiento"], numero)

    def test_lista_de_establecimientos(self):
        def actualizar(*numeros):
            self.respuestas["/v1/odoo/cuenta"] = {"data": {
                "cliente": {"nit": "1234567", "nombre": "Tienda"}, "regimen": 3,
                "establecimientos": [{"numero": n, "name": "Zona %s" % n} for n in numeros],
            }}
            self.company.action_fel_actualizar()

        # Sin lista, el número escrito a mano se conserva aunque el formulario envíe la lista vacía.
        self.diario.write({"fel_establecimiento": 7, "fel_establecimiento_id": False})
        self.assertEqual((self.diario.fel_con_lista, self.diario.fel_establecimiento), (False, 7))
        # Ya conectada y todavía sin lista (al actualizar el módulo): el principal tampoco cambia solo.
        self.company.fel_establecimiento = 9
        actualizar(1, 7)
        self.assertEqual((self.company.fel_establecimiento, self.company.fel_con_lista), (9, True))
        self.company.fel_establecimiento = 1
        siete = self.diario.fel_establecimiento_id
        self.assertEqual((siete.name, self.company.fel_establecimiento_id.numero), ("7 - Zona 7", 1))
        uno = self.company.fel_establecimiento_ids[0]
        # Como al guardar el formulario: sin nada calculado de antemano.
        self.env.invalidate_all()
        self.company.write({"fel_establecimiento_id": siete.id})
        self.env.invalidate_all()
        self.diario.write({"fel_establecimiento_id": uno.id})
        self.assertEqual((self.company.fel_establecimiento, self.diario.fel_establecimiento), (7, 1))
        self.diario.fel_establecimiento_id = False
        self.assertEqual(self.diario.fel_establecimiento, 0)
        self._factura()
        self._cron()
        self.assertEqual(self._emisiones()[-1][2]["establecimiento"], 7)
        # La SAT ya no lo tiene: no se emite desde otro sin avisar.
        self.diario.fel_establecimiento_id = siete
        actualizar(1, 3)
        self.assertEqual(self.company.fel_establecimiento_ids.mapped("numero"), [1, 3])
        self.assertIn("establishment 7", self._factura().fel_error)
        self.diario.fel_establecimiento_id = False
        self.assertEqual((self.company.fel_establecimiento, self.company.fel_establecimiento_id.id), (7, False))
        self.assertIn("establishment 7", self._factura().fel_error)
        self.assertEqual(len(self._emisiones()), 1)
        self.company.fel_establecimiento_id = self.company.fel_establecimiento_ids[1]
        self._factura()
        self._cron()
        self.assertEqual(self._emisiones()[-1][2]["establecimiento"], 3)
        ids = self.company.fel_establecimiento_ids.ids
        actualizar()
        self.assertEqual(self.company.fel_establecimiento_ids.ids, ids, "una respuesta vacía no borra la lista")
        actualizar(1, 3)
        self.assertEqual(self.company.fel_establecimiento_ids.ids, ids, "los que siguen no se recrean")
        self.env["felcore.document"].search([("company_id", "=", self.company.id)]).write({"estado": "issued"})
        with patch.object(type(self.company), "_fel_llamar"):
            self.company.action_fel_desconectar()
        self.assertFalse(self.company.fel_con_lista)

    def test_otra_compania_con_otro_nit(self):
        otra = self.env["res.company"].create({"name": "Segunda tienda"})
        self.env.user.write({"company_ids": [(4, otra.id)]})
        accion = self.env.ref("felcore_fel.action_configuracion").with_context(allowed_company_ids=[otra.id, self.company.id]).run()
        self.assertEqual(accion["res_id"], otra.id)
        w = self.env["felcore.conectar"].create({"company_id": otra.id, "token_cuenta": "cuenta"})
        w.emisor_id = self.env["felcore.conectar.emisor"].create({"wizard_id": w.id, "cliente": 9, "name": "Segunda"})
        self.respuestas["/v1/odoo/cuenta"] = {"data": {
            "cliente": {"nit": "7654321", "nombre": "Segunda"}, "regimen": 3, "establecimientos": [{"numero": 3}],
        }}
        with patch.object(felcore_conectar, "llamar", return_value={"data": {"access_token": "otro"}}) as api:
            w.action_conectar()
        self.assertEqual(api.call_args_list[0].kwargs["datos"], {"company_id": otra.id, "cliente_id": 9})
        self.assertEqual((otra.fel_nit, otra.sudo().fel_token, otra.fel_establecimiento), ("7654321", "otro", 3))
        self.assertEqual((self.company.fel_nit, self.company.sudo().fel_token), ("1234567", "secreto"))
        for company, token in ((self.company, "secreto"), (otra, "otro")):
            with patch.object(res_company, "llamar") as api:
                company._fel_llamar("GET", "/v1/odoo/cuenta")
            self.assertEqual(api.call_args.kwargs["token"], token)

    def test_registro_con_permisos_automaticos_o_manuales(self):
        for permisos, codigo in ((None, "123 456"), (None, False), ("manual", "123 456")):
            w = self.env["felcore.conectar"].create(dict({
                "company_id": self.company.id, "token_cuenta": "cuenta", "alta_nit": "765432-1",
                "alta_password_fel": "firma", "alta_password_sat": "agencia", "alta_codigo_2fa": codigo,
            }, **({"alta_permisos": permisos} if permisos else {})))
            w.plan_id = self.env["felcore.conectar.plan"].create({"wizard_id": w.id, "plan": 1, "name": "FREE"})
            respuestas = [{"data": {"id": 9}}, {"data": {"clientes": [{"id": 9, "nombre": "Nueva", "nit": "7654321"}], "total": 1}}]
            with patch.object(felcore_conectar, "llamar", side_effect=respuestas) as api:
                w.action_registrar()
            datos = api.call_args_list[0].kwargs["datos"]
            self.assertEqual((datos["modo"], datos["permisos"]), ("delegado", permisos or "automatico"))
            self.assertEqual(("password_sat" in datos, "codigo_2fa" in datos), (not permisos, bool(not permisos and codigo)))
            self.assertEqual(w.emisor_id.cliente, 9)
            self.assertFalse(w.alta_password_fel or w.alta_password_sat or w.alta_codigo_2fa)

    def test_xml_por_cuenta_y_por_token(self):
        xml = b"<dte:GTDocumento>\xc3\xb1</dte:GTDocumento>"
        for conexion, ruta, respuesta in (
            ("cuenta", "/xml", xml),
            ("token", "/descargar-xml", {"data": {"xml": xml.decode()}}),
            ("token", "/descargar-xml", {"data": {"xml": base64.b64encode(xml).decode()}}),
        ):
            self.company.sudo().fel_conexion = "cuenta"
            move = self._factura()
            self._cron()
            self.company.sudo().fel_conexion = conexion
            self.respuestas = {ruta: respuesta}
            antes = len(self.llamadas)
            self.assertIn("/xml/", move.action_fel_xml()["url"])
            move.action_fel_xml()
            self.assertEqual(len(self.llamadas), antes + 1)
            guardado = self.env["ir.attachment"].sudo().search([
                ("res_model", "=", "felcore.document"), ("res_field", "=", "xml"), ("res_id", "=", move.fel_document_id.id),
            ])
            self.assertEqual(guardado.raw if isinstance(guardado.raw, bytes) else guardado.raw.content, xml)
            self.respuestas = {}
        move = self._factura()
        with self.assertRaises(UserError):
            move.fel_document_id.action_xml()

    def test_xml_de_la_emision_por_token(self):
        xml = b"<dte:GTDocumento>\xc3\xb1</dte:GTDocumento>"
        self.company.sudo().fel_conexion = "token"
        emitida = dict(self._ok()["data"]["documento"], xml=xml.decode())
        self.respuestas = {"/emitir-factura": {"data": emitida}, "/descargar-pdf": FelcoreError("Sin PDF", 503)}
        move = self._factura()
        self._cron()
        self.assertEqual(move.fel_document_id.estado, "issued")
        self.assertTrue(move.fel_document_id.xml)
        move.action_fel_xml()
        self.assertFalse([x for x in self.llamadas if "/descargar-xml" in x[1]])

    def test_cambiaria(self):
        self.company.fel_cambiaria = True
        plazo = self.env.ref("account.account_payment_term_30days")
        sin_contacto = self._factura(invoice_payment_term_id=plazo.id)
        self.assertIn("acceptance", sin_contacto.fel_error)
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

    def test_verifica_desde_la_fecha_de_la_factura(self):
        self.company.sudo().fel_conexion = "token"
        fecha = fields.Date.today() - timedelta(days=3)
        doc = self._factura(invoice_date=fecha).fel_document_id
        self.respuestas = {"/fel/emitir-factura": [FelcoreError("tiempo", 504, True)]}
        self._cron()
        doc.estado_desde = fields.Datetime.now() - timedelta(minutes=16)
        self.respuestas = {"/fel/consultar-documentos": {"data": [], "completo": False}}
        self._cron()
        self.assertEqual(self.llamadas[-1][2]["fecha_inicio"], fecha.strftime("%d-%m-%Y"))

    def test_no_se_desconecta_con_facturas_en_cola(self):
        move = self._factura()
        self.assertEqual(move.fel_estado, "pending")
        with self.assertRaises(UserError):
            self.company.action_fel_desconectar()
        self.assertTrue(self.company.fel_conexion)

    def test_tipo_certificado_por_token(self):
        self.company.sudo().fel_conexion = "token"
        xml = b'<dte:GTDocumento><dte:DatosGenerales CodigoMoneda="GTQ" Tipo="FPEQ"/></dte:GTDocumento>'
        emitida = {k: v for k, v in self._ok()["data"]["documento"].items() if k != "tipo_dte"}
        self.respuestas = {
            "/emitir-factura": {"data": dict(emitida, xml=base64.b64encode(xml).decode())}, "/descargar-pdf": FelcoreError("Sin PDF", 503),
        }
        move = self._factura()
        self._cron()
        self.assertEqual(move.fel_document_id.tipo_dte, "FPEQ")

    def test_el_token_decide_el_modo_de_prueba(self):
        otra = self.env["res.company"].create({"name": "Tercera tienda"})
        self.respuestas = {"/fel/establecimientos": {"data": {"establecimientos": [{"numero": 1, "nombre": "Central"}]}}}
        for marcada, simulada in ((True, False), (False, True), (True, True)):
            w = self.env["felcore.conectar"].create({
                "company_id": otra.id, "metodo": "token", "acepta": True, "token": "t", "token_nit": "16693949", "token_prueba": marcada,
            })
            r = {"data": {"nombre": "X"}, "sandbox": True} if simulada else {"data": {"nombre": "X"}}
            with patch.object(felcore_conectar, "llamar", return_value=r):
                if marcada != simulada:
                    with self.assertRaises(UserError):
                        w.action_continuar()
                    self.assertFalse(otra.fel_conexion)
                else:
                    w.action_continuar()
        self.assertEqual((otra.fel_conexion, otra.fel_sandbox, otra.fel_establecimiento_id.name), ("token", True, "1 - Central"))

    def test_muestra_el_detalle_de_la_validacion(self):
        with patch.object(felcore_api.requests, "request") as api:
            api.return_value.ok, api.return_value.status_code, api.return_value.content = False, 422, b"x"
            api.return_value.json.return_value = {"error": {"message": "Datos no válidos.", "details": {"items": ["Falta el precio."]}}}
            with self.assertRaises(FelcoreError) as e:
                felcore_api.llamar("https://example.com", "POST", "/x")
        self.assertEqual(e.exception.mensaje, "Datos no válidos. Falta el precio.")

    def test_exportacion(self):
        self.company.sudo().write({"fel_conexion": "token", "fel_exportacion": True, "fel_lugar_expedicion": "Guatemala"})
        self.final.write({"country_id": self.env.ref("base.sv").id, "street": "Calle 1", "fel_identificacion": "A1234567"})
        datos = json.loads(self._factura(partner=self.final).fel_document_id.payload)
        self.assertEqual((datos["pais"], datos["id_extranjero_receptor"]), ("SV", "A1234567"))

    def test_nombre_receptor_en_cache(self):
        self.respuestas = {"/receptores/nombre": [{"data": {"nombre": "ANA"}}]}
        self.assertEqual(self.company._fel_nombre_receptor("7654334-k"), "ANA")
        self.assertEqual(self.company._fel_nombre_receptor("7654334K"), "ANA")
        self.assertEqual(len(self.llamadas), 1)
        for numero in ("ABC", "16693948"):  # el segundo tiene mal el dígito verificador
            with self.assertRaises(UserError):
                self.company._fel_nombre_receptor(numero)
        self.assertEqual(len(self.llamadas), 1)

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
