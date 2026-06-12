"""输出格式化模块

将 Utterance 列表格式化为题目要求的 txt 输出格式。

输出格式示例：
    00:00:00 - 00:00:15 说话人1
    说话内容第一行，可能比较长所以需要适当折行处理，保持可读性。

    00:00:15 - 00:01:00 说话人2
    说话内容继续。
"""

import textwrap
from typing import List

from core.models import Utterance


def format_transcript(
    utterances: List[Utterance],
    line_width: int = 80,
    merge_consecutive: bool = True,
) -> str:
    """将 Utterance 列表格式化为题目要求的 txt 格式

    格式化规则：
    1. 时间格式为 HH:MM:SS（不足两位补零）
    2. 时间戳后面直接跟说话人标识（空格分隔）
    3. 说话内容另起一行
    4. 每个说话片段之间用空行分隔
    5. 长文本自动折行（默认每行不超过80个字符）
    6. 相邻同一说话人的片段合并（可选）

    Args:
        utterances:         按时间排序的 Utterance 列表
        line_width:         文本折行宽度，默认80
        merge_consecutive:  是否合并相邻同说话人片段，默认True

    Returns:
        格式化后的文本字符串
    """
    if not utterances:
        return ""

    # 可选：合并相邻的同一说话人片段
    if merge_consecutive:
        utterances = _merge_consecutive_speakers(utterances)

    lines: List[str] = []
    for utterance in utterances:
        # 时间戳行：HH:MM:SS - HH:MM:SS 说话人X
        start_str = _format_timestamp(utterance.start)
        end_str = _format_timestamp(utterance.end)
        timestamp_line = f"{start_str} - {end_str} {utterance.speaker}"
        lines.append(timestamp_line)

        # 内容行：折行处理
        if utterance.text:
            wrapped_text = textwrap.fill(
                utterance.text,
                width=line_width,
                break_long_words=True,
                break_on_hyphens=False,
            )
            lines.append(wrapped_text)

        # 每个片段后加空行（最后一个除外）
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _format_timestamp(seconds: float) -> str:
    """将秒数格式化为 HH:MM:SS

    Args:
        seconds: 时间（秒）

    Returns:
        格式化字符串，如 "00:01:30"

    Examples:
        >>> _format_timestamp(0)
        '00:00:00'
        >>> _format_timestamp(90)
        '00:01:30'
        >>> _format_timestamp(3661)
        '01:01:01'
    """
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _merge_consecutive_speakers(utterances: List[Utterance]) -> List[Utterance]:
    """合并相邻的同一说话人片段

    避免输出中出现大量碎片化的同说话人片段。
    将相邻、同一说话人的 Utterance 合并为一个：
    - start 取第一个片段的 start
    - end 取最后一个片段的 end
    - text 拼接所有文本（用空格分隔）

    Args:
        utterances: 原始 Utterance 列表

    Returns:
        合并后的 Utterance 列表（长度 ≤ 原始列表）
    """
    if not utterances:
        return []

    merged: List[Utterance] = []
    current = utterances[0]

    for next_utt in utterances[1:]:
        if next_utt.speaker == current.speaker:
            # 同一说话人 → 合并
            current = Utterance(
                start=current.start,
                end=next_utt.end,
                speaker=current.speaker,
                text=current.text + " " + next_utt.text,
            )
        else:
            # 不同说话人 → 保存当前，开始新的
            merged.append(current)
            current = next_utt

    merged.append(current)
    return merged
