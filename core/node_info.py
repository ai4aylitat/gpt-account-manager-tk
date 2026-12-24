#!/usr/bin/env python3
"""节点信息与迁移提示。

profile 记录创建/使用时的出口节点（IP/国家/城市/时区/代理），
迁移到另一台电脑时提示是否需要切换代理节点，避免 IP 突变触发风控。
"""
import os, json, time, urllib.request

LANG_MAP = {"US": "en-US", "GB": "en-GB", "CA": "en-CA", "AU": "en-AU", "CN": "zh-CN",
            "HK": "zh-HK", "TW": "zh-TW", "JP": "ja-JP", "KR": "ko-KR", "DE": "de-DE",
            "FR": "fr-FR", "SG": "en-SG", "RU": "ru-RU", "IN": "en-IN", "BR": "pt-BR"}


def current_node(proxy="http://127.0.0.1:7897", timeout=15):
    """从代理出口获取当前节点信息。"""
    old = {k: os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
    os.environ["HTTP_PROXY"] = proxy
    os.environ["HTTPS_PROXY"] = proxy
    try:
        with urllib.request.urlopen("https://ipinfo.io/json", timeout=timeout) as r:
            geo = json.load(r)
        geo["lang"] = LANG_MAP.get(geo.get("country", ""), "en-US")
        geo["proxy"] = proxy
        geo["checked_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return geo
    except Exception:
        return {"ip": "", "country": "US", "timezone": "America/Los_Angeles",
                "city": "", "lang": "en-US", "proxy": proxy,
                "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "unreachable": True}
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def migration_hint(saved_node, current):
    """对比档案节点与当前节点，返回迁移/切换提示列表。"""
    saved = saved_node or {}
    cur = current or {}
    hints = []
    if saved.get("unreachable") or cur.get("unreachable"):
        hints.append("节点探测失败，请确认代理可用")
    if saved.get("ip") and cur.get("ip") and saved["ip"] != cur["ip"]:
        hints.append(f"IP 变化：{saved['ip']} ({saved.get('city','?')}, {saved.get('country','?')}) "
                     f"→ {cur['ip']} ({cur.get('city','?')}, {cur.get('country','?')})")
    if saved.get("proxy") and cur.get("proxy") and saved["proxy"] != cur["proxy"]:
        hints.append(f"代理地址变化：{saved['proxy']} → {cur['proxy']}")
    if saved.get("country") and cur.get("country") and saved["country"] != cur["country"]:
        hints.append(f"国家变化：{saved['country']} → {cur['country']}（建议切换回原节点或手动确认）")
    if saved.get("timezone") and cur.get("timezone") and saved["timezone"] != cur["timezone"]:
        hints.append(f"时区变化：{saved['timezone']} → {cur['timezone']}")
    return hints


def format_node(node):
    if not node:
        return "未记录"
    return f"{node.get('ip','?')} | {node.get('city','?')}, {node.get('country','?')} | {node.get('timezone','?')} | {node.get('proxy','?')}"
