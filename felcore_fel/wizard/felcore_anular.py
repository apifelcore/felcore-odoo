from odoo import _, fields, models
from odoo.exceptions import UserError


class FelcoreAnular(models.TransientModel):
    _name = "felcore.anular"
    _description = "Cancel FEL document"

    move_id = fields.Many2one("account.move", required=True)
    motivo = fields.Char("Reason", required=True, size=255)

    def action_anular(self):
        self.ensure_one()
        self.move_id.fel_document_id.sudo()._anular(self.motivo)
        return {"type": "ir.actions.act_window_close"}


class FelcoreEnlazar(models.TransientModel):
    _name = "felcore.enlazar"
    _description = "Resolve unverified document"

    document_id = fields.Many2one("felcore.document", required=True)
    resultado = fields.Selection(
        [("existe", "The invoice exists at SAT"), ("no", "The invoice does not exist at SAT")], "Result", required=True, default="existe"
    )
    autorizacion = fields.Char("Authorization")
    serie = fields.Char("Series")
    numero = fields.Char("Number")

    def action_resolver(self):
        self.ensure_one()
        doc = self.document_id.sudo()
        if doc.estado != "uncertain" or doc.company_id.fel_conexion != "token":
            raise UserError(_("This document does not need to be resolved manually."))
        if self.resultado == "no":
            doc._pasar(["uncertain"], "failed", error=_("Marked as not issued; you can try again."))
        else:
            if not (self.autorizacion and self.serie and self.numero):
                raise UserError(_("Enter the authorization, series and number."))
            autorizacion = self.autorizacion.strip().upper()
            if doc.search_count([("autorizacion", "=", autorizacion)]):
                raise UserError(_("That authorization is already linked to another invoice."))
            doc._emitida({"numero_autorizacion": autorizacion, "serie": self.serie.strip(), "numero": self.numero.strip()})
        return {"type": "ir.actions.act_window_close"}
