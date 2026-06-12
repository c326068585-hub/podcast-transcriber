"""ASR 引擎抽象基类

定义所有 ASR 引擎必须实现的统一接口。
通过策略模式隔离具体实现，使 Pipeline 不依赖特定引擎。
"""

from abc import ABC, abstractmethod
from typing import List

from core.models import Utterance, ASREngineError  # noqa: F401 — 重新导出供上层使用


class ASREngine(ABC):
    """ASR 引擎抽象接口

    所有具体的 ASR 引擎（讯飞、阿里云、Whisper 等）都必须实现此接口。
    """

    @abstractmethod
    def transcribe(self, audio_path: str, speaker_number: int = 2) -> List[Utterance]:
        """将音频转写为带说话人标签的文本

        Args:
            audio_path:     预处理后的音频文件路径
            speaker_number: 期望的说话人数量（0 = 自动检测）

        Returns:
            按时间排序的 Utterance 列表

        Raises:
            ASREngineError: 转写过程中的任何错误
        """
        ...
