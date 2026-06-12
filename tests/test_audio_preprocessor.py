"""音频预处理模块 — 单元测试

测试覆盖：
- 格式转码（采样率、声道、位宽）
- 手动 offset 截取
- VAD 语音活性检测
- 静音裁剪
- 错误处理（文件不存在、offset 越界）
"""

import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock

from pydub import AudioSegment as PydubSegment
from pydub.generators import Sine

from core.models import AudioPreprocessError
from core.audio_preprocessor import (
    preprocess,
    _convert_format,
    _extract_by_offset,
    _extract_by_vad,
    _count_speech_in_window,
)


class TestConvertFormat:
    """格式转码测试"""

    def test_resample_to_16k(self):
        """采样率转换为 16kHz"""
        audio = Sine(440).to_audio_segment(duration=1000)  # 440Hz 正弦波, 1s
        audio = audio.set_frame_rate(44100)  # 先设为 44.1k
        converted = _convert_format(audio, 16000, 1, 2)
        assert converted.frame_rate == 16000

    def test_stereo_to_mono(self):
        """立体声转单声道"""
        audio = Sine(440).to_audio_segment(duration=1000)
        audio = audio.set_channels(2)  # 立体声
        converted = _convert_format(audio, 16000, 1, 2)
        assert converted.channels == 1

    def test_sample_width_to_16bit(self):
        audio = Sine(440).to_audio_segment(duration=1000)
        audio = audio.set_sample_width(1)  # 8bit
        converted = _convert_format(audio, 16000, 1, 2)
        assert converted.sample_width == 2


class TestExtractByOffset:
    """手动 offset 截取测试"""

    def test_basic_extraction(self):
        audio = Sine(440).to_audio_segment(duration=5000)  # 5s
        audio = _convert_format(audio, 16000, 1, 2)
        extracted = _extract_by_offset(audio, offset=1.0, duration=2.0)
        assert len(extracted) == 2000  # 2 seconds in ms

    def test_offset_exceeds_length(self):
        audio = Sine(440).to_audio_segment(duration=1000)  # 1s
        audio = _convert_format(audio, 16000, 1, 2)
        with pytest.raises(AudioPreprocessError):
            _extract_by_offset(audio, offset=2.0, duration=1.0)

    def test_negative_offset(self):
        audio = Sine(440).to_audio_segment(duration=1000)
        audio = _convert_format(audio, 16000, 1, 2)
        with pytest.raises(AudioPreprocessError):
            _extract_by_offset(audio, offset=-1.0, duration=1.0)


class TestVADExtraction:
    """VAD 自动选择测试"""

    def test_short_audio_returns_whole(self):
        """音频短于目标时长时返回完整音频"""
        audio = Sine(440).to_audio_segment(duration=1000)  # 1s < 60s
        audio = _convert_format(audio, 16000, 1, 2)
        result = _extract_by_vad(audio, target_duration=60.0)
        assert len(result) == len(audio)

    def test_count_speech_in_window(self):
        nonsilent = [[1000, 2000], [3000, 4000]]
        speech = _count_speech_in_window(nonsilent, 0, 5000)
        assert speech == 2000.0  # 1000+1000

    def test_count_speech_no_overlap(self):
        nonsilent = [[5000, 7000]]
        speech = _count_speech_in_window(nonsilent, 0, 5000)
        assert speech == 0.0


class TestPreprocessErrors:
    """预处理错误处理测试"""

    def test_file_not_found(self):
        with pytest.raises(AudioPreprocessError, match="不存在"):
            preprocess("/nonexistent/path/audio.mp3")
