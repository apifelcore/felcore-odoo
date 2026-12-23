from odoo.tests import tagged

from odoo.addons.felcore_fel.tests.common import FelComun


@tagged("post_install", "-at_install")
class TestCaja(FelComun):
    def test_receptor_crea_un_solo_contacto(self):
        self.env.user.write({
            "group_ids" if "group_ids" in self.env.user._fields else "groups_id": [(4, self.env.ref("point_of_sale.group_pos_user").id)]
        })
        self.respuestas = {"/receptores/nombre": {"data": {"nombre": "PEDRO"}}}
        a = self.env["res.partner"].fel_pos_receptor("99-8877")
        b = self.env["res.partner"].fel_pos_receptor("998877")
        self.assertEqual((a["id"], a["nombre"]), (b["id"], "PEDRO"))
        self.assertIn("error", self.env["res.partner"].fel_pos_receptor("CF"))

    def test_venta_sin_cliente_va_a_cf(self):
        config = self.env["pos.config"].create({
            "name": "Caja", "company_id": self.company.id, "journal_id": self.diario.id,
            # [[<20]]
            "invoice_journal_id": self.diario.id,
            # [[end]]
            "fel_facturar": True, "payment_method_ids": [(5,)],
        })
        session = self.env["pos.session"].create({"config_id": config.id, "user_id": self.env.uid})
        clave = "session_id" if "is_edited" in self.env["pos.order"]._fields else "pos_session_id"
        datos = {"session_id": session.id, "pos_session_id": session.id}
        self.env["pos.order"]._fel_preparar(datos)
        self.assertTrue(clave and datos["to_invoice"])
        partner = self.env["res.partner"].browse(datos["partner_id"])
        self.assertEqual(partner._fel_receptor(), "CF")
