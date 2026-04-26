"""
Herramientas de consulta a Odoo para el chat terminal.
Todas son read-only. Cada función retorna datos JSON-serializables.
Al final del archivo se definen TOOLS_SCHEMA (para OpenAI) y TOOLS_IMPL (dispatch).
"""
import json
from datetime import datetime, timedelta
from odoo_client import OdooClient

# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _fecha_desde(dias: int) -> str:
    """Retorna una fecha ISO como 'YYYY-MM-DD HH:MM:SS' para filtrar en Odoo."""
    return (datetime.now() - timedelta(days=dias)).strftime('%Y-%m-%d %H:%M:%S')

def _state_label(state: str) -> str:
    labels = {
        'draft': 'Borrador', 'sent': 'Enviado', 'sale': 'Confirmado',
        'done': 'Bloqueado', 'cancel': 'Cancelado',
        'purchase': 'Orden de Compra', 'confirmed': 'Confirmado',
        'posted': 'Publicada', 'paid': 'Pagada', 'not_paid': 'Impaga',
        'partial': 'Pago parcial',
    }
    return labels.get(state, state)

def _partner_name(val) -> str:
    if isinstance(val, list) and len(val) >= 2:
        return val[1]
    return str(val) if val else ''

def _categ_name(val) -> str:
    return _partner_name(val)


# ---------------------------------------------------------------------------
# VENTAS / CLIENTES
# ---------------------------------------------------------------------------

def buscar_ventas(odoo: OdooClient, estado: str = None, cliente: str = None,
                  desde_dias: int = None, limit: int = 10) -> dict:
    """Lista pedidos de venta con filtros opcionales."""
    domain = []
    if estado:
        domain.append(['state', '=', estado])
    if cliente:
        domain.append(['partner_id.name', 'ilike', cliente])
    if desde_dias:
        domain.append(['date_order', '>=', _fecha_desde(desde_dias)])

    records = odoo.search_read(
        'sale.order', domain,
        ['name', 'partner_id', 'date_order', 'amount_total', 'state'],
        limit=limit, order='date_order desc'
    )
    for r in records:
        r['state_label'] = _state_label(r['state'])
        r['cliente'] = _partner_name(r.get('partner_id'))
        r.pop('partner_id', None)
    return {'ventas': records, 'total': len(records)}


def detalle_venta(odoo: OdooClient, numero_pedido: str) -> dict:
    """Retorna el detalle completo de una orden de venta, incluyendo sus líneas."""
    orders = odoo.search_read(
        'sale.order', [['name', '=', numero_pedido.upper()]],
        ['id', 'name', 'partner_id', 'date_order', 'amount_untaxed',
         'amount_tax', 'amount_total', 'state', 'note'],
        limit=1
    )
    if not orders:
        return {'error': f'No se encontró el pedido "{numero_pedido}"'}

    order = orders[0]
    order['state_label'] = _state_label(order['state'])
    order['cliente'] = _partner_name(order.pop('partner_id', None))

    lines = odoo.search_read(
        'sale.order.line', [['order_id', '=', order['id']]],
        ['product_id', 'name', 'product_uom_qty', 'price_unit', 'price_subtotal'],
        limit=50
    )
    for l in lines:
        l['producto'] = _partner_name(l.pop('product_id', None))

    order['lineas'] = lines
    return order


def buscar_clientes(odoo: OdooClient, nombre: str = None, limit: int = 10) -> dict:
    """Lista clientes registrados en Odoo."""
    domain = [['customer_rank', '>', 0]]
    if nombre:
        domain.append(['name', 'ilike', nombre])

    records = odoo.search_read(
        'res.partner', domain,
        ['name', 'email', 'phone', 'city', 'customer_rank'],
        limit=limit, order='name asc'
    )
    return {'clientes': records, 'total': len(records)}


