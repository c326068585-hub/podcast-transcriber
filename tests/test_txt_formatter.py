"""输出格式化模块 — 单元测试

测试覆盖：
- 单片段格式化
- 多片段格式化
- 同说话人合并
- 时间戳格式化
- 长文本折行
- 空输入处理
"""

import pytest
from core.models import Utterance
from formatter.txt_formatter import (
    format_transcript,
    _format_timestamp,
    _merge_consecutive_speakers,
)


class TestTimestampFormat:
    """时间戳格式化测试"""

    def test_zero_seconds(self):
        assert _format_timestamp(0) == "00:00:00"

    def test_one_minute_thirty_seconds(self):
        assert _format_timestamp(90) == "00:01:30"

    def test_one_hour(self):
        assert _format_timestamp(3661) == "01:01:01"

    def test_milliseconds_truncated(self):
        """毫秒部分应被截断"""
        assert _format_timestamp(90.999) == "00:01:30"


class TestMergeConsecutive:
    """同说话人合并测试"""

    def test_no_merge_different_speakers(self):
        utterances = [
            Utterance(0, 10, "说话人1", "你好"),
            Utterance(10, 20, "说话人2", "你也好"),
        ]
        merged = _merge_consecutive_speakers(utterances)
        assert len(merged) == 2

    def test_merge_same_speaker(self):
        utterances = [
            Utterance(0, 10, "说话人1", "第一句"),
            Utterance(10, 20, "说话人1", "第二句"),
            Utterance(20, 30, "说话人2", "回答"),
        ]
        merged = _merge_consecutive_speakers(utterances)
        assert len(merged) == 2
        # 合并后的第一个片段
        assert merged[0].start == 0
        assert merged[0].end == 20
        assert merged[0].speaker == "说话人1"
        assert "第一句" in merged[0].text
        assert "第二句" in merged[0].text

    def test_empty_list(self):
        assert _merge_consecutive_speakers([]) == []

    def test_single_utterance(self):
        utterances = [Utterance(0, 10, "说话人1", "唯一片段")]
        merged = _merge_consecutive_speakers(utterances)
        assert len(merged) == 1
        assert merged[0].text == "唯一片段"


class TestFormatTranscript:
    """格式化输出测试"""

    def test_format_single_utterance(self):
        utterances = [Utterance(0, 15, "说话人1", "大家好")]
        result = format_transcript(utterances, merge_consecutive=False)
        assert "00:00:00 - 00:00:15 说话人1" in result
        assert "大家好" in result

    def test_format_multiple_utterances(self):
        utterances = [
            Utterance(0, 15, "说话人1", "内容1"),
            Utterance(15, 30, "说话人2", "内容2"),
        ]
        result = format_transcript(utterances, merge_consecutive=False)
        assert "00:00:00 - 00:00:15 说话人1" in result
        assert "00:00:15 - 00:00:30 说话人2" in result

    def test_empty_input(self):
        assert format_transcript([], merge_consecutive=True) == ""

    def test_long_text_wrapping(self):
        """长文本应被折行"""
        long_text = "测试文本" * 30  # 120 字符
        utterances = [Utterance(0, 30, "说话人1", long_text)]
        result = format_transcript(utterances, line_width=40, merge_consecutive=False)
        lines = result.strip().split("\n")
        content_lines = [l for l in lines if not l.startswith("00:") and l.strip()]
        # 有多个内容行（被折行）
        assert len(content_lines) >= 2

    def test_merge_integration(self):
        """合并功能集成测试"""
        utterances = [
            Utterance(0, 10, "说话人1", "第一段"),
            Utterance(10, 20, "说话人1", "第二段"),
        ]
        result = format_transcript(utterances, merge_consecutive=True)
        # 应该只有1个时间戳行
        assert result.count("说话人1") == 1
        # start 应该是 0
        assert "00:00:00" in result
