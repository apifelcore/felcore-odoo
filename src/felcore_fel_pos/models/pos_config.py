from odoo import fields, models


class PosConfig(models.Model):
    _inherit = "pos.config"

    fel_facturar = fields.Boolean(
        "Issue FEL for every sale", help="Every sale gets an invoice. Without a NIT it is issued to final consumer (CF)."
    )

    def _fel_consumidor_final(self):
        """Contacto genérico para las ventas sin cliente."""
        self.ensure_one()
        Partner = self.env["res.partner"].sudo()
        partner = Partner.search([
            ("fel_identificacion", "=", "CF"), ("name", "=", "Consumidor Final"), ("company_id", "=", self.company_id.id),
        ], limit=1)
        return partner or Partner.create({
            "name": "Consumidor Final", "fel_identificacion": "CF", "company_id": self.company_id.id,
        })
