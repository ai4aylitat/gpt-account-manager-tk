# Account & Profile Studio (Modular)

模块化、可插拔的账号与指纹浏览器工作台。底层是 Fury 指纹档案管理器，
上层通过账号插件支持 ChatGPT、Claude、Gemini 等任意账号类型。

## 设计

```
Profile (Fury 指纹浏览器环境，独立可迁移)
   ▲ profile_id（可空）
   │
Account (归属某账号类型插件；可绑定 profile，也可纯协议/导入无 profile)
   ▲ account_id
   │
Chat (对话档案)
```

- 一个 Profile 可挂多个账号（同设备多账号/多站点）
- 一个账号可以没有 Profile（协议加载或 cookie 导入）
- 账号类型由插件决定，新增站点只需实现 `AccountPlugin` 并放到 `plugins/<type>/`

## 目录

```
core/
├── fury_profile.py    # Fury 档案底层（seed/persona/profile/state/指纹）
├── node_info.py       # 节点记录与迁移提示（IP/国家/城市/时区/代理）
├── storage.py         # 统一档案布局
├── plugin_base.py     # AccountPlugin 抽象基类 + 通用 Account
├── plugin_registry.py # 自动发现 plugins/<type>/
├── manager.py         # 顶层管理器 + 旧数据迁移
├── session_store.py   # 会话轮换写回
└── retry.py           # SSL EOF / 代理抖动重试
plugins/
├── gpt/               # ChatGPT/Codex 完整实现（Fury 登录 + WS 协议 + 订阅/额度）
├── claude/            # 骨架
└── gemini/            # 骨架
ui/main_window.py      # 三层树 + 插件选择 + 节点提示
```

## 数据布局

```
data/
├── profiles/<profile_id>/
│   ├── config.json        # seed / cdp_port / persona_rel / geo
│   ├── node.json          # 节点记录 + 使用历史（迁移参考）
│   ├── persona.json       # 设备画像副本
│   ├── profile/           # Fury --user-data-dir
│   ├── state.json
│   └── fingerprint.json
└── accounts/<type>/<account_id>/
    ├── meta.json          # email / profile_id（可空）/ 插件元数据
    ├── state.json         # cookie
    ├── chats.json         # 对话
    └── extra.json         # 插件自定义（models / info）
```

## Profile 迁移

导出：`选中 Profile → 导出 Profile → zip`，另一台电脑 `导入 Profile`。
zip 含 seed、persona、profile、state、fingerprint、node.json，指纹不变。
节点提示：打开时对比 `node.json` 记录与当前出口 IP，不一致会提示切换回原节点。

## Fury 依赖（启动自动检测/安装）

Fury 反检测浏览器默认安装在**项目同目录 `fury/`**（含 `install/fury-agent.exe`、
`core/Fury/chrome.exe`、`persona.json`），不写入 `%APPDATA%`。
启动时调用 `ensure_fury()` 检测，缺失自动从官方 GitHub Release 下载安装
（Fury 0.10.3，AGPL，约 170MB）。可用环境变量 `FURY_HOME` 覆盖安装目录。

`fury/` 已加入 `.gitignore`，不上传源码仓库；换机时自动安装或复制整个 `fury/` 目录。
仅使用协议对话/订阅额度探测时不需要 Fury。

## 运行

```bash
pip install -r requirements.txt
.\run.bat
# 或
& "C:\Users\kkos-leo\AppData\Local\Programs\Python\Python312\python.exe" main.py
```

`python main.py` 会检查依赖（`websocket-client` / `playwright` / `pyotp`），
若系统 `python` 指向缺依赖的解释器（如 IDA 3.11），打印修复指引而非 traceback。

## 扩展新账号类型

在 `plugins/<type>/__init__.py` 定义继承 `AccountPlugin` 的类，设置 `type_id` 并实现：
`make_account_id` / `login_fury` / `client` / `chat`（可选 `refresh_models` / `refresh_info`）。
重启后自动注册到「新建账号」下拉框与左栏账号树。

## SSL EOF 处理

`core/retry.py` 对 `UNEXPECTED_EOF_WHILE_READING`、连接重置、502/503/504 做 3 次退避重试。
若代理节点本身不可用（如 clash-verge 节点超时），仍需切换节点。
