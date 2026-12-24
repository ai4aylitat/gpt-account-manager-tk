#!/usr/bin/env python3
"""Codex 协议客户端：纯 WebSocket JSON-RPC，不依赖浏览器。"""
import os, json, uuid, time, urllib.request


def _import_websocket():
    try:
        import websocket
        return websocket
    except ImportError as e:
        raise RuntimeError(
            "缺少 websocket-client。请用装有依赖的 Python 3.12 运行，或执行: "
            "pip install websocket-client"
        ) from e

PROXY = "http://127.0.0.1:7897"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
WS_URL = "wss://codex-cloud-backend.chatgpt.com/"

CONFIG = {
    "features.guardian_reuse_parent_compaction": True,
    "features.apps_mcp_path_override": True,
    "features.unified_image_budget": True,
    "features.code_mode_tool_description_first": True,
    "features.untrusted_as_tool_output": False,
    "features.image_resize_notice": True,
    "features.code_mode_interrupt": True,
    "features.image_generation": True,
    "features.item_ids": True,
    "features.workspace_dependencies": True,
    "features.write_stdin_approval": True,
    "features.enable_mcp_apps": True,
    "features.realtime_conversation": True,
    "tools.experimental_request_user_input.enabled": False,
    "features.mcp_app_ui": True,
}


