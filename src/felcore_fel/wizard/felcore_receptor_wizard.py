from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.felcore_api import identificacion, normalizar


class FelcoreReceptorWizard(models.TransientModel):
    _name = "felcore.receptor.wizard"
    _description = "Facturar con NIT o CUI"

    move_id = fields.Many2one("account.move", required=True)
    receptor = fields.Char("NIT o CUI", required=True)
    nombre = fields.Char("Nombre en la SAT", readonly=True)
    emitida = fields.Boolean(compute="_compute_emitida")

    @api.depends("move_id")
    def _compute_emitida(self):
        for w in self:
            w.emitida = w.move_id.fel_estado == "issued"

    def action_validar(self):
        self.ensure_one()
        self.nombre = self.move_id.company_id._fel_nombre_receptor(self.receptor)
        return {
            "type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form",
            "target": "new", "name": _("Facturar con NIT"),
        }

    def action_facturar(self):
        self.ensure_one()
        move, receptor = self.move_id, normalizar(self.receptor)
        doc = move.fel_document_id.sudo()
        if move.move_type != "out_invoice" or move.state != "posted":
            raise UserError(_("Solo se cambia el receptor de facturas confirmadas."))
        if doc.estado == "issued":
            if doc.receptor != "CF":
                raise UserError(_("Esta factura ya se emitió con NIT. Anúlela primero si necesita emitirla a otro."))
            ident = identificacion(receptor)
            if not ident:
                raise UserError(_("Ingrese un NIT válido o un CUI de 13 dígitos."))
            if not move.company_id._fel_lista():
                raise UserError(_("La facturación FEL está inactiva."))
            datos = doc._datos()
            for campo in ("nit_receptor", "id_extranjero_receptor", "nombre_receptor", "exportacion", "pais", "fecha_emision"):
                datos.pop(campo, None)
            # La nueva factura solo se emite cuando la SAT confirma la anulación de la anterior.
            doc._anular(_("Refacturación: el comprador solicitó factura con NIT"), dict(datos, **ident))
            move.sudo().fel_receptor = receptor
            return {"type": "ir.actions.act_window_close"}
        move.sudo().fel_receptor = receptor
        move.action_fel_emitir()
        return {"type": "ir.actions.act_window_close"}