def top_clientes(odoo: OdooClient, desde_dias: int = 30, limit: int = 5) -> dict:
    """Retorna los clientes con mayor volumen de compra en el período dado."""
    domain = [
        ['state', 'in', ['sale', 'done']],
        ['date_order', '>=', _fecha_desde(desde_dias)]
    ]
    orders = odoo.search_read(
        'sale.order', domain,
        ['partner_id', 'amount_total'],
        limit=500, order='date_order desc'
    )
    totales: dict = {}
    for o in orders:
        name = _partner_name(o.get('partner_id'))
        totales[name] = totales.get(name, 0) + (o.get('amount_total') or 0)

    ranking = sorted(totales.items(), key=lambda x: x[1], reverse=True)[:limit]
    return {
        'periodo_dias': desde_dias,
        'top': [{'cliente': n, 'total_ars': round(t, 2)} for n, t in ranking]
    }


# ---------------------------------------------------------------------------
# STOCK / INVENTARIO
# ---------------------------------------------------------------------------

def buscar_productos(odoo: OdooClient, nombre: str = None, limit: int = 10) -> dict:
    """Lista productos con precio y stock disponible."""
    domain = [['active', '=', True], ['sale_ok', '=', True]]
    if nombre:
        domain.append(['name', 'ilike', nombre])

    records = odoo.search_read(
        'product.template', domain,
        ['name', 'list_price', 'categ_id', 'qty_available', 'description_sale'],
        limit=limit, order='name asc'
    )
    for r in records:
        r['categoria'] = _categ_name(r.pop('categ_id', None))
    return {'productos': records, 'total': len(records)}


def stock_bajo(odoo: OdooClient, umbral: float = 5, limit: int = 20) -> dict:
    """Lista productos cuyo stock disponible es igual o menor al umbral."""
    records = odoo.search_read(
        'product.template',
        [['active', '=', True], ['sale_ok', '=', True],
         ['qty_available', '<=', umbral]],
        ['name', 'qty_available', 'list_price', 'categ_id'],
        limit=limit, order='qty_available asc'
    )
    for r in records:
        r['categoria'] = _categ_name(r.pop('categ_id', None))
    return {
        'umbral': umbral,
        'productos_con_stock_bajo': records,
        'total': len(records)
    }


def top_productos_vendidos(odoo: OdooClient, desde_dias: int = 30, limit: int = 10) -> dict:
    """Retorna los productos más vendidos en el período dado (por cantidad)."""
    lines = odoo.search_read(
        'sale.order.line',
        [['order_id.state', 'in', ['sale', 'done']],
         ['order_id.date_order', '>=', _fecha_desde(desde_dias)]],
        ['product_id', 'product_uom_qty', 'price_subtotal'],
        limit=1000
    )
    totales: dict = {}
    ingresos: dict = {}
    for l in lines:
        name = _partner_name(l.get('product_id'))
        totales[name] = totales.get(name, 0) + (l.get('product_uom_qty') or 0)
        ingresos[name] = ingresos.get(name, 0) + (l.get('price_subtotal') or 0)

    ranking = sorted(totales.items(), key=lambda x: x[1], reverse=True)[:limit]
    return {
        'periodo_dias': desde_dias,
        'top': [
            {'producto': n, 'cantidad_vendida': round(q, 2),
             'ingresos_ars': round(ingresos.get(n, 0), 2)}
            for n, q in ranking
        ]
    }


# ---------------------------------------------------------------------------
# COMPRAS / PROVEEDORES
# ---------------------------------------------------------------------------

def buscar_compras(odoo: OdooClient, estado: str = None,
                   proveedor: str = None, limit: int = 10) -> dict:
    """Lista órdenes de compra."""
    domain = []
    if estado:
        domain.append(['state', '=', estado])
    if proveedor:
        domain.append(['partner_id.name', 'ilike', proveedor])

    records = odoo.search_read(
        'purchase.order', domain,
        ['name', 'partner_id', 'date_order', 'amount_total', 'state'],
        limit=limit, order='date_order desc'
    )
    for r in records:
        r['state_label'] = _state_label(r['state'])
        r['proveedor'] = _partner_name(r.pop('partner_id', None))
    return {'compras': records, 'total': len(records)}


