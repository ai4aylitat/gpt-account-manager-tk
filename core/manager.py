#!/usr/bin/env python3
"""顶层管理器：Profile × AccountPlugin × Account × Chat。"""
import os, json, shutil, threading
from datetime import datetime

from .storage import DATA_DIR, PROFILES_DIR, ACCOUNTS_DIR, list_accounts, load_json
from .fury_profile import FuryProfile, ProfileManager, close_browsers
from .plugin_base import Account
from . import plugin_registry


class Manager:
    def __init__(self):
        self.profiles = ProfileManager()
        self._locks = {}

    def plugins(self):
        return plugin_registry.all_plugins()

    def plugin(self, type_id):
        return plugin_registry.get(type_id)

    def _lock(self, key):
        if key not in self._locks:
            self._locks[key] = threading.Lock()
        return self._locks[key]

    # ---- Profile ----
    def list_profiles(self):
        return self.profiles.list()

    def get_profile(self, profile_id):
        return self.profiles.get(profile_id)

    def create_profile(self, profile_id, label=None, proxy=None):
        p = self.profiles.get(profile_id)
        if p.exists:
            return p
        p.create(label=label, proxy=proxy or "http://127.0.0.1:7897")
        return p

    def delete_profile(self, profile_id):
        self.profiles.delete(profile_id)

    def export_profile(self, profile_id, dest_zip):
        return self.profiles.get(profile_id).export_bundle(dest_zip)

    def import_profile(self, zip_path):
        import zipfile
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
        pid = names[0].split("/")[0] if names else None
        if not pid:
            raise ValueError("空档案包")
        return self.profiles.get(pid).import_bundle(zip_path)

    def node_hints(self, profile_id):
        return self.profiles.get(profile_id).hints_for_current_node()

    # ---- Account ----
    def list_accounts(self, account_type=None):
        out = []
        for t, aid in list_accounts():
            if account_type and t != account_type:
                continue
            if self.plugin(t):
                out.append(self.get_account(t, aid))
        return out

    def get_account(self, account_type, account_id):
        return Account(account_type, account_id)

    def accounts_for_profile(self, profile_id):
        return [a for a in self.list_accounts() if a.profile_id == profile_id]

    def create_account(self, account_type, credentials, profile_id=None, log=print):
        """登录并创建账号；profile_id=None 时自动按 email 建同名 profile。"""
        plugin = self.plugin(account_type)
        if not plugin:
            raise ValueError(f"未知账号类型: {account_type}")
        aid = plugin.make_account_id(credentials["email"])
        acc = Account(account_type, aid)
        p = self.get_profile(profile_id or aid)
        if not p.exists:
            p.create()
        ok = plugin.login_fury(acc, credentials, profile=p, log=log)
        if ok:
            acc.set_meta(account_type=account_type, profile_id=p.profile_id,
                         created_at=datetime.now().isoformat())
        return acc, ok

    def import_account(self, account_type, account_id, state, meta=None, profile_id=None):
        """协议/导入方式加载账号（无 profile 也可以）。"""
        acc = Account(account_type, account_id)
        acc.save_state(state)
        acc.set_meta(**(meta or {}))
        if profile_id:
            acc.bind_profile(profile_id)
        return acc

    def delete_account(self, account_type, account_id):
        acc = self.get_account(account_type, account_id)
        shutil.rmtree(acc.storage.dir, ignore_errors=True)

    # ---- 浏览器 ----
    def launch_browser(self, target, url=None, check_ip=False, log=print):
        """target 可为 profile_id 或 Account 对象。"""
        if isinstance(target, Account):
            p = target.fury_profile()
            if p is None:
                raise ValueError(f"账号 {target.account_id} 未绑定 profile，无法打开浏览器")
            plugin = self.plugin(target.account_type)
            u = url or (plugin.browser_url(target) if plugin else None)
            port, proc, _ = p.launch(url=u, check_ip=check_ip, log=log)
            if port and target.logged_in and plugin:
                plugin.inject_cookies(port, target, u)
            return port, proc
        else:
            p = self.get_profile(target)
            return p.launch(url=url, check_ip=check_ip, log=log)[:2]

    # ---- 对话 ----
    def chat(self, account_type, account_id, message, thread_id=None, model=None, on_delta=None):
        acc = self.get_account(account_type, account_id)
        plugin = self.plugin(account_type)
        with self._lock(f"{account_type}:{account_id}"):
            result = plugin.chat(acc, message, thread_id=thread_id, model=model, on_delta=on_delta)
            tid = result["thread_id"]
            acc.append_message(tid, "user", message)
            acc.append_message(tid, "assistant", result["reply"] or f"[状态: {result['status']}]")
            return result

    # ---- 旧数据迁移 ----
    def migrate_legacy(self):
        """把旧 data/<account_id>/ 迁移到 accounts/gpt/<id> + profiles/<fury_id>。"""
        legacy = os.path.join(DATA_DIR, "legacy")
        if not os.path.isdir(legacy):
            return []
        migrated = []
        for aid in sorted(os.listdir(legacy)):
            src = os.path.join(legacy, aid)
            if not os.path.isdir(src):
                continue
            meta = load_json(os.path.join(src, "meta.json"))
            state = load_json(os.path.join(src, "state.json"))
            fury_id = meta.get("fury_id") or aid
            if os.path.exists(os.path.join(PROFILES_DIR, fury_id, "config.json")):
                # 补齐旧 profile 的 node.json
                pf = self.get_profile(fury_id)
                if not pf.node:
                    from .node_info import current_node
                    pf.node = {"created": {}, "current": {
                        "ip": meta.get("geo_ip", ""), "country": meta.get("country", "US"),
                        "city": meta.get("geo_city", ""), "timezone": meta.get("timezone", ""),
                        "proxy": "http://127.0.0.1:7897", "migrated": True}, "history": []}
                    from .fury_profile import save_json
                    save_json(pf.node_path, pf.node)
            else:
                p = self.create_profile(fury_id)
                p.node["current"] = {
                    "ip": meta.get("geo_ip", ""), "country": meta.get("country", "US"),
                    "city": meta.get("geo_city", ""), "timezone": meta.get("timezone", ""),
                    "proxy": "http://127.0.0.1:7897", "migrated": True}
                from .fury_profile import save_json
                save_json(p.node_path, p.node)
            acc = self.import_account("gpt", aid, state, meta={**meta, "profile_id": fury_id}, profile_id=fury_id)
            extra = {}
            for key, dst in (("models.json", "models"), ("info.json", "info")):
                p = os.path.join(src, key)
                if os.path.exists(p):
                    extra[dst] = load_json(p)
            if extra:
                acc.storage.save_extra(extra)
            cp = os.path.join(src, "chats.json")
            if os.path.exists(cp):
                acc.storage.save_chats(load_json(cp, {}))
            migrated.append(aid)
        return migrated
