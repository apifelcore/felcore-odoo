from odoo import api, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.felcore_fel.models.felcore_api import identificacion, normalizar


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.model
    def fel_pos_receptor(self, valor):
        """Valida un NIT o CUI en la caja y devuelve su contacto; lo crea si no existe."""
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(self.env._("Sin permiso.") if hasattr(self.env, "_") else "Sin permiso.")
        receptor = normalizar(valor)
        company = self.env.company
        if not identificacion(receptor):
            return {"error": "Ingrese un NIT válido o un CUI de 13 dígitos."}
        try:
            nombre = company._fel_nombre_receptor(receptor)
        except UserError as e:
            return {"error": e.args[0]}
        dominio = [("company_id", "in", (False, company.id)), ("parent_id", "=", False)]
        partner = self.sudo().search(dominio + [("fel_identificacion", "=", receptor)], limit=1)
        if not partner:
            partner = self.sudo().search(dominio + [("vat", "=", receptor)], limit=1)
        if not partner:
            partner = self.sudo().create({
                "name": nombre, "fel_identificacion": receptor, "company_id": company.id,
                "country_id": self.env.ref("base.gt").id,
            })
        partner.fel_nombre = nombre
        return {"id": partner.id, "nombre": nombre, "receptor": receptor}
