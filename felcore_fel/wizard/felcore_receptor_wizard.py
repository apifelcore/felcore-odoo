from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.felcore_api import identificacion, normalizar


class FelcoreReceptorWizard(models.TransientModel):
    _name = "felcore.receptor.wizard"
    _description = "Invoice with NIT or CUI"

    move_id = fields.Many2one("account.move", required=True)
    receptor = fields.Char("NIT or CUI", required=True)
    nombre = fields.Char("Name at SAT", readonly=True)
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
            "target": "new", "name": _("Invoice with NIT"),
        }

    def action_facturar(self):
        self.ensure_one()
        move, receptor = self.move_id, normalizar(self.receptor)
        doc = move.fel_document_id.sudo()
        if move.move_type != "out_invoice" or move.state != "posted":
            raise UserError(_("The recipient can only be changed on confirmed invoices."))
        if doc.estado == "issued":
            if doc.receptor != "CF":
                raise UserError(_("This invoice was already issued with a NIT. Cancel it first if you need to issue it to someone else."))
            ident = identificacion(receptor)
            if not ident:
                raise UserError(_("Enter a valid NIT or a 13-digit CUI."))
            if not move.company_id._fel_lista():
                raise UserError(_("FEL invoicing is not active."))
            datos = doc._datos()
            for campo in ("nit_receptor", "id_extranjero_receptor", "nombre_receptor", "exportacion", "pais", "fecha_emision"):
                datos.pop(campo, None)
            # La nueva factura solo se emite cuando la SAT confirma la anulación de la anterior.
            doc._anular("Refacturación: el comprador solicitó factura con NIT", dict(datos, **ident))
            move.sudo().fel_receptor = receptor
            return {"type": "ir.actions.act_window_close"}
        move.sudo().fel_receptor = receptor
        move.action_fel_emitir()
        return {"type": "ir.actions.act_window_close"}
