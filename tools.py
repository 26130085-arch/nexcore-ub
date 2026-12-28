from typing import Any, Dict, List
from database import NexCoreDatabase
from pc_bridge import PCBridgeManager


OWNER_TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "name": "pc_open_app",
        "description": "Abre una aplicación común en la PC Windows del usuario (ej. spotify, chrome, edge, vscode, notepad, calculadora, explorador, discord, whatsapp, configuracion).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Nombre de la aplicación a abrir (ej. spotify, chrome, vscode, calculadora).",
                }
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "pc_open_url",
        "description": "Abre una página web (URL https://...) en el navegador predeterminado de la PC Windows.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "url": {"type": "STRING", "description": "URL completa a abrir (ej. https://youtube.com)."}
            },
            "required": ["url"],
        },
    },
    {
        "name": "pc_set_volume",
        "description": "Ajusta el volumen general de la PC Windows a un porcentaje específico (0 a 100) o activa/desactiva silencio.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "level": {
                    "type": "INTEGER",
                    "description": "Nivel de volumen deseado de 0 a 100.",
                },
                "mute": {
                    "type": "BOOLEAN",
                    "description": "Opcional: true para silenciar, false para quitar silencio.",
                },
            },
        },
    },
    {
        "name": "pc_media_control",
        "description": "Controla la reproducción de música o video en la PC Windows.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "Acción multimedia: 'play_pause', 'next', 'previous' o 'stop'.",
                }
            },
            "required": ["action"],
        },
    },
    {
        "name": "pc_system_status",
        "description": "Consulta el estado actual de la PC Windows (uso de CPU, memoria RAM, batería y hora local).",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "pc_list_files",
        "description": "Lista archivos recientes en una carpeta común de la PC del usuario ('desktop', 'downloads' o 'documents').",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "folder": {
                    "type": "STRING",
                    "description": "Carpeta a revisar: 'desktop', 'downloads' o 'documents'.",
                }
            },
            "required": ["folder"],
        },
    },
    {
        "name": "pc_lock_screen",
        "description": "Bloquea la pantalla de Windows de forma segura. Úsalo solo si el usuario lo pidió explícitamente.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "remember_fact",
        "description": "Guarda un dato importante sobre el usuario en la memoria permanente de NexCore.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "fact": {"type": "STRING", "description": "Dato o preferencia a recordar."}
            },
            "required": ["fact"],
        },
    },
    {
        "name": "save_note",
        "description": "Guarda una nota o recordatorio rápido en NexCore.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {"type": "STRING", "description": "Título corto de la nota."},
                "content": {"type": "STRING", "description": "Contenido de la nota."},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "list_notes",
        "description": "Lee las notas y recordatorios guardados del usuario en NexCore.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]


def get_gemini_tools_for_role(role: str) -> List[Dict[str, Any]]:
    """Only the owner gets PC control and personal memory tools. Guests get pure AI."""
    if role != "owner":
        return []
    return [{"functionDeclarations": OWNER_TOOL_DECLARATIONS}]


async def execute_tool(
    name: str,
    args: Dict[str, Any],
    role: str,
    db: NexCoreDatabase,
    pc_bridge: PCBridgeManager,
) -> Dict[str, Any]:
    if role != "owner":
        return {"ok": False, "error": "Permiso denegado: solo el dueño de NexCore puede usar herramientas."}

    if name == "remember_fact":
        fact = str(args.get("fact", "")).strip()
        if not fact:
            return {"ok": False, "error": "Dato vacío"}
        saved = db.add_memory(fact)
        return {"ok": True, "saved": saved}

    if name == "save_note":
        saved = db.add_note(str(args.get("title", "Nota")), str(args.get("content", "")))
        return {"ok": True, "note": saved}

    if name == "list_notes":
        return {"ok": True, "notes": db.list_notes()}

    pc_action_map = {
        "pc_open_app": "open_app",
        "pc_open_url": "open_url",
        "pc_set_volume": "set_volume",
        "pc_media_control": "media_control",
        "pc_system_status": "system_status",
        "pc_list_files": "list_files",
        "pc_lock_screen": "lock_screen",
    }
    if name in pc_action_map:
        return await pc_bridge.execute_on_pc(pc_action_map[name], args or {})

    return {"ok": False, "error": f"Herramienta desconocida: {name}"}
