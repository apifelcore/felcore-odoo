odoo.define("felcore_fel_pos.pago", function (require) {
"use strict";
const { _t } = require("@web/core/l10n/translation");
const { patch } = require("@web/core/utils/patch");
const PaymentScreen = require("point_of_sale.PaymentScreen");
const { status } = owl;

const limiteCF = () => _t("SAT does not allow final consumer (CF) from Q2,500.00. Enter the buyer's NIT or CUI.");

patch(PaymentScreen.prototype, "felcore_fel_pos.pago", {
    async ingresarNitFel() {
        const pedido = this.currentOrder;
        const pos = this.pos || this.env.pos;
        const title = "NIT / CUI";
        const opciones = { title, confirmText: _t("OK"), cancelText: _t("Cancel") };
        const respuesta = await this.showPopup("TextInputPopup", opciones);
        if (!respuesta.confirmed) return;
        const valor = respuesta.payload;

        // Una respuesta tardía no debe reemplazar una selección posterior.
        const consulta = {};
        this.consultaFel = consulta;
        let datos, contacto;
        try {
            datos = await this.env.services.rpc({
                model: "res.partner", method: "fel_pos_receptor", args: [valor],
            }, { shadow: true });
            if (datos.id) {
                await pos._loadMissingPartners([{ partner_id: datos.id }]);
                contacto = pos.db.get_partner_by_id(datos.id);
            }
        } catch {
            datos = { error: _t("The recipient could not be checked. Check your connection and try again.") };
        }
        if (status(this) !== "mounted" || this.consultaFel !== consulta ||
            pedido !== this.currentOrder || pedido.finalized) {
            return;
        }
        if (datos.error || !contacto) {
            this.errorFel(datos.error || _t("The contact could not be loaded. Try again."));
            return;
        }
        this.asignarReceptorFel(contacto);
        this.showNotification(datos.nombre);
    },

    asignarReceptorFel(contacto) {
        this.consultaFel = null;
        const pedido = this.currentOrder;
        pedido.set_partner(contacto);
        pedido.set_to_invoice(Boolean(contacto));
        pedido.updatePricelist(contacto);
    },

    errorFel(body) {
        const title = _t("FEL invoice");
        this.showPopup("ErrorPopup", { title, body });
    },

    async _isOrderValid(isForceValidate) {
        const pedido = this.currentOrder;
        const pos = this.pos || this.env.pos;
        if (pos.config.fel_facturar && !pedido.get_partner()) {
            if (pedido.get_total_with_tax() >= 2500) {
                this.errorFel(limiteCF());
                return false;
            }
            // El servidor asigna el contacto CF y marca la factura.
            pedido.set_to_invoice(false);
        }
        return this._super(isForceValidate);
    },

    shouldDownloadInvoice() {
        return !this.env.pos.config.fel_facturar && this._super(...arguments);
    },
});
});
