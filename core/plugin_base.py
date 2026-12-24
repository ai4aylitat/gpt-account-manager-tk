#!/usr/bin/env python3
"""账号插件基类与通用 Account 对象。"""
import os, json, time
from abc import ABC, abstractmethod
from datetime import datetime

from .storage import AccountStorage
from .fury_profile import FuryProfile


class Account:
    """通用账号对象：绑定一个 AccountStorage + 插件类型，profile_id 可空。"""

    def __init__(self, account_type, account_id, base=None):
        self.account_type = account_type
        self.account_id = account_id
        self.storage = AccountStorage(account_type, account_id, base=base) if base else AccountStorage(account_type, account_id)
        self.meta = self.storage.meta()
        self.state_path = self.storage.state_path

    @property
    def email(self):
        return self.meta.get("email", self.account_id)

    @property
    def display_name(self):
        return self.meta.get("display_name", self.account_id)

    @property
    def profile_id(self):
        return self.meta.get("profile_id") or None

    @property
    def logged_in(self):
        return os.path.exists(self.state_path)

    @property
    def has_profile(self):
        return bool(self.profile_id and FuryProfile(self.profile_id).exists)

    def set_meta(self, **kwargs):
        self.meta.update(kwargs)
        self.storage.save_meta(self.meta)

    def save_state(self, state):
        self.storage.save_state(state)

    def fury_profile(self):
        if not self.profile_id:
            return None
        return FuryProfile(self.profile_id)

    def bind_profile(self, profile_id):
        self.set_meta(profile_id=profile_id)

    # ---- 通用对话档案 ----
    def list_chats(self):
        return list(self.storage.chats().values())

    def get_chat(self, thread_id):
        return self.storage.chats().get(thread_id)

    def append_message(self, thread_id, role, content):
        chats = self.storage.chats()
        chat = chats.setdefault(thread_id, {
            "thread_id": thread_id, "title": content[:30],
            "created_at": datetime.now().isoformat(), "messages": [],
        })
        chat["messages"].append({"role": role, "content": content, "time": datetime.now().isoformat()})
        chat["updated_at"] = datetime.now().isoformat()
        self.storage.save_chats(chats)

    def save_chat(self, thread_id, messages, title=None):
        chats = self.storage.chats()
        if thread_id not in chats:
            chats[thread_id] = {"thread_id": thread_id, "title": title or "新对话",
                                "created_at": datetime.now().isoformat(), "messages": []}
        chats[thread_id]["messages"] = messages
        chats[thread_id]["updated_at"] = datetime.now().isoformat()
        self.storage.save_chats(chats)

    def delete_chat(self, thread_id):
        chats = self.storage.chats()
        chats.pop(thread_id, None)
        self.storage.save_chats(chats)


class AccountPlugin(ABC):
    """账号类型插件接口。新站点实现此接口并注册即可。"""

    type_id = "base"
    display_name = "Base"
    default_url = "https://chatgpt.com/"
    login_url = "https://auth.openai.com/log-in"
    supports_fury_login = True
    supports_pure_login = False
    supports_protocol_chat = True
    supports_info_probe = False

    @abstractmethod
    def make_account_id(self, identifier):
        """把邮箱/用户名转成稳定的 account_id。"""

    @abstractmethod
    def login_fury(self, account, credentials, profile, log=print):
        """用 Fury 有界面浏览器登录；成功后保存 cookie 并返回 True。"""

    def login_pure(self, account, credentials, log=print):
        """纯协议登录（可选）。"""
        log(f"[{self.display_name}] 纯协议登录未实现，请使用 Fury 登录")
        return False

    @abstractmethod
    def client(self, account, model=None):
        """返回该账号类型的协议客户端。"""

    @abstractmethod
    def chat(self, account, message, thread_id=None, model=None, on_delta=None):
        """发消息并返回 {'thread_id','reply','status'}。"""

    def refresh_models(self, account):
        return []

    def list_models(self, account):
        return account.storage.extra().get("models", [])

    def default_model(self, account):
        models = self.list_models(account)
        return next((m["model"] for m in models if m.get("isDefault")),
                    models[0]["model"] if models else None)

    def refresh_info(self, account):
        return {"ok": False, "error": "not supported"}

    def info(self, account):
        return account.storage.extra().get("info", {})

    def browser_url(self, account, thread_id=None):
        return self.default_url

    def inject_cookies(self, port, account, url=None):
        """打开浏览器后注入 cookie（可选，默认用 session_store）。"""
        from .session_store import load_state, playwright_cookies, save_state_atomic
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                  "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
            os.environ.pop(k, None)
        from playwright.sync_api import sync_playwright
        cookies = playwright_cookies(load_state(account.state_path))
        for _ in range(30):
            time.sleep(1)
            try:
                import urllib.request
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2)
                break
            except Exception:
                continue
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                ctx = browser.contexts[0]
                ctx.add_cookies(cookies)
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                if ("chatgpt.com" in page.url or "auth.openai.com" in page.url or
                        (url and "openai.com" in url)):
                    page.reload(timeout=30000)
                    time.sleep(2)
                    save_state_atomic(account.state_path, ctx.storage_state())
                browser.close()
        except Exception:
            pass
