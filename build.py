#!/usr/bin/env python3
"""Genera los módulos para una versión de Odoo: build.py <16|17|18|19|20> <destino>."""
import re
import shutil
import sys
from pathlib import Path

ABRE = re.compile(r"\[\[(>=|<=|==|<|>)(\d+)\]\]")
OPS = {">=": int.__ge__, "<=": int.__le__, "==": int.__eq__, "<": int.__lt__, ">": int.__gt__}


def convertir(texto, v, sufijo):
    salida, activo, abierto = [], True, False
    for linea in texto.splitlines(keepends=True):
        m = ABRE.search(linea)
        if m:
            if abierto:
                raise ValueError("bloque anidado: " + linea)
            abierto, activo = True, OPS[m[1]](v, int(m[2]))
        elif "[[end]]" in linea:
            abierto, activo = False, True
        elif activo:
            salida.append(linea)
    if abierto:
        raise ValueError("bloque sin cerrar")
    texto = "".join(salida)
    if sufijo == ".xml":
        if v == 16:
            texto = re.sub(r'invisible="[^"]*"\s+x16="([^"]*)"', "attrs=\"{'invisible': \\1}\"", texto)
            texto = re.sub(r'readonly="[^"]*"\s+x16r="([^"]*)"', "attrs=\"{'readonly': \\1}\"", texto)
        texto = re.sub(r'\s+x16r?="[^"]*"', "", texto)
        if v < 18:
            texto = re.sub(r"<(/?)list\b", r"<\1tree", texto).replace("list,form", "tree,form")
    if sufijo == ".py" and v < 18:
        texto = texto.replace("list,form", "tree,form")
    return texto.replace("@ODOO@", f"{v}.0")


def main():
    v, destino = int(sys.argv[1]), Path(sys.argv[2])
    origen = Path(__file__).parent / "src"
    for modulo in sorted(p for p in origen.iterdir() if p.is_dir()):
        salida = destino / modulo.name
        if salida.exists():
            shutil.rmtree(salida)
        for f in modulo.rglob("*"):
            if not f.is_file() or "__pycache__" in f.parts:
                continue
            d = salida / f.relative_to(modulo)
            d.parent.mkdir(parents=True, exist_ok=True)
            if f.suffix in (".py", ".xml", ".js", ".csv", ".sql", ".scss", ".html"):
                try:
                    original = f.read_text()
                    texto = convertir(original, v, f.suffix)
                    if texto.strip() or not original.strip():  # los archivos de otra versión no se copian
                        d.write_text(texto)
                except ValueError as e:
                    sys.exit(f"{f}: {e}")
            else:
                shutil.copy2(f, d)


if __name__ == "__main__":
    main()
