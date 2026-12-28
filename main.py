import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import websockets
from fastapi import FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import GEMINI_API_KEY, GUEST_TOKEN, OWNER_TOKEN, PRESETS, VOICES
from database import NexCoreDatabase
from pc_bridge import PCBridgeManager
from tools import execute_tool, get_gemini_tools_for_role

app = FastAPI(title="NexCore Hub", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

db = NexCoreDatabase()
pc_bridge = PCBridgeManager()
STATIC_DIR = Path(__file__).resolve().parent


def resolve_role(token: Optional[str]) -> str:
    clean = (token or "").strip()
    if clean == OWNER_TOKEN:
        return "owner"
    if GUEST_TOKEN and clean == GUEST_TOKEN:
        return "guest"
    raise HTTPException(status_code=401, detail="Token de NexCore inválido.")


def require_owner(token: Optional[str]) -> str:
    role = resolve_role(token)
    if role != "owner":
        raise HTTPException(status_code=403, detail="Solo el dueño puede hacer esto.")
    return role


def get_active_api_key(override_key: Optional[str] = None) -> str:
    key = (override_key or "").strip() or GEMINI_API_KEY
    if not key:
        raise HTTPException(
            status_code=400,
            detail="Falta GEMINI_API_KEY en el servidor (.env) o en la petición.",
        )
    return key


async def discover_best_models(api_key: str) -> Dict[str, Optional[str]]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=100&key={api_key}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        models = resp.json().get("models", [])

    chat_candidates: List[str] = []
    live_candidates: List[str] = []

    for m in models:
        full_name = m.get("name", "")
        if not full_name.startswith("models/gemini"):
            continue
        short = full_name.removeprefix("models/")
        lower = short.lower()
        methods = set(m.get("supportedGenerationMethods", []))

        if "bidiGenerateContent" in methods:
            live_candidates.append(full_name)

        bad_tokens = ("embedding", "tts", "image", "audio", "live", "robotics", "computer-use", "aqa")
        deprecated = ("1.0", "1.5", "2.0")
        if (
            "generateContent" in methods
            and not any(tok in lower for tok in bad_tokens)
            and not any(dep in lower for dep in deprecated)
            and lower != "gemini-2.5-flash"
        ):
            chat_candidates.append(short)

    chat_priority = [
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash",
        "gemini-3-flash",
        "gemini-flash-latest",
        "gemini-2.5-flash-lite",
    ]
    live_priority = [
        "gemini-3.8-live",
        "gemini-3.1-flash-live-preview",
        "gemini-live-2.5-flash-native-audio",
        "native-audio",
        "live",
    ]

    best_chat = next(
        (c for pref in chat_priority for c in chat_candidates if pref in c.lower()),
        chat_candidates[0] if chat_candidates else None,
    )
    best_live = next(
        (c for pref in live_priority for c in live_candidates if pref in c.lower()),
        live_candidates[0] if live_candidates else None,
    )
    return {"chat_model": best_chat, "live_model": best_live}


class ChatRequest(BaseModel):
    message: str = ""
    image_base64: Optional[str] = None
    history: List[Dict[str, str]] = []
    assistant_name: Optional[str] = None
    system_prompt: Optional[str] = None


class MemoryRequest(BaseModel):
    fact: str


class NoteRequest(BaseModel):
    title: str
    content: str


class PCActionRequest(BaseModel):
    action: str
    params: Dict[str, Any] = {}


@app.get("/")
async def serve_dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    profile = db.get_profile()
    return {
        "status": "ok",
        "service": "NexCore Hub",
        "assistant_name": profile["assistant_name"],
        "voice": profile["voice"],
        "gemini_key_configured": bool(GEMINI_API_KEY),
        "pc_agent": pc_bridge.status(),
    }


@app.get("/api/options")
async def get_options():
    return {"voices": VOICES, "presets": PRESETS}


@app.get("/api/profile")
async def get_profile(x_nexcore_token: Optional[str] = Header(default=None)):
    role = resolve_role(x_nexcore_token)
    profile = db.get_profile()
    if role != "owner":
        return {
            "assistant_name": profile["assistant_name"],
            "voice": profile["voice"],
            "preset": profile["preset"],
            "role": "guest",
        }
    return {**profile, "role": "owner", "pc_agent": pc_bridge.status()}


@app.put("/api/profile")
async def update_profile(
    patch: Dict[str, Any],
    x_nexcore_token: Optional[str] = Header(default=None),
):
    require_owner(x_nexcore_token)
    return db.save_profile(patch)


@app.post("/api/models/discover")
async def api_discover_models(x_nexcore_token: Optional[str] = Header(default=None)):
    require_owner(x_nexcore_token)
    api_key = get_active_api_key()
    discovered = await discover_best_models(api_key)
    patch = {k: v for k, v in discovered.items() if v}
    if patch:
        db.save_profile(patch)
    return {"ok": True, "discovered": discovered}


@app.get("/api/memories")
async def api_list_memories(x_nexcore_token: Optional[str] = Header(default=None)):
    require_owner(x_nexcore_token)
    return {"memories": db.list_memories()}


@app.post("/api/memories")
async def api_add_memory(
    req: MemoryRequest,
    x_nexcore_token: Optional[str] = Header(default=None),
):
    require_owner(x_nexcore_token)
    return db.add_memory(req.fact)


@app.delete("/api/memories/{memory_id}")
async def api_delete_memory(
    memory_id: int,
    x_nexcore_token: Optional[str] = Header(default=None),
):
    require_owner(x_nexcore_token)
    return {"deleted": db.delete_memory(memory_id)}


@app.get("/api/notes")
async def api_list_notes(x_nexcore_token: Optional[str] = Header(default=None)):
    require_owner(x_nexcore_token)
    return {"notes": db.list_notes()}


@app.post("/api/notes")
async def api_add_note(
    req: NoteRequest,
    x_nexcore_token: Optional[str] = Header(default=None),
):
    require_owner(x_nexcore_token)
    return db.add_note(req.title, req.content)


@app.post("/api/pc/action")
async def api_pc_action(
    req: PCActionRequest,
    x_nexcore_token: Optional[str] = Header(default=None),
):
    require_owner(x_nexcore_token)
    return await pc_bridge.execute_on_pc(req.action, req.params)


@app.post("/api/chat")
async def api_chat(
    req: ChatRequest,
    x_nexcore_token: Optional[str] = Header(default=None),
):
    role = resolve_role(x_nexcore_token)
    api_key = get_active_api_key()
    profile = db.get_profile()
    model = str(profile.get("chat_model", "gemini-3.5-flash-lite")).removeprefix("models/")

    contents: List[Dict[str, Any]] = []
    for h in req.history[-12:]:
        contents.append(
            {
                "role": "user" if h.get("role") == "user" else "model",
                "parts": [{"text": h.get("text", "")}],
            }
        )

    user_parts: List[Dict[str, Any]] = []
    if req.image_base64:
        user_parts.append(
            {"inlineData": {"mimeType": "image/jpeg", "data": req.image_base64}}
        )
    user_parts.append({"text": req.message.strip() or "¿Qué ves en esta imagen?"})
    contents.append({"role": "user", "parts": user_parts})

    tools = get_gemini_tools_for_role(role)
    sys_prompt = (
        req.system_prompt.strip()
        if req.system_prompt and req.system_prompt.strip()
        else db.build_system_prompt(role=role, pc_online=pc_bridge.is_connected)
    )

    async def call_gemini(target_model: str, current_contents: List[Dict[str, Any]]) -> Dict[str, Any]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent?key={api_key}"
        payload: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": current_contents,
        }
        if tools:
            payload["tools"] = tools
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 404 or "no longer available" in resp.text.lower():
                discovered = await discover_best_models(api_key)
                better = discovered.get("chat_model")
                if better and better != target_model:
                    db.save_profile({"chat_model": better})
                    retry_url = f"https://generativelanguage.googleapis.com/v1beta/models/{better}:generateContent?key={api_key}"
                    resp = await client.post(retry_url, json=payload)
            if not resp.is_success:
                raise HTTPException(status_code=resp.status_code, detail=resp.text)
            return resp.json()

    executed_tools: List[Dict[str, Any]] = []

    for _ in range(4):
        data = await call_gemini(model, contents)
        candidate = (data.get("candidates") or [{}])[0]
        model_content = candidate.get("content") or {}
        parts = model_content.get("parts") or []

        function_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not function_calls:
            reply_text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
            return {
                "reply": reply_text or "Listo.",
                "assistant_name": req.assistant_name or profile["assistant_name"],
                "tools_used": executed_tools,
                "pc_online": pc_bridge.is_connected,
            }

        contents.append({"role": "model", "parts": parts})
        response_parts = []
        for fc in function_calls:
            fn_name = fc["name"]
            fn_args = fc.get("args") or {}
            tool_res = await execute_tool(fn_name, fn_args, role, db, pc_bridge)
            executed_tools.append({"name": fn_name, "args": fn_args, "result": tool_res})
            response_parts.append(
                {"functionResponse": {"name": fn_name, "response": {"result": tool_res}}}
            )
        contents.append({"role": "user", "parts": response_parts})

    return {"reply": "Acción completada.", "tools_used": executed_tools}


