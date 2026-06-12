# 播客语音识别与说话人分离工具 — 架构设计文档

> **项目目标**：将播客音频文件转写成带时间戳和说话人标注的文本，输出为 txt 文件。
>
> **技术选型**：讯飞开放平台「语音转写」API（原生支持说话人分离）

---

## 一、整体架构概览

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLI / Config Layer                       │
│                   (argparse + config.yaml)                       │
└─────────────────────────────┬───────────────────────────────────┘
                              │
┌─────────────────────────────▼───────────────────────────────────┐
│                      Pipeline Orchestrator                       │
│                    (责任链 / Pipeline 模式)                       │
└─────────────────────────────┬───────────────────────────────────┘
                              │
     ┌────────────────────────┼────────────────────────┐
     ▼                        ▼                         ▼
┌──────────┐    ┌──────────────────────┐    ┌──────────────────┐
│  Audio    │    │    ASR Engine        │    │  Result Merger   │
│Preprocessor│   │  (策略模式)           │    │  & Formatter     │
└──────────┘    └──────────┬───────────┘    └──────────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ 讯飞 语转写│ │ 阿里云 ASR│ │ 本地Whisper│
        │ (原生说话人│ │ (备用)    │ │ (离线备用) │
        │  分离)    │ │           │ │           │
        └──────────┘ └──────────┘ └──────────┘
```

---

## 二、核心设计决策

### 决策 1：ASR 引擎选型 — 讯飞「语音转写」API

讯飞开放平台有两个相关产品：

| 产品 | 适用场景 | 说话人分离 | 调用方式 |
|------|----------|------------|----------|
| **语音听写** | 实时短音频（≤60s） | ❌ 不支持 | 流式 WebSocket |
| **语音转写** | 离线长音频（最长5小时） | ✅ 原生支持 | HTTP 异步（上传→轮询） |

**选择「语音转写」的原因**：一次 API 调用即可拿到带时间戳、分说话人的完整转写结果，无需额外集成 Speaker Diarization 模块。这是架构简化的关键决策。

**成本估算**：
- 6分钟音频转写约消耗 **0.6-1.0 元**（截至2026年6月，具体参考讯飞官方定价）
- 需要提前在[讯飞开放平台](https://console.xfyun.cn)注册应用，开通「语音转写」服务

---

### 决策 2：策略模式隔离 ASR 引擎

通过策略模式抽象 `ASREngine` 接口，核心业务逻辑不依赖于具体引擎实现：

- **优势 1 — 可替换**：未来可无缝切换为阿里云、腾讯云、本地 Whisper + pyannote 等方案
- **优势 2 — 可测试**：单测时可 Mock ASREngine，不依赖真实网络调用
- **优势 3 — 可降级**：主引擎失败时可自动切换备用引擎

**核心接口定义**：

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List

@dataclass
class Utterance:
    """一次完整的说话片段"""
    start: float        # 起始时间（秒）
    end: float          # 结束时间（秒）
    speaker: str        # 说话人标识，如 "说话人1"、"说话人2"
    text: str           # 转写文本内容

@dataclass
class AudioSegment:
    """预处理后的音频片段信息"""
    path: str           # 音频文件路径
    duration: float     # 时长（秒）
    sample_rate: int    # 采样率（Hz）
    channels: int       # 声道数

class ASREngine(ABC):
    """ASR 引擎抽象接口"""

    @abstractmethod
    def transcribe(self, audio_path: str, speaker_number: int = 2) -> List[Utterance]:
        """
        将音频转写为带说话人标签的文本

        Args:
            audio_path:   音频文件路径
            speaker_number: 期望的说话人数量（0表示自动检测）

        Returns:
            按时间排序的 Utterance 列表

        Raises:
            ASREngineError: 转写失败时抛出
        """
        ...
```

---

### 决策 3：音频预处理独立为单独模块

原始播客音频可能存在格式不兼容的问题（如 44.1kHz、立体声、FLAC/M4A 等），独立预处理层负责：

| 处理步骤 | 说明 | 工具 |
|----------|------|------|
| **格式转码** | 统一转为 API 要求的格式 | ffmpeg / pydub |
| **采样率转换** | 转为 16kHz（讯飞要求） | ffmpeg |
| **声道合并** | 立体声→单声道 | ffmpeg |
| **音频切片** | 从6分钟中截取1分钟 | pydub |
| **VAD 语音活性检测** | 优先截取语音密度最高的1分钟片段 | webrtcvad / silero-vad |
| **静音裁剪** | 去除首尾过长静音 | pydub |

