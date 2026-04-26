"""
Servidor web para el Chat IA de Ferretería del Centro.
Uso: py web_app.py  →  abre http://localhost:8000 automáticamente
"""
import sys
import os
import json
import threading
import webbrowser

_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _DIR)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_DIR, '.env'))
except ImportError:
    pass

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
from openai import OpenAI

from odoo_client import OdooClient
from odoo_tools import TOOLS_SCHEMA, TOOLS_IMPL

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="Ferretería del Centro — Chat IA", docs_url=None)
_STATIC = os.path.join(_DIR, "static")
os.makedirs(_STATIC, exist_ok=True)

_odoo: OdooClient = None
_openai_client: OpenAI = None

def _get_odoo() -> OdooClient:
    global _odoo
    if _odoo is None:
        _odoo = OdooClient()
    return _odoo

def _get_openai() -> OpenAI:
    global _openai_client
    if _openai_client is None:
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("OPENAI_API_KEY no está configurado en .env")
        _openai_client = OpenAI(api_key=key)
    return _openai_client

DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

SYSTEM_PROMPT = (
    "Sos el asistente de análisis de negocio de Ferretería del Centro, "
    "una ferretería ubicada en Rosario, Argentina. "
    "Tenés acceso de SOLO LECTURA a la base de datos de Odoo de la empresa. "
    "SIEMPRE usá las herramientas disponibles para obtener datos reales antes de responder. "
    "Nunca inventes datos, cifras ni nombres. "
    "Respondé en español argentino, de forma clara y concisa. "
    "Usá tablas o listas markdown cuando haya varios ítems. "
    "Los precios son en pesos argentinos (ARS) — formateá los montos con separadores de miles (ej: $1.250.000). "
    "Si el usuario pide hacer cambios en el sistema (crear, editar, borrar), "
    "explicale amablemente que este asistente es de solo consulta y no puede modificar datos. "
    "Cuando des sugerencias o análisis, basate siempre en los datos reales que obtuviste de Odoo."
)

# ── Pydantic models ───────────────────────────────────────────────────────────

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: List[Message]
    model: Optional[str] = None

# ── Tool execution ────────────────────────────────────────────────────────────

def _run_tool(name: str, arguments: str) -> str:
    fn = TOOLS_IMPL.get(name)
    if not fn:
        return json.dumps({"error": f"Herramienta '{name}' no encontrada"})
    try:
        kwargs = json.loads(arguments) if arguments else {}
        result = fn(_get_odoo(), **kwargs)
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": str(e)})

# ── Chart extraction ──────────────────────────────────────────────────────────

_PALETTE = ["#E67E22", "#2C3E50", "#27AE60", "#E74C3C", "#9B59B6",
            "#1ABC9C", "#F39C12", "#3498DB", "#E91E63", "#00BCD4"]

