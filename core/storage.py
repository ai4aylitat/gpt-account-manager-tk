#!/usr/bin/env python3
"""统一档案存储布局。

关系：
  Profile (指纹浏览器环境，独立可迁移)
      ▲ profile_id（可空）
      │
  Account (归属某账号类型插件；可绑定 profile，也可纯协议/导入无 profile)
      ▲ account_id
      │
  Chat (对话档案)

一个 profile 下可挂多个账号；一个账号也可以没有 profile。
"""
import os, json

DATA_DIR = os.environ.get("ACCOUNT_MANAGER_DATA_DIR",
                          os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
PROFILES_DIR = os.path.join(DATA_DIR, "profiles")
ACCOUNTS_DIR = os.path.join(DATA_DIR, "accounts")

for _d in (DATA_DIR, PROFILES_DIR, ACCOUNTS_DIR):
    os.makedirs(_d, exist_ok=True)


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class AccountStorage:
    """单个账号的目录与文件访问。"""

    def __init__(self, account_type, account_id, base=ACCOUNTS_DIR):
        self.account_type = account_type
        self.account_id = account_id
        self.dir = os.path.join(base, account_type, account_id)
        self.meta_path = os.path.join(self.dir, "meta.json")
        self.state_path = os.path.join(self.dir, "state.json")
        self.chats_path = os.path.join(self.dir, "chats.json")
        self.extra_path = os.path.join(self.dir, "extra.json")  # 插件自定义数据
        os.makedirs(self.dir, exist_ok=True)

    def meta(self):
        return load_json(self.meta_path)

    def save_meta(self, data):
        save_json(self.meta_path, data)

    def state(self):
        return load_json(self.state_path)

    def save_state(self, data):
        save_json(self.state_path, data)

    def chats(self):
        return load_json(self.chats_path, {})

    def save_chats(self, data):
        save_json(self.chats_path, data)

    def extra(self):
        return load_json(self.extra_path)

    def save_extra(self, data):
        save_json(self.extra_path, data)


def list_accounts(base=ACCOUNTS_DIR):
    """返回 [(account_type, account_id), ...]。"""
    out = []
    if not os.path.isdir(base):
        return out
    for t in sorted(os.listdir(base)):
        tdir = os.path.join(base, t)
        if not os.path.isdir(tdir):
            continue
        for aid in sorted(os.listdir(tdir)):
            if os.path.exists(os.path.join(tdir, aid, "meta.json")):
                out.append((t, aid))
    return out
