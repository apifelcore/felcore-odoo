from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    fel_factura_venta = fields.Selection(
        [("no", "No crear"), ("confirmar", "Al confirmar el pedido"), ("entregar", "Al completar la entrega")],
        "Crear la factura del pedido", default="no", required=True,
        help="Crea y confirma la factura; el documento FEL se emite según el momento de emisión.",
    )
