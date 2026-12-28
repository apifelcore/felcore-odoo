{
    "name": "Guatemala FEL Invoicing",
    "version": "@ODOO@.1.2.2",
    "summary": "FEL Guatemala: certify invoices and credit notes with SAT Guatemala through the FELCORE service",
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
    "depends": ["account", "portal"],
    "data": [
        # [[<20]]
        "security/ir.model.access.csv",
        "security/felcore_security.xml",
        # [[end]]
        # [[>=20]]
        "security/ir.access.csv",
        # [[end]]
        "data/cron.xml",
        "data/mail_template.xml",
        "report/felcore_reports.xml",
        "views/felcore_document_views.xml",
        "views/account_move_views.xml",
        "views/res_partner_views.xml",
        "views/res_company_views.xml",
        "views/portal_templates.xml",
        "wizard/felcore_wizard_views.xml",
        "views/menus.xml",
    ],
    "assets": {"web.assets_frontend": ["felcore_fel/static/src/js/aceptacion.js"]},
    "application": True,
}
