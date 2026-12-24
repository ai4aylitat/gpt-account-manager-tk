#!/usr/bin/env python3
"""账号订阅等级 + 额度探测（纯协议，不启动浏览器）。

数据源（均需 cookie 换 accessToken）：
  1. GET /api/auth/session            -> accessToken(JWT) 内含 chatgpt_plan_type
  2. GET /backend-api/accounts/check/v4-2023-04-27
       -> account.plan_type / entitlement.subscription_plan / has_active_subscription / expires_at
  3. GET /backend-api/wham/usage       -> rate_limit.primary_window / secondary_window / credits
"""
import os, json, time, base64, urllib.request, urllib.error

PROXY = "http://127.0.0.1:7897"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
CODEX_UA = "codex_cli_rs/0.76.0 (Debian 13.0.0; x86_64) WindowsTerminal"
SESSION_URL = "https://chatgpt.com/api/auth/session"
CHECK_URL = "https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27"
USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"

PLAN_LABELS = {
    "free": "Free", "plus": "Plus", "pro": "Pro", "team": "Team",
    "business": "Business", "enterprise": "Enterprise", "edu": "Edu",
}


def _cookie_header(state):
    return "; ".join(
        f"{c['name']}={c['value']}" for c in state.get("cookies", [])
        if "chatgpt.com" in c.get("domain", "") or "openai.com" in c.get("domain", "")
    )


def _decode_jwt_claims(token):
    try:
        p = token.split(".")[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p))
    except Exception:
        return {}


def _get(op, url, headers, timeout=30, state_path=None):
    h = {"User-Agent": UA, "Accept": "application/json", **headers}
    try:
        from core.retry import request_with_retry
        r = request_with_retry(op, urllib.request.Request(url, headers=h), timeout=timeout, retries=3)
        if state_path:
            try:
                from .session_store import apply_set_cookie
                apply_set_cookie(state_path, r.headers.get_all("Set-Cookie"))
            except Exception:
                pass
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, body
    except Exception as e:
        return 0, str(e)


def _as_dict(v):
    return v if isinstance(v, dict) else {}


def parse_plan(accounts_check_body, jwt_claims=None):
    """从 accounts/check + JWT claims 提取订阅等级。"""
    jwt_claims = _as_dict(jwt_claims)
    auth = _as_dict(jwt_claims.get("https://api.openai.com/auth"))
    jwt_plan = str(auth.get("chatgpt_plan_type") or "").strip().lower()

    result = {
        "plan_type": jwt_plan,
        "subscription_plan": "",
        "has_active_subscription": False,
        "expires_at": None,
        "renews_at": None,
        "cancels_at": None,
        "billing_period": None,
        "account_id": str(auth.get("chatgpt_account_id") or ""),
        "source": "jwt",
    }
    body = _as_dict(accounts_check_body)
    accounts = _as_dict(body.get("accounts"))
    if not accounts:
        return result

    item = None
    acct_id = result["account_id"]
    if acct_id and isinstance(accounts.get(acct_id), dict):
        item = accounts[acct_id]
    elif isinstance(accounts.get("default"), dict):
        item = accounts["default"]
    else:
        item = next((v for v in accounts.values() if isinstance(v, dict)), None)
    if not isinstance(item, dict):
        return result

    account = _as_dict(item.get("account"))
    entitlement = _as_dict(item.get("entitlement"))
    plan_type = str(account.get("plan_type") or "").strip().lower()
    result.update({
        "plan_type": plan_type or jwt_plan,
        "subscription_plan": str(entitlement.get("subscription_plan") or "").strip(),
        "has_active_subscription": bool(entitlement.get("has_active_subscription")),
        "expires_at": entitlement.get("expires_at"),
        "renews_at": entitlement.get("renews_at"),
        "cancels_at": entitlement.get("cancels_at"),
        "billing_period": entitlement.get("billing_period"),
        "source": "accounts/check",
    })
    return result