class CodexClient:
    """纯协议对话客户端。一个实例对应一个账号。"""

    def __init__(self, state_path, proxy=PROXY):
        self.state_path = state_path
        self.proxy = proxy
        self._state = None
        self._model_cache = None
        self._load_state()

    def _load_state(self):
        with open(self.state_path, encoding="utf-8") as f:
            self._state = json.load(f)

    def refresh_state(self):
        self._load_state()

    def set_models(self, models):
        """注入已持久化的模型列表，避免运行时查询。"""
        self._models_cache = models
        self._model_cache = next((m["model"] for m in models if m.get("isDefault")),
                                 models[0]["model"] if models else None)

    def cached_models(self):
        return getattr(self, "_models_cache", [])

    def _cookie(self):
        return "; ".join(
            f"{c['name']}={c['value']}"
            for c in self._state["cookies"]
            if "chatgpt.com" in c["domain"] or "openai.com" in c["domain"]
        )

    def _get_token(self):
        old = {k: os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
        os.environ["HTTP_PROXY"] = self.proxy
        os.environ["HTTPS_PROXY"] = self.proxy
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": self.proxy, "https": self.proxy})
        )
        rq = urllib.request.Request(
            "https://chatgpt.com/api/auth/session",
            headers={"cookie": self._cookie(), "user-agent": UA, "accept": "*/*"},
        )
        try:
            from core.retry import request_with_retry
            with request_with_retry(op, rq, timeout=30, retries=3) as r:
                token = json.loads(r.read()).get("accessToken")
                # 关键：会话轮换，把新 session-token 写回 state.json
                try:
                    from .session_store import apply_set_cookie
                    apply_set_cookie(self.state_path, r.headers.get_all("Set-Cookie"))
                    self._load_state()
                except Exception:
                    pass
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return token

    def _connect(self):
        token = self._get_token()
        if not token:
            raise RuntimeError("no accessToken — 账号可能已登出")
        os.environ["http_proxy"] = self.proxy
        os.environ["https_proxy"] = self.proxy
        prots = ["codex-app-server", "codex-client.browser",
                 "openai-product-sku.codex", f"openai-bearer.{token}"]
        from core.retry import ws_connect_with_retry
        return ws_connect_with_retry(
            lambda: _import_websocket().create_connection(
                WS_URL, subprotocols=prots,
                header={"Origin": "https://chatgpt.com", "User-Agent": UA},
                timeout=180,
            ),
            retries=3,
        )

    @staticmethod
    def _send(ws, method, params, mid=None):
        mid = mid or str(uuid.uuid4())
        ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        return mid

    def _handshake(self, ws):
        self._send(ws, "initialize", {
            "clientInfo": {"name": "codex-browser", "title": "Codex Browser", "version": "browser"},
            "capabilities": {"experimentalApi": True, "requestAttestation": False},
        }, "__init__")
        for _ in range(20):
            if json.loads(ws.recv()).get("id") == "__init__":
                break
        self._send(ws, "initialized", {})

    def list_models(self):
        ws = self._connect()
        try:
            self._handshake(ws)
            mid = self._send(ws, "model/list", {"includeHidden": False, "cursor": None, "limit": 50})
            for _ in range(30):
                r = json.loads(ws.recv())
                if r.get("id") == mid:
                    return r.get("result", {}).get("data", [])
        finally:
            ws.close()
        return []

    def default_model(self):
        if self._model_cache:
            return self._model_cache
        # 优先用注入的持久化列表
        cached = getattr(self, "_models_cache", None)
        if cached:
            self._model_cache = next((m["model"] for m in cached if m.get("isDefault")),
                                     cached[0]["model"])
            return self._model_cache
        models = self.list_models()
        self._model_cache = next((m["model"] for m in models if m.get("isDefault")),
                                 models[0]["model"] if models else "gpt-6-luna")
        return self._model_cache

    def new_thread(self, model=None, cwd="/workspace"):
        ws = self._connect()
        try:
            self._handshake(ws)
            model = model or self.default_model()
            mid = self._send(ws, "thread/start", {"model": model, "cwd": cwd, "config": CONFIG})
            for _ in range(30):
                r = json.loads(ws.recv())
                if r.get("id") == mid:
                    if "error" in r:
                        raise RuntimeError(json.dumps(r["error"], ensure_ascii=False))
                    return r.get("result", {}).get("thread", {}).get("id")
        finally:
            ws.close()
        raise RuntimeError("thread/start 无响应")

    def list_threads(self, limit=50):
        ws = self._connect()
        try:
            self._handshake(ws)
            mid = self._send(ws, "thread/list", {
                "archived": False, "currentAccountOnly": True,
                "useStateDbOnly": False, "sortKey": "recency",
                "sortDirection": "desc", "cursor": None, "limit": limit,
            })
            for _ in range(30):
                r = json.loads(ws.recv())
                if r.get("id") == mid:
                    return r.get("result", {}).get("data", [])
        finally:
            ws.close()
        return []

    def chat(self, message, thread_id=None, model=None, effort="low", on_delta=None, timeout=180):
        """发送消息并返回回复。thread_id=None 时新建对话。"""
        ws = self._connect()
        try:
            self._handshake(ws)
            model = model or self.default_model()

            if thread_id:
                mid = self._send(ws, "thread/resume", {
                    "threadId": thread_id, "history": None, "path": None,
                    "model": None, "modelProvider": None, "cwd": "/workspace",
                    "excludeTurns": True, "config": CONFIG, "replayPendingItems": True,
                }, f"thread/resume:{thread_id}")
            else:
                mid = self._send(ws, "thread/start", {
                    "model": model, "cwd": "/workspace", "config": CONFIG,
                })

            for _ in range(30):
                r = json.loads(ws.recv())
                if r.get("id") == mid:
                    if "error" in r:
                        raise RuntimeError(json.dumps(r["error"], ensure_ascii=False))
                    t = r.get("result", {}).get("thread", {})
                    thread_id = t.get("id", thread_id)
                    break

            self._send(ws, "turn/addUserMessage", {
                "threadId": thread_id, "disabledPluginIds": [],
                "turnTrigger": "composer", "clientUserMessageId": str(uuid.uuid4()),
                "input": [{"type": "text", "text": message + "\n", "text_elements": []}],
                "cwd": None, "runtimeWorkspaceRoots": None,
                "approvalPolicy": None, "approvalsReviewer": None,
                "sandboxPolicy": None, "permissions": None,
                "model": model, "effort": effort,
                "cyberAccessProgram": "standard", "serviceTier": None,
                "multiAgentMode": "explicitRequestOnly", "summary": "none",
                "outputSchema": None,
                "responsesapiClientMetadata": {
                    "source": "codex", "client_type": "desktop_web",
                    "in_space": "false", "codex_app_used_dictation": "false",
                    "workspace_kind": "projectless",
                },
                "additionalContext": {},
            })

            full, start = "", time.time()
            status = "unknown"
            while time.time() - start < timeout:
                r = json.loads(ws.recv())
                m = r.get("method", "")
                p = r.get("params", {})
                if m == "item/agentMessage/delta":
                    d = p.get("delta", "")
                    full += d
                    if on_delta:
                        on_delta(d)
                elif m == "turn/completed":
                    status = p.get("turn", {}).get("status")
                    break
                elif m == "error":
                    status = "error:" + json.dumps(p, ensure_ascii=False)[:200]
                    break
            return {"thread_id": thread_id, "reply": full, "status": status}
        finally:
            ws.close()
