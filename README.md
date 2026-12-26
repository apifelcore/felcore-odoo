# FELCORE para Odoo

Facturación electrónica FEL (SAT Guatemala) para Odoo 16, 17, 18, 19 y 20.

- `src/`: código fuente único de los módulos.
- `build.py`: genera la rama de cada versión (`python3 build.py 19 dist/19`).

Marcas que resuelve `build.py`:

- Bloques por versión: una línea con `[[>=18]]` (o `<18`, `==16`…) abre el bloque y otra con `[[end]]` lo cierra. Van dentro de un comentario XML, Python o JS.
- `invisible="expresión" x16="dominio"`: Odoo 16 usa `attrs`; las demás versiones usan la expresión.
- `<list>` y `list,form` pasan a `tree` antes de Odoo 18.

Odoo Apps lee una rama por versión (`16.0` a `20.0`), con los módulos en la raíz. Las genera `./ramas.sh`; no se editan a mano.

`./zips.sh` genera `dist/felcore-odoo-<versión>.zip` con los 4 módulos juntos. Al instalar `felcore_fel`, Odoo activa los complementos cuyas apps ya estén instaladas. En las fichas, `@ODOO@` es la versión (`19.0`).

## Textos

El código está en inglés porque Odoo Apps lo exige en la ficha y las capturas; la traducción va en `i18n/es.po`. Facturas, tickets, correos, la aceptación de cambiarias y lo que se envía a la SAT quedan siempre en español.
