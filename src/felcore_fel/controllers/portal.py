import base64
import binascii
import re

from odoo import _, fields, http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request
from odoo.tools import consteq

from odoo.addons.portal.controllers.portal import CustomerPortal

# [[<19]]
JSON = "json"
# [[end]]
# [[>=19]]
JSON = "jsonrpc"
# [[end]]


class FelcorePortal(CustomerPortal):
    @http.route("/my/invoices/<int:invoice_id>/fel", type="http", auth="public")
    def fel_pdf(self, invoice_id, access_token=None, **kw):
        """PDF del DTE. Solo el dueño de la factura o quien tenga su enlace."""
        try:
            move = self._document_check_access("account.move", invoice_id, access_token)
        except (AccessError, MissingError):
            return request.redirect("/my")
        doc = move.sudo().fel_document_id
        if not doc.pdf or doc.estado not in ("issued", "annulling", "annulled"):
            return request.not_found()
        return request.make_response(doc._pdf_contenido(), [
            ("Content-Type", "application/pdf"), ("Cache-Control", "private, no-store"),
            ("Content-Disposition", 'inline; filename="%s.pdf"' % doc.autorizacion),
        ])

    def _cambiaria(self, doc_id, token):
        doc = request.env["felcore.document"].sudo().browse(doc_id).exists()
        if (
            not doc or doc.tipo != "FCAM" or doc.estado != "issued" or not doc.token_aceptacion
            or not consteq(doc.token_aceptacion, token)
        ):
            return None
        return doc

    @http.route("/fel/aceptar/<int:doc_id>/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def fel_aceptar(self, doc_id, token, **kw):
        doc = self._cambiaria(doc_id, token)
        if not doc or (not doc.aceptada_el and doc.aceptacion_vence < fields.Datetime.now()):
            return request.render("felcore_fel.aceptacion_vencida")
        return request.render("felcore_fel.aceptacion", {
            "doc": doc, "token": token, "condiciones": doc._abonos(), "company": doc.company_id,
        })

    @http.route("/fel/aceptar/<int:doc_id>/<string:token>/firmar", type=JSON, auth="public", website=True)
    def fel_firmar(self, doc_id, token, dpi=None, firma=None, acepta=False, **kw):
        doc = self._cambiaria(doc_id, token)
        if not doc or doc.aceptacion_vence < fields.Datetime.now():
            return {"error": _("El enlace venció. Solicite uno nuevo a su proveedor.")}
        if doc.aceptada_el:
            return {"error": _("La factura ya fue aceptada.")}
        dpi = re.sub(r"\D", "", str(dpi or ""))
        if len(dpi) != 13:
            return {"error": _("Ingrese los 13 dígitos de su DPI.")}
        if acepta is not True:
            return {"error": _("Marque la casilla para aceptar la factura.")}
        try:
            imagen = base64.b64decode(str(firma or "").split(",")[-1], validate=True)
        except (binascii.Error, ValueError):
            imagen = b""
        if not imagen.startswith(b"\x89PNG") or len(imagen) > 300000:
            return {"error": _("Firme en el recuadro.")}
        try:
            nombre = doc.company_id._fel_nombre_receptor(dpi)
        except UserError as e:
            return {"error": e.args[0]}
        if not doc._aceptar(nombre, dpi, base64.b64encode(imagen).decode(), request.httprequest.remote_addr):
            return {"error": _("La factura ya fue aceptada.")}
        return {"ok": True, "nombre": nombre}
