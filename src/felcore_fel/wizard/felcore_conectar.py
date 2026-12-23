import uuid

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.felcore_api import FelcoreError, llamar, normalizar


class FelcoreConectar(models.TransientModel):
    _name = "felcore.conectar"
    _description = "Conectar con FELCORE"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    paso = fields.Selection([("inicio", "Inicio"), ("emisor", "Emisor"), ("alta", "Alta")], default="inicio")
    metodo = fields.Selection(
        [("cuenta", "Con mi cuenta FELCORE"), ("token", "Con un token de API o de prueba")], default="cuenta", required=True
    )
    acepta = fields.Boolean("Acepto enviar los datos de mis facturas y clientes a FELCORE para certificarlas en la SAT")
    correo = fields.Char("Correo")
    contrasena = fields.Char("Contraseña")
    token_cuenta = fields.Char()
    integrador = fields.Boolean()
    emisor_id = fields.Many2one("felcore.conectar.emisor", "Emisor", domain="[('wizard_id', '=', id)]")
    emisor_ids = fields.One2many("felcore.conectar.emisor", "wizard_id", "Emisores")
    # Token de API
    token = fields.Char("Token")
    token_nit = fields.Char("NIT emisor")
    token_establecimiento = fields.Integer("Establecimiento", default=1)
    token_prueba = fields.Boolean("Es un token de prueba (sandbox)")
    # Alta de un emisor nuevo
    clave_alta = fields.Char()
    plan_id = fields.Many2one("felcore.conectar.plan", "Plan", domain="[('wizard_id', '=', id)]")
    alta_nit = fields.Char("NIT")
    alta_correo = fields.Char("Correo del emisor")
    alta_telefono = fields.Char("Teléfono (8 dígitos)")
    alta_establecimiento = fields.Char("Establecimiento SAT")
    alta_password_fel = fields.Char("Contraseña de firma FEL")
    alta_permisos = fields.Selection(
        [("manual", "Ya asigné los permisos en Agencia Virtual"), ("automatico", "Que FELCORE los asigne por mí")],
        default="manual", string="Permisos en la SAT",
    )
    alta_password_sat = fields.Char("Contraseña de Agencia Virtual")
    alta_codigo_2fa = fields.Char("Código 2FA")

    def _llamar(self, metodo, ruta, datos=None, token=None, **kw):
        try:
            return llamar(self.env["res.company"]._fel_url(), metodo, ruta, token=token or self.token_cuenta, datos=datos, **kw)
        except FelcoreError as e:
            raise UserError(e.mensaje) from e

    def _reabrir(self):
        return {
            "type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form",
            "target": "new", "name": _("Conectar con FELCORE"),
        }

    def action_continuar(self):
        self.ensure_one()
        if not self.acepta:
            raise UserError(_("Acepte el envío de datos a FELCORE para continuar."))
        if self.company_id.fel_conexion:
            raise UserError(_("La compañía ya está conectada. Desconéctela antes de usar otra cuenta."))
        if self.metodo == "token":
            return self._conectar_token()
        r = self._llamar("POST", "/v1/odoo/login", {
            "email": self.correo or "", "password": self.contrasena or "",
            "instance_uuid": self.company_id._fel_instancia(),
        }, espera=30)["data"]
        self.write({"contrasena": False, "token_cuenta": r["access_token"], "integrador": r.get("rol") == "INTEGRATOR"})
        self._cargar_emisores()
        self.paso = "emisor"
        return self._reabrir()

    def _cargar_emisores(self):
        self.emisor_ids.unlink()
        pagina, filas = 1, []
        while True:
            d = self._llamar("GET", "/v1/odoo/clientes?per_page=100&page=%s" % pagina, espera=30)["data"]
            filas += d["clientes"]
            if len(filas) >= d["total"] or not d["clientes"]:
                break
            pagina += 1
        self.env["felcore.conectar.emisor"].create([
            {"wizard_id": self.id, "cliente": c["id"], "name": "%s (%s)" % (c["nombre"], c["nit"])} for c in filas
        ])
        if len(self.emisor_ids) == 1:
            self.emisor_id = self.emisor_ids

    def action_conectar(self):
        self.ensure_one()
        if not self.emisor_id or self.emisor_id.wizard_id != self:
            raise UserError(_("Elija el emisor."))
        r = self._llamar(
            "POST", "/v1/odoo/conexiones", {"company_id": self.company_id.id, "cliente_id": self.emisor_id.cliente}, espera=30
        )["data"]
        company = self.company_id
        company.sudo().write({"fel_conexion": "cuenta", "fel_token": r["access_token"], "fel_sandbox": False})
        company.action_fel_actualizar()
        self._cerrar_cuenta()
        return {"type": "ir.actions.act_window_close"}

    def _cerrar_cuenta(self):
        """El token de la cuenta solo sirve para conectar: se revoca y no se guarda."""
        try:
            llamar(self.env["res.company"]._fel_url(), "DELETE", "/v1/odoo/token", token=self.token_cuenta, espera=15)
        except FelcoreError:
            pass
        self.token_cuenta = False

    def _conectar_token(self):
        nit = normalizar(self.token_nit)
        if not self.token or nit == "CF":
            raise UserError(_("Ingrese el token y el NIT emisor."))
        # Consulta de prueba: confirma el token y el NIT sin emitir nada.
        self._llamar("POST", "/fel/nombre-receptor", {"nit": nit, "nit_receptor": nit if not self.token_prueba else "CF"}, token=self.token.strip(), espera=60)
        self.company_id.sudo().write({
            "fel_conexion": "token", "fel_token": self.token.strip(), "fel_nit": nit,
            "fel_emisor": self.company_id.name, "fel_establecimiento": self.token_establecimiento or 1,
            "fel_sandbox": self.token_prueba, "fel_establecimientos": False, "fel_disponibles": 0,
        })
        self.token = False
        return {"type": "ir.actions.act_window_close"}

    # --- Alta -----------------------------------------------------------
    def action_alta(self):
        self.ensure_one()
        if not self.integrador:
            raise UserError(_("Su cuenta no puede registrar emisores. Pida el alta a su integrador."))
        planes = self._llamar("GET", "/v1/integrador/catalogos", espera=30)["data"]["planes"]
        self.env["felcore.conectar.plan"].search([("wizard_id", "=", self.id)]).unlink()
        self.env["felcore.conectar.plan"].create([
            {"wizard_id": self.id, "plan": p["id"], "name": _("%(plan)s - Q%(precio)s al mes, %(facturas)s facturas", plan=p["nombre"], precio=p["precio"], facturas=p["solicitudes_maximas"])}
            for p in planes
        ])
        self.write({"paso": "alta", "clave_alta": self.clave_alta or str(uuid.uuid4())})
        return self._reabrir()

    def action_registrar(self):
        self.ensure_one()
        if not self.plan_id:
            raise UserError(_("Elija un plan."))
        datos = {
            "nit": normalizar(self.alta_nit), "email": self.alta_correo or "", "telefono": self.alta_telefono or "",
            "password_fel": self.alta_password_fel or "", "plan_id": self.plan_id.plan, "modo": "delegado",
            "permisos": self.alta_permisos, "external_id": "odoo:%s:%s" % (self.company_id._fel_instancia(), self.company_id.id),
        }
        if self.alta_establecimiento:
            datos["establecimiento_numero"] = self.alta_establecimiento
        if self.alta_permisos == "automatico":
            datos["password_sat"] = self.alta_password_sat or ""
            if self.alta_codigo_2fa:
                datos["codigo_2fa"] = self.alta_codigo_2fa
        try:
            r = llamar(
                self.env["res.company"]._fel_url(), "POST", "/v1/integrador/clientes",
                token=self.token_cuenta, datos=datos, clave=self.clave_alta,
            )
        except FelcoreError as e:
            # Rechazo definitivo: el siguiente intento es otra operación. Incierto: conserva la clave.
            if not e.incierto:
                self.clave_alta = str(uuid.uuid4())
                self.env.cr.commit()
            raise UserError(e.mensaje) from e
        self.write({"alta_password_fel": False, "alta_password_sat": False, "alta_codigo_2fa": False, "paso": "emisor"})
        self._cargar_emisores()
        self.emisor_id = self.emisor_ids.filtered(lambda x: x.cliente == r["data"]["id"])[:1]
        return self._reabrir()

    @api.autovacuum
    def _gc_secretos(self):
        self.search([]).write({
            "contrasena": False, "token": False, "token_cuenta": False, "alta_password_fel": False,
            "alta_password_sat": False, "alta_codigo_2fa": False,
        })


class FelcoreConectarEmisor(models.TransientModel):
    _name = "felcore.conectar.emisor"
    _description = "Emisor disponible en FELCORE"

    wizard_id = fields.Many2one("felcore.conectar", required=True, ondelete="cascade")
    cliente = fields.Integer(required=True)
    name = fields.Char()


class FelcoreConectarPlan(models.TransientModel):
    _name = "felcore.conectar.plan"
    _description = "Plan de FELCORE"

    wizard_id = fields.Many2one("felcore.conectar", required=True, ondelete="cascade")
    plan = fields.Integer(required=True)
    name = fields.Char()