def parse_quota(usage_body):
    """解析 wham/usage 的额度信息。"""
    body = _as_dict(usage_body)
    rl = _as_dict(body.get("rate_limit"))

    def window(w):
        w = _as_dict(w)
        if not w:
            return None
        return {
            "used_percent": w.get("used_percent"),
            "limit_window_seconds": w.get("limit_window_seconds"),
            "reset_after_seconds": w.get("reset_after_seconds"),
            "reset_at": w.get("reset_at"),
        }

    credits = _as_dict(body.get("credits"))
    return {
        "plan_type": str(body.get("plan_type") or "").strip().lower(),
        "allowed": rl.get("allowed"),
        "limit_reached": rl.get("limit_reached"),
        "primary_window": window(rl.get("primary_window")),
        "secondary_window": window(rl.get("secondary_window")),
        "credits": {
            "has_credits": credits.get("has_credits"),
            "unlimited": credits.get("unlimited"),
            "overage_limit_reached": credits.get("overage_limit_reached"),
            "balance": credits.get("balance"),
            "approx_local_messages": credits.get("approx_local_messages"),
            "approx_cloud_messages": credits.get("approx_cloud_messages"),
        },
        "spend_control": _as_dict(body.get("spend_control")),
        "rate_limit_reached_type": body.get("rate_limit_reached_type"),
    }


def format_quota(quota):
    """把额度格式化成可读一行。"""
    if not quota:
        return "—"
    parts = []
    for key in ("primary_window", "secondary_window"):
        w = quota.get(key)
        if not w:
            continue
        pct = w.get("used_percent")
        secs = w.get("limit_window_seconds")
        label = _fmt_window(secs)
        parts.append(f"{label}: {pct}%")
    if quota.get("limit_reached"):
        parts.append("LIMIT REACHED")
    credits = quota.get("credits") or {}
    if credits.get("unlimited"):
        parts.append("credits: unlimited")
    elif credits.get("has_credits"):
        parts.append(f"credits: {credits.get('balance')}")
    return " | ".join(parts) if parts else "—"


def _fmt_window(secs):
    try:
        secs = int(secs)
    except Exception:
        return "?"
    if secs % 86400 == 0:
        return f"{secs // 86400}d"
    if secs % 3600 == 0:
        return f"{secs // 3600}h"
    return f"{secs}s"


def plan_label(plan_type):
    return PLAN_LABELS.get(str(plan_type or "").lower(), str(plan_type or "unknown"))


class AccountInfoProbe:
    """用 state.json 的 cookie 探测订阅等级 + 额度。"""

    def __init__(self, state_path, proxy=PROXY):
        self.state_path = state_path
        self.proxy = proxy

    def _opener(self):
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": self.proxy, "https": self.proxy}))

    def fetch(self):
        """返回 {plan, quota, access_token_present, errors}。"""
        state = json.load(open(self.state_path, encoding="utf-8-sig"))
        cookie = _cookie_header(state)
        op = self._opener()
        errors = []

        # 1. session -> accessToken（同步写回轮换后的 session cookie）
        st, body = _get(op, SESSION_URL, {"cookie": cookie}, state_path=self.state_path)
        if st != 200:
            return {"ok": False, "error": f"session HTTP {st}: {body[:200]}", "plan": {}, "quota": {}}
        try:
            sess = json.loads(body)
        except Exception:
            return {"ok": False, "error": "session not JSON", "plan": {}, "quota": {}}
        at = sess.get("accessToken") or ""
        if not at:
            return {"ok": False, "error": "no accessToken (cookie expired?)", "plan": {}, "quota": {}}
        claims = _decode_jwt_claims(at)
        auth = _as_dict(claims.get("https://api.openai.com/auth"))
        acct = str(auth.get("chatgpt_account_id") or "")
        # 用轮换后的最新 cookie 请求后续接口
        cookie = _cookie_header(json.load(open(self.state_path, encoding="utf-8-sig")))

        # 2. accounts/check
        st, body = _get(op, CHECK_URL, {
            "cookie": cookie, "Authorization": f"Bearer {at}",
            "Chatgpt-Account-Id": acct,
        }, state_path=self.state_path)
        check_body = {}
        if st == 200:
            try: check_body = json.loads(body)
            except Exception: errors.append("accounts/check not JSON")
        else:
            errors.append(f"accounts/check HTTP {st}")
        plan = parse_plan(check_body, claims)

        # 3. wham/usage
        st, body = _get(op, USAGE_URL, {
            "cookie": cookie, "Authorization": f"Bearer {at}",
            "Chatgpt-Account-Id": acct, "User-Agent": CODEX_UA,
        }, state_path=self.state_path)
        quota = {}
        if st == 200:
            try: quota = parse_quota(json.loads(body))
            except Exception: errors.append("wham/usage not JSON")
        else:
            errors.append(f"wham/usage HTTP {st}")

        return {"ok": True, "plan": plan, "quota": quota,
                "errors": errors, "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
