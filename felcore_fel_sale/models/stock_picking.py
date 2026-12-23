from odoo import models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _action_done(self):
        res = super()._action_done()
        ordenes = self.filtered(lambda p: p.state == "done" and p.picking_type_code == "outgoing").sale_id
        ordenes.filtered(
            lambda o: o.company_id.fel_factura_venta == "entregar"
            and all(p.state in ("done", "cancel") for p in o.picking_ids if p.picking_type_code == "outgoing")
        )._fel_facturar()
        return res
