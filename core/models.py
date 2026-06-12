"""领域模型定义

本模块定义了播客转写工具中所有的核心数据结构与异常类型。
所有其他模块均依赖此模块。
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


# ============================================================
# 领域数据类
# ============================================================

@dataclass
class Utterance:
    """一次完整的说话片段

    Attributes:
        start:   起始时间（秒）
        end:     结束时间（秒）
        speaker: 说话人标识，如 "说话人1"、"说话人2"
        text:    转写文本内容
    """
    start: float
    end: float
    speaker: str
    text: str

    @property
    def duration(self) -> float:
        """该片段的持续时间（秒）"""
        return self.end - self.start


@dataclass
class AudioSegment:
    """预处理后的音频片段信息

    Attributes:
        path:          预处理后音频文件的路径
        duration:      音频时长（秒）
        sample_rate:   采样率（Hz）
        channels:      声道数
        original_path: 原始文件路径（用于日志追踪）
    """
    path: str
    duration: float
    sample_rate: int
    channels: int
    original_path: str = ""


@dataclass
class TranscriptionResult:
    """转写完整结果

    Attributes:
        utterances:     按时间排序的 Utterance 列表
        total_duration: 处理的总音频时长（秒）
        speaker_count:  实际检测到的说话人数量
        engine_name:    使用的引擎名称
        metadata:       扩展元数据（引擎特有信息等）
    """
    utterances: List[Utterance]
    total_duration: float
    speaker_count: int
    engine_name: str
    metadata: Dict[str, Any] = field(default_factory=dict)


# ============================================================
# 异常类
# ============================================================

class ASREngineError(Exception):
    """ASR 引擎通用异常

    包括鉴权失败、上传失败、转写失败、轮询超时等所有引擎相关错误。
    """
    pass


class AudioPreprocessError(Exception):
    """音频预处理异常

    包括文件不存在、格式不支持、ffmpeg 转换失败等。
    """
    pass


class ConfigError(Exception):
    """配置错误异常

    包括配置文件缺失、引擎不存在、必要参数未填写等。
    """
    pass
