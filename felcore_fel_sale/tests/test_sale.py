from odoo.tests import tagged

from odoo.addons.felcore_fel.tests.common import FelComun


@tagged("post_install", "-at_install")
class TestVentas(FelComun):
    def _pedido(self, precio=100.0, partner=None, politica="order", **valores):
        producto = self.env["product.product"].create({
            "name": "Camisa", "type": "consu", "invoice_policy": politica, "list_price": precio, "company_id": self.company.id,
            "taxes_id": [(6, 0, self.iva.ids)], "property_account_income_id": self.ingreso.id,
        })
        return self.env["sale.order"].create(dict({
            "partner_id": (partner or self.cliente).id, "company_id": self.company.id,
            "order_line": [(0, 0, {"product_id": producto.id, "product_uom_qty": 1, "price_unit": precio})],
        }, **valores))

    def test_factura_al_confirmar(self):
        self.company.fel_factura_venta = "confirmar"
        pedido = self._pedido(fel_receptor="1234567")
        pedido.action_confirm()
        self._cron()
        self.assertEqual(pedido.invoice_ids.fel_estado, "issued")
        self.assertEqual(self._emisiones()[0][2]["nit_receptor"], "1234567")

    def test_factura_al_entregar(self):
        self.company.fel_factura_venta = "entregar"
        pedido = self._pedido(politica="delivery")
        pedido.action_confirm()
        self.assertFalse(pedido.invoice_ids)
        entrega = pedido.picking_ids
        for m in entrega.move_ids:
            m["quantity" if "quantity" in m._fields else "quantity_done"] = 1
            if "picked" in m._fields:
                m.picked = True
        entrega._action_done()
        self.assertEqual(pedido.invoice_ids.fel_estado, "pending")

    def test_sin_factura(self):
        self.company.fel_factura_venta = "confirmar"
        pedido = self._pedido(fel_omitir=True)
        pedido.action_confirm()
        self.assertFalse(pedido.invoice_ids)

    def test_requiere_nit(self):
        self.assertTrue(self._pedido(2500.0, self.final)._fel_requiere_nit())
        self.assertFalse(self._pedido(2499.99, self.final)._fel_requiere_nit())
        self.assertFalse(self._pedido(2500.0)._fel_requiere_nit())
