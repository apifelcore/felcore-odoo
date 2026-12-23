/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { status } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { ErrorPopup } from "@point_of_sale/app/errors/popups/error_popup";
import { TextInputPopup } from "@point_of_sale/app/utils/input_popups/text_input_popup";

const limiteCF = () => _t("SAT does not allow final consumer (CF) from Q2,500.00. Enter the buyer's NIT or CUI.");

patch(PaymentScreen.prototype, {
    async ingresarNitFel() {
        const pedido = this.currentOrder;
        const pos = this.pos || this.env.pos;
        const title = "NIT / CUI";
        const opciones = { title, confirmText: _t("OK"), cancelText: _t("Cancel") };
        const respuesta = await this.popup.add(TextInputPopup, opciones);
        if (!respuesta.confirmed) return;
        const valor = respuesta.payload;

        // Una respuesta tardía no debe reemplazar una selección posterior.
        const consulta = {};
        this.consultaFel = consulta;
        let datos, contacto;
        try {
            datos = await this.env.services.orm.silent.call("res.partner", "fel_pos_receptor", [valor]);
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
        this.notification.add(datos.nombre);
    },

    asignarReceptorFel(contacto) {
        this.consultaFel = null;
        const pedido = this.currentOrder;
        pedido.set_partner(contacto);
        pedido.set_to_invoice(Boolean(contacto));
    },

    errorFel(body) {
        const title = _t("FEL invoice");
        this.popup.add(ErrorPopup, { title, body });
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
        return super._isOrderValid(isForceValidate);
    },
    shouldDownloadInvoice() {
        return !this.pos.config.fel_facturar && super.shouldDownloadInvoice(...arguments);
    },
});
