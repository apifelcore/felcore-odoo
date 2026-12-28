{
    "name": "Guatemala FEL POS",
    "version": "@ODOO@.1.0.0",
    "summary": "FEL Guatemala for Point of Sale: NIT/CUI at the register and an invoice for every sale",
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
    "depends": ["felcore_fel", "point_of_sale"],
    "data": [
        "views/pos_config_views.xml",
        # [[>=20]]
        "receipt/pos_order_receipt.xml",
        # [[end]]
    ],
    "assets": {
        # [[==16]]
        "point_of_sale.assets": ["felcore_fel_pos/static/src/*"],
        # [[end]]
        # [[>=17]]
        "point_of_sale._assets_pos": ["felcore_fel_pos/static/src/*"],
        # [[end]]
    },
    "auto_install": True,
}
