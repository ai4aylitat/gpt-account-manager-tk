#!/usr/bin/env python3
"""Claude 账号插件（骨架：实现 AccountPlugin 后自动出现在界面）。"""
from core.plugin_base import AccountPlugin


class ClaudePlugin(AccountPlugin):
    type_id = "claude"
    display_name = "Claude"
    default_url = "https://claude.ai/"
    login_url = "https://claude.ai/login"
    supports_fury_login = False
    supports_pure_login = False
    supports_protocol_chat = False
    supports_info_probe = False

    def make_account_id(self, identifier):
        return str(identifier).replace("@", "_").replace(".", "_").replace("+", "_")

    def login_fury(self, account, credentials, profile=None, log=print):
        log("[Claude] 插件骨架，尚未实现登录流程")
        return False

    def client(self, account, model=None):
        raise NotImplementedError("Claude 协议客户端未实现")

    def chat(self, account, message, thread_id=None, model=None, on_delta=None):
        raise NotImplementedError("Claude 对话未实现")
