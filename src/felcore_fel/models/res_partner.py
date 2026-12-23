from odoo import api, fields, models

from .felcore_api import normalizar, telefono


class ResPartner(models.Model):
    _inherit = "res.partner"

    fel_identificacion = fields.Char(
        "NIT o CUI para FEL", help="Vacío: se usa el número de identificación fiscal del contacto."
    )
    fel_nombre = fields.Char("Nombre en la SAT", readonly=True, copy=False)

    @api.onchange("fel_identificacion")
    def _onchange_fel_identificacion(self):
        self.fel_nombre = False

    def _fel_receptor(self):
        self.ensure_one()
        return normalizar(
            self.fel_identificacion or self.commercial_partner_id.fel_identificacion or self.commercial_partner_id.vat
        )

    def _fel_telefono(self):
        """Teléfono con código de país, para WhatsApp. Odoo 19 ya no tiene el campo mobile."""
        self.ensure_one()
        return telefono(self["mobile"] if "mobile" in self._fields and self["mobile"] else self.phone)

    def action_fel_validar(self):
        for partner in self:
            partner.fel_nombre = self.env.company._fel_nombre_receptor(partner._fel_receptor())
