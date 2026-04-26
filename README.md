# Chat Terminal IA — Ferretería del Centro

Consultas en lenguaje natural sobre la base de datos de Odoo, desde la terminal.
Solo lectura — el asistente nunca modifica datos.

## Instalación

```bash
cd "d:\Claude Proyectos\Packcomercio\chat_terminal"
pip install -r requirements.txt
```

## Configuración

1. Copiá el archivo de ejemplo:
   ```bash
   copy .env.example .env
   ```
2. Abrí `.env` y pegá tu `OPENAI_API_KEY`.  
   Las credenciales de Odoo ya están configuradas.

## Uso

```bash
python chat.py
```

## Comandos

| Comando | Descripción |
|---------|-------------|
| `/help` | Ver ayuda y ejemplos |
| `/reset` | Limpiar el historial de conversación |
| `/modelo gpt-4o` | Cambiar a GPT-4o (más potente, más caro) |
| `/salir` | Cerrar el chat |

## Ejemplos de preguntas

- ¿Cuánto facturé este mes?
- ¿Qué productos tengo con poco stock?
- Mostrame los 5 clientes que más compraron en los últimos 30 días
- Detalle del pedido S00008
- ¿Cuánto me deben los clientes?
- ¿Cuáles son mis productos más vendidos?
- ¿Tengo órdenes de compra pendientes de recibir?
- Dame un resumen del negocio de los últimos 7 días
- Dame sugerencias para mejorar las ventas basándote en los datos actuales
