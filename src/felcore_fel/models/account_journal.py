from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    fel_excluir = fields.Boolean("No emitir FEL", help="Las facturas de este diario no se envían a la SAT.")
    fel_establecimiento = fields.Integer(
        "Establecimiento SAT", help="Número de establecimiento para este diario. 0: el principal de la compañía."
    )
