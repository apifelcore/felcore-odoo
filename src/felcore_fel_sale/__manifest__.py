{
    "name": "Guatemala FEL Sales",
    "version": "@ODOO@.1.0.0",
    "summary": "FEL Guatemala for Sales: NIT/CUI on sales orders and automatic invoicing on confirmation or delivery",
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
    "depends": ["felcore_fel", "sale_stock"],
    "data": ["views/sale_views.xml"],
    "auto_install": True,
}
