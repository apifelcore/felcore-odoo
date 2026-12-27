from odoo import api, fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    fel_excluir = fields.Boolean("Do not issue FEL", help="Invoices in this journal are not sent to SAT.")
    fel_establecimiento = fields.Integer(
        "SAT establishment", help="Establishment number for this journal. 0: the company's main one."
    )
    fel_con_lista = fields.Boolean(compute="_compute_fel_establecimiento_id", compute_sudo=True)
    fel_establecimiento_id = fields.Many2one(
        "felcore.establecimiento", "SAT establishment to issue from", domain="[('company_id', '=', company_id)]",
        compute="_compute_fel_establecimiento_id", inverse="_inverse_fel_establecimiento_id", compute_sudo=True,
        help="Invoices in this journal are issued from this establishment. Empty: the company's main one.",
    )

    @api.depends("fel_establecimiento", "company_id.fel_establecimiento_ids.numero")
    def _compute_fel_establecimiento_id(self):
        for journal in self:
            lista = journal.company_id.fel_establecimiento_ids
            journal.fel_con_lista = bool(lista)
            journal.fel_establecimiento_id = lista.filtered(lambda e: e.numero == journal.fel_establecimiento)[:1]

    def _inverse_fel_establecimiento_id(self):
        # Sin lista, el formulario envía el campo vacío y no debe borrar el número escrito a mano.
        # No se lee fel_con_lista: recalcularlo pisaría el valor elegido.
        for journal in self.filtered(lambda j: j.sudo().company_id.fel_establecimiento_ids):
            journal.fel_establecimiento = journal.fel_establecimiento_id.numero
