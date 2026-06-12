"""ASR 引擎层

策略模式：运行时根据配置选择具体的 ASR 引擎实现。
"""

from .base import ASREngine
from .factory import EngineFactory
from .iflytek import IflytekEngine

# 注册内置引擎
EngineFactory.register("iflytek", IflytekEngine)

__all__ = ["ASREngine", "EngineFactory", "IflytekEngine"]