**推荐的 API 输入格式规格**：

| 参数 | 值 |
|------|-----|
| 文件格式 | WAV / MP3 / PCM |
| 采样率 | 16000 Hz |
| 采样精度 | 16 bit |
| 声道数 | 1（单声道） |
| 大小限制 | ≤ 500 MB |

---

## 三、目录结构

```
podcast-transcriber/
│
├── main.py                    # CLI 入口，程序启动点
├── config.yaml                # 配置文件（API密钥、引擎选择、参数）
├── config.example.yaml        # 配置文件模板（脱敏版，可提交Git）
├── requirements.txt           # Python 依赖
├── README.md                  # 使用说明
│
├── core/                      # 核心业务逻辑
│   ├── __init__.py
│   ├── pipeline.py            # 流水线编排器
│   ├── audio_preprocessor.py  # 音频预处理（转码/切片/VAD）
│   └── models.py              # 领域模型定义
│
├── engines/                   # ASR 引擎层（策略模式）
│   ├── __init__.py
│   ├── base.py                # ASREngine 抽象基类 + 异常定义
│   ├── iflytek.py             # 讯飞语音转写实现
│   └── factory.py             # 引擎工厂（根据配置创建引擎实例）
│
├── formatter/                 # 输出格式化
│   ├── __init__.py
│   └── txt_formatter.py       # 将 Utterance[] 格式化为题目要求的 txt
│
├── tests/                     # 单元测试
│   ├── __init__.py
│   ├── test_audio_preprocessor.py
│   ├── test_pipeline.py
│   ├── test_iflytek.py
│   └── test_txt_formatter.py
│
└── output/                    # 输出目录
    └── .gitkeep
```

---

## 四、模块详细设计

### 4.1 CLI 入口层（main.py）

**职责**：
- 解析命令行参数
- 加载 config.yaml
- 调用 Pipeline 执行
- 处理异常并给出用户友好的提示

**接口设计**：

```python
# 命令行使用方式
python main.py --audio ./podcast.mp3 --duration 60 --speakers 2 --output ./output/result.txt
python main.py --audio ./podcast.wav --auto-speakers            # 自动检测说话人数量
python main.py --help                                           # 查看所有参数
```

**参数表**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `--audio` | str | **必填** | 输入音频文件路径 |
| `--duration` | int | 60 | 截取时长（秒），题目要求60秒 |
| `--offset` | float | None | 手动指定截取起始位置（秒），不指定则基于VAD自动选择 |
| `--speakers` | int | 2 | 说话人数量（0=自动检测） |
| `--engine` | str | "iflytek" | ASR 引擎选择 |
| `--output` | str | "./output/transcript.txt" | 输出文件路径 |
| `--config` | str | "./config.yaml" | 配置文件路径 |

**main.py 伪代码结构**：

```python
def main():
    args = parse_args()
    config = load_config(args.config)

    # 1. 校验输入文件存在
    validate_input(args.audio)

    # 2. 音频预处理
    segment = preprocess(args.audio, args.duration, args.offset)

    # 3. 创建 ASR 引擎
    engine = EngineFactory.create(args.engine, config)

    # 4. 调用 ASR 转写
    utterances = engine.transcribe(segment.path, args.speakers)

    # 5. 格式化输出
    output = format_transcript(utterances)

    # 6. 写入文件
    write_output(output, args.output)

    print(f"转写完成！输出文件：{args.output}")
```

---

### 4.2 领域模型（core/models.py）

```python
from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class Utterance:
    """一次完整的说话片段"""
    start: float        # 起始时间（秒）
    end: float          # 结束时间（秒）
    speaker: str        # 说话人标识，如 "说话人1"
    text: str           # 转写文本内容

@dataclass
class AudioSegment:
    """预处理后的音频片段"""
    path: str           # 文件路径
    duration: float     # 时长（秒）
    sample_rate: int    # 采样率（Hz）
    channels: int       # 声道数
    original_path: str  # 原始文件路径（用于日志追踪）

@dataclass
class TranscriptionResult:
    """转写完整结果"""
    utterances: List[Utterance]
    total_duration: float       # 处理的总时长
    speaker_count: int          # 实际检测到的说话人数量
    engine_name: str            # 使用的引擎名称
    metadata: dict = field(default_factory=dict)  # 扩展元数据

class ASREngineError(Exception):
    """ASR 引擎通用异常"""
    pass

class AudioPreprocessError(Exception):
    """音频预处理异常"""
    pass

class ConfigError(Exception):
    """配置错误异常"""
    pass
```

