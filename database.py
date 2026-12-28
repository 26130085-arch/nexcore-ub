import json
import sqlite3
import time
from typing import Any, Dict, List
from config import DB_PATH, DEFAULT_CHAT_MODEL, DEFAULT_LIVE_MODEL, PRESETS


DEFAULT_PROFILE: Dict[str, Any] = {
    "assistant_name": "Elisa",
    "user_name": "",
    "user_about": "",
    "voice": "Aoede",
    "preset": "jarvis_charismatic",
    "warmth": 80,
    "humor": 60,
    "verbosity": 35,
    "language": "Español",
    "custom_instructions": "",
    "live_model": DEFAULT_LIVE_MODEL,
    "chat_model": DEFAULT_CHAT_MODEL,
}


class NexCoreDatabase:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def get_profile(self) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'profile'").fetchone()
            if not row:
                return dict(DEFAULT_PROFILE)
            try:
                saved = json.loads(row["value"])
                merged = dict(DEFAULT_PROFILE)
                merged.update(saved)
                return merged
            except Exception:
                return dict(DEFAULT_PROFILE)

    def save_profile(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = self.get_profile()
        for k, v in patch.items():
            if k in DEFAULT_PROFILE and v is not None:
                current[k] = v
        if not str(current.get("assistant_name", "")).strip():
            current["assistant_name"] = "Elisa"
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('profile', ?)",
                (json.dumps(current, ensure_ascii=False),),
            )
            conn.commit()
        return current

    def list_memories(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, fact, created_at FROM memories ORDER BY id DESC LIMIT 50"
            ).fetchall()
            return [dict(r) for r in rows]

    def add_memory(self, fact: str) -> Dict[str, Any]:
        clean = fact.strip()
        ts = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO memories (fact, created_at) VALUES (?, ?)", (clean, ts)
            )
            conn.commit()
            return {"id": cur.lastrowid, "fact": clean, "created_at": ts}

    def delete_memory(self, memory_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            conn.commit()
            return cur.rowcount > 0

    def list_notes(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM notes ORDER BY id DESC LIMIT 30"
            ).fetchall()
            return [dict(r) for r in rows]

    def add_note(self, title: str, content: str) -> Dict[str, Any]:
        ts = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
                (title.strip() or "Nota", content.strip(), ts),
            )
            conn.commit()
            return {"id": cur.lastrowid, "title": title, "content": content, "created_at": ts}

    def delete_note(self, note_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            conn.commit()
            return cur.rowcount > 0

    def build_system_prompt(self, role: str = "owner", pc_online: bool = False) -> str:
        p = self.get_profile()
        preset_info = PRESETS.get(p["preset"], PRESETS["jarvis_charismatic"])
        warmth = int(p.get("warmth", 80))
        humor = int(p.get("humor", 60))
        verbosity = int(p.get("verbosity", 35))

        tone_desc = (
            "muy cálida, amable y cercana"
            if warmth >= 75
            else "equilibrada y cordial"
            if warmth >= 45
            else "formal, serena y profesional"
        )
        humor_desc = (
            "con buen humor, carisma y ocurrencias simpáticas"
            if humor >= 75
            else "con un toque sutil de carisma e ingenio elegante"
            if humor >= 40
            else "seria y enfocada"
        )
        length_desc = (
            "Responde de forma ágil y concisa (1 a 3 frases salvo que pidan detalle o pasos)."
            if verbosity <= 35
            else "Responde con un nivel de detalle equilibrado."
            if verbosity <= 70
            else "Da explicaciones completas y detalladas."
        )

        lines = [
            f"Tu nombre es {p['assistant_name']} y operas en la plataforma NexCore.",
            preset_info["prompt"],
            f"Idioma principal: {p['language']}.",
            f"Estilo: sé {tone_desc}, {humor_desc}.",
            length_desc,
            "Cuando recibas imágenes o video en vivo de cámara (ingredientes, objetos, pantallas), analízalos con naturalidad y ayuda al instante.",
        ]

        if role == "owner":
            if p.get("user_name"):
                lines.append(f"El dueño de NexCore se llama {p['user_name']}.")
            if p.get("user_about"):
                lines.append(f"Sobre el usuario: {p['user_about']}")
            if p.get("custom_instructions"):
                lines.append(f"Instrucciones personalizadas: {p['custom_instructions']}")
            if pc_online:
                lines.append(
                    "La PC Windows del usuario está CONECTADA en este momento. Puedes usar tus herramientas para abrir apps, ajustar volumen, controlar música/multimedia, ver el estado del sistema, listar archivos o ver la pantalla cuando te lo pidan."
                )
            else:
                lines.append(
                    "La PC Windows del usuario está DESCONECTADA ahora mismo. Si pide controlar su PC, avísale amablemente que su PC no está conectada en este momento."
                )
            mems = self.list_memories()
            if mems:
                lines.append("Recuerdos guardados del usuario:")
                for m in mems[:20]:
                    lines.append(f"- {m['fact']}")
        else:
            lines.append(
                "Estás atendiendo a un usuario invitado de NexCore en modo IA normal. No tienes acceso a la PC del dueño ni a sus recuerdos privados."
            )

        return "\n".join(lines)
