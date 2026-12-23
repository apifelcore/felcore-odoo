// [[==16]]
odoo.define("felcore_fel_pos.recibo", function (require) {
"use strict";
const { _t } = require("@web/core/l10n/translation");
const Registries = require("point_of_sale.Registries");
const ReceiptScreen = require("point_of_sale.ReceiptScreen");
const { onMounted, onWillUnmount, useState } = owl;
// [[end]]
// [[>=17]]
/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
// [[end]]
// [[==17]]
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { Order } from "@point_of_sale/app/store/models";

patch(Order.prototype, {
    export_for_printing() {
        const datos = super.export_for_printing(...arguments);
        if (this.pos.config.fel_facturar) datos.fel = this.uiState.fel;
        return datos;
    },
});
// [[end]]
// [[==18]]
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

patch(PosOrder.prototype, {
    export_for_printing() {
        const datos = super.export_for_printing(...arguments);
        if (this.config.fel_facturar) datos.fel = this.uiState.fel;
        return datos;
    },
});
// [[end]]
// [[==19]]
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
// [[end]]
// [[>=20]]
import { proxy, untrack, useEffect } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { FeedbackScreen } from "@point_of_sale/app/screens/feedback_screen/feedback_screen";
import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";

patch(GeneratePrinterData.prototype, {
    generateReceiptData() {
        const data = super.generateReceiptData(...arguments);
        data.extra_data.fel = this.config.fel_facturar && this.order.uiState.fel;
        return data;
    },
});
// [[end]]

const estados = () => ({
    manual: _t("To issue"),
    pending: _t("In progress"),
    processing: _t("In progress"),
    issued: _t("Issued"),
    failed: _t("Error"),
    uncertain: _t("Unverified"),
});

// [[==16]]
Registries.Component.extend(ReceiptScreen, (Base) => class extends Base {
    setup() {
        super.setup(...arguments);
        if (!this.env.pos.config.fel_facturar) return;
// [[end]]
// [[==17]]
patch(ReceiptScreen.prototype, {
// [[end]]
// [[==18]]
patch(ReceiptScreen.prototype, {
// [[end]]
// [[==19]]
patch(ReceiptScreen.prototype, {
// [[end]]
// [[>=20]]
patch(FeedbackScreen.prototype, {
// [[end]]
// [[>=17]]
    setup() {
        super.setup(...arguments);
        if (!this.pos.config.fel_facturar) return;
// [[end]]

        // [[<20]]
        const pedido = this.currentOrder;
        // [[end]]
        // [[<18]]
        const referencia = pedido.name;
        // [[end]]
        // [[==18]]
        const referencia = pedido.pos_reference;
        // [[end]]
        // [[==19]]
        const referencia = pedido.pos_reference;
        // [[end]]
        // [[<20]]
        this.fel = useState({ texto: "", actualizar: false });
        // [[end]]
        // [[>=20]]
        this.fel = proxy({ texto: "", actualizar: false });
        // [[end]]
        let intervalo, limite, consulta, fin;

        const detener = () => {
            clearInterval(intervalo);
            clearTimeout(limite);
            intervalo = null;
            consulta = null;
        };
        this.actualizarFel = async () => {
            if (consulta) return;
            // [[>=20]]
            const pedido = this.currentOrder;
            const referencia = pedido.pos_reference;
            // [[end]]
            // Un reintento manual conserva el plazo original de la pantalla.
            const restante = fin - Date.now();
            if (!intervalo && restante > 0) {
                this.fel.actualizar = false;
                limite = setTimeout(() => {
                    detener();
                    if (!this.fel.texto) this.fel.texto = _t("Status not available");
                    this.fel.actualizar = true;
                }, restante);
                intervalo = setInterval(this.actualizarFel, 3000);
            }
            const actual = {};
            consulta = actual;
            let datos;
            try {
                // [[==16]]
                datos = await this.env.services.rpc({
                    model: "pos.order", method: "fel_pos_estado_por_referencia", args: [referencia],
                }, { shadow: true });
                // [[end]]
                // [[>=17]]
                datos = await this.env.services.orm.silent.call(
                    "pos.order", "fel_pos_estado_por_referencia", [referencia]
                );
                // [[end]]
            } catch {
                datos = { estado: false };
            }
            if (actual !== consulta) return;
            consulta = null;
            const { estado, error } = datos;
            this.fel.texto = estados()[estado] || _t("Status not available");
            if (estado === "failed" && error) this.fel.texto += " — " + error;
            if (estado === "pending" || estado === "processing") return;

            detener();
            this.fel.actualizar = estado !== "issued";
            if (estado === "issued") {
                pedido.uiState.fel = datos;
            }
        };
        // [[<20]]
        onMounted(() => {
            fin = Date.now() + 60000;
            this.actualizarFel();
        });
        onWillUnmount(detener);
        // [[end]]
        // [[>=20]]
        useEffect(() => {
            // FeedbackScreen desactiva loading al terminar props.waitFor.
            if (this.loading()) return;
            fin = Date.now() + 60000;
            untrack(this.actualizarFel);
            return detener;
        });
        // [[end]]
    }
});
// [[==16]]
});
// [[end]]
