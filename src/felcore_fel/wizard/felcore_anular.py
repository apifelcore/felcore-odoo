from odoo import _, fields, models
from odoo.exceptions import UserError


class FelcoreAnular(models.TransientModel):
    _name = "felcore.anular"
    _description = "Anular documento FEL"

    move_id = fields.Many2one("account.move", required=True)
    motivo = fields.Char(required=True, size=255)

    def action_anular(self):
        self.ensure_one()
        self.move_id.fel_document_id.sudo()._anular(self.motivo)
        return {"type": "ir.actions.act_window_close"}


class FelcoreEnlazar(models.TransientModel):
    _name = "felcore.enlazar"
    _description = "Resolver documento por verificar"

    document_id = fields.Many2one("felcore.document", required=True)
    resultado = fields.Selection(
        [("existe", "La factura existe en la SAT"), ("no", "La factura no existe en la SAT")], required=True, default="existe"
    )
    autorizacion = fields.Char("Autorización")
    serie = fields.Char()
    numero = fields.Char("Número")

    def action_resolver(self):
        self.ensure_one()
        doc = self.document_id.sudo()
        if doc.estado != "uncertain" or doc.company_id.fel_conexion != "token":
            raise UserError(_("Este documento no necesita resolución manual."))
        if self.resultado == "no":
            doc._pasar(["uncertain"], "failed", error=_("Marcada como no emitida; puede reintentar."))
        else:
            if not (self.autorizacion and self.serie and self.numero):
                raise UserError(_("Ingrese autorización, serie y número."))
            autorizacion = self.autorizacion.strip().upper()
            if doc.search_count([("autorizacion", "=", autorizacion)]):
                raise UserError(_("Esa autorización ya está enlazada a otra factura."))
            doc._emitida({"numero_autorizacion": autorizacion, "serie": self.serie.strip(), "numero": self.numero.strip()})
        return {"type": "ir.actions.act_window_close"}
