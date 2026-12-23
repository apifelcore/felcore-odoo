from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    fel_excluir = fields.Boolean("Do not issue FEL", help="Invoices in this journal are not sent to SAT.")
    fel_establecimiento = fields.Integer(
        "SAT establishment", help="Establishment number for this journal. 0: the company's main one."
    )
