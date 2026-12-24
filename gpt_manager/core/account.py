#!/usr/bin/env python3
"""GPT 账号管理：在 FuryProfile 基础上增加登录 + 协议对话 + 模型持久化。"""
import os, json, time
from datetime import datetime

from .fury_profile import FuryProfile, ProfileManager, close_browsers, geo_from_proxy
from .codex_client import CodexClient
from .account_info import AccountInfoProbe, format_quota, plan_label

BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")


class GPTAccount:
    """一个 GPT 账号：Fury 档案 + cookie + 对话 + 模型。"""

    def __init__(self, account_id, base_dir=BASE_DIR):
        self.account_id = account_id
        self.dir = os.path.join(base_dir, account_id)
        self.state_path = os.path.join(self.dir, "state.json")
        self.meta_path = os.path.join(self.dir, "meta.json")
        self.chats_path = os.path.join(self.dir, "chats.json")
        self.models_path = os.path.join(self.dir, "models.json")
        self.info_path = os.path.join(self.dir, "info.json")
        os.makedirs(self.dir, exist_ok=True)
        self._meta = self._load(self.meta_path, {})
        self._chats = self._load(self.chats_path, {})
        self._models = self._load(self.models_path, [])
        self._info = self._load(self.info_path, {})

    @staticmethod
    def _load(path, default):
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8-sig") as f:
                    return json.load(f)
            except Exception:
                pass
        return default

    def _save(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @property
    def logged_in(self):
        return os.path.exists(self.state_path)

    @property
    def email(self):
        return self._meta.get("email", self.account_id)

    @property
    def display_name(self):
        return self._meta.get("display_name", self.account_id)

    def set_meta(self, **kwargs):
        self._meta.update(kwargs)
        self._save(self.meta_path, self._meta)

    def save_state(self, state):
        self._save(self.state_path, state)

    def client(self, model=None):
        """返回协议客户端，注入持久化的模型列表（不触发网络查询）。"""
        if not self.logged_in:
            raise RuntimeError("账号未登录")
        c = CodexClient(self.state_path)
        if self._models:
            c.set_models(self._models)
        if model:
            c._model_cache = model
        return c

    # ---- 模型 ----
    def list_models(self):
        return self._models

    def default_model(self):
        return next((m["model"] for m in self._models if m.get("isDefault")),
                    self._models[0]["model"] if self._models else None)

    def save_models(self, models):
        self._models = models
        self._save(self.models_path, models)

    def refresh_models(self):
        c = CodexClient(self.state_path)
        models = c.list_models()
        self.save_models(models)
        return models

    # ---- 订阅等级 / 额度 ----
    def info(self):
        return self._info

    def refresh_info(self):
        """协议探测订阅等级 + 额度，持久化到 info.json。"""
        probe = AccountInfoProbe(self.state_path)
        result = probe.fetch()
        self._info = result
        self._save(self.info_path, result)
        return result

    @property
    def plan_type(self):
        return self._info.get("plan", {}).get("plan_type") or ""

    def plan_display(self):
        return plan_label(self.plan_type)

    def quota_summary(self):
        return format_quota(self._info.get("quota", {}))

    # ---- 对话 ----
    def list_chats(self):
        return list(self._chats.values())

    def get_chat(self, thread_id):
        return self._chats.get(thread_id)

    def append_message(self, thread_id, role, content):
        chat = self._chats.setdefault(thread_id, {
            "thread_id": thread_id, "title": content[:30],
            "created_at": datetime.now().isoformat(), "messages": [],
        })
        chat["messages"].append({"role": role, "content": content, "time": datetime.now().isoformat()})
        chat["updated_at"] = datetime.now().isoformat()
        self._save(self.chats_path, self._chats)

    def delete_chat(self, thread_id):
        self._chats.pop(thread_id, None)
        self._save(self.chats_path, self._chats)

    # ---- Fury 档案（复用 Fury Profile Manager） ----
    def fury_profile(self, fury_root=None):
        root = fury_root or os.path.join(os.path.dirname(self.dir), "fury_profiles")
        return FuryProfile(self.account_id, root)

    def open_browser(self, url="https://chatgpt.com/", fury_root=None, check_ip=False):
        """复用 FuryProfile 打开独立 profile，并注入 cookie 保证登录态。"""
        p = self.fury_profile(fury_root)
        if not p.exists:
            p.create()
        port, proc, _ = p.launch(url=url, check_ip=check_ip)
        if port and self.logged_in:
            self._inject_cookies(port, self.state_path, url)
        return port, proc

    @staticmethod
    def _inject_cookies(port, state_path, url):
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                  "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
            os.environ.pop(k, None)
        from playwright.sync_api import sync_playwright
        state = GPTAccount._load(state_path, {})
        cookies = []
        for c in state.get("cookies", []):
            item = {"name": c["name"], "value": c["value"],
                    "domain": c["domain"], "path": c.get("path", "/")}
            if c.get("expires") and c["expires"] > 0:
                item["expires"] = c["expires"]
            for k in ("httpOnly", "secure"):
                if k in c: item[k] = c[k]
            if c.get("sameSite") in ("Lax", "Strict", "None"):
                item["sameSite"] = c["sameSite"]
            cookies.append(item)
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
                if "chatgpt.com" in page.url or "auth.openai.com" in page.url:
                    page.reload(timeout=30000)
                browser.close()
        except Exception:
            pass


Account = GPTAccount  # 兼容旧 UI 的 import 名


class AccountManager:
    """多账号管理 + Fury 登录。"""

    def __init__(self, base_dir=BASE_DIR):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)

    def list_accounts(self):
        return [GPTAccount(d, self.base_dir) for d in sorted(os.listdir(self.base_dir))
                if os.path.exists(os.path.join(self.base_dir, d, "meta.json")) or
                   os.path.exists(os.path.join(self.base_dir, d, "state.json"))]

    def get(self, account_id):
        return GPTAccount(account_id, self.base_dir)

    @staticmethod
    def make_account_id(email):
        return email.replace("@", "_").replace(".", "_").replace("+", "_")

    @staticmethod
    def close_browsers():
        close_browsers()

    def launch_browser(self, account, url="https://chatgpt.com", check_ip=False):
        """浏览器打开：复用 Fury Profile Manager 的独立 profile。"""
        return account.open_browser(url=url, check_ip=check_ip)

    def login_fury(self, account, email, password, totp_secret, log=print):
        """Fury 有界面登录 → 保存 cookie/模型 → 关闭浏览器。"""
        import pyotp
        from playwright.sync_api import sync_playwright

        p = account.fury_profile()
        if not p.exists:
            p.create()
        port, proc, _ = p.launch(url="https://auth.openai.com/log-in", check_ip=False, log=log)
        time.sleep(8)
        try:
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                      "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
                os.environ.pop(k, None)
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                ctx = browser.contexts[0]
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                if "auth.openai.com" not in page.url:
                    page.goto("https://auth.openai.com/log-in", timeout=60000)
                time.sleep(2)
                if "session has ended" in page.locator("body").inner_text().lower():
                    el = page.get_by_role("button", name="Log in")
                    if el.count() == 0: el = page.get_by_text("Log in", exact=True)
                    el.first.click(); time.sleep(2)

                page.locator("xpath=/html/body/div/div/fieldset/form/div[2]").locator("input").first.fill(email)
                page.locator("xpath=/html/body/div/div/fieldset/form/div[3]").locator("button").first.click()
                time.sleep(3)
                opt = page.get_by_text("Continue with password", exact=False)
                for i in range(opt.count()):
                    if opt.nth(i).is_visible(): opt.nth(i).click(); break
                time.sleep(3)
                page.locator("input[type='password']:visible").first.fill(password)
                page.get_by_role("button", name="Continue").first.click()
                time.sleep(3)
                code = pyotp.TOTP(totp_secret).now()
                otp = page.locator("input[name='code']:visible, input[autocomplete='one-time-code']:visible")
                if otp.count() == 0: otp = page.locator("input:visible").first
                otp.first.fill(code)
                page.get_by_role("button", name="Continue").first.click()
                log(f"[Fury] TOTP {code} 已提交")

                for _ in range(30):
                    time.sleep(2)
                    if "chatgpt.com" in page.url and "auth.openai.com" not in page.url:
                        break

                state = ctx.storage_state()
                ok = any("session-token" in c["name"] or c["name"] == "session"
                         for c in state["cookies"])
                if ok:
                    account.save_state(state)
                    account.set_meta(email=email, totp_secret=totp_secret,
                                     login_at=datetime.now().isoformat(),
                                     display_name=page.locator("body").inner_text()[:50])
                    log(f"[Fury] 登录成功，保存 {len(state['cookies'])} cookies")
                    try:
                        models = account.refresh_models()
                        log(f"[Fury] 已保存 {len(models)} 个模型")
                    except Exception as e:
                        log(f"[Fury] 模型抓取失败（可手动更新）：{e}")
                    p.solidify(port)
                browser.close()
                return ok
        finally:
            try: proc.terminate()
            except Exception: pass
            close_browsers()

    def login_pure(self, account, email, password, totp_secret, log=print):
        """纯脚本登录入口（需 Sentinel VM，见 GPT-Register-Tool 的 sms_tool.auth_flow）。"""
        log("[Pure] 需要 curl_cffi + Sentinel VM，当前请用 Fury 登录")
        return False
