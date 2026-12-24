#!/usr/bin/env python3
"""GPT/Codex 账号插件：Fury 登录 + Codex WS 协议对话 + 订阅/额度探测。"""
import os, sys, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.plugin_base import AccountPlugin
from core.fury_profile import close_browsers, FuryProfile
from .codex_client import CodexClient
from .account_info import AccountInfoProbe, format_quota, plan_label


class GPTPlugin(AccountPlugin):
    type_id = "gpt"
    display_name = "ChatGPT / Codex"
    default_url = "https://chatgpt.com/"
    login_url = "https://auth.openai.com/log-in"
    supports_fury_login = True
    supports_pure_login = False
    supports_protocol_chat = True
    supports_info_probe = True

    def make_account_id(self, identifier):
        return str(identifier).replace("@", "_").replace(".", "_").replace("+", "_")

    def client(self, account, model=None):
        if not account.logged_in:
            raise RuntimeError("账号未登录")
        c = CodexClient(account.state_path)
        models = self.list_models(account)
        if models:
            c.set_models(models)
        if model:
            c._model_cache = model
        return c

    def chat(self, account, message, thread_id=None, model=None, on_delta=None):
        return self.client(account, model=model).chat(
            message, thread_id=thread_id, model=model, on_delta=on_delta)

    def refresh_models(self, account):
        models = CodexClient(account.state_path).list_models()
        extra = account.storage.extra()
        extra["models"] = models
        account.storage.save_extra(extra)
        return models

    def list_models(self, account):
        return account.storage.extra().get("models", [])

    def default_model(self, account):
        models = self.list_models(account)
        return next((m["model"] for m in models if m.get("isDefault")),
                    models[0]["model"] if models else None)

    def refresh_info(self, account):
        info = AccountInfoProbe(account.state_path).fetch()
        extra = account.storage.extra()
        extra["info"] = info
        account.storage.save_extra(extra)
        return info

    def info(self, account):
        return account.storage.extra().get("info", {})

    def plan_display(self, account):
        return plan_label(self.info(account).get("plan", {}).get("plan_type", ""))

    def quota_summary(self, account):
        return format_quota(self.info(account).get("quota", {}))

    def browser_url(self, account, thread_id=None):
        return f"https://chatgpt.com/local/{thread_id}" if thread_id else self.default_url

    def login_fury(self, account, credentials, profile=None, log=print):
        """Fury 有界面登录 → 保存 cookie + 模型 → 关闭浏览器。"""
        import pyotp
        from playwright.sync_api import sync_playwright

        email = credentials["email"]
        password = credentials["password"]
        totp_secret = credentials["totp_secret"]
        p = profile or FuryProfile(account.profile_id or self.make_account_id(email))
        if not p.exists:
            p.create()
        account.bind_profile(p.profile_id)
        port, proc, _ = p.launch(url=self.login_url, check_ip=False, log=log)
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
                    page.goto(self.login_url, timeout=60000)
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
                        models = self.refresh_models(account)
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
