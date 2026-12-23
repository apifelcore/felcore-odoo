from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase

from ..models import res_company

UUID = "AAAAAAAA-BBBB-4CCC-8DDD-%012d"


class FelComun(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        gtq = cls.env.ref("base.GTQ")
        gtq.active = True
        cls.company = cls.env["res.company"].create({
            "name": "Tienda FEL", "currency_id": gtq.id, "country_id": cls.env.ref("base.gt").id,
        })
        cls.env.user.write({"company_ids": [(4, cls.company.id)], "company_id": cls.company.id})
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=[cls.company.id]))
        cls.company = cls.company.with_env(cls.env)
        Cuenta = cls.env["account.account"]
        campo = "company_ids" if "company_ids" in Cuenta._fields else "company_id"
        comp = [(6, 0, cls.company.ids)] if campo == "company_ids" else cls.company.id
        cls.ingreso = Cuenta.create({"name": "Ventas", "code": "400100", "account_type": "income", campo: comp})
        cobrar = Cuenta.create({"name": "Clientes", "code": "110100", "account_type": "asset_receivable", "reconcile": True, campo: comp})
        cls.diario = cls.env["account.journal"].create({
            "name": "Ventas", "code": "VFEL", "type": "sale", "company_id": cls.company.id, "default_account_id": cls.ingreso.id,
        })
        Grupo = cls.env["account.tax.group"]
        datos = {"name": "IVA", "company_id": cls.company.id, "country_id": cls.env.ref("base.gt").id}
        grupo = Grupo.create({k: v for k, v in datos.items() if k in Grupo._fields})
        impuesto = {
            "name": "IVA 12%", "amount": 12, "amount_type": "percent", "type_tax_use": "sale", "company_id": cls.company.id,
            "tax_group_id": grupo.id, "country_id": cls.env.ref("base.gt").id,
        }
        impuesto["price_include_override" if "price_include_override" in cls.env["account.tax"]._fields else "price_include"] = (
            "tax_included" if "price_include_override" in cls.env["account.tax"]._fields else True
        )
        cls.iva = cls.env["account.tax"].create(impuesto)
        cls.cliente = cls.env["res.partner"].create({
            "name": "Ana", "property_account_receivable_id": cobrar.id, "fel_identificacion": "7654321-K",
        })
        cls.final = cls.env["res.partner"].create({"name": "Mostrador", "property_account_receivable_id": cobrar.id})
        cls.company.sudo().write({
            "fel_conexion": "cuenta", "fel_token": "secreto", "fel_nit": "1234567", "fel_activo": True, "fel_correo": False,
        })

    def setUp(self):
        super().setUp()
        self.llamadas = []
        self.respuestas = {}
        self.contador = 0
        p = patch.object(res_company, "llamar", self._falso)
        p.start()
        self.addCleanup(p.stop)

    def _falso(self, base, metodo, ruta, token=None, datos=None, clave=None, binario=False, espera=0, context=None):
        self.llamadas.append((metodo, ruta, datos, clave))
        for parte, r in self.respuestas.items():
            if parte in ruta:
                r = r.pop(0) if isinstance(r, list) and r else r
                if isinstance(r, Exception):
                    raise r
                if r:
                    return r
        if binario:
            return b"%PDF-1.7"
        if ruta.endswith("/emitir"):
            return self._ok(datos["tipo_dte"])
        if ruta.endswith("/anular"):
            return {"data": {"estado": "succeeded", "documento": {}}}
        raise AssertionError("llamada inesperada: " + ruta)

    def _ok(self, tipo="FACT"):
        self.contador += 1
        return {"data": {"estado": "succeeded", "documento": {
            "numero_autorizacion": UUID % self.contador, "serie": "AAAAAAAA", "numero": str(self.contador),
            "fecha_emision": "2026-12-23T10:00:00.000Z", "nombre_receptor": "ANA", "tipo_dte": tipo,
        }}}

    def _factura(self, precio=100.0, partner=None, lineas=None, publicar=True, **valores):
        lineas = lineas or [{"name": "Camisa", "quantity": 2, "price_unit": precio}]
        move = self.env["account.move"].create(dict({
            "move_type": "out_invoice", "partner_id": (partner or self.cliente).id, "journal_id": self.diario.id,
            "invoice_date": fields.Date.today(),
            "invoice_line_ids": [(0, 0, dict({"account_id": self.ingreso.id, "tax_ids": [(6, 0, self.iva.ids)]}, **l)) for l in lineas],
        }, **valores))
        if publicar:
            move.action_post()
        return move

    def _devolver(self, move, cantidad=None):
        nc = move._reverse_moves([{"invoice_date": fields.Date.today(), "ref": "Devolución"}])
        if cantidad:
            nc.invoice_line_ids.write({"quantity": cantidad})
        nc.action_post()
        return nc

    def _cron(self):
        self.env["felcore.document"]._cron_procesar()

    def _emisiones(self):
        return [x for x in self.llamadas if x[1].endswith("/emitir")]