def _extract_charts(tool_results: list) -> list:
    charts = []
    for tool_name, result_str in tool_results:
        try:
            d = json.loads(result_str)
        except Exception:
            continue
        if "error" in d:
            continue

        # Top clientes → bar chart
        if tool_name == "top_clientes" and d.get("top"):
            items = d["top"]
            charts.append({
                "type": "bar",
                "title": f"Top Clientes — últimos {d.get('periodo_dias', 30)} días",
                "labels": [i["cliente"] for i in items],
                "datasets": [{
                    "label": "Total ARS",
                    "data": [i["total_ars"] for i in items],
                    "backgroundColor": _PALETTE[:len(items)],
                    "borderRadius": 6,
                }],
            })

        # Top productos → horizontal bar
        elif tool_name == "top_productos_vendidos" and d.get("top"):
            items = d["top"]
            charts.append({
                "type": "bar",
                "indexAxis": "y",
                "title": f"Productos más vendidos — últimos {d.get('periodo_dias', 30)} días",
                "labels": [i["producto"] for i in items],
                "datasets": [{
                    "label": "Cantidad vendida",
                    "data": [i["cantidad_vendida"] for i in items],
                    "backgroundColor": "#E67E22",
                    "borderRadius": 4,
                }],
            })

        # Resumen financiero → doughnut
        elif tool_name == "resumen_financiero":
            cobrado    = d.get("cobrado_ars", 0)
            por_cobrar = d.get("por_cobrar_ars", 0)
            por_pagar  = d.get("por_pagar_proveedores_ars", 0)
            if cobrado + por_cobrar + por_pagar > 0:
                charts.append({
                    "type": "doughnut",
                    "title": f"Resumen Financiero — últimos {d.get('periodo_dias', 30)} días",
                    "labels": ["Cobrado ✓", "Por cobrar (clientes)", "Por pagar (proveedores)"],
                    "datasets": [{
                        "data": [cobrado, por_cobrar, por_pagar],
                        "backgroundColor": ["#27AE60", "#E67E22", "#E74C3C"],
                        "borderWidth": 0,
                    }],
                })

        # Stock bajo → horizontal bar rojo
        elif tool_name == "stock_bajo" and d.get("productos_con_stock_bajo"):
            items = d["productos_con_stock_bajo"]
            charts.append({
                "type": "bar",
                "indexAxis": "y",
                "title": f"Productos con Stock Bajo (umbral ≤ {d.get('umbral', 5)} u.)",
                "labels": [i["name"] for i in items],
                "datasets": [{
                    "label": "Stock disponible",
                    "data": [i["qty_available"] for i in items],
                    "backgroundColor": "#E74C3C",
                    "borderRadius": 4,
                }],
            })

        # Ventas → line chart por mes
        elif tool_name == "buscar_ventas" and d.get("ventas"):
            monthly: dict = {}
            for v in d["ventas"]:
                month = str(v.get("date_order", ""))[:7]
                if month:
                    monthly[month] = monthly.get(month, 0) + (v.get("amount_total") or 0)
            if len(monthly) >= 2:
                sm = sorted(monthly.items())
                charts.append({
                    "type": "line",
                    "title": "Evolución de Ventas por Mes",
                    "labels": [m[0] for m in sm],
                    "datasets": [{
                        "label": "Total ARS",
                        "data": [m[1] for m in sm],
                        "borderColor": "#E67E22",
                        "backgroundColor": "rgba(230,126,34,0.12)",
                        "fill": True,
                        "tension": 0.4,
                        "pointBackgroundColor": "#E67E22",
                    }],
                })

        # Facturas → pie por estado de pago
        elif tool_name == "buscar_facturas" and d.get("facturas"):
            states: dict = {}
            for f in d["facturas"]:
                lbl = f.get("pago_label") or f.get("payment_state") or "?"
                states[lbl] = states.get(lbl, 0) + (f.get("amount_total") or 0)
            if len(states) >= 2:
                charts.append({
                    "type": "pie",
                    "title": "Facturas por Estado de Pago",
                    "labels": list(states.keys()),
                    "datasets": [{
                        "data": list(states.values()),
                        "backgroundColor": _PALETTE[:len(states)],
                        "borderWidth": 0,
                    }],
                })

    return charts

# ── API ───────────────────────────────────────────────────────────────────────

@app.get("/api/status")
async def status():
    try:
        count = _get_odoo().search_count("res.partner", [])
        return {"status": "ok", "connected": True, "partners": count}
    except Exception as e:
        return {"status": "error", "connected": False, "detail": str(e)}

@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest):
    try:
        client = _get_openai()
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))

    model = req.model or DEFAULT_MODEL
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in req.messages[-20:]:
        messages.append({"role": m.role, "content": m.content})

    tool_results: list = []

    try:
        while True:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=TOOLS_SCHEMA,
                tool_choice="auto",
            )
            msg = resp.choices[0].message

            if msg.tool_calls:
                messages.append({
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                        for tc in msg.tool_calls
                    ],
                })
                for tc in msg.tool_calls:
                    result = _run_tool(tc.function.name, tc.function.arguments)
                    tool_results.append((tc.function.name, result))
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
                continue

            # De-duplicate tools_used preserving order
            seen = set()
            tools_used = []
            for t in tool_results:
                if t[0] not in seen:
                    seen.add(t[0])
                    tools_used.append(t[0])

            return {
                "reply": msg.content or "",
                "charts": _extract_charts(tool_results),
                "tools_used": tools_used,
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ── Static + SPA routing ──────────────────────────────────────────────────────

app.mount("/static", StaticFiles(directory=_STATIC), name="static")

@app.get("/")
async def root():
    return FileResponse(os.path.join(_STATIC, "index.html"))

# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print()
    print("  🔧  Ferretería del Centro — Chat IA")
    print("  📡  http://localhost:8000")
    print("  Ctrl+C para detener")
    print()
    threading.Timer(1.5, lambda: webbrowser.open("http://localhost:8000")).start()
    uvicorn.run("web_app:app", host="0.0.0.0", port=8000, reload=False, log_level="warning")
