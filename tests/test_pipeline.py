"""流水线编排器 — 集成测试

测试覆盖：
- 端到端 Mock 流程
- 配置错误处理
- 预处理错误处理
- 文件不存在处理
"""

import os
import pytest
from unittest.mock import patch, MagicMock, call

from core.pipeline import Pipeline
from core.models import (
    Utterance,
    TranscriptionResult,
    AudioPreprocessError,
    ASREngineError,
    ConfigError,
)


class TestPipelineEndToEnd:
    """端到端集成测试（Mock ASR 引擎）"""

    @pytest.fixture
    def config(self):
        return {
            "engines": {
                "iflytek": {
                    "app_id": "test_app",
                    "api_key": "test_key",
                    "api_secret": "test_secret",
                }
            },
            "output": {
                "line_width": 80,
                "merge_consecutive": True,
                "encoding": "utf-8",
            },
        }

    @pytest.fixture
    def mock_utterances(self):
        return [
            Utterance(0, 15, "说话人1", "大家好欢迎收听"),
            Utterance(15, 30, "说话人2", "今天聊什么话题呢"),
            Utterance(30, 60, "说话人1", "来谈谈AI"),
        ]

    def test_full_pipeline_success(self, config, mock_utterances, tmp_path):
        """完整流水线成功场景"""
        audio_file = tmp_path / "test.wav"
        audio_file.write_bytes(b"fake_wav_data")
        output_file = tmp_path / "output.txt"

        with patch("core.pipeline.preprocess") as mock_preprocess, \
             patch("core.pipeline.EngineFactory.create") as mock_factory:

            from core.models import AudioSegment as DomainAudioSegment
            mock_segment = DomainAudioSegment(
                path=str(audio_file),
                duration=60.0,
                sample_rate=16000,
                channels=1,
                original_path=str(audio_file),
            )
            mock_preprocess.return_value = mock_segment

            mock_engine = MagicMock()
            mock_engine.transcribe.return_value = mock_utterances
            mock_factory.return_value = mock_engine

            pipeline = Pipeline(config)
            result = pipeline.run(
                audio_path=str(audio_file),
                duration=60.0,
                offset=None,
                speaker_number=2,
                engine_name="iflytek",
                output_path=str(output_file),
            )

            # 验证返回值
            assert isinstance(result, TranscriptionResult)
            assert result.speaker_count == 2
            assert result.engine_name == "iflytek"
            assert len(result.utterances) == 3

            # 验证输出文件存在且有内容
            assert output_file.exists()
            content = output_file.read_text(encoding="utf-8")
            assert "说话人1" in content
            assert "说话人2" in content

    def test_pipeline_file_not_found(self, config, tmp_path):
        """输入文件不存在的场景"""
        pipeline = Pipeline(config)
        with pytest.raises(FileNotFoundError):
            pipeline.run(
                audio_path=str(tmp_path / "nonexistent.mp3"),
                duration=60.0,
                offset=None,
                speaker_number=2,
                engine_name="iflytek",
                output_path=str(tmp_path / "out.txt"),
            )

    def test_pipeline_preprocess_error(self, config, tmp_path):
        """预处理失败场景"""
        audio_file = tmp_path / "test.mp3"
        audio_file.write_bytes(b"fake_mp3_data")

        pipeline = Pipeline(config)
        with patch("core.pipeline.preprocess") as mock_preprocess:
            mock_preprocess.side_effect = AudioPreprocessError("格式不支持")

            with pytest.raises(AudioPreprocessError, match="格式不支持"):
                pipeline.run(
                    audio_path=str(audio_file),
                    duration=60.0,
                    offset=None,
                    speaker_number=2,
                    engine_name="iflytek",
                    output_path=str(tmp_path / "out.txt"),
                )

    def test_pipeline_asr_error(self, config, tmp_path):
        """ASR 转写失败场景"""
        audio_file = tmp_path / "test.wav"
        audio_file.write_bytes(b"fake_wav_data")

        with patch("core.pipeline.preprocess") as mock_preprocess, \
             patch("core.pipeline.EngineFactory.create") as mock_factory:

            from core.models import AudioSegment as DomainAudioSegment
            mock_segment = DomainAudioSegment(
                path=str(audio_file),
                duration=60.0,
                sample_rate=16000,
                channels=1,
            )
            mock_preprocess.return_value = mock_segment

            mock_engine = MagicMock()
            mock_engine.transcribe.side_effect = ASREngineError("转写失败")
            mock_factory.return_value = mock_engine

            pipeline = Pipeline(config)
            with pytest.raises(ASREngineError, match="转写失败"):
                pipeline.run(
                    audio_path=str(audio_file),
                    duration=60.0,
                    offset=None,
                    speaker_number=2,
                    engine_name="iflytek",
                    output_path=str(tmp_path / "out.txt"),
                )

    def test_pipeline_config_error(self, config, tmp_path):
        """配置错误场景"""
        audio_file = tmp_path / "test.wav"
        audio_file.write_bytes(b"fake_wav_data")

        with patch("core.pipeline.preprocess") as mock_preprocess, \
             patch("core.pipeline.EngineFactory.create") as mock_factory:

            from core.models import AudioSegment as DomainAudioSegment
            mock_segment = DomainAudioSegment(
                path=str(audio_file),
                duration=60.0,
                sample_rate=16000,
                channels=1,
            )
            mock_preprocess.return_value = mock_segment
            mock_factory.side_effect = ConfigError("引擎不存在")

            pipeline = Pipeline(config)
            with pytest.raises(ConfigError, match="引擎不存在"):
                pipeline.run(
                    audio_path=str(audio_file),
                    duration=60.0,
                    offset=None,
                    speaker_number=2,
                    engine_name="unknown",
                    output_path=str(tmp_path / "out.txt"),
                )
