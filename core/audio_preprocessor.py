"""音频预处理模块

负责将原始播客音频文件转换为 ASR 引擎可接受的标准化格式，
并通过 VAD 语音活性检测自动选择语音密度最高的片段。

核心功能：
1. 格式转码 — 任意格式 → WAV / 16kHz / 16bit / 单声道
2. VAD 检测 + 滑动窗口 — 自动选择语音最丰富的 60s 片段
3. 手动 offset — 允许用户指定截取起始位置
4. 静音裁剪 — 去除首尾过长静音
"""

import os
import tempfile
from pathlib import Path
from typing import Optional

from pydub import AudioSegment as PydubSegment
from pydub.silence import detect_nonsilent

from .models import AudioSegment as DomainAudioSegment, AudioPreprocessError

# ============================================================
# 常量配置
# ============================================================

# 讯飞 API 要求的音频格式
TARGET_SAMPLE_RATE = 16000       # 16kHz
TARGET_CHANNELS = 1              # 单声道
TARGET_SAMPLE_WIDTH = 2          # 16bit = 2 bytes
TARGET_FORMAT = "wav"

# VAD / 切片默认参数
DEFAULT_SEGMENT_DURATION = 60.0  # 默认截取时长（秒）
SLIDING_WINDOW_STEP = 5.0        # 滑动窗口步长（秒）

# 静音检测参数
SILENCE_THRESHOLD = -40          # 静音阈值（dBFS），低于此值为静音
MIN_SILENCE_LEN = 500            # 最小静音长度（ms）


# ============================================================
# 公开接口
# ============================================================

def preprocess(
    audio_path: str,
    target_duration: float = DEFAULT_SEGMENT_DURATION,
    offset: Optional[float] = None,
    target_sr: int = TARGET_SAMPLE_RATE,
    target_channels: int = TARGET_CHANNELS,
    target_sample_width: int = TARGET_SAMPLE_WIDTH,
    output_format: str = TARGET_FORMAT,
) -> DomainAudioSegment:
    """预处理音频文件

    处理流程：
    1. 校验输入文件存在
    2. 加载音频
    3. 格式转码（采样率、声道、位宽、格式）
    4. 根据 offset 参数决定切片策略：
       - offset=None → VAD 自动选择语音密度最高的片段
       - offset=数值  → 从指定位置截取
    5. 静音裁剪
    6. 导出标准化音频文件

    Args:
        audio_path:         原始音频文件路径
        target_duration:    目标截取时长（秒），默认60秒
        offset:             手动指定起始位置（秒），None则自动VAD选择
        target_sr:          目标采样率（Hz），默认16000
        target_channels:    目标声道数，默认1（单声道）
        target_sample_width: 目标采样位宽（bytes），默认2（16bit）
        output_format:      输出音频格式，默认"wav"

    Returns:
        AudioSegment 对象，包含预处理后音频的路径和元信息

    Raises:
        AudioPreprocessError: 输入文件不存在、格式不支持或处理失败
    """
    # 1. 校验输入文件
    if not os.path.isfile(audio_path):
        raise AudioPreprocessError(f"音频文件不存在: {audio_path}")

    # 2. 加载音频（pydub 自动检测格式）
    try:
        audio = PydubSegment.from_file(audio_path)
    except Exception as e:
        raise AudioPreprocessError(f"无法加载音频文件，格式可能不支持: {e}")

    original_duration = len(audio) / 1000.0  # pydub 长度单位是毫秒

    # 3. 格式转码
    audio = _convert_format(audio, target_sr, target_channels, target_sample_width)

    # 4. 选择截取片段
    if offset is not None:
        audio = _extract_by_offset(audio, offset, target_duration)
    else:
        audio = _extract_by_vad(audio, target_duration)

    # 5. 静音裁剪（去除首尾过长静音）
    audio = _trim_silence(audio)

    # 6. 导出文件
    output_dir = _get_output_dir()
    output_filename = f"preprocessed_{Path(audio_path).stem}.{output_format}"
    output_path = os.path.join(output_dir, output_filename)

    try:
        audio.export(
            output_path,
            format=output_format,
            parameters=[
                "-ac", str(target_channels),
                "-ar", str(target_sr),
            ],
        )
    except Exception as e:
        raise AudioPreprocessError(f"音频导出失败: {e}")

    # 7. 构建返回对象
    final_duration = len(audio) / 1000.0
    return DomainAudioSegment(
        path=output_path,
        duration=final_duration,
        sample_rate=target_sr,
        channels=target_channels,
        original_path=audio_path,
    )


# ============================================================
# 内部辅助函数
# ============================================================

def _convert_format(
    audio: PydubSegment,
    target_sr: int,
    target_channels: int,
    target_sample_width: int,
) -> PydubSegment:
    """转换音频格式到目标规格

    使用 pydub 提供的方法进行转换：
    - set_frame_rate: 采样率转换
    - set_channels:   声道数转换（立体声→单声道）
    - set_sample_width: 位深转换
    """
    if audio.frame_rate != target_sr:
        audio = audio.set_frame_rate(target_sr)
    if audio.channels != target_channels:
        audio = audio.set_channels(target_channels)
    if audio.sample_width != target_sample_width:
        audio = audio.set_sample_width(target_sample_width)
    return audio