@app.websocket("/ws/pc-agent")
async def ws_pc_agent(ws: WebSocket, token: str = Query(default="")):
    if token.strip() != OWNER_TOKEN:
        await ws.close(code=4401, reason="Unauthorized PC agent")
        return

    await ws.accept()
    host_info: Dict[str, Any] = {}
    try:
        first_msg = await asyncio.wait_for(ws.receive_json(), timeout=10.0)
        host_info = first_msg.get("host_info", {})
        await pc_bridge.register(ws, host_info)
        await ws.send_json({"type": "registered", "status": "online"})

        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
            elif msg.get("type") == "result":
                pc_bridge.handle_agent_message(msg)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        pc_bridge.unregister(ws)


@app.websocket("/ws/live")
async def ws_live_relay(ws: WebSocket, token: str = Query(default="")):
    """
    Unified real-time Gemini Live WebSocket relay for:
    - Android NexCore app (POCO X5 Pro 5G / friends with guest token)
    - Web Dashboard
    - Future ESP32-S3 portable assistant
    Supports live audio, live camera frames, AND real-time Function Calling to Windows PC!
    """
    try:
        role = resolve_role(token)
    except HTTPException:
        await ws.close(code=4401, reason="Invalid NexCore token")
        return

    if not GEMINI_API_KEY:
        await ws.accept()
        await ws.send_json({"type": "error", "message": "Falta GEMINI_API_KEY en el Hub."})
        await ws.close(code=1011)
        return

    await ws.accept()
    profile = db.get_profile()
    voice_name = profile["voice"]
    live_model = str(profile.get("live_model", "models/gemini-3.1-flash-live-preview"))
    sys_prompt = db.build_system_prompt(role=role, pc_online=pc_bridge.is_connected)

    # Allow mobile app to send its own per-device voice & custom personality first
    first_buffered: Optional[Dict[str, Any]] = None
    try:
        raw_first = await asyncio.wait_for(ws.receive_text(), timeout=2.0)
        parsed_first = json.loads(raw_first)
        if parsed_first.get("type") == "config":
            if parsed_first.get("voice"):
                voice_name = str(parsed_first["voice"]).strip()
            if parsed_first.get("system_prompt"):
                sys_prompt = str(parsed_first["system_prompt"]).strip()
            if parsed_first.get("live_model"):
                live_model = str(parsed_first["live_model"]).strip()
        else:
            first_buffered = parsed_first
    except asyncio.TimeoutError:
        pass
    except Exception:
        pass

    if not live_model.startswith("models/"):
        live_model = f"models/{live_model}"

    gemini_url = (
        f"wss://generativelanguage.googleapis.com/ws/"
        f"google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={GEMINI_API_KEY}"
    )

    try:
        async with websockets.connect(gemini_url, max_size=8 * 1024 * 1024) as g_ws:
            setup_payload: Dict[str, Any] = {
                "setup": {
                    "model": live_model,
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {
                                "prebuiltVoiceConfig": {"voiceName": voice_name}
                            }
                        },
                    },
                    "systemInstruction": {
                        "parts": [{"text": sys_prompt}]
                    },
                    "inputAudioTranscription": {},
                    "outputAudioTranscription": {},
                }
            }
            tools = get_gemini_tools_for_role(role)
            if tools:
                setup_payload["setup"]["tools"] = tools

            await g_ws.send(json.dumps(setup_payload))

            async def forward_client_payload(data: Dict[str, Any]) -> None:
                msg_type = data.get("type")
                if msg_type == "audio":
                    await g_ws.send(
                        json.dumps(
                            {
                                "realtimeInput": {
                                    "audio": {
                                        "mimeType": "audio/pcm;rate=16000",
                                        "data": data["data"],
                                    }
                                }
                            }
                        )
                    )
                elif msg_type == "video":
                    await g_ws.send(
                        json.dumps(
                            {
                                "realtimeInput": {
                                    "video": {
                                        "mimeType": "image/jpeg",
                                        "data": data["data"],
                                    }
                                }
                            }
                        )
                    )
                elif msg_type == "text":
                    await g_ws.send(
                        json.dumps(
                            {
                                "clientContent": {
                                    "turns": [
                                        {
                                            "role": "user",
                                            "parts": [{"text": data.get("text", "")}],
                                        }
                                    ],
                                    "turnComplete": True,
                                }
                            }
                        )
                    )

            async def client_to_gemini():
                if first_buffered is not None:
                    await forward_client_payload(first_buffered)
                while True:
                    raw = await ws.receive_text()
                    data = json.loads(raw)
                    await forward_client_payload(data)

            async def gemini_to_client():
                async for raw in g_ws:
                    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                    payload = json.loads(text)

                    # Intercept live tool calls and execute on Windows PC / SQLite!
                    tool_call = payload.get("toolCall")
                    if tool_call and tool_call.get("functionCalls"):
                        fn_responses = []
                        for fc in tool_call["functionCalls"]:
                            fn_name = fc["name"]
                            fn_id = fc.get("id", "")
                            fn_args = fc.get("args") or {}
                            await ws.send_json(
                                {"type": "tool_status", "tool": fn_name, "args": fn_args}
                            )
                            res = await execute_tool(fn_name, fn_args, role, db, pc_bridge)
                            fn_responses.append(
                                {
                                    "id": fn_id,
                                    "name": fn_name,
                                    "response": {"result": res},
                                }
                            )
                        await g_ws.send(
                            json.dumps({"toolResponse": {"functionResponses": fn_responses}})
                        )
                        continue

                    await ws.send_text(text)

            await asyncio.gather(client_to_gemini(), gemini_to_client())
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await ws.send_json({"type": "error", "message": str(exc)})
        except Exception:
            pass
