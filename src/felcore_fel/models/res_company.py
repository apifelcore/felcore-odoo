import logging
import uuid
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .felcore_api import URL, FelcoreError, identificacion, llamar, normalizar

_logger = logging.getLogger(__name__)
INCOTERMS = ["DAP", "DDP", "EXW", "FCA", "CPT", "CIP", "FAS", "FOB", "CFR", "CIF", "DAT", "ZZZ"]

FUNCIONES = {
    "automatica": "emisión automática",
    "correo": "envío por correo",
    "otros_documentos": "facturas cambiarias y notas de crédito",
    "establecimientos": "varios establecimientos",
    "reportes": "resumen mensual",
}


class ResCompany(models.Model):
    _inherit = "res.company"

    fel_conexion = fields.Selection(
        [("cuenta", "Cuenta FELCORE"), ("token", "Token de API")], "Conexión FEL", readonly=True, copy=False
    )
    fel_token = fields.Char("Token FELCORE", groups="base.group_system", copy=False)
    fel_sandbox = fields.Boolean("Modo prueba", readonly=True, copy=False)
    fel_nit = fields.Char("NIT emisor", readonly=True, copy=False)
    fel_emisor = fields.Char("Nombre del emisor", readonly=True, copy=False)
    fel_regimen = fields.Selection(
        [("general", "General"), ("pequeno", "Pequeño contribuyente"), ("otro", "Otro")],
        "Régimen", default="general",
    )
    fel_establecimientos = fields.Text("Establecimientos", readonly=True, copy=False)
    fel_disponibles = fields.Integer("Solicitudes disponibles", readonly=True, copy=False)
    fel_plan = fields.Char("Plan", readonly=True, copy=False)
    # "facturas" más las funciones del plan, separadas por comas. Vacío: sin restricciones.
    fel_funciones = fields.Char(readonly=True, copy=False)
    fel_no_incluye = fields.Char("No incluido en su plan", compute="_compute_fel_no_incluye")
    fel_url_planes = fields.Char(readonly=True, copy=False)
    fel_establecimiento = fields.Integer("Establecimiento principal", default=1)
    fel_activo = fields.Boolean("Facturación FEL activa", copy=False)
    fel_momento = fields.Selection(
        [("publicar", "Al confirmar la factura"), ("pago", "Al quedar pagada"), ("manual", "Solo manualmente")],
        "Momento de emisión", default="publicar", required=True,
    )
    fel_correo = fields.Boolean("Enviar la factura por correo al emitirla", default=True)
    fel_cambiaria = fields.Boolean(
        "Emitir factura cambiaria en ventas al crédito",
        help="Aplica cuando los términos de pago tienen un vencimiento futuro.",
    )
    fel_exportacion = fields.Boolean("Emitir facturas de exportación")
    fel_lugar_expedicion = fields.Char("Lugar de expedición", size=150)
    fel_incoterm = fields.Selection([(i, i) for i in INCOTERMS], "Incoterm", default="DAP")
    fel_nombre_exportador = fields.Char("Nombre del exportador", size=70)
    fel_codigo_exportador = fields.Char("Código del exportador", size=17)
    fel_mensaje_ticket = fields.Char("Mensaje del ticket", default="¡Gracias por su compra!")
    fel_firma = fields.Binary("Firma del emisor")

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
            raise FelcoreError(_("Conecte la compañía con FELCORE."), 401)
        return llamar(self._fel_url(), metodo, ruta, token=token, datos=datos, **kw)

    def _fel_lista(self):
        self.ensure_one()
        return bool(self.fel_activo and self.fel_conexion and self.fel_nit)

    # --- Plan -----------------------------------------------------------
    def _fel_permite(self, funcion):
        self.ensure_one()
        return self.fel_conexion != "cuenta" or not self.fel_funciones or funcion in self.fel_funciones.split(",")

    def _fel_exigir(self, funcion):
        if not self._fel_permite(funcion):
            raise UserError(_("Su plan de FELCORE no incluye: %s. Cambie de plan en FEL Guatemala > Configuración.") % FUNCIONES[funcion])

    @api.depends("fel_conexion", "fel_funciones")
    def _compute_fel_no_incluye(self):
        for company in self:
            company.fel_no_incluye = ", ".join(n for f, n in FUNCIONES.items() if not company._fel_permite(f)) or False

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
            "target": "new", "name": _("Conectar con FELCORE"), "context": {"default_company_id": self.id},
        }

    def action_fel_actualizar(self):
        self.ensure_one()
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
        numeros = [int(e["numero"]) for e in establecimientos if str(e.get("numero") or "").isdigit()]
        if numeros and self.fel_establecimiento not in numeros:
            valores["fel_establecimiento"] = numeros[0]
        self.write(valores)

    def action_fel_desconectar(self):
        self.ensure_one()
        abiertos = self.env["felcore.document"].sudo().search_count(
            [("company_id", "=", self.id), ("estado", "in", ("processing", "uncertain", "annulling"))]
        )
        if abiertos:
            raise UserError(_("Hay documentos en proceso o por verificar. Espere a que terminen antes de desconectar."))
        if self.fel_conexion == "cuenta":
            try:
                self._fel_llamar("DELETE", "/v1/odoo/token", espera=30)
            except FelcoreError as e:
                if e.status != 401:  # 401: el token ya estaba revocado
                    raise UserError(e.mensaje) from e
        self.sudo().write({
            "fel_token": False, "fel_conexion": False, "fel_nit": False, "fel_emisor": False,
            "fel_sandbox": False, "fel_activo": False, "fel_plan": False, "fel_funciones": False, "fel_url_planes": False,
        })

    # --- Receptor -------------------------------------------------------
    def _fel_nombre_receptor(self, valor):
        """Nombre registrado en la SAT. UserError si el número no es válido o no hay servicio."""
        self.ensure_one()
        receptor = normalizar(valor)
        if receptor == "CF":
            return "CONSUMIDOR FINAL"
        ident = identificacion(receptor)
        if not ident:
            raise UserError(_("Ingrese un NIT válido o un CUI de 13 dígitos."))
        if not self.fel_conexion:
            raise UserError(_("La validación de NIT no está disponible. Conecte la compañía con FELCORE."))
        Consulta = self.env["felcore.consulta"].sudo()
        ahora = fields.Datetime.now()
        previa = Consulta.search(
            [("company_id", "=", self.id), ("receptor", "=", receptor), ("vence", ">", ahora)], limit=1
        )
        if previa:
            if previa.nombre:
                return previa.nombre
            raise UserError(_("La SAT no encontró este NIT o CUI. Revise el número."))
        recientes = Consulta.search_count(
            [("company_id", "=", self.id), ("create_date", ">", ahora - timedelta(minutes=1))]
        )
        if recientes >= 30:
            raise UserError(_("Demasiadas consultas. Intente de nuevo en un minuto."))
        try:
            if self.fel_conexion == "cuenta":
                r = self._fel_llamar("POST", "/v1/odoo/receptores/nombre", ident, espera=60)
            else:
                r = self._fel_llamar("POST", "/fel/nombre-receptor", dict(ident, nit=self.fel_nit), espera=60)
            nombre = str((r.get("data") or {}).get("nombre") or "").strip()
        except FelcoreError as e:
            if e.status != 404:
                raise UserError(_("No se pudo validar el NIT en este momento. %s") % e.mensaje) from e
            nombre = ""
        Consulta.create({
            "company_id": self.id, "receptor": receptor, "nombre": nombre,
            "vence": ahora + (timedelta(hours=24) if nombre else timedelta(minutes=10)),
        })
        if not nombre:
            # La tienda web captura este error, así que ahí la caché negativa sí se guarda.
            raise UserError(_("La SAT no encontró este NIT o CUI. Revise el número."))
        return nombre


class FelcoreConsulta(models.Model):
    _name = "felcore.consulta"
    _description = "Caché de nombres de la SAT"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade", index=True)
    receptor = fields.Char(required=True, index=True)
    nombre = fields.Char()
    vence = fields.Datetime(required=True)

    @api.autovacuum
    def _gc(self):
        self.search([("vence", "<", fields.Datetime.now())], limit=10000).unlink()
