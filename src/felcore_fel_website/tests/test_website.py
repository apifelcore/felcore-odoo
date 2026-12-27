from odoo.tests import tagged

from odoo.addons.felcore_fel.tests.common import FelComun
from odoo.addons.felcore_fel_website.controllers.main import FelcoreWebsiteSale
# [[<19]]
from odoo.addons.website.tools import MockRequest
# [[end]]
# [[>=19]]
from odoo.addons.http_routing.tests.common import MockRequest
# [[end]]


@tagged("post_install", "-at_install")
class TestTienda(FelComun):
    def setUp(self):
        super().setUp()
        self.sitio = self.env["website"].create({"name": "Tienda FEL", "company_id": self.company.id})

    def _pedido(self, precio):
        producto = self.env["product.product"].create({
            "name": "Camisa", "type": "consu", "list_price": precio, "taxes_id": [(6, 0, self.iva.ids)],
        })
        return self.env["sale.order"].create({
            "partner_id": self.final.id, "company_id": self.company.id, "website_id": self.sitio.id,
            "order_line": [(0, 0, {"product_id": producto.id, "price_unit": precio})],
        })

    def _guardar(self, order, **datos):
        control = FelcoreWebsiteSale()
        control._fel_carrito = lambda: order
        with MockRequest(self.env, website=self.sitio):
            return FelcoreWebsiteSale.fel_guardar.__wrapped__(control, **datos) if hasattr(
                FelcoreWebsiteSale.fel_guardar, "__wrapped__") else control.fel_guardar(**datos)

    def test_nit_en_el_carrito(self):
        order = self._pedido(2500.0)
        self.assertTrue(self._guardar(order, factura=True, receptor="CF")["requiere_nit"])
        self.assertIn("error", self._guardar(order, factura=True, receptor="ABC"))
        self.respuestas = {"/receptores/nombre": {"data": {"nombre": "ANA"}}}
        r = self._guardar(order, factura=True, receptor="1669394-9")
        self.assertEqual((r["nombre"], r["requiere_nit"], order.fel_receptor), ("ANA", False, "16693949"))
        self._guardar(order, factura=False)
        self.assertTrue(order.fel_omitir)
        self.assertIn("empty", self._guardar(self.env["sale.order"], factura=True)["error"])

    # [[>=20]]
    def test_alerta_bloquea_el_pago(self):
        order = self._pedido(2500.0)
        order.fel_receptor = "CF"
        with MockRequest(self.env, website=self.sitio):
            self.assertTrue(FelcoreWebsiteSale()._get_shop_payment_values(order)["cart_has_blocking_alerts"])
            order._clear_alerts()
            order.fel_receptor = "7654321"
            self.assertFalse(FelcoreWebsiteSale()._get_shop_payment_values(order)["cart_has_blocking_alerts"])
    # [[end]]