def buscar_proveedores(odoo: OdooClient, nombre: str = None, limit: int = 10) -> dict:
    """Lista proveedores registrados en Odoo."""
    domain = [['supplier_rank', '>', 0]]
    if nombre:
        domain.append(['name', 'ilike', nombre])

    records = odoo.search_read(
        'res.partner', domain,
        ['name', 'email', 'phone', 'city', 'supplier_rank'],
        limit=limit, order='name asc'
    )
    return {'proveedores': records, 'total': len(records)}


# ---------------------------------------------------------------------------
# CONTABILIDAD / FINANZAS
# ---------------------------------------------------------------------------

def buscar_facturas(odoo: OdooClient, tipo: str = 'out_invoice',
                    estado: str = None, pagada: bool = None, limit: int = 10) -> dict:
    """Lista facturas de venta (out_invoice) o compra (in_invoice)."""
    domain = [['move_type', '=', tipo]]
    if estado:
        domain.append(['state', '=', estado])
    if pagada is True:
        domain.append(['payment_state', '=', 'paid'])
    elif pagada is False:
        domain.append(['payment_state', 'in', ['not_paid', 'partial']])

    records = odoo.search_read(
        'account.move', domain,
        ['name', 'partner_id', 'invoice_date', 'amount_total',
         'state', 'payment_state'],
        limit=limit, order='invoice_date desc'
    )
    for r in records:
        r['state_label'] = _state_label(r['state'])
        r['pago_label'] = _state_label(r.get('payment_state', ''))
        r['contraparte'] = _partner_name(r.pop('partner_id', None))
    return {'facturas': records, 'total': len(records)}


def resumen_financiero(odoo: OdooClient, desde_dias: int = 30) -> dict:
    """Resumen financiero: facturación, cobros y deuda pendiente."""
    fecha = _fecha_desde(desde_dias)

    # Facturas de venta posteadas en el período
    facturas_venta = odoo.search_read(
        'account.move',
        [['move_type', '=', 'out_invoice'], ['state', '=', 'posted'],
         ['invoice_date', '>=', fecha[:10]]],
        ['amount_total', 'payment_state'], limit=500
    )
    total_facturado = sum(r.get('amount_total', 0) for r in facturas_venta)
    total_cobrado   = sum(r.get('amount_total', 0) for r in facturas_venta
                         if r.get('payment_state') == 'paid')
    por_cobrar      = sum(r.get('amount_total', 0) for r in facturas_venta
                         if r.get('payment_state') in ('not_paid', 'partial'))

    # Facturas de compra posteadas pendientes de pago (sin filtro de fecha para deuda total)
    facturas_compra = odoo.search_read(
        'account.move',
        [['move_type', '=', 'in_invoice'], ['state', '=', 'posted'],
         ['payment_state', 'in', ['not_paid', 'partial']]],
        ['amount_total'], limit=500
    )
    por_pagar = sum(r.get('amount_total', 0) for r in facturas_compra)

    # Ventas confirmadas en el período
    ventas = odoo.search_read(
        'sale.order',
        [['state', 'in', ['sale', 'done']],
         ['date_order', '>=', fecha]],
        ['amount_total'], limit=500
    )
    total_ventas = sum(r.get('amount_total', 0) for r in ventas)

    return {
        'periodo_dias': desde_dias,
        'ventas_confirmadas_ars': round(total_ventas, 2),
        'cantidad_ventas': len(ventas),
        'facturado_ars': round(total_facturado, 2),
        'cobrado_ars': round(total_cobrado, 2),
        'por_cobrar_ars': round(por_cobrar, 2),
        'por_pagar_proveedores_ars': round(por_pagar, 2),
        'cantidad_facturas_venta': len(facturas_venta),
    }


