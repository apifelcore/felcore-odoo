from odoo import api, models


class PosOrder(models.Model):
    _inherit = "pos.order"

    # [[<18]]
    @api.model
    def _process_order(self, order, draft, existing_order):
        if not draft:
            self._fel_preparar(order["data"])
        return super()._process_order(order, draft, existing_order)
    # [[end]]

    # [[>=18]]
    @api.model
    def _process_order(self, order, existing_order):
        if order.get("state") != "draft":
            self._fel_preparar(order)
        return super()._process_order(order, existing_order)
    # [[end]]

    @api.model
    def _fel_preparar(self, datos):
        """Marca la venta para facturar. Las devoluciones de ventas facturadas generan su nota de crédito."""
        # [[<18]]
        session = self.env["pos.session"].browse(datos["pos_session_id"])
        # [[end]]
        # [[>=18]]
        session = self.env["pos.session"].browse(datos["session_id"])
        # [[end]]
        config = session.config_id
        if not config.fel_facturar or not config.company_id._fel_lista():
            return
        datos["to_invoice"] = True
        if not datos.get("partner_id"):
            datos["partner_id"] = config._fel_consumidor_final().id

    def fel_pos_estado(self):
        """Estado FEL para la pantalla de recibo."""
        self.ensure_one()
        self.check_access("read") if hasattr(self, "check_access") else self.check_access_rights("read")
        doc = self.sudo().account_move.fel_document_id
        return {
            "estado": doc.estado or False, "error": doc.error or "", "autorizacion": doc.autorizacion or "",
            "serie": doc.serie or "", "numero": doc.numero or "", "receptor": doc.receptor or "",
            "nombre": doc.nombre_receptor or "", "prueba": doc.sandbox, "qr": doc._qr() if doc.autorizacion else "",
            "factura_id": self.sudo().account_move.id,
        }

    # [[>=20]]
    def order_receipt_generate_data(self, basic_receipt=False):
        datos = super().order_receipt_generate_data(basic_receipt)
        datos["extra_data"]["fel"] = self.config_id.fel_facturar and self.sudo().fel_pos_estado()
        return datos
    # [[end]]

    @api.model
    def fel_pos_estado_por_referencia(self, referencia):
        pedido = self.search([("pos_reference", "=", referencia)], limit=1)
        return pedido.fel_pos_estado() if pedido else {"estado": False}
