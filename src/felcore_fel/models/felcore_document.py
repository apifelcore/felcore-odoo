import base64
import json
import logging
import secrets
import threading
import uuid
from datetime import timedelta
from urllib.parse import urlencode

import pytz

from odoo import _, api, fields, models, modules
from odoo.exceptions import UserError

from .felcore_api import FelcoreError, tipo_certificado, total_items, xml_certificado

_logger = logging.getLogger(__name__)

RUTAS = {
    "FACT": "/fel/emitir-factura",
    "FCAM": "/fel/emitir-factura-cambiaria",
    "NCRE": "/fel/emitir-nota-credito",
}
TIPOS_SAT = {"FACT": ("FACT", "FPEQ"), "FCAM": ("FCAM", "FCAP"), "NCRE": ("NCRE",)}
MAX_INTENTOS = 3
DIAS_ACEPTACION = 7
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
GT = pytz.timezone("America/Guatemala")


class FelcoreDocument(models.Model):
    _name = "felcore.document"
    _description = "FEL document"
    _order = "id desc"

    name = fields.Char("Document", compute="_compute_name", store=True)
    move_id = fields.Many2one("account.move", "Invoice", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="move_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="move_id.currency_id")
    partner_id = fields.Many2one(related="move_id.partner_id", store=True)
    seq = fields.Integer("Sequence", required=True, readonly=True)
    tipo = fields.Selection(
        [("FACT", "Invoice"), ("FCAM", "Factura cambiaria (credit)"), ("NCRE", "Credit note")], "Type",
        required=True, readonly=True,
    )
    tipo_dte = fields.Char("Certified type", readonly=True)
    estado = fields.Selection(
        [
            ("manual", "To issue"), ("pending", "Queued"), ("processing", "In progress"),
            ("issued", "Issued"), ("failed", "Error"), ("uncertain", "Unverified"),
            ("annulling", "Cancelling"), ("annulled", "Cancelled"),
        ],
        "Status", required=True, default="manual", readonly=True, index=True,
    )
    receptor = fields.Char("Recipient", readonly=True)
    nombre_receptor = fields.Char("Name at SAT", readonly=True)
    total = fields.Monetary(readonly=True)
    payload = fields.Text(readonly=True, groups="account.group_account_invoice")
    clave = fields.Char(readonly=True, copy=False)
    autorizacion = fields.Char("Authorization", readonly=True, index=True)
    serie = fields.Char("Series", readonly=True)
    numero = fields.Char("Number", readonly=True)
    fecha_emision = fields.Char("Issue date", readonly=True)
    emitida_el = fields.Datetime("Issued on", readonly=True, index=True)
    estado_desde = fields.Datetime(default=fields.Datetime.now, readonly=True)
    error = fields.Text(readonly=True)
    intentos = fields.Integer(readonly=True)
    origen_id = fields.Many2one("felcore.document", "Adjusted invoice", readonly=True)
    sandbox = fields.Boolean("Test", readonly=True)
    enviada_el = fields.Datetime("Email sent", readonly=True)
    pdf = fields.Binary("PDF", attachment=True, readonly=True)
    xml = fields.Binary("XML", attachment=True, readonly=True)
    motivo_anulacion = fields.Char("Cancellation reason", readonly=True)
    clave_anulacion = fields.Char(readonly=True)
    anulacion_enviada = fields.Boolean(readonly=True)
    reemplazo = fields.Text(readonly=True, groups="account.group_account_invoice")
    # Aceptación de la factura cambiaria
    token_aceptacion = fields.Char(readonly=True, groups="base.group_system", copy=False)
    aceptacion_vence = fields.Datetime(readonly=True)
    aceptada_el = fields.Datetime("Accepted on", readonly=True)
    aceptante_nombre = fields.Char("Accepted by", readonly=True)
    aceptante_dpi = fields.Char("Accepting person's DPI", readonly=True, groups="account.group_account_invoice")
    aceptante_firma = fields.Binary("Accepting person's signature", attachment=True, readonly=True)
    aceptante_ip = fields.Char(readonly=True, groups="account.group_account_invoice")

    # [[<19]]
    _sql_constraints = [("move_seq", "unique(move_id, seq)", "The FEL document is already registered.")]
    # [[end]]
    # [[>=19]]
    _move_seq = models.Constraint("unique(move_id, seq)", "The FEL document is already registered.")
    # [[end]]

    @api.depends("tipo", "serie", "numero", "move_id.name")
    def _compute_name(self):
        for d in self:
            numero = "-".join(x for x in (d.serie, d.numero) if x)
            d.name = "%s %s" % (d.tipo or "", numero or d.move_id.name or "")

    # --- Utilidades -----------------------------------------------------
    @api.model
    def _commit(self):
        """Guarda antes y después de hablar con la SAT: un DTE emitido no se puede revertir. En pruebas no aplica."""
        if not (getattr(modules.module, "current_test", False) or getattr(threading.current_thread(), "testing", False)):
            self.env.cr.commit()

    def _pasar(self, desde, hasta, **valores):
        """Cambio de estado condicional: solo un proceso puede ganar."""
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute(
            "UPDATE felcore_document SET estado=%s, estado_desde=now() at time zone 'utc' "
            "WHERE id=%s AND estado IN %s RETURNING id",
            (hasta, self.id, tuple(desde)),
        )
        gano = bool(self.env.cr.fetchone())
        self.invalidate_recordset()
        if gano:
            # estado se escribe también por el ORM para refrescar los campos que dependen de él.
            self.write(dict(valores, estado=hasta))
        return gano

    @api.model
    def _despertar(self):
        self.env.ref("felcore_fel.cron_felcore").sudo()._trigger()

    def _datos(self):
        self.ensure_one()
        return json.loads(self.sudo().payload or "{}")

    def _fecha_iso(self):
        """Fecha de emisión AAAA-MM-DD. La SAT responde «22-dic-2026 09:43:54» y el sandbox usa ISO."""
        self.ensure_one()
        texto = self.fecha_emision or ""
        if len(texto) >= 10 and texto[4] == "-":
            return texto[:10]
        partes = texto.split(" ")[0].split("-")
        if len(partes) == 3 and partes[1][:3].lower() in MESES:
            return "%s-%02d-%02d" % (partes[2], MESES.index(partes[1][:3].lower()) + 1, int(partes[0]))
        return pytz.utc.localize(self.emitida_el or fields.Datetime.now()).astimezone(GT).strftime("%Y-%m-%d")

    def _qr(self):
        """Enlace del verificador público de la SAT."""
        self.ensure_one()
        return "https://felpub.c.sat.gob.gt/verificador-web/publico/vistas/verificacionDte.jsf?" + urlencode({
            "tipo": "autorizacion", "numero": self.autorizacion or "", "emisor": self.company_id.fel_nit or "",
            "receptor": self.receptor or "", "monto": "%.2f" % self.total,
        })

    # --- Cola -----------------------------------------------------------
    @api.model
    def _cron_procesar(self):
        ahora = fields.Datetime.now()
        for d in self.search([("estado", "=", "processing"), ("estado_desde", "<", ahora - timedelta(minutes=10))]):
            d._pasar(["processing"], "uncertain", error=_("Issuing was interrupted. It will be verified with SAT."))
        self._commit()
        pendientes = self.search([("estado", "in", ("pending", "annulling", "uncertain"))], order="id", limit=50)
        for d in pendientes:
            # Los mensajes se guardan en el idioma de quien registró el documento, no en el del cron.
            d = d.with_company(d.company_id).with_context(lang=d.create_uid.lang)
            try:
                if d.estado == "pending":
                    d._emitir()
                elif d.estado == "annulling":
                    d._enviar_anulacion()
                elif d.estado == "uncertain":
                    d._verificar()
                self._commit()
            except Exception:
                if getattr(modules.module, "current_test", False) or getattr(threading.current_thread(), "testing", False):
                    raise
                self.env.cr.rollback()
                _logger.exception("Documento FEL %s", d.id)
        if len(pendientes) == 50:
            self._despertar()

    # --- Emisión --------------------------------------------------------
    def _encolar(self):
        for d in self:
            company = d.company_id
            if not company._fel_lista():
                raise UserError(_("FEL invoicing is not active. Connect and activate the company in FEL Guatemala."))
            if not (d._datos().get("items")):
                raise UserError(d.error or _("This document has no lines to issue."))
            # Tras un rechazo definitivo FELCORE exige otra clave; un resultado incierto conserva la suya.
            if not d._pasar(
                ["manual", "failed"], "pending", error=False, intentos=0, clave=str(uuid.uuid4()), sandbox=company.fel_sandbox
            ):
                raise UserError(_("The document status changed. Refresh the page."))
        self._despertar()

    def _emitir(self):
        self.ensure_one()
        if not self.company_id._fel_lista():
            return self._pasar(["pending"], "failed", error=_("FEL invoicing is not active."))
        if not self._pasar(["pending"], "processing", intentos=self.intentos + 1):
            return
        self._commit()
        company = self.company_id
        datos = self._datos()
        try:
            if company.fel_conexion == "cuenta":
                cuerpo = dict(
                    datos, external_id="account.move:%s:%s" % (self.move_id.id, self.seq), tipo_dte=self.tipo, moneda="GTQ"
                )
                r = company._fel_llamar("POST", "/v1/odoo/documentos/emitir", cuerpo, clave=self.clave)
                self._aplicar_operacion(r)
            else:
                r = company._fel_llamar("POST", RUTAS[self.tipo], dict(datos, nit=company.fel_nit))
                d = r.get("data") or {}
                if not d.get("numero_autorizacion"):
                    raise FelcoreError(_("FELCORE responded without an authorization number."), 502, True)
                self._emitida(d)
        except FelcoreError as e:
            self._fallo(e)
        self._commit()

    def _fallo(self, e):
        # Ocupado, límite de velocidad o sin conexión: la solicitud no se ejecutó.
        repetir = not e.enviado or e.status == 429 or e.codigo == "operation_pending"
        if repetir and self.intentos < MAX_INTENTOS:
            self._pasar(["processing"], "pending", error=e.mensaje)
        elif e.incierto:
            self._pasar(["processing"], "uncertain", error=_("SAT did not respond in time. We will check whether the invoice exists."))
        else:
            self._pasar(["processing"], "failed", error=e.mensaje)

    def _aplicar_operacion(self, r):
        """Respuesta de /v1/odoo/documentos/emitir y /operaciones para una emisión."""
        op = r.get("data") or {}
        doc = op.get("documento") or {}
        if op.get("estado") == "succeeded" and doc.get("numero_autorizacion"):
            self._emitida(doc)
        elif op.get("estado") == "failed":
            self._pasar(["processing", "uncertain"], "failed", error=(r.get("error") or {}).get("message") or _("SAT rejected the document."))
        else:
            self._pasar(
                ["processing", "uncertain"], "uncertain", error=_("SAT did not respond in time. We will check whether the invoice exists.")
            )

    def _emitida(self, d):
        # Por token la emisión ya trae el XML (con él, el tipo certificado); por cuenta se pide al descargarlo.
        contenido = xml_certificado(d.get("xml"))
        if not self._pasar(
            ["processing", "uncertain"], "issued",
            autorizacion=str(d["numero_autorizacion"]).upper(), serie=str(d.get("serie") or ""),
            numero=str(d.get("numero") or d.get("numero_documento") or ""), fecha_emision=str(d.get("fecha_emision") or ""),
            nombre_receptor=d.get("nombre_receptor") or False, tipo_dte=d.get("tipo_dte") or d.get("tipo_documento") or tipo_certificado(contenido) or self.tipo,
            emitida_el=fields.Datetime.now(), error=False,
        ):
            return
        self._commit()
        self.move_id.message_post(body=_("FEL document issued: %(doc)s, authorization %(aut)s.", doc=self.name, aut=self.autorizacion))
        # El DTE ya existe: un fallo del PDF o del correo no cambia el estado.
        try:
            if b"GTDocumento" in contenido:
                self.xml = base64.b64encode(contenido).decode()
            with self.env.cr.savepoint():
                self._guardar_pdf()
                if self.company_id.fel_correo and self.partner_id.email and self.company_id._fel_permite("correo"):
                    self._enviar_correo()
        except Exception as e:
            _logger.warning("Documento FEL %s emitido sin PDF o correo: %s", self.id, type(e).__name__)
            self.error = _('Issued, but the PDF could not be retrieved or the email could not be sent. Use "PDF" or "Send by email".')

    # --- Verificación ---------------------------------------------------
    def _verificar(self):
        self.ensure_one()
        try:
            if self.company_id.fel_conexion == "cuenta":
                self._verificar_operacion()
            else:
                self._verificar_sat()
        except FelcoreError as e:
            self.error = _("Could not verify with SAT: %s") % e.mensaje

    def _verificar_operacion(self):
        try:
            r = self.company_id._fel_llamar("GET", "/v1/odoo/operaciones/" + self.clave)
        except FelcoreError as e:
            if e.status == 422:
                self._pasar(["uncertain"], "failed", error=e.mensaje)
                return
            if e.status != 404:
                raise
            # FELCORE nunca recibió la solicitud: se envía de nuevo con la misma clave.
            hasta = "pending" if self.intentos < MAX_INTENTOS else "failed"
            self._pasar(["uncertain"], hasta, error=_("FELCORE did not receive the request."))
            if hasta == "pending":
                self._despertar()
            return
        self._aplicar_operacion(r)

    def _verificar_sat(self):
        """Conexión por token: FELCORE no guarda la operación, así que se busca el DTE en la SAT."""
        ahora = fields.Datetime.now()
        # La factura puede tener otra fecha que la del envío: sin cubrirla, parecería que no existe y se duplicaría.
        fecha = fields.Date.to_date(self._datos().get("fecha_emision"))
        if self.estado_desde > ahora - timedelta(minutes=15):
            return  # La SAT puede tardar en mostrar un DTE recién certificado.
        dia = lambda f: pytz.utc.localize(f).astimezone(GT).date()
        r = self.company_id._fel_llamar("POST", "/fel/consultar-documentos", {
            "nit": self.company_id.fel_nit, "nit_receptor": self.receptor, "tipo_operacion": "EMITIDOS",
            "fecha_inicio": min(dia(self.create_date), fecha or dia(ahora)).strftime("%d-%m-%Y"),
            "fecha_fin": max(dia(ahora), fecha or dia(ahora)).strftime("%d-%m-%Y"), "estado_dte": "VIGENTE", "exigir_completo": True,
        })
        if r.get("completo") is not True:
            self.error = _("SAT did not confirm the full list of invoices. It will be checked again.")
            return
        enlazadas = set(
            self.sudo().search([("company_id", "=", self.company_id.id), ("autorizacion", "!=", False)]).mapped("autorizacion")
        )
        candidatos = [
            x for x in r.get("data") or []
            if abs(float(x.get("monto") or 0) - self.total) < 0.005
            and str(x.get("numero_autorizacion")).upper() not in enlazadas
            and (not x.get("tipo_documento") or x["tipo_documento"] in TIPOS_SAT[self.tipo])
        ]
        if candidatos:
            # Mismo receptor y monto puede ser otra venta: lo decide una persona.
            self.error = _('There are similar invoices at SAT (%s). Check which one matches and use "Resolve".') % ", ".join(
                str(c["numero_autorizacion"]) for c in candidatos[:5]
            )
        elif self.intentos < MAX_INTENTOS and self.move_id.state == "posted":
            self._pasar(["uncertain"], "pending", error=False)
            self._despertar()
        else:
            self._pasar(["uncertain"], "failed", error=_("Not found at SAT; you can try again."))

    # --- Anulación ------------------------------------------------------
    def _anular(self, motivo, reemplazo=None):
        """Encola la anulación. reemplazo: detalle de la factura que se emite cuando la SAT confirme."""
        self.ensure_one()
        if self.tipo != "NCRE":
            notas = self.sudo().search([("origen_id", "=", self.id), ("estado", "not in", ("annulled", "failed", "manual"))])
            if notas:
                raise UserError(_("Cancel this invoice's credit notes first."))
        if not self._pasar(
            ["issued"], "annulling", motivo_anulacion=(motivo or "Anulación solicitada por el comercio")[:255],
            clave_anulacion=str(uuid.uuid4()), anulacion_enviada=False, error=False,
            reemplazo=json.dumps(reemplazo) if reemplazo else False,
        ):
            raise UserError(_("The document is not issued or is already being cancelled."))
        self._despertar()

    def _enviar_anulacion(self):
        self.ensure_one()
        company = self.company_id
        repetida = self.anulacion_enviada
        self.anulacion_enviada = True
        self._commit()
        try:
            if company.fel_conexion == "cuenta":
                # Con la misma clave FELCORE no anula dos veces: solo consulta el resultado.
                r = company._fel_llamar(
                    "POST", "/v1/odoo/documentos/%s/anular" % self.autorizacion,
                    {"observacion": self.motivo_anulacion}, clave=self.clave_anulacion,
                )
                if (r.get("data") or {}).get("estado") != "succeeded":
                    self.error = _("SAT has not confirmed the cancellation yet.")
                    return
            elif repetida:
                return self._anulacion_fallida(_(
                    "SAT did not confirm the cancellation. Check the document in Agencia Virtual before trying again."
                ))
            else:
                company._fel_llamar("POST", "/fel/anular-documento", {
                    "nit": company.fel_nit, "nit_receptor": self.receptor,
                    "numero_autorizacion": self.autorizacion, "observacion": self.motivo_anulacion,
                })
        except FelcoreError as e:
            if not e.enviado or e.status == 429 or e.codigo == "operation_pending":
                self.write({"anulacion_enviada": repetida, "error": e.mensaje})
            elif e.incierto:
                self.error = _("SAT has not confirmed the cancellation yet.")
            else:
                self._anulacion_fallida(_("Could not cancel: %s") % e.mensaje)
            return
        self._anulada()

    def _anulacion_fallida(self, error):
        self._pasar(["annulling"], "issued", reemplazo=False, error=error)
        # La devolución que pidió la anulación vuelve a quedar pendiente para reintentar con «Emitir FEL».
        devoluciones = self.env["account.move"].sudo().search([("fel_ajusta_id", "=", self.id)])
        devoluciones.fel_ajusta_id = False
        for move in devoluciones:
            move.message_post(body=_("FEL: adjustment pending. %s") % error)

    def _anulada(self):
        reemplazo = self.sudo().reemplazo
        if not self._pasar(["annulling"], "annulled", error=False, reemplazo=False):
            return
        self.move_id.message_post(body=_("FEL document %s cancelled at SAT.") % self.name)
        if reemplazo:
            nuevo = self.move_id._fel_crear(json.loads(reemplazo), self.tipo)
            nuevo._encolar()

    # --- PDF, correo y aceptación ---------------------------------------
    def _guardar_pdf(self):
        self.ensure_one()
        if self.pdf:
            return
        company = self.company_id
        if company.fel_conexion == "cuenta":
            contenido = base64.b64encode(
                company._fel_llamar("GET", "/v1/odoo/documentos/%s/pdf" % self.autorizacion, binario=True, espera=60)
            ).decode()
        else:
            r = company._fel_llamar("POST", "/fel/descargar-pdf", {
                "nit": company.fel_nit, "nit_receptor": self.receptor, "numero_autorizacion": self.autorizacion,
            }, espera=60)
            contenido = (r.get("data") or {}).get("base64")
        if not contenido:
            raise FelcoreError(_("FELCORE did not return the PDF."))
        self.pdf = contenido

    def _pdf_contenido(self):
        # [[<20]]
        return base64.b64decode(self.pdf or b"")
        # [[end]]
        # [[>=20]]
        return self.pdf.content
        # [[end]]

    def action_pdf(self):
        self.ensure_one()
        if not self.autorizacion:
            raise UserError(_("The document has not been issued yet."))
        try:
            self._guardar_pdf()
        except FelcoreError as e:
            raise UserError(e.mensaje) from e
        return {
            "type": "ir.actions.act_url", "target": "new",
            "url": "/web/content/felcore.document/%s/pdf/%s.pdf?download=true" % (self.id, self.autorizacion),
        }

    def _guardar_xml(self):
        """XML certificado. No cambia: se guarda para no gastar otra solicitud."""
        self.ensure_one()
        if self.xml:
            return
        company = self.company_id
        if company.fel_conexion == "cuenta":
            contenido = company._fel_llamar("GET", "/v1/odoo/documentos/%s/xml" % self.autorizacion, binario=True, espera=60)
        else:
            r = company._fel_llamar("POST", "/fel/descargar-xml", {
                "nit": company.fel_nit, "nit_receptor": self.receptor, "numero_autorizacion": self.autorizacion,
            }, espera=60)
            contenido = xml_certificado((r.get("data") or {}).get("xml"))
        if b"GTDocumento" not in contenido:
            raise FelcoreError(_("FELCORE did not return the XML."))
        self.xml = base64.b64encode(contenido).decode()

    def action_xml(self):
        self.ensure_one()
        if not self.autorizacion:
            raise UserError(_("The document has not been issued yet."))
        try:
            self._guardar_xml()
        except FelcoreError as e:
            raise UserError(e.mensaje) from e
        return {
            "type": "ir.actions.act_url", "target": "new",
            "url": "/web/content/felcore.document/%s/xml/%s.xml?download=true" % (self.id, self.autorizacion),
        }

    def _enviar_correo(self):
        self.ensure_one()
        nombre = "%s.pdf" % (self.name or self.autorizacion).replace("/", "-")
        adjunto = self.env["ir.attachment"].create({
            "name": nombre, "raw": self._pdf_contenido(), "mimetype": "application/pdf",
            "res_model": "account.move", "res_id": self.move_id.id,
        })
        plantilla = self.env.ref("felcore_fel.mail_template_fel")
        plantilla.sudo().send_mail(self.id, email_values={"attachment_ids": [(4, adjunto.id)]})
        self.write({"enviada_el": fields.Datetime.now(), "error": False})

    def action_correo(self):
        self.ensure_one()
        if self.estado != "issued":
            raise UserError(_("The document has not been issued yet."))
        self.company_id._fel_exigir("correo")
        if not self.partner_id.email:
            raise UserError(_("The customer has no email."))
        try:
            self._guardar_pdf()
        except FelcoreError as e:
            raise UserError(e.mensaje) from e
        self._enviar_correo()

    def _enlace_aceptacion(self):
        """Enlace vigente para que el comprador acepte la cambiaria; None si no aplica."""
        self.ensure_one()
        d = self.sudo()
        if d.tipo != "FCAM" or d.estado != "issued" or d.aceptada_el:
            return None
        if not d.token_aceptacion or not d.aceptacion_vence or d.aceptacion_vence < fields.Datetime.now():
            d.write({
                "token_aceptacion": secrets.token_urlsafe(32),
                "aceptacion_vence": fields.Datetime.now() + timedelta(days=DIAS_ACEPTACION),
            })
        return "%s/fel/aceptar/%s/%s" % (d.move_id.get_base_url(), d.id, d.token_aceptacion)

    def _abonos(self):
        """Condiciones de la cambiaria para mostrarlas al comprador."""
        datos = self._datos()
        total = total_items(datos.get("items") or [])
        abono = float(datos.get("abono") or 0)
        return {"periodos": datos.get("periodos") or 1, "abono": abono, "saldo": total - abono, "vence": datos.get("fecha_fin")}

    def _aceptar(self, nombre, dpi, firma, ip):
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute("SELECT aceptada_el FROM felcore_document WHERE id=%s FOR UPDATE", (self.id,))
        if self.env.cr.fetchone()[0]:
            return False
        self.write({
            "aceptada_el": fields.Datetime.now(), "aceptante_nombre": nombre, "aceptante_dpi": dpi,
            "aceptante_firma": firma, "aceptante_ip": ip,
        })
        self.move_id.message_post(body=_("Factura cambiaria accepted by %s.") % nombre)
        return True

    # --- Botones de la lista --------------------------------------------
    def action_emitir(self):
        self._encolar()

    def action_verificar(self):
        self.ensure_one()
        if self.estado not in ("uncertain", "annulling"):
            raise UserError(_("This document has no result to verify."))
        self._despertar()

    def action_resolver(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "res_model": "felcore.enlazar", "view_mode": "form", "target": "new",
            "name": _("Resolve with SAT"), "context": {"default_document_id": self.id},
        }

    def action_factura(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "account.move", "view_mode": "form", "res_id": self.move_id.id}
