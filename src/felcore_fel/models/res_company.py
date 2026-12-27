import logging
import uuid
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .felcore_api import URL, FelcoreError, digito_valido, identificacion, llamar, normalizar

_logger = logging.getLogger(__name__)
INCOTERMS = ["DAP", "DDP", "EXW", "FCA", "CPT", "CIP", "FAS", "FOB", "CFR", "CIF", "DAT", "ZZZ"]

class ResCompany(models.Model):
    _inherit = "res.company"

    fel_conexion = fields.Selection(
        [("cuenta", "FELCORE account"), ("token", "API token")], "FEL connection", readonly=True, copy=False
    )
    fel_token = fields.Char("FELCORE token", groups="base.group_system", copy=False)
    fel_sandbox = fields.Boolean("Test mode", readonly=True, copy=False)
    fel_nit = fields.Char("Issuer NIT", readonly=True, copy=False)
    fel_emisor = fields.Char("Issuer name", readonly=True, copy=False)
    fel_regimen = fields.Selection(
        [("general", "General"), ("pequeno", "Small taxpayer"), ("otro", "Other")],
        "Tax regime", default="general",
    )
    fel_establecimientos = fields.Text("Establishments", readonly=True, copy=False)
    fel_disponibles = fields.Integer("Documents available", readonly=True, copy=False)
    fel_plan = fields.Char("Plan", readonly=True, copy=False)
    # "facturas" más las funciones del plan, separadas por comas. Vacío: sin restricciones.
    fel_funciones = fields.Char(readonly=True, copy=False)
    fel_no_incluye = fields.Char("Not included in your plan", compute="_compute_fel_no_incluye")
    fel_url_planes = fields.Char(readonly=True, copy=False)
    fel_establecimiento = fields.Integer("Main establishment", default=1)
    # Lista de la SAT. Con token de API no hay lista y el número se escribe a mano.
    fel_establecimiento_ids = fields.One2many("felcore.establecimiento", "company_id", readonly=True)
    fel_con_lista = fields.Boolean(compute="_compute_fel_establecimiento_id", compute_sudo=True)
    fel_establecimiento_id = fields.Many2one(
        "felcore.establecimiento", "Main SAT establishment", domain="[('company_id', '=', id)]",
        compute="_compute_fel_establecimiento_id", inverse="_inverse_fel_establecimiento_id", compute_sudo=True,
    )
    fel_activo = fields.Boolean("FEL invoicing active", copy=False)
    fel_momento = fields.Selection(
        [("publicar", "When the invoice is confirmed"), ("pago", "When it is paid"), ("manual", "Manually only")],
        "Issue documents", default="publicar", required=True,
    )
    fel_correo = fields.Boolean("Email the invoice once issued", default=True)
    fel_cambiaria = fields.Boolean(
        "Issue factura cambiaria for credit sales",
        help="Applies when the payment terms have a future due date.",
    )
    fel_exportacion = fields.Boolean("Issue export invoices")
    fel_lugar_expedicion = fields.Char("Place of dispatch", size=150)
    fel_incoterm = fields.Selection([(i, i) for i in INCOTERMS], "Incoterm", default="DAP")
    fel_nombre_exportador = fields.Char("Exporter name", size=70)
    fel_codigo_exportador = fields.Char("Exporter code", size=17)
    fel_mensaje_ticket = fields.Char("Receipt message", default="¡Gracias por su compra!")
    fel_firma = fields.Binary("Issuer signature")

    @api.model
    def _fel_url(self):
        return self._fel_parametro("felcore_fel.api_url") or URL

    @api.model
    def _fel_parametro(self, clave):
        parametros = self.env["ir.config_parameter"].sudo()
        # [[<20]]
        return parametros.get_param(clave)
        # [[end]]
        # [[>=20]]
        return parametros.get_str(clave)
        # [[end]]

    @api.model
    def _fel_instancia(self):
        """Identifica esta base ante FELCORE. Una base duplicada recibe su propio identificador."""
        base = self._fel_parametro("database.uuid")
        try:
            return str(uuid.UUID(base))
        except (ValueError, TypeError, AttributeError):
            return str(uuid.uuid5(uuid.NAMESPACE_URL, str(base)))

    def _fel_llamar(self, metodo, ruta, datos=None, **kw):
        self.ensure_one()
        token = self.sudo().fel_token
        if not token:
            raise FelcoreError(_("Connect the company to FELCORE."), 401)
        return llamar(self._fel_url(), metodo, ruta, token=token, datos=datos, context={"lang": self.env.lang}, **kw)

    def _fel_lista(self):
        self.ensure_one()
        return bool(self.fel_activo and self.fel_conexion and self.fel_nit)

    # --- Establecimientos -----------------------------------------------
    @api.depends("fel_establecimiento", "fel_establecimiento_ids.numero")
    def _compute_fel_establecimiento_id(self):
        for company in self:
            lista = company.fel_establecimiento_ids
            company.fel_con_lista = bool(lista)
            company.fel_establecimiento_id = lista.filtered(lambda e: e.numero == company.fel_establecimiento)[:1]

    def _inverse_fel_establecimiento_id(self):
        for company in self.filtered("fel_establecimiento_id"):
            company.fel_establecimiento = company.fel_establecimiento_id.numero

    def _fel_guardar_establecimientos(self, nombres):
        """Iguala la lista a la de la SAT ({número: nombre}) sin recrear los que siguen."""
        self.ensure_one()
        actuales = self.sudo().fel_establecimiento_ids
        actuales.filtered(lambda e: e.numero not in nombres).unlink()
        previos = {e.numero: e for e in actuales.exists()}
        for numero, nombre in nombres.items():
            etiqueta = "%s - %s" % (numero, nombre) if nombre else str(numero)
            if numero not in previos:
                actuales.create({"company_id": self.id, "numero": numero, "name": etiqueta})
            elif previos[numero].name != etiqueta:
                previos[numero].name = etiqueta

    # --- Plan -----------------------------------------------------------
    def _fel_nombres_funciones(self):
        return {
            "automatica": _("automatic issuing"),
            "correo": _("email delivery"),
            "otros_documentos": _("facturas cambiarias and credit notes"),
            "establecimientos": _("multiple establishments"),
            "reportes": _("monthly summary"),
        }

    def _fel_permite(self, funcion):
        self.ensure_one()
        return self.fel_conexion != "cuenta" or not self.fel_funciones or funcion in self.fel_funciones.split(",")

    def _fel_exigir(self, funcion):
        if not self._fel_permite(funcion):
            raise UserError(_("Your FELCORE plan does not include: %s. Change your plan in FEL Guatemala > Configuration.") % self._fel_nombres_funciones()[funcion])

    @api.depends("fel_conexion", "fel_funciones")
    @api.depends_context("lang")
    def _compute_fel_no_incluye(self):
        for company in self:
            company.fel_no_incluye = ", ".join(n for f, n in company._fel_nombres_funciones().items() if not company._fel_permite(f)) or False

    def action_fel_planes(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": self.fel_url_planes, "target": "new"}

    @api.model
    def _fel_cron_plan(self):
        for company in self.search([("fel_conexion", "=", "cuenta")]):
            try:
                with self.env.cr.savepoint():
                    company.action_fel_actualizar()
            except Exception as e:
                _logger.warning("FEL: no se actualizó el plan de la compañía %s: %s", company.id, type(e).__name__)

    # --- Conexión -------------------------------------------------------
    def action_fel_conectar(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "res_model": "felcore.conectar", "view_mode": "form",
            "target": "new", "name": _("Connect to FELCORE"), "context": {"default_company_id": self.id},
        }

    def action_fel_actualizar(self):
        self.ensure_one()
        if self.fel_conexion == "token":
            return self._fel_actualizar_token()
        if self.fel_conexion != "cuenta":
            return
        try:
            d = self._fel_llamar("GET", "/v1/odoo/cuenta", espera=30)["data"]
        except FelcoreError as e:
            raise UserError(e.mensaje) from e
        establecimientos = d.get("establecimientos") or []
        plan = d.get("plan") or {}
        valores = {
            "fel_nit": normalizar(d["cliente"]["nit"]),
            "fel_emisor": d["cliente"]["nombre"],
            "fel_regimen": {1: "pequeno", 2: "general", 3: "general"}.get(int(d.get("regimen") or 0), "otro"),
            "fel_establecimientos": "\n".join(
                "%s - %s" % (e.get("numero"), e.get("name") or "") for e in establecimientos
            ),
            "fel_disponibles": plan.get("solicitudes_disponibles", 0),
            "fel_plan": plan.get("nombre"),
            "fel_funciones": ",".join(["facturas"] + plan["funciones"]) if "funciones" in plan else False,
            "fel_url_planes": d.get("url_planes"),
        }
        nombres = {int(e["numero"]): e.get("name") for e in establecimientos if str(e.get("numero") or "").isdigit()}
        # Solo al conectar: si el principal desaparece después, se avisa y no se emite desde otro.
        if nombres and not self.fel_nit and self.fel_establecimiento not in nombres:
            valores["fel_establecimiento"] = next(iter(nombres))
        if nombres:  # una respuesta sin establecimientos no borra la lista
            self._fel_guardar_establecimientos(nombres)
        self.write(valores)

    def action_fel_desconectar(self):
        self.ensure_one()
        abiertos = self.env["felcore.document"].sudo().search_count(
            [("company_id", "=", self.id), ("estado", "in", ("pending", "processing", "uncertain", "annulling"))]
        )
        if abiertos:
            raise UserError(_("Some documents are in progress or unverified. Wait for them to finish before disconnecting."))
        if self.fel_conexion == "cuenta":
            try:
                self._fel_llamar("DELETE", "/v1/odoo/token", espera=30)
            except FelcoreError as e:
                if e.status != 401:  # 401: el token ya estaba revocado
                    raise UserError(e.mensaje) from e
        self._fel_guardar_establecimientos({})
        self.sudo().write({
            "fel_token": False, "fel_conexion": False, "fel_nit": False, "fel_emisor": False,
            "fel_sandbox": False, "fel_activo": False, "fel_plan": False, "fel_funciones": False, "fel_url_planes": False,
        })

    def _fel_actualizar_token(self):
        """Por token solo se conocen los establecimientos, no el plan."""
        try:
            d = self._fel_llamar("POST", "/fel/establecimientos", {"nit": self.fel_nit}, espera=30)["data"]
        except FelcoreError as e:
            raise UserError(e.mensaje) from e
        nombres = {int(e["numero"]): e.get("nombre") for e in d.get("establecimientos") or [] if str(e.get("numero") or "").isdigit()}
        if nombres:  # una respuesta sin establecimientos no borra la lista
            self._fel_guardar_establecimientos(nombres)

    # --- Receptor -------------------------------------------------------
    def _fel_nombre_receptor(self, valor):
        """Nombre registrado en la SAT. UserError si el número no es válido o no hay servicio."""
        self.ensure_one()
        receptor = normalizar(valor)
        if receptor == "CF":
            return "CONSUMIDOR FINAL"
        ident = identificacion(receptor)
        if not ident or not digito_valido(receptor):
            raise UserError(_("Enter a valid NIT or a 13-digit CUI."))
        if not self.fel_conexion:
            raise UserError(_("NIT validation is not available. Connect the company to FELCORE."))
        Consulta = self.env["felcore.consulta"].sudo()
        ahora = fields.Datetime.now()
        previa = Consulta.search(
            [("company_id", "=", self.id), ("receptor", "=", receptor), ("vence", ">", ahora)], limit=1
        )
        if previa:
            if previa.nombre:
                return previa.nombre
            raise UserError(_("SAT did not find this NIT or CUI. Check the number."))
        recientes = Consulta.search_count(
            [("company_id", "=", self.id), ("create_date", ">", ahora - timedelta(minutes=1))]
        )
        if recientes >= 30:
            raise UserError(_("Too many lookups. Try again in a minute."))
        try:
            if self.fel_conexion == "cuenta":
                r = self._fel_llamar("POST", "/v1/odoo/receptores/nombre", ident, espera=60)
            else:
                r = self._fel_llamar("POST", "/fel/nombre-receptor", dict(ident, nit=self.fel_nit), espera=60)
            nombre = str((r.get("data") or {}).get("nombre") or "").strip()
        except FelcoreError as e:
            if e.status != 404:
                raise UserError(_("The NIT could not be validated right now. %s") % e.mensaje) from e
            nombre = ""
        Consulta.create({
            "company_id": self.id, "receptor": receptor, "nombre": nombre,
            "vence": ahora + (timedelta(hours=24) if nombre else timedelta(minutes=10)),
        })
        if not nombre:
            # La tienda web captura este error, así que ahí la caché negativa sí se guarda.
            raise UserError(_("SAT did not find this NIT or CUI. Check the number."))
        return nombre


class FelcoreEstablecimiento(models.Model):
    _name = "felcore.establecimiento"
    _description = "SAT establishment"
    _order = "numero"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade", index=True)
    numero = fields.Integer(required=True)
    name = fields.Char(required=True)


class FelcoreConsulta(models.Model):
    _name = "felcore.consulta"
    _description = "SAT name cache"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade", index=True)
    receptor = fields.Char(required=True, index=True)
    nombre = fields.Char()
    vence = fields.Datetime(required=True)

    @api.autovacuum
    def _gc(self):
        self.search([("vence", "<", fields.Datetime.now())], limit=10000).unlink()