def _extract_by_offset(
    audio: PydubSegment,
    offset: float,
    duration: float,
) -> PydubSegment:
    """根据手动指定的起始位置截取片段

    Args:
        audio:    已转码的音频
        offset:   起始位置（秒）
        duration: 截取时长（秒）

    Returns:
        截取后的音频片段

    Raises:
        AudioPreprocessError: offset 超出音频范围时
    """
    audio_length = len(audio) / 1000.0  # 秒

    if offset < 0:
        raise AudioPreprocessError(f"offset 不能为负数: {offset}")
    if offset >= audio_length:
        raise AudioPreprocessError(
            f"offset ({offset}s) 超出音频总时长 ({audio_length:.1f}s)"
        )

    start_ms = int(offset * 1000)
    end_ms = min(start_ms + int(duration * 1000), len(audio))

    return audio[start_ms:end_ms]


def _extract_by_vad(
    audio: PydubSegment,
    target_duration: float,
) -> PydubSegment:
    """通过 VAD 语音活性检测自动选择语音密度最高的片段

    算法：
    1. 检测音频中的语音/非语音区域
    2. 以 target_duration 为窗口大小、SLIDING_WINDOW_STEP 为步长滑动
    3. 计算每个窗口的语音覆盖率
    4. 选择覆盖率最高的窗口
    5. 若 VAD 检测不到语音，回退到从音频中间截取

    Args:
        audio:           已转码的音频
        target_duration: 目标截取时长（秒）

    Returns:
        语音密度最高的音频片段
    """
    audio_length = len(audio) / 1000.0

    # 如果音频本身就比目标短，直接返回
    if audio_length <= target_duration:
        return audio

    # 1. 检测非静音区域（语音区域）
    try:
        nonsilent_ranges = detect_nonsilent(
            audio,
            min_silence_len=MIN_SILENCE_LEN,
            silence_thresh=SILENCE_THRESHOLD,
        )
    except Exception:
        # detect_nonsilent 在某些音频上可能失败，回退
        nonsilent_ranges = []

    # 2. 如果没有检测到语音区域，或检测失败，回退到中间截取
    if not nonsilent_ranges:
        start_ms = max(0, (audio_length - target_duration) * 1000 / 2)
        end_ms = start_ms + target_duration * 1000
        return audio[int(start_ms):int(end_ms)]

    # 3. 滑动窗口扫描，找语音覆盖率最高的窗口
    target_ms = target_duration * 1000
    step_ms = SLIDING_WINDOW_STEP * 1000
    best_score = -1.0
    best_start_ms = 0.0

    window_start = 0.0
    while window_start + target_ms <= len(audio):
        window_end = window_start + target_ms
        speech_ms = _count_speech_in_window(
            nonsilent_ranges, window_start, window_end
        )
        coverage = speech_ms / target_ms

        if coverage > best_score:
            best_score = coverage
            best_start_ms = window_start

        window_start += step_ms

    # 4. 如果所有窗口语音覆盖率都为 0，回退到中间截取
    if best_score <= 0:
        best_start_ms = max(0, (audio_length * 1000 - target_ms) / 2)

    end_ms = min(best_start_ms + target_ms, len(audio))
    return audio[int(best_start_ms):int(end_ms)]


def _count_speech_in_window(
    nonsilent_ranges: list,
    window_start_ms: float,
    window_end_ms: float,
) -> float:
    """计算给定窗口内的语音总时长（毫秒）

    Args:
        nonsilent_ranges: 非静音区间列表，每个元素为 [start_ms, end_ms]
        window_start_ms:  窗口起始位置（ms）
        window_end_ms:    窗口结束位置（ms）

    Returns:
        窗口内语音总时长（ms）
    """
    total_speech_ms = 0.0
    for seg_start, seg_end in nonsilent_ranges:
        # 计算区间与窗口的重叠部分
        overlap_start = max(seg_start, window_start_ms)
        overlap_end = min(seg_end, window_end_ms)
        if overlap_start < overlap_end:
            total_speech_ms += overlap_end - overlap_start
    return total_speech_ms


def _trim_silence(
    audio: PydubSegment,
    threshold: float = SILENCE_THRESHOLD,
    min_silence_len: int = MIN_SILENCE_LEN,
) -> PydubSegment:
    """去除音频首尾过长静音

    使用 pydub 的 detect_nonsilent 找到语音区间，
    然后裁剪掉首尾的静音部分。如果音频整体语音极少，
    保留至少 50% 的内容以免截取过短。

    Args:
        audio:           音频对象
        threshold:       静音阈值（dBFS）
        min_silence_len: 最小静音长度（ms）

    Returns:
        裁剪后的音频
    """
    try:
        nonsilent = detect_nonsilent(
            audio,
            min_silence_len=min_silence_len,
            silence_thresh=threshold,
        )
    except Exception:
        return audio  # 裁剪失败就原样返回

    if not nonsilent:
        return audio

    first_speech_start = nonsilent[0][0]
    last_speech_end = nonsilent[-1][1]

    # 安全边界：不裁剪过短（至少保留 0.5 秒）
    min_keep_ms = 500
    if last_speech_end - first_speech_start < min_keep_ms:
        return audio

    return audio[first_speech_start:last_speech_end]


def _get_output_dir() -> str:
    """获取音频预处理的输出目录，确保目录存在"""
    # 使用项目根目录下的 output 目录
    project_root = Path(__file__).resolve().parent.parent
    output_dir = project_root / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    return str(output_dir)
