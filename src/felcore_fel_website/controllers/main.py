from odoo import _, http
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.felcore_fel.controllers.portal import JSON
from odoo.addons.felcore_fel.models.felcore_api import identificacion, normalizar
from odoo.addons.website_sale.controllers.main import WebsiteSale


class FelcoreWebsiteSale(WebsiteSale):
    def _fel_carrito(self):
        # [[<19]]
        return request.website.sale_get_order()
        # [[end]]
        # [[>=19]]
        return request.cart
        # [[end]]

    # [[<20]]
    def _get_shop_payment_errors(self, order):
        errores = super()._get_shop_payment_errors(order)
        if order.sudo()._fel_requiere_nit():
            errores.append((
                _("Falta el NIT o CUI"),
                _("La SAT no permite facturar a consumidor final desde Q2,500.00. Ingrese su NIT o CUI para continuar."),
            ))
        return errores
    # [[end]]

    # [[>=20]]
    def _get_shop_payment_values(self, order, **kwargs):
        if order.sudo()._fel_requiere_nit():
            order.sudo()._add_blocking_alert(
                _("La SAT no permite facturar a consumidor final desde Q2,500.00. Ingrese su NIT o CUI para continuar.")
            )
        return super()._get_shop_payment_values(order, **kwargs)
    # [[end]]

    @http.route("/shop/fel", type=JSON, auth="public", website=True)
    def fel_guardar(self, factura=True, receptor="", **kw):
        """Guarda en el carrito si el comprador quiere factura y a qué NIT o CUI."""
        order = self._fel_carrito()
        if not order:
            return {"error": _("Su carrito está vacío.")}
        order = order.sudo()
        if factura is not True:
            order.fel_omitir = True
            return {"ok": True, "nombre": ""}
        valor = normalizar(str(receptor)[:30])
        nombre = ""
        if valor != "CF":
            if not identificacion(valor):
                return {"error": _("Ingrese un NIT válido o un CUI de 13 dígitos.")}
            try:
                nombre = order.company_id._fel_nombre_receptor(valor)
            except UserError as e:
                return {"error": e.args[0]}
        order.write({"fel_omitir": False, "fel_receptor": valor})
        return {"ok": True, "nombre": nombre, "requiere_nit": order._fel_requiere_nit()}
