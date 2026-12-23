from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.felcore_fel.models.felcore_api import LIMITE_CF, normalizar


class SaleOrder(models.Model):
    _inherit = "sale.order"

    fel_receptor = fields.Char(
        "NIT or CUI for FEL", compute="_compute_fel_receptor", store=True, readonly=False, copy=False,
        help="CF for final consumer (only below Q2,500.00).",
    )
    fel_omitir = fields.Boolean("No FEL invoice", copy=False)

    @api.depends("partner_invoice_id")
    def _compute_fel_receptor(self):
        for order in self:
            order.fel_receptor = order.partner_invoice_id._fel_receptor() if order.partner_invoice_id else "CF"

    def _fel_requiere_nit(self):
        """La SAT no admite consumidor final desde Q2,500.00."""
        self.ensure_one()
        return bool(
            self.company_id._fel_lista() and not self.fel_omitir and self.currency_id.name == "GTQ"
            and self.amount_total >= LIMITE_CF and normalizar(self.fel_receptor) == "CF"
        )

    def _prepare_invoice(self):
        return dict(super()._prepare_invoice(), fel_receptor=normalizar(self.fel_receptor), fel_omitir=self.fel_omitir)

    def _fel_facturar(self):
        """Crea y confirma la factura pendiente. Un error no revierte la venta ni la entrega."""
        for order in self:
            if order.fel_omitir or not order.company_id._fel_lista() or order.invoice_status != "to invoice":
                continue
            try:
                with self.env.cr.savepoint():
                    order.sudo()._create_invoices().action_post()
            except UserError as e:
                order.message_post(body=_("The invoice could not be created automatically: %s") % e.args[0])

    def action_confirm(self):
        res = super().action_confirm()
        self.filtered(lambda o: o.state == "sale" and o.company_id.fel_factura_venta == "confirmar")._fel_facturar()
        return res
