{
    "name": "Guatemala FEL eCommerce",
    "version": "@ODOO@.1.0.1",
    "summary": "FEL Guatemala for eCommerce: NIT/CUI at checkout, SAT name validation and final consumer limit",
    "description": """
Requires FELCORE, an external paid service that certifies the documents with SAT (Guatemala's tax authority).
Invoice, customer and issuer data is sent to FELCORE only after a user accepts it when connecting the company.
""",
    "category": "Accounting/Localizations",
    "author": "FELCORE",
    "website": "https://apifelcore.com/plugin/odoo",
    "support": "info@apifelcore.com",
    "images": ["static/description/cover_screenshot.png"],
    "license": "LGPL-3",
    "depends": ["felcore_fel_sale", "website_sale"],
    "data": ["views/templates.xml"],
    "assets": {"web.assets_frontend": ["felcore_fel_website/static/src/js/checkout.js"]},
    "auto_install": True,
}