# ---------------------------------------------------------------------------
# OpenAI tool schemas
# ---------------------------------------------------------------------------

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "buscar_ventas",
            "description": "Lista pedidos de venta de Odoo. Puede filtrar por estado (draft/sale/done/cancel), nombre de cliente y rango de días.",
            "parameters": {
                "type": "object",
                "properties": {
                    "estado":      {"type": "string", "description": "Estado del pedido: draft, sale, done, cancel"},
                    "cliente":     {"type": "string", "description": "Nombre o parte del nombre del cliente"},
                    "desde_dias":  {"type": "integer", "description": "Últimos N días a consultar (ej: 7, 30)"},
                    "limit":       {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "detalle_venta",
            "description": "Retorna el detalle completo de una orden de venta (productos, cantidades, precios, total) dado su número, ej: S00008.",
            "parameters": {
                "type": "object",
                "properties": {
                    "numero_pedido": {"type": "string", "description": "Número del pedido, ej: S00008"},
                },
                "required": ["numero_pedido"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_clientes",
            "description": "Lista clientes registrados en Odoo con datos de contacto.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre o parte del nombre del cliente"},
                    "limit":  {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "top_clientes",
            "description": "Retorna los clientes con mayor volumen de compra en los últimos N días.",
            "parameters": {
                "type": "object",
                "properties": {
                    "desde_dias": {"type": "integer", "description": "Período en días (default 30)"},
                    "limit":      {"type": "integer", "description": "Cantidad de clientes a listar (default 5)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_productos",
            "description": "Lista productos del catálogo con precio de venta y stock disponible.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre o parte del nombre del producto"},
                    "limit":  {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stock_bajo",
            "description": "Lista productos cuyo stock disponible es menor o igual al umbral dado. Útil para detectar qué hay que reponer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "umbral": {"type": "number", "description": "Cantidad mínima de stock (default 5)"},
                    "limit":  {"type": "integer", "description": "Máximo de resultados (default 20)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "top_productos_vendidos",
            "description": "Retorna los productos más vendidos (por cantidad) en los últimos N días, con sus ingresos.",
            "parameters": {
                "type": "object",
                "properties": {
                    "desde_dias": {"type": "integer", "description": "Período en días (default 30)"},
                    "limit":      {"type": "integer", "description": "Cantidad de productos a listar (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_compras",
            "description": "Lista órdenes de compra a proveedores. Puede filtrar por estado (draft/purchase/done/cancel) y nombre de proveedor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "estado":    {"type": "string", "description": "Estado: draft, purchase (confirmada), done, cancel"},
                    "proveedor": {"type": "string", "description": "Nombre o parte del nombre del proveedor"},
                    "limit":     {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_proveedores",
            "description": "Lista proveedores registrados en Odoo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre o parte del nombre del proveedor"},
                    "limit":  {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_facturas",
            "description": "Lista facturas de venta (tipo=out_invoice) o compra (tipo=in_invoice). Puede filtrar por estado de pago.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tipo":   {"type": "string", "description": "out_invoice (venta) o in_invoice (compra). Default: out_invoice"},
                    "estado": {"type": "string", "description": "Estado contable: draft, posted, cancel"},
                    "pagada": {"type": "boolean", "description": "true=pagadas, false=impagas/pendientes. Omitir para todas."},
                    "limit":  {"type": "integer", "description": "Máximo de resultados (default 10)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resumen_financiero",
            "description": "Resumen financiero del negocio: total facturado, cobrado, por cobrar (clientes) y por pagar (proveedores) en los últimos N días.",
            "parameters": {
                "type": "object",
                "properties": {
                    "desde_dias": {"type": "integer", "description": "Período en días (default 30)"},
                },
            },
        },
    },
]

# Dispatch: nombre de tool → función Python
TOOLS_IMPL = {
    "buscar_ventas":         buscar_ventas,
    "detalle_venta":         detalle_venta,
    "buscar_clientes":       buscar_clientes,
    "top_clientes":          top_clientes,
    "buscar_productos":      buscar_productos,
    "stock_bajo":            stock_bajo,
    "top_productos_vendidos": top_productos_vendidos,
    "buscar_compras":        buscar_compras,
    "buscar_proveedores":    buscar_proveedores,
    "buscar_facturas":       buscar_facturas,
    "resumen_financiero":    resumen_financiero,
}
