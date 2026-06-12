"""引擎工厂

使用注册表模式管理所有 ASR 引擎，支持运行时根据配置创建引擎实例。
"""

from typing import Dict, Type

from .base import ASREngine
from core.models import ConfigError


class EngineFactory:
    """ASR 引擎工厂

    通过注册表模式管理引擎，新增引擎只需调用 register() 注册即可。
    """

    _registry: Dict[str, Type[ASREngine]] = {}

    @classmethod
    def register(cls, name: str, engine_cls: Type[ASREngine]) -> None:
        """注册新的引擎实现

        Args:
            name:       引擎名称（如 "iflytek"、"aliyun"）
            engine_cls: ASREngine 的子类

        Example:
            EngineFactory.register("iflytek", IflytekEngine)
        """
        cls._registry[name] = engine_cls

    @classmethod
    def create(cls, name: str, config: dict) -> ASREngine:
        """根据配置创建引擎实例

        Args:
            name:   引擎名称
            config: 完整配置字典，格式为 {"engines": {"iflytek": {...}}}

        Returns:
            ASREngine 实例

        Raises:
            ConfigError: 引擎未注册或配置缺失
        """
        if name not in cls._registry:
            available = list(cls._registry.keys())
            raise ConfigError(
                f"不支持的引擎: {name}，可选: {available}"
            )

        engine_config = config.get("engines", {}).get(name, {})

        # 检查必要的凭证字段是否填写真实值
        credential_fields = ["app_id", "api_key", "api_secret"]
        for field in credential_fields:
            value = engine_config.get(field, "")
            if not value or value in ("YOUR_APP_ID", "YOUR_API_KEY", "YOUR_API_SECRET"):
                raise ConfigError(
                    f"引擎 '{name}' 的 '{field}' 未填写真实值，请检查 config.yaml"
                )

        engine_cls = cls._registry[name]
        return engine_cls(**engine_config)
