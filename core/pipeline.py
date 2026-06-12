"""流水线编排器

协调预处理 → ASR 转写 → 格式化的完整流程。
责任链模式：每一步有明确的输入输出，异常统一处理。
"""

import os
from typing import Optional

from .models import (
    TranscriptionResult,
    AudioSegment,
    AudioPreprocessError,
    ConfigError,
    ASREngineError,
)
from .audio_preprocessor import preprocess
from engines import EngineFactory
from formatter import format_transcript


class Pipeline:
    """转写流水线编排器

    职责：
    - 协调预处理 → ASR → 格式化的完整流程
    - 处理各阶段的异常
    - 提供执行摘要

    使用方式:
        pipeline = Pipeline(config)
        result = pipeline.run(
            audio_path="podcast.mp3",
            duration=60.0,
            engine_name="iflytek",
            ...
        )
    """

    def __init__(self, config: dict):
        self.config = config

    def run(
        self,
        audio_path: str,
        duration: float,
        offset: Optional[float],
        speaker_number: int,
        engine_name: str,
        output_path: str,
    ) -> TranscriptionResult:
        """执行完整的转写流水线

        流程:
        1. 校验输入文件存在
        2. 音频预处理（转码 + VAD 切片）
        3. 创建 ASR 引擎
        4. 调用 ASR 转写
        5. 格式化输出
        6. 写入文件
        7. 返回 TranscriptionResult

        Args:
            audio_path:     原始音频文件路径
            duration:       截取时长（秒）
            offset:         手动指定起始位置，None 则自动 VAD 选择
            speaker_number: 说话人数量（0=自动检测）
            engine_name:    引擎名称
            output_path:    输出 txt 文件路径

        Returns:
            TranscriptionResult 包含全部转写结果

        Raises:
            FileNotFoundError:   音频文件不存在
            ConfigError:         配置错误
            AudioPreprocessError: 预处理失败
            ASREngineError:      转写失败
        """
        # 1. 校验输入文件
        if not os.path.isfile(audio_path):
            raise FileNotFoundError(f"音频文件不存在: {audio_path}")

        print(f"[Pipeline] 开始处理: {audio_path}")
        print(f"[Pipeline] 目标时长: {duration}s, 说话人数: {speaker_number}, 引擎: {engine_name}")

        # 2. 音频预处理
        print("[Pipeline] 步骤 1/4: 音频预处理...")
        try:
            segment = preprocess(
                audio_path,
                target_duration=duration,
                offset=offset,
            )
        except AudioPreprocessError:
            raise
        except Exception as e:
            raise AudioPreprocessError(f"预处理过程中发生意外错误: {e}")

        print(f"  -> 完成: {segment.duration:.1f}s, {segment.sample_rate}Hz, {segment.channels}ch")

        # 3. 创建 ASR 引擎
        print(f"[Pipeline] 步骤 2/4: 初始化 {engine_name} 引擎...")
        try:
            engine = EngineFactory.create(engine_name, self.config)
        except ConfigError:
            raise
        except Exception as e:
            raise ConfigError(f"创建引擎失败: {e}")

        print("  -> 引擎就绪")

        # 4. 调用 ASR 转写
        print("[Pipeline] 步骤 3/4: ASR 转写中（可能需要等待几十秒到几分钟）...")
        try:
            utterances = engine.transcribe(segment.path, speaker_number)
        except ASREngineError:
            raise
        except Exception as e:
            raise ASREngineError(f"转写过程中发生意外错误: {e}")

        speaker_count = len(set(u.speaker for u in utterances))
        print(f"  -> 完成: {len(utterances)} 个片段, {speaker_count} 位说话人")

        # 5. 格式化输出
        print("[Pipeline] 步骤 4/4: 格式化输出...")
        output_config = self.config.get("output", {})
        formatted_text = format_transcript(
            utterances,
            line_width=output_config.get("line_width", 80),
            merge_consecutive=output_config.get("merge_consecutive", True),
        )

        # 6. 写入文件
        output_encoding = output_config.get("encoding", "utf-8")
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", encoding=output_encoding) as f:
            f.write(formatted_text)

        print(f"  -> 输出文件: {output_path}")

        # 7. 构建结果
        total_duration = max((u.end for u in utterances), default=0) - min(
            (u.start for u in utterances), default=0
        )
        result = TranscriptionResult(
            utterances=utterances,
            total_duration=total_duration if total_duration > 0 else segment.duration,
            speaker_count=speaker_count,
            engine_name=engine_name,
        )

        print(f"[Pipeline] 完成! {len(utterances)} 片段, {speaker_count} 说话人, "
              f"输出: {output_path}")

        return result
