#!/usr/bin/env python3
"""插件注册表：自动发现 plugins/<type>/ 下的 AccountPlugin 子类。"""
import os, sys, importlib, inspect, pkgutil

PLUGINS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins")
_REGISTRY = {}


def discover(force=False):
    if _REGISTRY and not force:
        return _REGISTRY
    _REGISTRY.clear()
    if PLUGINS_DIR not in sys.path:
        sys.path.insert(0, PLUGINS_DIR)
    import plugins
    for mod in pkgutil.iter_modules(plugins.__path__):
        if mod.name.startswith("_"):
            continue
        try:
            pkg = importlib.import_module(f"plugins.{mod.name}")
            for _, obj in inspect.getmembers(pkg, inspect.isclass):
                if issubclass(obj, _plugin_base()) and obj is not _plugin_base() and obj.type_id != "base":
                    _REGISTRY[obj.type_id] = obj()
        except Exception as e:
            print(f"[plugin] load {mod.name} failed: {e}")
    return _REGISTRY


def _plugin_base():
    from .plugin_base import AccountPlugin
    return AccountPlugin


def get(type_id):
    return discover().get(type_id)


def all_plugins():
    return discover()
