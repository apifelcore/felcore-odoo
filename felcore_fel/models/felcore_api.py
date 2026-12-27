"""Cliente HTTP de FELCORE y reglas fiscales sin dependencias de modelos."""
import base64
import json
import logging
import re

import requests

from odoo import _

_logger = logging.getLogger(__name__)

URL = "https://apifelcore.com/api"
ESPERA = 150  # La SAT puede tardar; FELCORE corta antes con 504.
LIMITE_CF = 2500.0


class FelcoreError(Exception):
    """incierto: no se sabe si la SAT emitió. enviado: la solicitud pudo llegar a FELCORE."""

    def __init__(self, mensaje, status=0, incierto=False, codigo=None, enviado=True):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.status = status
        self.incierto = incierto
        self.codigo = codigo
        self.enviado = enviado


def llamar(base, metodo, ruta, token=None, datos=None, clave=None, binario=False, espera=ESPERA, context=None):
    # _() toma el idioma de la variable local context.
    cabeceras = {"Accept": "application/json"}
    if token:
        cabeceras["Authorization"] = "Bearer " + token
    if clave:
        cabeceras["Idempotency-Key"] = clave
    try:
        res = requests.request(
            metodo, base.rstrip("/") + ruta, headers=cabeceras, json=datos,
            timeout=(15, espera), allow_redirects=False,
        )
    except (requests.exceptions.ConnectTimeout, requests.exceptions.SSLError) as e:
        raise FelcoreError(_("Could not connect to FELCORE."), enviado=False) from e
    except requests.exceptions.RequestException as e:
        enviado = "NewConnectionError" not in repr(e) and "NameResolutionError" not in repr(e)
        _logger.warning("FELCORE %s: %s", ruta, type(e).__name__)
        raise FelcoreError(
            _("FELCORE did not respond in time.") if enviado else _("Could not connect to FELCORE."),
            incierto=enviado and metodo == "POST", enviado=enviado,
        ) from e
    if binario and res.ok:
        return res.content
    try:
        cuerpo = res.json() if res.content else {}
    except ValueError:
        cuerpo = {}
    if not isinstance(cuerpo, dict):
        cuerpo = {}
    if 200 <= res.status_code < 300 and cuerpo.get("success") is not False and cuerpo.get("ok") is not False:
        return cuerpo
    error = cuerpo.get("error") if isinstance(cuerpo.get("error"), dict) else {}
    mensaje = error.get("message") or cuerpo.get("message") or _("FELCORE error (%s).") % res.status_code
    detalle = error.get("details") or cuerpo.get("errors") or error.get("errors")
    if isinstance(detalle, dict) and detalle:
        primero = next(iter(detalle.values()))
        mensaje = "%s %s" % (mensaje, primero[0] if isinstance(primero, list) and primero else primero)
    codigo = error.get("code")
    incierto = (
        res.status_code in (500, 502, 503, 504)
        or error.get("resultado_indeterminado") is True
        or codigo in ("sat_result_uncertain", "operation_in_progress")
    )
    raise FelcoreError(str(mensaje)[:500], res.status_code, incierto, codigo)


def normalizar(valor):
    v = re.sub(r"[\s-]", "", str(valor or "").upper())
    return "CF" if v in ("", "CF", "C/F") else v


def identificacion(valor):
    """{'nit_receptor': …} o {'cui_receptor': …}; None si no es NIT ni CUI. CF no identifica a nadie."""
    if re.fullmatch(r"\d{13}", valor):
        return {"cui_receptor": valor}
    if re.fullmatch(r"\d{1,12}K?", valor):
        return {"nit_receptor": valor}
    return None


def digito_valido(valor):
    """Dígito verificador del NIT (módulo 11); un CUI solo se revisa por longitud."""
    if re.fullmatch(r"\d{13}", valor):
        return True
    if not re.fullmatch(r"\d{1,11}[\dK]", valor):
        return False
    cuerpo = valor[:-1]
    digito = -sum(int(d) * (len(cuerpo) + 1 - i) for i, d in enumerate(cuerpo)) % 11
    return valor[-1] == ("K" if digito == 10 else str(digito))


def telefono(valor):
    d = re.sub(r"\D", "", valor or "")
    if len(d) == 8:
        return "502" + d
    return d if 10 <= len(d) <= 15 else None


def xml_certificado(valor):
    """Bytes del XML. Por token llega como texto, en base64 o como una lista JSON con un elemento."""
    texto = str(valor or "").strip()
    try:
        if texto.startswith("["):
            texto = str(json.loads(texto)[0]).strip()
        return texto.encode() if texto.lstrip("\ufeff").startswith("<") else base64.b64decode(texto)
    except (ValueError, IndexError):
        return b""


def tipo_certificado(xml):
    """FACT, FPEQ, FCAM… según el XML certificado."""
    tipo = re.search(rb'DatosGenerales\b[^>]*\bTipo="(\w+)"', xml or b"")
    return tipo.group(1).decode() if tipo else False


def total_items(items):
    return round(sum(i["cantidad"] * i["precio"] - i.get("descuento", 0) for i in items), 2)
