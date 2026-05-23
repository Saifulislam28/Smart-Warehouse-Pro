{

    'name':'Smart Warehouse Pro',
    'version':'1.0',
    'category':'Inventory/Warehouse',
    'summary':'Advanced Warehouse Management with AI-Ready Logic',
    'author':'Saif Ul Islam',
    'license':'LGPL-3',
    'depends': ['base', 'stock', 'mail'], 
   'data': [
        'security/security.xml',        
        'security/ir.model.access.csv',
        'views/warehouse_view.xml',     
        'views/menu_view.xml',          
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
    }