---

### 4.3 音频预处理模块（core/audio_preprocessor.py）

**VAD 自动切片策略**（核心算法）：

```
输入: 6分钟播客音频
               │
               ▼
     ┌─────────────────────┐
     │  对音频进行 VAD 检测  │  ← webrtcvad / silero-vad
     │  标记语音/静音区间    │
     └─────────┬───────────┘
               │
               ▼
     ┌─────────────────────┐
     │  滑动窗口扫描         │  ← window_size = 60s, step = 5s
     │  计算每个窗口的        │
     │  语音覆盖率           │
     └─────────┬───────────┘
               │
               ▼
     ┌─────────────────────┐
     │  选择语音覆盖率       │
     │  最高的窗口           │  ← 确保截取的1分钟内容最丰富
     └─────────┬───────────┘
               │
               ▼
     ┌─────────────────────┐
     │  格式转码             │  ← 16kHz / 16bit / 单声道 / WAV
     │  输出标准音频片段      │
     └─────────────────────┘
```

**对外接口**：

```python
def preprocess(
    audio_path: str,
    target_duration: float = 60.0,
    offset: Optional[float] = None,
    target_sr: int = 16000,
    target_channels: int = 1,
    target_sample_width: int = 2,  # 16bit = 2 bytes
    output_format: str = "wav"
) -> AudioSegment:
    """
    预处理音频文件

    Args:
        audio_path:        原始音频文件路径
        target_duration:   目标时长（秒）
        offset:            手动指定起始位置，None则自动VAD选择
        target_sr:         目标采样率
        target_channels:   目标声道数
        target_sample_width: 目标采样位宽（bytes）
        output_format:     输出格式

    Returns:
        AudioSegment 对象，包含预处理后音频的元信息
    """
    ...
```

**关键技术选型**：

| 功能 | 库 | 原因 |
|------|-----|------|
| 音频编解码 | `pydub` | 封装 ffmpeg，API 简洁，支持绝大多数格式 |
| VAD 语音检测 | `silero-vad` | 准确的深度学习 VAD，优于传统 webrtcvad |
| 底层转码 | `ffmpeg`（系统依赖） | 音频处理的工业标准 |

---

### 4.4 ASR 引擎 — 讯飞实现（engines/iflytek.py）

**讯飞语音转写 API 调用流程**：

```
Client                                    讯飞开放平台
  │                                           │
  │  ① 鉴权                                   │
  │  使用 API Key + Secret 组装鉴权 Header      │
  │                                           │
  │  ② POST /v1/upload                        │
  │  上传音频文件（multipart/form-data）         │
  │  ─────────────────────────────────────►   │
  │  ◄─────────────────────────────────────   │
  │  返回 { data: { task_id: "xxx" } }         │
  │                                           │
  │  ③ POST /v1/query                         │
  │  { task_id, speaker_number, ... }          │
  │  ─────────────────────────────────────►   │
  │  ◄─────────────────────────────────────   │
  │  返回 { data: {                           │
  │           status: "completed"|"processing",│
  │           result: { sentences: [...] }     │
  │         }}                                 │
  │                                           │
  │  ④ 若 status = "processing"，间隔 2-3 秒   │
  │    继续轮询步骤③                            │
  │                                           │
  │  ⑤ 解析 result.sentences → Utterance[]    │
  │    状态 "completed" → 完成                  │
```

**API 鉴权方式**（讯飞使用 HMAC-SHA256 签名）：

