# Podcast Transcriber — 播客语音识别与说话人分离工具

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-≥3.9-blue.svg)](https://www.python.org/)

将播客音频文件自动转写成带时间戳和说话人标注的文本，输出为 txt 文件。

**技术选型**：讯飞开放平台「录音文件转写大模型」API（原生支持说话人分离）

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

**系统依赖**：需要安装 [ffmpeg](https://ffmpeg.org)（≥ 4.0）

### 2. 配置讯飞密钥

```bash
cp config.example.yaml config.yaml
```

编辑 `config.yaml`，填入讯飞控制台的凭证：

```yaml
engines:
  iflytek:
    app_id: "你的APPID"
    api_key: "你的APIKey"
    api_secret: "你的APISecret"
```

> 密钥获取：登录 [讯飞开放平台控制台](https://console.xfyun.cn) → 创建应用 → 开通「录音文件转写大模型」→ 查看 API 密钥

### 3. 运行

```bash
python main.py --audio "你的音频文件.mp3"
```

---

## 使用说明

### 命令行参数

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `--audio` | str | **必填** | 输入音频文件路径 |
| `--duration` | int | 60 | 截取时长（秒），设为大于音频长度的值可处理完整文件 |
| `--offset` | float | 无 | 手动指定截取起始位置（秒），不指定则基于 VAD 自动选择语音最丰富的片段 |
| `--speakers` | int | 2 | 期望的说话人数量，0 = 自动检测 |
| `--engine` | str | iflytek | ASR 引擎选择 |
| `--output` | str | ./output/transcript.txt | 输出文件路径 |
| `--config` | str | ./config.yaml | 配置文件路径 |

### 使用示例

```bash
# 最简用法：处理60秒片段
python main.py --audio podcast.mp3

# 处理完整音频（6分钟）
python main.py --audio podcast.mp3 --duration 360

# 自动检测说话人数量
python main.py --audio podcast.mp3 --speakers 0

# 从第30秒开始截取
python main.py --audio podcast.mp3 --offset 30

# 指定输出路径
python main.py --audio podcast.mp3 --output ./output/我的结果.txt
```

### 输出格式

```text
00:00:00 - 00:00:16 说话人1
说话内容第一行，长文本会自动折行处理，保持可读性。

00:00:16 - 00:00:20 说话人2
说话内容继续。
```

---

## 项目架构

```
├── main.py                        # CLI 入口，程序启动点
├── config.yaml                    # 配置文件（API密钥等，不提交Git）
├── config.example.yaml            # 配置文件模板（脱敏版）
├── requirements.txt               # Python 依赖
│
├── core/                          # 核心业务逻辑
│   ├── models.py                  # 领域模型（Utterance, AudioSegment 等）
│   ├── audio_preprocessor.py      # 音频预处理（转码 / 切片 / VAD）
│   └── pipeline.py                # 流水线编排器
│
├── engines/                       # ASR 引擎层（策略模式）
│   ├── base.py                    # ASREngine 抽象基类
│   ├── iflytek.py                 # 讯飞录音文件转写大模型 实现
│   └── factory.py                 # 引擎工厂（注册表模式）
│
├── formatter/                     # 输出格式化
│   └── txt_formatter.py           # 格式化为题目要求的 txt 格式
│
├── tests/                         # 单元测试（37个）
│   ├── test_audio_preprocessor.py
│   ├── test_iflytek.py
│   ├── test_pipeline.py
│   └── test_txt_formatter.py
│
└── output/                        # 输出目录
    └── transcript.txt
```

### 设计模式

| 模式 | 位置 | 说明 |
|------|------|------|
| **策略模式** | engines/ | 运行时切换 ASR 引擎（讯飞 / 阿里云 / Whisper） |
| **工厂模式** | engines/factory.py | 集中管理引擎创建，新增引擎只需注册 |
| **责任链模式** | core/pipeline.py | 预处理 → ASR → 格式化，各阶段独立 |

### 数据处理流程

```
原始音频（MP3/FLAC/M4A…）
    │
    ▼
音频预处理（ffmpeg + pydub）
    ├── 格式转码 → WAV / 16kHz / 16bit / 单声道
    ├── VAD 语音检测 → 滑动窗口选最优片段
    └── 静音裁剪
    │
    ▼
讯飞录音文件转写大模型 API
    ├── HMAC-SHA1 签名鉴权
    ├── POST /v2/upload → 上传音频
    └── GET  /v2/getResult → 轮询结果
    │
    ▼
Lattice2 解析（词格 + 说话人标注）
    │
    ▼
格式化输出
    ├── 时间戳 HH:MM:SS
    ├── 说话人标注
    ├── 同说话人合并
    └── 长文本折行
    │
    ▼
txt 文件
```

---

## 运行测试

```bash
pytest tests/ -v
```

```
tests/test_audio_preprocessor.py ... 10 passed
tests/test_iflytek.py ............ 9 passed
tests/test_pipeline.py ......... 8 passed
tests/test_txt_formatter.py ....... 10 passed
============================= 37 passed =============================
```

---

## 扩展能力（二期规划）

- [ ] 支持阿里云 ASR 引擎（通义听悟 API）
- [ ] 支持本地 OpenAI Whisper + pyannote 说话人分离（完全离线）
- [ ] 输出格式扩展：SRT 字幕、JSON、Markdown
- [ ] Web UI（Gradio 界面）
- [ ] 批量音频处理

---

## 技术栈

| 组件 | 技术 |
|------|------|
| 语言 | Python ≥ 3.9 |
| ASR 引擎 | 讯飞录音文件转写大模型 |
| 音频处理 | ffmpeg + pydub |
| VAD | pydub silence detection |
| HTTP | requests |
| 配置 | pyyaml |
| CLI | argparse |
| 测试 | pytest + pytest-mock |

---

## 许可证

MIT License — 详见 [LICENSE](LICENSE) 文件。
