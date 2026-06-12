"""播客语音识别与说话人分离工具 — CLI 入口

使用方式：
    python main.py --audio ./podcast.mp3 --duration 60 --speakers 2 --output ./output/result.txt
    python main.py --audio ./podcast.wav --auto-speakers
    python main.py --help
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

import yaml

from core.pipeline import Pipeline
from core.models import (
    ASREngineError,
    AudioPreprocessError,
    ConfigError,
)


def parse_args() -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="播客语音识别与说话人分离工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py --audio ./podcast.mp3
  python main.py --audio ./podcast.mp3 --duration 60 --speakers 2
  python main.py --audio ./podcast.wav --auto-speakers --output ./my_result.txt
  python main.py --audio ./podcast.mp3 --offset 30 --duration 60
        """,
    )

    parser.add_argument(
        "--audio",
        type=str,
        required=True,
        help="输入音频文件路径（必填）",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="截取时长（秒），默认60秒",
    )
    parser.add_argument(
        "--offset",
        type=float,
        default=None,
        help="手动指定截取起始位置（秒），不指定则基于 VAD 自动选择",
    )
    parser.add_argument(
        "--speakers",
        type=int,
        default=2,
        help="说话人数量，0=自动检测，默认2",
    )
    parser.add_argument(
        "--engine",
        type=str,
        default="iflytek",
        help="ASR 引擎选择，默认 iflytek",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="./output/transcript.txt",
        help="输出文件路径，默认 ./output/transcript.txt",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="./config.yaml",
        help="配置文件路径，默认 ./config.yaml",
    )

    return parser.parse_args()


def load_config(config_path: str) -> dict:
    """加载 YAML 配置文件

    Args:
        config_path: 配置文件路径

    Returns:
        配置字典

    Raises:
        ConfigError: 文件不存在或解析失败
    """
    if not os.path.isfile(config_path):
        raise ConfigError(
            f"配置文件不存在: {config_path}\n"
            f"请复制 config.example.yaml 为 config.yaml 并填入真实值"
        )

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(f"配置文件解析失败: {e}")

    if config is None:
        raise ConfigError("配置文件为空")

    return config


def main():
    """主入口函数"""
    try:
        args = parse_args()

        # 1. 加载配置
        print(f"[CLI] 加载配置: {args.config}")
        config = load_config(args.config)

        # 2. 校验输入文件
        if not os.path.isfile(args.audio):
            print(f"[错误] 音频文件不存在: {args.audio}")
            sys.exit(1)

        # 3. 创建流水线并执行
        pipeline = Pipeline(config)
        result = pipeline.run(
            audio_path=args.audio,
            duration=args.duration,
            offset=args.offset,
            speaker_number=args.speakers,
            engine_name=args.engine,
            output_path=args.output,
        )

        # 4. 输出摘要
        print()
        print("=" * 50)
        print("转写完成!")
        print(f"  音频时长:   {result.total_duration:.1f} 秒")
        print(f"  说话人数:   {result.speaker_count}")
        print(f"  转写片段:   {len(result.utterances)}")
        print(f"  使用引擎:   {result.engine_name}")
        print(f"  输出文件:   {args.output}")
        print("=" * 50)

    except ConfigError as e:
        print(f"[配置错误] {e}")
        print("请检查 config.yaml 是否存在且配置正确。")
        print("提示: 复制 config.example.yaml 为 config.yaml 并填入真实 API 密钥。")
        sys.exit(2)

    except AudioPreprocessError as e:
        print(f"[预处理错误] {e}")
        print("建议: 确认音频文件格式正确，并确保已安装 ffmpeg。")
        sys.exit(3)

    except ASREngineError as e:
        print(f"[转写错误] {e}")
        print("建议: 检查网络连接和 API 密钥配置，或稍后重试。")
        sys.exit(4)

    except FileNotFoundError as e:
        print(f"[文件错误] {e}")
        sys.exit(5)

    except KeyboardInterrupt:
        print("\n[中断] 用户取消操作")
        sys.exit(130)

    except Exception as e:
        print(f"[未知错误] {type(e).__name__}: {e}")
        sys.exit(99)


if __name__ == "__main__":
    main()