- 需要在 [讯飞开放平台控制台](https://console.xfyun.cn) 创建应用
- 获取 `APP_ID`、`API_KEY`、`API_SECRET`
- 每次请求需携带鉴权 Header（使用 `wsse` 签名算法或讯飞 SDK）

**输入参数**：

| 参数 | 说明 | 取值 |
|------|------|------|
| `task_id` | 上传后获得的任务ID | — |
| `speaker_number` | 说话人数量 | 0（自动检测）/ 2（指定两人） |
| `language` | 语种 | `zh_cn` |
| `role_type` | 角色分离类型 | 1（说话人分离） |

**返回数据结构**（关键字段）：

```json
{
  "data": {
    "status": "completed",
    "result": {
      "sentences": [
        {
          "bg": "0",        // 开始时间（毫秒）
          "ed": "15000",    // 结束时间（毫秒）
          "spk": "0",       // 说话人编号（0, 1, ...）
          "onebest": "大家好欢迎收听今天的播客节目",
          "si": 0           // 语义分段标识
        },
        {
          "bg": "15000",
          "ed": "60000",
          "spk": "1",
          "onebest": "今天我们来聊一个非常有趣的话题",
          "si": 0
        }
      ]
    }
  }
}
```

**实现关键逻辑**：

```python
class IflytekEngine(ASREngine):
    def __init__(self, app_id: str, api_key: str, api_secret: str):
        self.app_id = app_id
        self.api_key = api_key
        self.api_secret = api_secret

    def transcribe(self, audio_path: str, speaker_number: int = 2) -> List[Utterance]:
        # 1. 上传音频 → task_id
        task_id = self._upload(audio_path)

        # 2. 轮询等待完成
        result = self._poll_until_complete(task_id, speaker_number)

        # 3. 解析 sentences → List[Utterance]
        utterances = self._parse_sentences(result)
        return utterances

    def _upload(self, audio_path: str) -> str:
        """上传音频文件，返回 task_id"""
        ...

    def _poll_until_complete(self, task_id: str, speaker_number: int) -> dict:
        """
        轮询查询转写结果
        - 间隔: 2-3 秒
        - 超时: 300 秒（5 分钟）
        - 最大重试: 100 次
        """
        ...

    def _parse_sentences(self, raw_result: dict) -> List[Utterance]:
        """将 API 返回的 JSON 转成领域模型"""
        ...
```

**轮询策略**：

```python
POLL_INTERVAL = 3        # 轮询间隔（秒）
POLL_TIMEOUT = 300       # 总超时（秒）
MAX_RETRIES = 100        # 最大重试次数

def _poll_until_complete(self, task_id, speaker_number):
    start_time = time.time()
    retries = 0

    while retries < MAX_RETRIES:
        if time.time() - start_time > POLL_TIMEOUT:
            raise ASREngineError("转写超时，请稍后重试")

        response = self._query_task(task_id, speaker_number)
        status = response["data"]["status"]

        if status == "completed":
            return response
        elif status == "failed":
            raise ASREngineError(f"转写失败: {response}")

        time.sleep(POLL_INTERVAL)
        retries += 1

    raise ASREngineError("超过最大重试次数")
```

---

### 4.5 引擎工厂（engines/factory.py）

```python
class EngineFactory:
    _registry: Dict[str, Type[ASREngine]] = {
        "iflytek": IflytekEngine,
        # 未来扩展：
        # "aliyun": AliyunEngine,
        # "whisper": WhisperEngine,
    }

    @classmethod
    def register(cls, name: str, engine_cls: Type[ASREngine]):
        """注册新的引擎实现"""
        cls._registry[name] = engine_cls

    @classmethod
    def create(cls, name: str, config: dict) -> ASREngine:
        """
        根据配置创建引擎实例

        Args:
            name:   引擎名称
            config: 完整配置字典

        Returns:
            ASREngine 实例

        Raises:
            ConfigError: 引擎不存在或配置缺失时抛出
        """
        if name not in cls._registry:
            raise ConfigError(f"不支持的引擎: {name}，可选: {list(cls._registry.keys())}")

        engine_config = config.get("engines", {}).get(name, {})
        engine_cls = cls._registry[name]
        return engine_cls(**engine_config)
```

---

### 4.6 输出格式化（formatter/txt_formatter.py）

**题目要求的输出格式**：

```text
00:00:00 - 00:00:15 说话人1
说话内容第一行，可能比较长所以需要适当折行处理，保持可读性。

00:00:15 - 00:01:00 说话人2
说话内容继续。

……
```

**实现规范**：

```python
def format_transcript(utterances: List[Utterance]) -> str:
    """
    将 Utterance 列表格式化为题目要求的 txt 格式

    格式化规则：
    1. 时间格式为 HH:MM:SS（不足两位补零）
    2. 时间戳后面直接跟说话人标识（空格分隔）
    3. 说话内容另起一行
    4. 每个说话片段之间用空行分隔
    5. 长文本自动折行（建议每行不超过80个中文字符）
    6. 相邻同一说话人的片段合并（可选优化）

    Args:
        utterances: 按时间排序的 Utterance 列表

    Returns:
        格式化后的文本字符串
    """
    ...


def _format_timestamp(seconds: float) -> str:
    """将秒数格式化为 HH:MM:SS"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _merge_consecutive_speakers(utterances: List[Utterance]) -> List[Utterance]:
    """
    合并相邻的同一说话人片段（可选优化）
    避免输出中出现大量碎片化的同说话人片段
    """
    ...
```

---

### 4.7 流水线编排器（core/pipeline.py）

```python
class Pipeline:
    """
    转写流水线编排器

    职责：
    - 协调预处理 → ASR → 格式化的完整流程
    - 处理各阶段的异常
    - 提供执行摘要
    """

    def __init__(self, config: dict):
        self.config = config

    def run(self, audio_path: str, duration: float, offset: Optional[float],
            speaker_number: int, engine_name: str, output_path: str) -> TranscriptionResult:
        """
        执行完整的转写流水线

        流程:
        1. 音频预处理
        2. 创建 ASR 引擎
        3. 调用 ASR 转写
        4. 格式化输出
        5. 写入文件
        6. 返回 TranscriptionResult
        """
        ...
```

**异常处理策略**：

| 异常类型 | 处理方式 |
|----------|----------|
| `AudioPreprocessError` | 提示音频格式不支持，给出格式建议 |
| `ASREngineError`（鉴权） | 提示检查 API Key / Secret 配置 |
| `ASREngineError`（转写失败） | 建议重试或切换引擎 |
| `ASREngineError`（超时） | 建议稍后重试 |
| `ConfigError` | 提示检查 config.yaml |
| `FileNotFoundError` | 提示检查音频文件路径 |

---

## 五、配置文件设计（config.yaml）

```yaml
# ============================================
# 播客语音识别工具 — 配置文件
# ============================================

# 默认引擎
default_engine: iflytek

# 讯飞引擎配置
engines:
  iflytek:
    app_id: "YOUR_APP_ID"           # 讯飞控制台获取
    api_key: "YOUR_API_KEY"         # 讯飞控制台获取
    api_secret: "YOUR_API_SECRET"   # 讯飞控制台获取
    # API 地址（一般无需修改）
    upload_url: "https://zwapi.xfyun.cn/v1/upload"
    query_url: "https://zwapi.xfyun.cn/v1/query"

# 音频预处理配置
preprocess:
  target_sample_rate: 16000        # 目标采样率
  target_channels: 1               # 目标声道数（单声道）
  target_sample_width: 2           # 采样位宽 bytes（2=16bit）
  output_format: "wav"             # 输出格式
  segment_duration: 60             # 截取时长（秒）

# 轮询配置
polling:
  interval: 3                      # 轮询间隔（秒）
  timeout: 300                     # 超时时间（秒）
  max_retries: 100                 # 最大重试次数

# 输出配置
output:
  line_width: 80                   # 长文本折行宽度
  merge_consecutive: true          # 是否合并相邻同说话人片段
  encoding: "utf-8"                # 输出文件编码
```

**配置模板文件（config.example.yaml）**：将上述内容中的敏感值替换为占位符，可安全提交到 Git。

---

## 六、依赖清单（requirements.txt）

```text
# ASR SDK（按需选择）
websocket-client>=1.6.0          # 讯飞 WebSocket 通信

# HTTP 请求
requests>=2.31.0                 # HTTP 客户端

# 音频处理
pydub>=0.25.1                    # 音频格式转换、切片

# VAD 语音活性检测
silero-vad>=5.0                  # 深度学习 VAD（推荐）
# webrtcvad>=2.0.24              # 备选，传统 VAD

# 配置管理
pyyaml>=6.0                      # YAML 配置解析

# 命令行
# (argparse 为 Python 标准库，无需安装)

# 开发/测试
pytest>=7.0                      # 测试框架
pytest-mock>=3.10                # Mock 支持
```

**系统依赖**：

| 依赖 | 版本 | 安装方式 |
|------|------|----------|
| ffmpeg | ≥ 4.0 | `brew install ffmpeg` (macOS) / `apt install ffmpeg` (Linux) / 官网下载 (Windows) |
| Python | ≥ 3.9 | [python.org](https://www.python.org) |

---

## 七、关键设计原则总结

| 原则 | 体现位置 | 说明 |
|------|----------|------|
| **单一职责** | 整体结构 | 预处理、ASR、格式化每个模块只做一件事 |
| **开闭原则** | 引擎层 | 新增 ASR 引擎只需实现接口并注册，不修改现有代码 |
| **依赖倒置** | Pipeline | Pipeline 依赖抽象 `ASREngine` 接口，而非具体引擎实现 |
| **策略模式** | 引擎层 | 运行时根据配置选择引擎，算法可互换 |
| **工厂模式** | EngineFactory | 集中管理引擎创建逻辑 |
| **可测试性** | 全模块 | 每层可独立单测，引擎层可 Mock |
| **可配置性** | config.yaml | API 密钥、引擎选择、参数调优全部外置 |
| **Fail Fast** | 入口校验 | 输入文件检查、配置校验在前，避免运行时半途报错 |

---

## 八、测试策略

| 测试层级 | 测试内容 | 框架 |
|----------|----------|------|
| **单元测试** | AudioPreprocessor（用短音频验证格式转换）、TxtFormatter（验证格式化输出）、IflytekEngine（Mock API 响应） | pytest + pytest-mock |
| **集成测试** | Pipeline 端到端（用小音频+真实API或Mock）、工厂创建引擎 | pytest |
| **边界测试** | 空音频、超长音频、纯静音、单说话人、多说话人 | pytest |

**测试用例清单**：

```
tests/
├── test_audio_preprocessor.py
│   ├── test_convert_format_to_wav()       # 格式转码
│   ├── test_resample_to_16k()             # 采样率转换
│   ├── test_stereo_to_mono()              # 立体声转单声道
│   ├── test_extract_segment()             # 音频切片
│   ├── test_vad_select_best_segment()     # VAD 最佳片段选择
│   └── test_handle_empty_audio()          # 空音频处理
│
├── test_txt_formatter.py
│   ├── test_format_single_utterance()     # 单片段格式化
│   ├── test_format_multiple_utterances()  # 多片段格式化
│   ├── test_merge_consecutive_speakers()  # 合并相邻同说话人
│   ├── test_timestamp_format()            # 时间戳格式化
│   └── test_long_text_wrapping()          # 长文本折行
│
├── test_iflytek.py
│   ├── test_parse_sentences()             # API 响应解析
│   ├── test_poll_until_complete()         # 轮询逻辑
│   ├── test_auth_header()                 # 鉴权 Header 组装
│   └── test_handle_api_error()            # API 错误处理
│
└── test_pipeline.py
    ├── test_end_to_end_with_mock()        # 端到端 Mock 测试
    ├── test_pipeline_config_error()       # 配置错误处理
    └── test_pipeline_preprocess_error()   # 预处理错误处理
```

---

## 九、关键技术风险与缓解措施

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| **讯飞说话人分离准确度不足** | 播客中有重叠对话、背景音乐时分离效果下降 | 在输出中标注置信度低的片段；允许手动调整 `speaker_number` 参数 |
| **VAD 在嘈杂场景失效** | 选择的1分钟片段可能包含大量非语音内容 | 使用 silero-vad（深度学习 VAD）比传统方法更鲁棒；允许 `--offset` 手动指定 |
| **讯飞 API 调用超时** | 网络波动或服务繁忙导致转写失败 | 合理设置轮询间隔和超时；支持断点重试 |
| **音频格式不兼容** | 部分容器格式（如 OGG、FLAC）可能不被支持 | 预处理层统一转为 WAV；pydub 支持 30+ 格式 |
| **API 密钥泄露** | 密钥被提交到代码仓库 | 使用 config.yaml（加入 .gitignore）；提供 config.example.yaml 模板 |

---

## 十、扩展能力（二期规划，不在当前交付范围）

- [ ] 支持阿里云 ASR 引擎（阿里通义听悟 API）
- [ ] 支持本地 OpenAI Whisper + pyannote 说话人分离（完全离线）
- [ ] 输出格式扩展：SRT 字幕、JSON、Markdown
- [ ] 实时语音识别模式（WebSocket 流式）
- [ ] 批量音频处理
- [ ] Web UI（Gradio 界面）

---

> **文档版本**: v1.0
> **创建日期**: 2026-06-10
