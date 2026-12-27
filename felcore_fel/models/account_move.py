import json
from datetime import datetime
from urllib.parse import quote

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .felcore_api import LIMITE_CF, identificacion, normalizar, total_items

GT = pytz.timezone("America/Guatemala")


class AccountMove(models.Model):
    _inherit = "account.move"

    fel_document_ids = fields.One2many("felcore.document", "move_id", "FEL documents", readonly=True)
    fel_document_id = fields.Many2one("felcore.document", "FEL document", compute="_compute_fel", store=True)
    fel_estado = fields.Selection(related="fel_document_id.estado", store=True, string="FEL status")
    fel_error = fields.Text(related="fel_document_id.error", string="FEL error")
    fel_autorizacion = fields.Char(related="fel_document_id.autorizacion", string="FEL authorization")
    fel_serie = fields.Char(related="fel_document_id.serie", string="FEL series")
    fel_numero = fields.Char(related="fel_document_id.numero", string="FEL number")
    fel_sandbox = fields.Boolean(related="fel_document_id.sandbox")
    fel_receptor = fields.Char(
        "NIT or CUI", compute="_compute_fel_receptor", store=True, readonly=False, copy=False,
        help="CF for final consumer (only below Q2,500.00).",
    )
    fel_omitir = fields.Boolean("Do not issue FEL", copy=False)
    fel_ajusta_id = fields.Many2one("felcore.document", "Replaced FEL invoice", readonly=True, copy=False)
    fel_aplica = fields.Boolean(compute="_compute_fel_aplica")

    @api.depends("fel_document_ids.seq")
    def _compute_fel(self):
        for move in self:
            move.fel_document_id = move.fel_document_ids.sorted("seq")[-1:]

    @api.depends("partner_id", "partner_id.vat", "partner_id.fel_identificacion")
    def _compute_fel_receptor(self):
        for move in self:
            # Una factura registrada conserva el receptor aunque el contacto cambie después.
            if move.fel_receptor and move.state != "draft":
                continue
            move.fel_receptor = move.partner_id._fel_receptor() if move.partner_id else "CF"

    @api.depends("move_type", "journal_id.fel_excluir", "company_id.fel_conexion")
    def _compute_fel_aplica(self):
        for move in self:
            move.fel_aplica = bool(
                move.move_type in ("out_invoice", "out_refund")
                and move.company_id.fel_conexion and not move.journal_id.fel_excluir
            )

    # --- Detalle --------------------------------------------------------
    def _fel_items(self):
        """Ítems FEL (precio con IVA incluido). Su suma es igual al total de la factura."""
        self.ensure_one()
        if self.currency_id.name != "GTQ":
            raise UserError(_("Currency %s is not supported; FEL is only issued in GTQ.") % self.currency_id.name)
        exporta = self._fel_exporta()
        items, rebaja, lineas = [], 0.0, 0
        for linea in self.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            neto = linea.price_total
            if not neto and not linea.price_unit:
                continue
            lineas += 1
            if self.company_id.fel_regimen == "general" and not exporta and abs(neto - linea.price_subtotal * 1.12) > 0.02:
                raise UserError(_('Line "%s" has no 12%% VAT (IVA). Fix the tax before issuing.') % (linea.name or ""))
            if neto < 0:
                rebaja -= neto
                continue
            cantidad = abs(linea.quantity)
            if cantidad < 0.01:
                raise UserError(_("The minimum quantity per line is 0.01."))
            bruto = neto
            if linea.discount:
                bruto = linea.tax_ids.compute_all(
                    linea.price_unit, currency=self.currency_id, quantity=linea.quantity,
                    product=linea.product_id, partner=self.partner_id,
                )["total_included"] if linea.tax_ids else linea.price_unit * linea.quantity
                bruto = max(abs(bruto), neto)
            producto = linea.product_id
            items.append({
                "cantidad": round(cantidad, 6),
                "descripcion": " ".join((linea.name or producto.display_name or "Producto").split())[:255],
                "precio": round(bruto / cantidad, 6),
                "tipo": "B" if producto and producto.type != "service" else "S",
                "descuento": round(bruto - neto, 2),
            })
        if not items:
            raise UserError(_("The invoice has no billable lines."))
        if len(items) > 100:
            raise UserError(_("FEL allows up to 100 lines per document."))
        # Descuentos globales, cupones y anticipos vienen como líneas negativas: se reparten entre las demás.
        netos = [i["cantidad"] * i["precio"] - i["descuento"] for i in items]
        suma, pendiente = sum(netos), round(rebaja, 2)
        if pendiente >= suma > 0:
            raise UserError(_("Discounts cover the whole invoice; there is nothing to bill."))
        for item, neto in zip(items, netos):
            parte = min(round(rebaja * neto / suma, 2), pendiente) if suma else 0
            item["descuento"] = round(item["descuento"] + parte, 2)
            pendiente = round(pendiente - parte, 2)
        mayor = max(items, key=lambda i: i["cantidad"] * i["precio"] - i["descuento"])
        mayor["descuento"] = round(mayor["descuento"] + pendiente, 2)
        # Centavos del redondeo global de impuestos.
        diferencia = round(self.amount_total - total_items(items), 2)
        if abs(diferencia) > 0.01 * (lineas + 1):
            raise UserError(
                _("The lines (Q%(detalle).2f) do not match the invoice total (Q%(total).2f).",
                  detalle=total_items(items), total=self.amount_total)
            )
        if diferencia > 0:
            mayor["precio"] = round(mayor["precio"] + diferencia / mayor["cantidad"], 6)
        elif diferencia < 0:
            mayor["descuento"] = round(mayor["descuento"] - diferencia, 2)
        return items

    def _fel_partner_envio(self):
        self.ensure_one()
        return self.partner_shipping_id or self.partner_id

    def _fel_exporta(self):
        """Exportación: envío fuera de Guatemala y receptor sin NIT ni CUI."""
        self.ensure_one()
        pais = self._fel_partner_envio().country_id.code
        return bool(
            self.company_id.fel_exportacion and pais and pais != "GT"
            and not identificacion(normalizar(self.fel_receptor))
        )

    def _fel_credito(self):
        """periodos, abono y fecha_fin si es una venta al crédito y la compañía emite cambiarias."""
        self.ensure_one()
        if not self.company_id.fel_cambiaria or not self.company_id._fel_permite("otros_documentos") or self._fel_exporta() or not self.invoice_payment_term_id:
            return None
        hoy = datetime.now(GT).date()
        plazos = self.line_ids.filtered(lambda l: l.display_type == "payment_term")
        futuros = plazos.filtered(lambda l: l.date_maturity and l.date_maturity > hoy)
        if not futuros:
            return None
        abono = round(sum((plazos - futuros).mapped("amount_currency")), 2)
        return {
            "periodos": min(12, len(set(futuros.mapped("date_maturity")))), "abono": abono,
            "fecha_fin": max(futuros.mapped("date_maturity")).isoformat(),
        }

    def _fel_identificar(self, receptor, total, tipo, exporta=False, nombre=None):
        receptor = normalizar(receptor)
        if receptor == "CF":
            if tipo == "FCAM":
                raise UserError(_("A factura cambiaria requires the buyer's NIT or CUI."))
            if total >= LIMITE_CF:
                raise UserError(_("SAT does not allow final consumer (CF) from Q2,500.00. Enter the buyer's NIT or CUI."))
            return {"nit_receptor": "CF"}
        ident = identificacion(receptor)
        if ident:
            return ident
        if exporta and receptor.isalnum() and receptor.isascii() and 3 <= len(receptor) <= 18:
            return {"id_extranjero_receptor": receptor, "nombre_receptor": (nombre or "")[:255]}
        raise UserError(_('"%s" is not a valid NIT or CUI.') % receptor)

    def _fel_payload(self):
        """Tipo de DTE y cuerpo de la solicitud. UserError con el motivo si no se puede emitir."""
        self.ensure_one()
        company = self.company_id
        items = self._fel_items()
        partner = self.partner_id
        establecimiento = (company._fel_permite("establecimientos") and self.journal_id.fel_establecimiento) or company.fel_establecimiento
        lista = company.sudo().fel_establecimiento_ids
        if lista and establecimiento not in lista.mapped("numero"):
            raise UserError(_("SAT establishment %(numero)s does not belong to this issuer. Choose another one in the journal %(diario)s or in the FEL configuration.", numero=establecimiento, diario=self.journal_id.name))
        datos = {
            "establecimiento": establecimiento,
            "direccion_receptor": (", ".join(x for x in (partner.street, partner.city) if x) or "Ciudad")[:255],
            "items": items,
        }
        hoy = datetime.now(GT).date()
        if self.invoice_date and self.invoice_date != hoy:
            datos["fecha_emision"] = self.invoice_date.isoformat()
        if self.move_type == "out_refund":
            company._fel_exigir("otros_documentos")
            return "NCRE", dict(datos, **self._fel_referencia())
        exporta = self._fel_exporta()
        credito = self._fel_credito()
        tipo = "FCAM" if credito else "FACT"
        receptor = self._fel_identificar(self.fel_receptor, self.amount_total, tipo, exporta, partner.name)
        if credito:
            if not (partner.email or partner._fel_telefono()):
                raise UserError(_("A factura cambiaria requires the buyer's phone or email to send the acceptance link."))
            datos.update(credito)
        if exporta:
            if company.fel_conexion == "cuenta":
                raise UserError(_("Export invoices are only available with an API token connection."))
            if not company.fel_lugar_expedicion:
                raise UserError(_("Set the place of dispatch to issue export invoices."))
            envio = self._fel_partner_envio()
            pais = envio.country_id.code
            direccion = ", ".join(
                x for x in (envio.street, envio.street2, envio.city, envio.state_id.name, envio.zip, envio.country_id.name) if x
            )
            datos["pais"] = pais
            datos["exportacion"] = {k: v for k, v in {
                "lugar_expedicion": company.fel_lugar_expedicion[:150],
                "nombre_consignatario": (envio.name or partner.name or "Comprador")[:70],
                "direccion_consignatario": (direccion or pais)[:300],
                "pais_consignatario": pais, "incoterm": company.fel_incoterm or "DAP",
                "otra_referencia": (self.name or "")[:1000],
                "nombre_exportador": company.fel_nombre_exportador, "codigo_exportador": company.fel_codigo_exportador,
            }.items() if v}
        datos.update(receptor)
        return tipo, datos

    def _fel_origen(self):
        """Factura certificada que ajusta esta rectificativa."""
        self.ensure_one()
        return self.reversed_entry_id.sudo().fel_document_ids.filtered(
            lambda d: d.tipo != "NCRE" and d.estado == "issued"
        ).sorted("seq")[-1:]

    def _fel_referencia(self):
        origen = self._fel_origen()
        if not origen:
            raise UserError(_("The credit note needs an original invoice issued at SAT."))
        return dict(
            identificacion(origen.receptor) or {},
            referencia={
                "numero_autorizacion": origen.autorizacion, "fecha_emision": origen._fecha_iso(),
                "serie": origen.serie, "numero": origen.numero, "motivo_ajuste": (self.ref or "Devolución")[:200],
            },
        )

    # --- Registro -------------------------------------------------------
    def _fel_crear(self, datos, tipo, **valores):
        self.ensure_one()
        docs = self.env["felcore.document"].sudo()
        ultimo = docs.search([("move_id", "=", self.id)], order="seq desc", limit=1)
        receptor = datos.get("id_extranjero_receptor") or datos.get("cui_receptor") or datos.get("nit_receptor") or normalizar(self.fel_receptor)
        return docs.create(dict({
            "move_id": self.id, "seq": ultimo.seq + 1 if ultimo else 0, "tipo": tipo, "receptor": receptor,
            "total": total_items(datos["items"]) if datos.get("items") else self.amount_total,
            "payload": json.dumps(datos), "sandbox": self.company_id.fel_sandbox,
        }, **valores))

    def _fel_vigente(self):
        self.ensure_one()
        return self.sudo().fel_document_ids.filtered(lambda d: d.estado not in ("annulled", "failed", "manual"))

    def _fel_registrar(self):
        """Prepara el documento con los datos actuales de la factura y lo deja «Por emitir» o con error."""
        self.ensure_one()
        tipo = "NCRE" if self.move_type == "out_refund" else "FACT"
        error, datos = False, {}
        try:
            tipo, datos = self._fel_payload()
        except UserError as e:
            error = e.args[0]
        abierto = self.sudo().fel_document_ids.filtered(lambda d: d.estado in ("manual", "failed")).sorted("seq")[-1:]
        if not abierto:
            origen = self._fel_origen() if tipo == "NCRE" else False
            return self._fel_crear(datos, tipo, estado="failed" if error else "manual", error=error, origen_id=origen.id if origen else False)
        receptor = datos.get("id_extranjero_receptor") or datos.get("cui_receptor") or datos.get("nit_receptor") or normalizar(self.fel_receptor)
        abierto.write({
            "tipo": tipo, "payload": json.dumps(datos), "receptor": receptor, "error": error,
            "total": total_items(datos["items"]) if datos.get("items") else self.amount_total,
            "estado": "failed" if error else "manual",
            "origen_id": self._fel_origen().id if tipo == "NCRE" else False,
        })
        return abierto

    def _fel_automatico(self, evento):
        """evento: publicar o pago. Nunca interrumpe la operación contable: los errores quedan en el documento."""
        for move in self:
            company = move.company_id
            if not move.fel_aplica or not company._fel_lista() or move.fel_omitir or move._fel_vigente() or move.fel_ajusta_id:
                continue
            momento = company.fel_momento if company._fel_permite("automatica") else "manual"
            credito = move.move_type == "out_invoice" and bool(move._fel_credito())
            if move.move_type == "out_refund":
                if evento != "publicar":
                    continue
                if not move._fel_origen():
                    # Factura en proceso o anulándose: la devolución queda con aviso para emitirla después.
                    if move.reversed_entry_id and move.reversed_entry_id._fel_vigente():
                        move._fel_registrar()
                    continue
                emitir = momento != "manual"
                if emitir and move._fel_requiere_reemplazo():
                    try:
                        move._fel_reemplazar()
                    except UserError as e:
                        move.message_post(body=_("FEL: adjustment pending. %s") % e.args[0])
                    continue
            else:
                # La cambiaria se emite al confirmar: no se espera el pago.
                emitir = evento == momento or (credito and evento == "publicar" and momento != "manual")
                if evento == "pago" and not emitir:
                    continue
            doc = move._fel_registrar()
            if emitir and doc.estado == "manual":
                doc._encolar()

    def _post(self, soft=True):
        publicadas = super()._post(soft=soft)
        publicadas._fel_automatico("publicar")
        return publicadas

    def _invoice_paid_hook(self):
        res = super()._invoice_paid_hook()
        self.filtered(lambda m: m.move_type == "out_invoice")._fel_automatico("pago")
        return res

    # --- Consumidor final y pequeño contribuyente: anular y emitir de nuevo
    def _fel_requiere_reemplazo(self):
        """La SAT no admite nota de crédito a CF, de exportación ni de pequeño contribuyente."""
        self.ensure_one()
        origen = self._fel_origen()
        return bool(origen) and (
            not identificacion(origen.receptor or "") or bool(origen._datos().get("exportacion"))
            or self.company_id.fel_regimen == "pequeno" or origen.tipo_dte in ("FPEQ", "FCAP")
        )

    def _fel_reemplazar(self):
        """Anula la factura de origen y, si queda saldo, emite otra con lo que no se devolvió."""
        self.ensure_one()
        origen = self._fel_origen()
        datos = origen._datos()
        restante = self._fel_restar(datos["items"], self._fel_items(), self.amount_total)
        nuevo = None
        if restante:
            nuevo = dict(datos, items=restante)
            nuevo.pop("fecha_emision", None)
            if origen.tipo == "FCAM":
                if (nuevo.get("abono") or 0) >= total_items(restante):
                    raise UserError(_("The down payment covers the new total. Cancel and issue manually."))
                if nuevo["fecha_fin"] <= datetime.now(GT).date().isoformat():
                    raise UserError(_("The factura cambiaria is past due. Cancel and issue manually."))
        origen._anular("Devolución %s" % (self.name or ""), nuevo)
        self.fel_ajusta_id = origen
        self.message_post(body=_("FEL: %s is being cancelled and, if a balance remains, another invoice is issued for the items not returned.") % origen.name)

    @api.model
    def _fel_restar(self, originales, devueltos, monto):
        items = [dict(i) for i in originales]
        esperado = round(total_items(items) - monto, 2)
        if esperado < -0.01:
            raise UserError(_("The refund exceeds the certified invoice total."))
        if esperado <= 0.01:
            return []
        for dev in devueltos:
            item = next((i for i in items if i["descripcion"] == dev["descripcion"] and i["cantidad"] > 0), None)
            if not item:
                raise UserError(_('"%s" is not on the certified invoice. Cancel and issue manually.') % dev["descripcion"])
            neto = item["cantidad"] * item["precio"] - item["descuento"]
            devuelto = dev["cantidad"] * dev["precio"] - dev["descuento"]
            unidad = neto / item["cantidad"]
            if dev["cantidad"] <= item["cantidad"] + 1e-6 and abs(devuelto - unidad * dev["cantidad"]) < 0.02:
                resto = round(item["cantidad"] - dev["cantidad"], 6)
                item["descuento"] = round(item["descuento"] * resto / item["cantidad"], 2)
                item["cantidad"] = resto
            else:  # Rebaja de precio: las unidades siguen facturadas con más descuento.
                item["descuento"] = round(item["descuento"] + devuelto, 2)
                if item["descuento"] > item["cantidad"] * item["precio"] + 0.01:
                    raise UserError(_('The refund of "%s" exceeds the invoiced amount.') % dev["descripcion"])
        items = [i for i in items if i["cantidad"] >= 0.01]
        diferencia = round(esperado - total_items(items), 2)
        if not items or abs(diferencia) > 0.05:
            raise UserError(_("The refund does not match the certified invoice. Cancel and issue manually."))
        if diferencia:
            mayor = max(items, key=lambda i: i["cantidad"] * i["precio"])
            mayor["precio"] = round(mayor["precio"] + diferencia / mayor["cantidad"], 6)
        return items

    # --- Protección contable --------------------------------------------
    def _fel_bloquear(self):
        for move in self:
            if move._fel_vigente() or (move.fel_ajusta_id and move.fel_ajusta_id.estado in ("annulling", "annulled")):
                raise UserError(_("%s has a FEL document issued or in progress. Cancel it at SAT before changing the invoice.") % move.name)

    def button_draft(self):
        self._fel_bloquear()
        return super().button_draft()

    def button_cancel(self):
        self._fel_bloquear()
        return super().button_cancel()

    # --- Botones --------------------------------------------------------
    def action_fel_emitir(self):
        for move in self:
            if move.state != "posted" or not move.fel_aplica:
                raise UserError(_("Confirm the invoice before issuing the FEL document."))
            if move._fel_vigente() or move.fel_ajusta_id:
                raise UserError(_("This invoice already has a FEL document issued or in progress."))
            if not move.company_id._fel_lista():
                raise UserError(_("FEL invoicing is not active. Connect and activate the company in FEL Guatemala."))
            if move.move_type == "out_refund" and move._fel_requiere_reemplazo():
                move._fel_reemplazar()
                continue
            doc = move._fel_registrar()
            if doc.estado == "manual":
                doc._encolar()

    def _fel_wizard(self, modelo, nombre):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "res_model": modelo, "view_mode": "form", "target": "new",
            "name": nombre, "context": {"default_move_id": self.id},
        }

    def action_fel_receptor(self):
        return self._fel_wizard("felcore.receptor.wizard", _("Invoice with NIT"))

    def action_fel_anular(self):
        return self._fel_wizard("felcore.anular", _("Cancel at SAT"))

    def action_fel_pdf(self):
        self.ensure_one()
        return self.fel_document_id.action_pdf()

    def action_fel_xml(self):
        self.ensure_one()
        return self.fel_document_id.action_xml()

    def action_fel_correo(self):
        self.ensure_one()
        return self.fel_document_id.action_correo()

    def action_fel_verificar(self):
        self.ensure_one()
        return self.fel_document_id.action_verificar()

    def action_fel_ticket(self):
        self.ensure_one()
        return self.env.ref("felcore_fel.action_report_ticket").report_action(self)

    def action_fel_whatsapp(self):
        """Abre WhatsApp con el enlace de la factura (o de aceptación, si es una cambiaria sin aceptar)."""
        self.ensure_one()
        doc = self.fel_document_id
        if doc.estado != "issued":
            raise UserError(_("The document has not been issued yet."))
        enlace = doc._enlace_aceptacion()
        if enlace:
            texto = "%s: revise y acepte la factura cambiaria %s por Q%.2f en %s (vence en 7 días)." % (self.company_id.name, doc.name, doc.total, enlace)
        else:
            self._portal_ensure_token()
            url = "%s/my/invoices/%s/fel?access_token=%s" % (self.get_base_url(), self.id, self.access_token)
            texto = "%s: su factura electrónica %s por Q%.2f: %s" % (self.company_id.name, doc.name, doc.total, url)
        numero = self.partner_id._fel_telefono()
        return {
            "type": "ir.actions.act_url", "target": "new",
            "url": "https://wa.me/%s?text=%s" % (numero or "", quote(texto)),
        }
