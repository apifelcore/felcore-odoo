/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { status } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

const limiteCF = () => _t("SAT does not allow final consumer (CF) from Q2,500.00. Enter the buyer's NIT or CUI.");

patch(PaymentScreen.prototype, {
    async ingresarNitFel() {
        const pedido = this.currentOrder;
        const pos = this.pos || this.env.pos;
        const title = "NIT / CUI";
        const valor = await makeAwaitable(this.dialog, TextInputPopup, { title });
        if (valor === undefined) return;

        // Una respuesta tardía no debe reemplazar una selección posterior.
        const consulta = {};
        this.consultaFel = consulta;
        let datos, contacto;
        try {
            datos = await this.env.services.orm.silent.call("res.partner", "fel_pos_receptor", [valor]);
            if (datos.id) {
                contacto = pos.models["res.partner"].get(datos.id);
                if (!contacto) {
                    [contacto] = await pos.data.read("res.partner", [datos.id]);
                }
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
        pedido.setPartner(contacto);
        pedido.setToInvoice(Boolean(contacto));
    },

    errorFel(body) {
        const title = _t("FEL invoice");
        this.dialog.add(AlertDialog, { title, body });
    },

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
    shouldDownloadInvoice() {
        return !this.pos.config.fel_facturar && super.shouldDownloadInvoice(...arguments);
    },
});
