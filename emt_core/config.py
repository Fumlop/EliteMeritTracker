import json
import tkinter as tk
from config import config

class ConfigPlugin:
    def __init__(self):
        # Semantic from 5.0.0 (user, 2026-12-28); the old tags were v0.4.400.x.xxx.
        self.version = 'v5.0.0-beta1'
        self.beta = False  # Will be loaded from config
        self.loadConfig()

    def getTextCopy(self):
        return "@Leadership earned @MeritsValue merits in @System, @CPControlling, @CPOpposition"
    
    def getCacheTime(self):
        return 43200
    
    def old(self):
        self.never = True
    
    def loadConfig(self):
        self.power_info_width = int(config.get_str("power_info_width") or "1280")
        self.power_info_height = int(config.get_str("power_info_height") or "800")
        self.cacheTime = int(config.get_str("cacheTime") or self.getCacheTime())
        self.copyText = tk.StringVar(value=config.get_str("copyText") or self.getTextCopy())
        self.reportOnFSDJump = tk.BooleanVar(value=config.get_bool("reportOnFSDJump") or False)
        self.discordHook = tk.StringVar(value=config.get_str("discordHook") or "")
        self.siteUrl = tk.StringVar(value=config.get_str("siteUrl") or "")
        self.siteApiKey = tk.StringVar(value=config.get_str("siteApiKey") or "")
        self.reportSave = config.get_bool("reportSave") or True
        self.never = config.get_bool("never") or False
        self.beta = config.get_bool("beta") or False
        self.hide_stats = tk.BooleanVar(value=config.get_bool("hide_stats") or False)

    def dumpConfig(self):
        config.set("power_info_width", str(self.power_info_width))
        config.set("power_info_height", str(self.power_info_height))
        config.set("cacheTime", str(self.cacheTime))
        config.set("copyText", str(self.copyText.get()))
        config.set("reportOnFSDJump", bool(self.reportOnFSDJump.get()))
        config.set("discordHook", str(self.discordHook.get()))
        config.set("siteUrl", str(self.siteUrl.get()).strip())
        config.set("siteApiKey", str(self.siteApiKey.get()).strip())
        config.set("reportSave", bool(self.reportSave))
        config.set("never", bool(self.never))
        config.set("beta", bool(self.beta))
        config.set("hide_stats", bool(self.hide_stats.get()))

class ConfigEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, (tk.StringVar, tk.BooleanVar)):
            return o.get()
        if isinstance(o, ConfigPlugin):
            config_dict = o.__dict__.copy()
            config_dict.pop('version', None)  # Remove version from config
            return config_dict
        return super().default(o)


configPlugin = ConfigPlugin()
