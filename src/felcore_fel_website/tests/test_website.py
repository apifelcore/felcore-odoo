import json

from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestTienda(HttpCase):
    def test_guardar_sin_carrito(self):
        r = self.url_open(
            "/shop/fel", data=json.dumps({"params": {"factura": True, "receptor": "CF"}}),
            headers={"Content-Type": "application/json"},
        )
        self.assertIn("carrito", r.json()["result"]["error"])
