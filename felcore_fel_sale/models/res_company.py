from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    fel_factura_venta = fields.Selection(
        [("no", "Do not create"), ("confirmar", "When the order is confirmed"), ("entregar", "When the delivery is completed")],
        "Create the order invoice", default="no", required=True,
        help='Creates and confirms the invoice; the FEL document follows the "Issue documents" setting.',
    )
