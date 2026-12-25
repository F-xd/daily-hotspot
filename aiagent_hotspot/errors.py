"""项目内统一的异常类型。"""


class ConfigError(ValueError):
    """配置缺失或非法。"""


class DataSourceError(RuntimeError):
    """行情、资金流、新闻等数据抓取失败。"""


class NotificationError(RuntimeError):
    """推送到聊天平台失败。"""
