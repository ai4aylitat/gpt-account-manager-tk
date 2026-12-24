#!/usr/bin/env python3
"""Gemini 账号插件（骨架）。"""
from core.plugin_base import AccountPlugin


class GeminiPlugin(AccountPlugin):
    type_id = "gemini"
    display_name = "Gemini"
    default_url = "https://gemini.google.com/"
    login_url = "https://accounts.google.com/"
    supports_fury_login = False
    supports_pure_login = False
    supports_protocol_chat = False
    supports_info_probe = False

    def make_account_id(self, identifier):
        return str(identifier).replace("@", "_").replace(".", "_").replace("+", "_")

    def login_fury(self, account, credentials, profile=None, log=print):
        log("[Gemini] 插件骨架，尚未实现登录流程")
        return False

    def client(self, account, model=None):
        raise NotImplementedError("Gemini 协议客户端未实现")

    def chat(self, account, message, thread_id=None, model=None, on_delta=None):
        raise NotImplementedError("Gemini 对话未实现")
