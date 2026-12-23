"""适配器注册表：companies.yaml 里的 adapter 字段映射到对应模块。"""

from . import feishu, mihoyo, moka, netease, tencent

ADAPTERS = {
    "mihoyo": mihoyo,
    "tencent": tencent,
    "netease": netease,
    "feishu": feishu,
    "moka": moka,
}