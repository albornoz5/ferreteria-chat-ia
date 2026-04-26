"""
Cliente Odoo read-only para chat_terminal.
Solo expone operaciones de lectura (whitelist estricta).
Lee credenciales desde variables de entorno con fallback a los valores de la demo.
"""
import os
import xmlrpc.client

_READ_METHODS = frozenset({
    'search', 'search_read', 'read', 'search_count',
    'name_search', 'fields_get', 'name_get',
})

_DEFAULTS = {
    'url':  'https://pstest-packcomerciov2.odoo.com',
    'db':   'pstest-packcomerciov2',
    'uid':  2,
    'pass': 'JCA200010',
}


class OdooClient:
    """Wrapper XML-RPC sobre Odoo que solo permite operaciones de lectura."""

    def __init__(self):
        url  = os.getenv('ODOO_URL',  _DEFAULTS['url'])
        db   = os.getenv('ODOO_DB',   _DEFAULTS['db'])
        uid  = int(os.getenv('ODOO_UID', _DEFAULTS['uid']))
        pwd  = os.getenv('ODOO_PASS', _DEFAULTS['pass'])

        self.db  = db
        self.uid = uid
        self.pwd = pwd
        self._models = xmlrpc.client.ServerProxy(
            f'{url}/xmlrpc/2/object', allow_none=True
        )

    def execute_read(self, model: str, method: str, args: list, kwargs: dict = None):
        """
        Ejecuta execute_kw solo si el método está en la whitelist de lectura.
        Lanza ValueError si se intenta cualquier método de escritura.
        """
        if method not in _READ_METHODS:
            raise ValueError(
                f"Método '{method}' no está permitido (solo lectura). "
                f"Métodos permitidos: {sorted(_READ_METHODS)}"
            )
        return self._models.execute_kw(
            self.db, self.uid, self.pwd,
            model, method, args, kwargs or {}
        )

    # --- Helpers de conveniencia ---

    def search_read(self, model: str, domain: list, fields: list,
                    limit: int = 80, order: str = None, offset: int = 0):
        kwargs = {'fields': fields, 'limit': limit, 'offset': offset}
        if order:
            kwargs['order'] = order
        return self.execute_read(model, 'search_read', [domain], kwargs)

    def read(self, model: str, ids: list, fields: list):
        return self.execute_read(model, 'read', [ids], {'fields': fields})

    def search_count(self, model: str, domain: list) -> int:
        return self.execute_read(model, 'search_count', [domain])

    def search(self, model: str, domain: list, limit: int = 80, order: str = None):
        kwargs = {'limit': limit}
        if order:
            kwargs['order'] = order
        return self.execute_read(model, 'search', [domain], kwargs)
