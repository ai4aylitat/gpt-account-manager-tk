#!/usr/bin/env python3
"""会话 cookie 存取：处理 ChatGPT /api/auth/session 的会话轮换。

关键：/api/auth/session 每次响应都带新的
  __Secure-next-auth.session-token.0 / .1
如果只用 accessToken 而不写回新 cookie，本地 state.json 会停留在旧版本；
浏览器再用旧 cookie 打开或协议侧与浏览器交替使用，会触发服务端会话失效
（"Your session has expired / Please log in again to continue"）。
"""
import os, re, json, time

_COOKIE_RE = re.compile(
    r"(__Secure-next-auth\.session-token\.\d+|__Host-next-auth\.csrf-token|"
    r"oai-did|oai-client-session-epoch|__Host-unified_session_manifest|"
    r"oai-client-auth-info)=([^;\s,]+)"
)


def load_state(state_path):
    with open(state_path, encoding="utf-8-sig") as f:
        return json.load(f)


def save_state_atomic(state_path, state):
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, state_path)


def cookie_header(state):
    return "; ".join(
        f"{c['name']}={c['value']}" for c in state.get("cookies", [])
        if "chatgpt.com" in c.get("domain", "") or "openai.com" in c.get("domain", "")
    )


def apply_set_cookie(state_path, set_cookie):
    """把响应里的新 session cookie 写回 state.json。返回是否更新。"""
    if not set_cookie:
        return False
    raw = "\n".join(set_cookie) if isinstance(set_cookie, (list, tuple)) else str(set_cookie)
    updates = dict(_COOKIE_RE.findall(raw))
    if not updates:
        return False
    try:
        state = load_state(state_path)
    except Exception:
        return False
    found = set()
    for c in state.get("cookies", []):
        if c.get("name") in updates:
            c["value"] = updates[c["name"]]
            found.add(c["name"])
    for name, value in updates.items():
        if name not in found:
            state.setdefault("cookies", []).append({
                "name": name, "value": value, "domain": ".chatgpt.com",
                "path": "/", "secure": True, "httpOnly": True,
            })
    save_state_atomic(state_path, state)
    return True


def playwright_cookies(state):
    """转成 playwright context.add_cookies() 需要的格式。"""
    out = []
    for c in state.get("cookies", []):
        item = {"name": c["name"], "value": c["value"],
                "domain": c["domain"], "path": c.get("path", "/")}
        if c.get("expires") and c["expires"] > 0:
            item["expires"] = c["expires"]
        for k in ("httpOnly", "secure"):
            if k in c:
                item[k] = c[k]
        if c.get("sameSite") in ("Lax", "Strict", "None"):
            item["sameSite"] = c["sameSite"]
        out.append(item)
    return out
