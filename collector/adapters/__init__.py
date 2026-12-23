"""适配器注册表：companies.yaml 里的 adapter 字段映射到对应模块。"""

from . import mihoyo, netease, tencent

ADAPTERS = {
    "mihoyo": mihoyo,
    "tencent": tencent,
    "netease": netease,
}