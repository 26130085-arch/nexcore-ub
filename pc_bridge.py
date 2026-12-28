import asyncio
import time
import uuid
from typing import Any, Dict, Optional
from fastapi import WebSocket


class PCBridgeManager:
    """Maintains the secure reverse WebSocket connection from the owner's Windows PC Agent."""

    def __init__(self) -> None:
        self._agent_ws: Optional[WebSocket] = None
        self._agent_info: Dict[str, Any] = {}
        self._connected_at: Optional[int] = None
        self._pending: Dict[str, asyncio.Future] = {}

    @property
    def is_connected(self) -> bool:
        return self._agent_ws is not None

    def status(self) -> Dict[str, Any]:
        return {
            "connected": self.is_connected,
            "connected_at": self._connected_at,
            "host_info": self._agent_info if self.is_connected else {},
        }

    async def register(self, ws: WebSocket, host_info: Dict[str, Any]) -> None:
        if self._agent_ws is not None:
            try:
                await self._agent_ws.close(code=1000, reason="Replaced by newer PC agent session")
            except Exception:
                pass
        self._agent_ws = ws
        self._agent_info = host_info
        self._connected_at = int(time.time())

    def unregister(self, ws: WebSocket) -> None:
        if self._agent_ws is ws:
            self._agent_ws = None
            self._agent_info = {}
            self._connected_at = None
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_result({"ok": False, "error": "La PC se desconectó durante la acción."})
            self._pending.clear()

    def handle_agent_message(self, data: Dict[str, Any]) -> None:
        req_id = data.get("request_id")
        if req_id and req_id in self._pending:
            fut = self._pending.pop(req_id)
            if not fut.done():
                fut.set_result(data.get("result", {"ok": True}))

    async def execute_on_pc(
        self, action: str, params: Dict[str, Any], timeout_s: float = 15.0
    ) -> Dict[str, Any]:
        if self._agent_ws is None:
            return {
                "ok": False,
                "error": "Tu PC Windows no está conectada al Hub en este momento.",
            }

        req_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[req_id] = fut

        try:
            await self._agent_ws.send_json(
                {"type": "command", "request_id": req_id, "action": action, "params": params}
            )
            return await asyncio.wait_for(fut, timeout=timeout_s)
        except asyncio.TimeoutError:
            self._pending.pop(req_id, None)
            return {"ok": False, "error": f"La PC tardó demasiado en responder a '{action}'."}
        except Exception as exc:
            self._pending.pop(req_id, None)
            return {"ok": False, "error": f"Error enviando orden a la PC: {exc}"}
