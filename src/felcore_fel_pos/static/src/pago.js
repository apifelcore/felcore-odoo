// [[==16]]
odoo.define("felcore_fel_pos.pago", function (require) {
"use strict";
const { _t } = require("@web/core/l10n/translation");
const { patch } = require("@web/core/utils/patch");
const PaymentScreen = require("point_of_sale.PaymentScreen");
const { status } = owl;
// [[end]]
// [[>=17]]
/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { status } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
// [[end]]
// [[==17]]
import { ErrorPopup } from "@point_of_sale/app/errors/popups/error_popup";
import { TextInputPopup } from "@point_of_sale/app/utils/input_popups/text_input_popup";
// [[end]]
// [[>=18]]
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
// [[end]]
// [[==18]]
import { TextInputPopup } from "@point_of_sale/app/utils/input_popups/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/store/make_awaitable_dialog";
// [[end]]
// [[>=19]]
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
// [[end]]

const limiteCF = () => _t("SAT does not allow final consumer (CF) from Q2,500.00. Enter the buyer's NIT or CUI.");

// [[==16]]
patch(PaymentScreen.prototype, "felcore_fel_pos.pago", {
// [[end]]
// [[>=17]]
patch(PaymentScreen.prototype, {
// [[end]]
    async ingresarNitFel() {
        const pedido = this.currentOrder;
        const pos = this.pos || this.env.pos;
        const title = "NIT / CUI";
        // [[<18]]
        const opciones = { title, confirmText: _t("OK"), cancelText: _t("Cancel") };
        // [[end]]
        // [[==16]]
        const respuesta = await this.showPopup("TextInputPopup", opciones);
        // [[end]]
        // [[==17]]
        const respuesta = await this.popup.add(TextInputPopup, opciones);
        // [[end]]
        // [[<18]]
        if (!respuesta.confirmed) return;
        const valor = respuesta.payload;
        // [[end]]
        // [[>=18]]
        const valor = await makeAwaitable(this.dialog, TextInputPopup, { title });
        if (valor === undefined) return;
        // [[end]]

        // Una respuesta tardía no debe reemplazar una selección posterior.
        const consulta = {};
        this.consultaFel = consulta;
        let datos, contacto;
        try {
            // [[==16]]
            datos = await this.env.services.rpc({
                model: "res.partner", method: "fel_pos_receptor", args: [valor],
            }, { shadow: true });
            // [[end]]
            // [[>=17]]
            datos = await this.env.services.orm.silent.call("res.partner", "fel_pos_receptor", [valor]);
            // [[end]]
            if (datos.id) {
                // [[<18]]
                await pos._loadMissingPartners([{ partner_id: datos.id }]);
                contacto = pos.db.get_partner_by_id(datos.id);
                // [[end]]
                // [[>=18]]
                contacto = pos.models["res.partner"].get(datos.id);
                if (!contacto) {
                    [contacto] = await pos.data.read("res.partner", [datos.id]);
                }
                // [[end]]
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
        // [[==16]]
        this.showNotification(datos.nombre);
        // [[end]]
        // [[>=17]]
        this.notification.add(datos.nombre);
        // [[end]]
    },

    asignarReceptorFel(contacto) {
        this.consultaFel = null;
        const pedido = this.currentOrder;
        // [[<19]]
        pedido.set_partner(contacto);
        pedido.set_to_invoice(Boolean(contacto));
        // [[end]]
        // [[==16]]
        pedido.updatePricelist(contacto);
        // [[end]]
        // [[>=19]]
        pedido.setPartner(contacto);
        pedido.setToInvoice(Boolean(contacto));
        // [[end]]
    },

    errorFel(body) {
        const title = _t("FEL invoice");
        // [[==16]]
        this.showPopup("ErrorPopup", { title, body });
        // [[end]]
        // [[==17]]
        this.popup.add(ErrorPopup, { title, body });
        // [[end]]
        // [[>=18]]
        this.dialog.add(AlertDialog, { title, body });
        // [[end]]
    },

    // [[<19]]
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
    // [[end]]
    // [[==16]]
        return this._super(isForceValidate);
    },

    shouldDownloadInvoice() {
        return !this.env.pos.config.fel_facturar && this._super(...arguments);
    },
});
});
    // [[end]]
    // [[==17]]
        return super._isOrderValid(isForceValidate);
    },
    // [[end]]
    // [[==18]]
        return super._isOrderValid(isForceValidate);
    },
    // [[end]]
// [[>=19]]
});

patch(OrderPaymentValidation.prototype, {
    async isOrderValid(isForceValidate) {
        if (this.pos.config.fel_facturar && !this.order.getPartner()) {
            if (this.order.currency.round(this.order.priceIncl) >= 2500) {
                this.pos.dialog.add(AlertDialog, { title: _t("FEL invoice"), body: limiteCF() });
                return false;
            }
            this.order.setToInvoice(false);
        }
        return super.isOrderValid(isForceValidate);
    },
// [[end]]
// [[>=17]]
    shouldDownloadInvoice() {
        return !this.pos.config.fel_facturar && super.shouldDownloadInvoice(...arguments);
    },
});
// [[end]]
