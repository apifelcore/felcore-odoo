{
    "name": "Guatemala FEL - eCommerce",
    "version": "@ODOO@.1.0.0",
    "summary": "NIT/CUI at checkout, SAT name validation and final consumer limit",
    "category": "Accounting/Localizations",
    "author": "FELCORE",
    "license": "LGPL-3",
    "depends": ["felcore_fel_sale", "website_sale"],
    "data": ["views/templates.xml"],
    "assets": {"web.assets_frontend": ["felcore_fel_website/static/src/js/checkout.js"]},
    "auto_install": True,
}
