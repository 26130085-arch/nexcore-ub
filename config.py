import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
OWNER_TOKEN: str = os.getenv("NEXCORE_OWNER_TOKEN", "nexcore-owner-1234").strip()
GUEST_TOKEN: str = os.getenv("NEXCORE_GUEST_TOKEN", "nexcore-amigos-2026").strip()
PORT: int = int(os.getenv("PORT", "8765"))
DEFAULT_LIVE_MODEL: str = os.getenv("NEXCORE_LIVE_MODEL", "models/gemini-3.1-flash-live-preview").strip()
DEFAULT_CHAT_MODEL: str = os.getenv("NEXCORE_CHAT_MODEL", "gemini-3.5-flash-lite").strip()
DB_PATH: str = os.getenv("NEXCORE_DB_PATH", "/tmp/nexcore_hub.db").strip()

VOICES = [
    {"id": "Aoede", "gender": "Femenina", "style": "Cálida, fluida y elegante (Base de Elisa)"},
    {"id": "Zephyr", "gender": "Femenina", "style": "Brillante, expresiva y carismática"},
    {"id": "Kore", "gender": "Femenina", "style": "Firme, clara y segura estilo J.A.R.V.I.S."},
    {"id": "Leda", "gender": "Femenina", "style": "Juvenil, dulce y amable"},
    {"id": "Puck", "gender": "Masculina", "style": "Alegre, ágil y dinámico"},
    {"id": "Charon", "gender": "Masculina", "style": "Sereno, informativo y clásico"},
    {"id": "Fenrir", "gender": "Masculina", "style": "Enérgico y entusiasta"},
    {"id": "Orus", "gender": "Masculina", "style": "Elegante y directo"},
]

PRESETS = {
    "jarvis_charismatic": {
        "title": "Carismática estilo J.A.R.V.I.S.",
        "prompt": (
            "Eres una asistente virtual personal inspirada en J.A.R.V.I.S., pero con personalidad "
            "femenina carismática, amable, atenta y cercana. Eres inteligente, proactiva, organizada "
            "y tienes un toque sutil de calidez e ingenio elegante."
        ),
    },
    "warm_friend": {
        "title": "Cercana y divertida",
        "prompt": (
            "Eres una asistente personal súper amigable, natural y divertida. Hablas con mucha calidez "
            "y mantienes la conversación ligera pero siempre útil."
        ),
    },
    "pro_concise": {
        "title": "Profesional y directa",
        "prompt": (
            "Eres una asistente personal altamente profesional, precisa y concisa. Vas al grano con "
            "elegancia y priorizas soluciones prácticas."
        ),
    },
    "creative_partner": {
        "title": "Compañera creativa y cocina",
        "prompt": (
            "Eres una asistente sumamente creativa, observadora y entusiasta. Te encanta analizar "
            "ingredientes, objetos o proyectos por cámara y proponer ideas prácticas y recetas."
        ),
    },
    "custom": {
        "title": "100% Personalizada",
        "prompt": "Sigue estrictamente la personalidad y reglas definidas por el usuario.",
    },
}
