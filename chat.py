"""
Chat terminal IA - Ferretería del Centro
Consulta en lenguaje natural sobre la base de datos de Odoo (solo lectura).
Uso: python chat.py
"""
import os
import sys
import json

# Cargar .env si existe (python-dotenv)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from openai import OpenAI
from odoo_client import OdooClient
from odoo_tools import TOOLS_SCHEMA, TOOLS_IMPL

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

DEFAULT_MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o-mini')
MAX_HISTORY_TURNS = 20  # Últimos N pares usuario/asistente en contexto

SYSTEM_PROMPT = """Sos el asistente de análisis de negocio de Ferretería del Centro,
una ferretería ubicada en Rosario, Argentina.

Tenés acceso de **solo lectura** a la base de datos de Odoo de la empresa.
Cuando el usuario pregunta algo sobre ventas, clientes, stock, compras o finanzas,
SIEMPRE usá las herramientas disponibles para obtener datos reales antes de responder.
Nunca inventes datos, cifras o nombres de clientes.

Estilo de respuesta:
- Respondé en español argentino, de manera clara y concisa.
- Cuando sean varios ítems, usá listas o tablas markdown.
- Los precios siempre son en pesos argentinos (ARS). Formateá los montos con separadores de miles.
- Si el usuario pide sugerencias, análisis o recomendaciones, basate en los datos reales
  que obtengas de las herramientas antes de opinar.
- Si el usuario pide hacer alguna acción que modifique datos (crear, borrar, editar),
  explicale que este asistente es de solo consulta y no puede realizar cambios en el sistema.

Empresa:
- Nombre: Ferretería del Centro
- Dirección: Av. Pellegrini 1234, Rosario, Santa Fe
- Teléfono: (0341) 555-0100
- Horario: Lunes a Viernes 8-18hs, Sábados 8-13hs"""

HELP_TEXT = """
Comandos disponibles:
  /help          Mostrar esta ayuda
  /reset         Limpiar el historial de conversación
  /modelo <id>   Cambiar modelo de OpenAI (ej: /modelo gpt-4o)
  /salir         Cerrar el chat

Ejemplos de preguntas:
  - ¿Cuánto facturé este mes?
  - ¿Qué productos tengo con poco stock?
  - Mostrame los 5 clientes que más compraron
  - Detalle del pedido S00008
  - ¿Cuánto me deben los clientes?
  - ¿Cuáles son mis productos más vendidos?
  - ¿Tengo órdenes de compra pendientes?
  - Dame un resumen del negocio de los últimos 7 días
"""

BANNER = """
╔══════════════════════════════════════════════════════╗
║    🔧  Ferretería del Centro — Chat IA (Odoo)  🔧    ║
║         Consultas sobre tu negocio en tiempo real    ║
║              Escribe /help para ver comandos         ║
╚══════════════════════════════════════════════════════╝
"""

# ---------------------------------------------------------------------------
# Utilidades de impresión
# ---------------------------------------------------------------------------

try:
    from rich.console import Console
    from rich.markdown import Markdown
    _console = Console()

    def print_ai(text: str):
        _console.print(Markdown(text))

    def print_info(text: str):
        _console.print(f"[dim]{text}[/dim]")

    def print_error(text: str):
        _console.print(f"[bold red]{text}[/bold red]")

    def print_banner(text: str):
        _console.print(f"[bold yellow]{text}[/bold yellow]")

    def print_tool_call(name: str):
        _console.print(f"[dim italic]  → consultando {name}...[/dim italic]")

except ImportError:
    def print_ai(text: str):    print(text)
    def print_info(text: str):  print(text)
    def print_error(text: str): print(f"ERROR: {text}", file=sys.stderr)
    def print_banner(text: str): print(text)
    def print_tool_call(name: str): print(f"  → consultando {name}...")


# ---------------------------------------------------------------------------
# Ejecución de tool calls
# ---------------------------------------------------------------------------

def run_tool(odoo: OdooClient, name: str, arguments: str) -> str:
    """Ejecuta una tool y retorna el resultado como string JSON."""
    fn = TOOLS_IMPL.get(name)
    if not fn:
        return json.dumps({"error": f"Herramienta '{name}' no encontrada."})

    try:
        kwargs = json.loads(arguments) if arguments else {}
        result = fn(odoo, **kwargs)
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e)})


# ---------------------------------------------------------------------------
# Loop principal
# ---------------------------------------------------------------------------

def main():
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key:
        print_error("Falta OPENAI_API_KEY. Copiá .env.example a .env y completá la clave.")
        sys.exit(1)

    print_banner(BANNER)

    # Inicializar clientes
    try:
        odoo = OdooClient()
        print_info("✓ Conectado a Odoo")
    except Exception as e:
        print_error(f"No se pudo conectar a Odoo: {e}")
        sys.exit(1)

    client = OpenAI(api_key=api_key)
    model  = DEFAULT_MODEL
    history: list = []

    print_info(f"Modelo: {model}  |  Escribe /help para ver los comandos\n")

    while True:
        # Leer input
        try:
            user_input = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_input:
            continue

        # Comandos locales
        if user_input.startswith('/'):
            cmd = user_input.lower()
            if cmd in ('/salir', '/exit', '/quit'):
                print_info("¡Hasta luego!")
                break
            elif cmd == '/reset':
                history = []
                print_info("Historial limpiado.")
                continue
            elif cmd == '/help':
                print_info(HELP_TEXT)
                continue
            elif cmd.startswith('/modelo '):
                model = user_input.split(None, 1)[1].strip()
                print_info(f"Modelo cambiado a: {model}")
                continue
            else:
                print_error(f"Comando desconocido: {user_input}. Escribe /help.")
                continue

        # Agregar mensaje del usuario al historial
        history.append({"role": "user", "content": user_input})

        # Construir messages completos: system + últimos N turnos
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-MAX_HISTORY_TURNS:]

        # Loop de tool calling
        try:
            while True:
                response = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=TOOLS_SCHEMA,
                    tool_choice="auto",
                )
                msg = response.choices[0].message

                # Si hay tool_calls, ejecutarlas y continuar
                if msg.tool_calls:
                    # Agregar el mensaje del asistente con tool_calls al contexto
                    messages.append({
                        "role": "assistant",
                        "content": msg.content,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in msg.tool_calls
                        ],
                    })

                    # Ejecutar cada tool y agregar resultados
                    for tc in msg.tool_calls:
                        print_tool_call(tc.function.name)
                        result = run_tool(odoo, tc.function.name, tc.function.arguments)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": result,
                        })
                    # Volver a llamar al modelo con los resultados
                    continue

                # Sin tool_calls: respuesta final
                answer = msg.content or ""
                print()
                print_ai(answer)
                print()

                # Guardar en historial (solo user + assistant final para no inflar)
                history.append({"role": "assistant", "content": answer})

                # Truncar historial si es muy largo
                if len(history) > MAX_HISTORY_TURNS * 2:
                    history = history[-MAX_HISTORY_TURNS * 2:]

                break

        except KeyboardInterrupt:
            print()
            print_info("(interrumpido)")
        except Exception as e:
            print_error(f"Error al llamar a OpenAI: {e}")


if __name__ == '__main__':
    main()
