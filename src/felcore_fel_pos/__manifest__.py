{
    "name": "Guatemala FEL - Point of Sale",
    "version": "@ODOO@.1.0.0",
    "summary": "NIT/CUI at the register and FEL invoice for every sale",
    "category": "Accounting/Localizations",
    "author": "FELCORE",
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
