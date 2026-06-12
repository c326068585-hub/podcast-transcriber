"""讯飞录音文件转写引擎（大模型版）

API: office-api-ist-dx.iflyaisol.com
鉴权: HMAC-SHA1 签名 → HTTP Header `signature`

文档: https://www.xfyun.cn/doc/spark/asr_llm/Ifasr_llm.html
"""

import base64
import hashlib
import hmac
import json
import os
import random
import string
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from typing import List

import requests

from .base import ASREngine
from core.models import Utterance, ASREngineError

POLL_INTERVAL = 5
POLL_TIMEOUT = 300
MAX_RETRIES = 100


class IflytekEngine(ASREngine):
    """讯飞录音文件转写引擎（大模型版）

    密钥映射（来自控制台）:
      app_id  → APPID
      api_key → APIKey = accessKeyId
      api_secret → APISecret = accessKeySecret (HMAC-SHA1 密钥)
    """

    def __init__(
        self,
        app_id: str,
        api_key: str,
        api_secret: str,
        upload_url: str = "https://office-api-ist-dx.iflyaisol.com/v2/upload",
        query_url: str = "https://office-api-ist-dx.iflyaisol.com/v2/getResult",
    ):
        self.app_id = app_id
        self.access_key_id = api_key
        self.access_key_secret = api_secret
        self.upload_url = upload_url
        self.query_url = query_url

    # ========================================================
    # 公开接口
    # ========================================================

    def transcribe(self, audio_path: str, speaker_number: int = 2) -> List[Utterance]:
        order_id = self._upload(audio_path, speaker_number)
        print(f"  -> 上传成功, orderId={order_id}")
        result = self._poll_until_complete(order_id)
        return self._parse_result(result)

    # ========================================================
    # HMAC-SHA1 签名（放入 HTTP Header `signature`）
    # ========================================================

    def _compute_signature(self, params: dict) -> str:
        """HMAC-SHA1 签名

        1. URL 参数按 key 字典序排序
        2. 每个 value 做标准 URL 编码
        3. key1=encoded_v1&key2=encoded_v2...
        4. HMAC-SHA1(APISecret, baseString) → Base64
        """
        sorted_keys = sorted(params.keys())
        pairs = []
        for key in sorted_keys:
            value = params[key]
            if value is not None and value != "":
                encoded = urllib.parse.quote(str(value), safe="")
                pairs.append(f"{key}={encoded}")
        base_string = "&".join(pairs)
        sig_raw = hmac.new(
            self.access_key_secret.encode("utf-8"),
            base_string.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        return base64.b64encode(sig_raw).decode()

    @staticmethod
    def _random_16() -> str:
        return "".join(random.choices(string.ascii_letters + string.digits, k=16))

    @staticmethod
    def _datetime_iso() -> str:
        tz = timezone(timedelta(hours=8))
        return datetime.now(tz).strftime("%Y-%m-%dT%H:%M:%S+0800")

    # ========================================================
    # 上传
    # ========================================================

    def _upload(self, audio_path: str, speaker_number: int) -> str:
        if not os.path.isfile(audio_path):
            raise ASREngineError(f"音频文件不存在: {audio_path}")

        file_size = os.path.getsize(audio_path)
        file_name = os.path.basename(audio_path)
        duration_ms = int((file_size / (16000.0 * 1 * 2)) * 1000)

        url_params = {
            "appId": self.app_id,
            "accessKeyId": self.access_key_id,
            "dateTime": self._datetime_iso(),
            "signatureRandom": self._random_16(),
            "fileSize": str(file_size),
            "fileName": file_name,
            "duration": str(duration_ms),
            "language": "autodialect",
            "roleType": "1",
            "roleNum": str(speaker_number),
        }

        # 签名从 URL 参数计算，但放入 Header
        signature = self._compute_signature(url_params)
        full_url = self.upload_url + "?" + urllib.parse.urlencode(url_params, quote_via=urllib.parse.quote)

        headers = {
            "Content-Type": "application/octet-stream",
            "signature": signature,
        }

        print(f"  [DEBUG] Upload: size={file_size}, dur={duration_ms}ms")

        try:
            with open(audio_path, "rb") as f:
                resp = requests.post(full_url, data=f.read(), headers=headers, timeout=120)
        except requests.RequestException as e:
            raise ASREngineError(f"上传网络错误: {e}")

        print(f"  [DEBUG] Upload response: HTTP {resp.status_code}")

        try:
            data = resp.json()
        except ValueError:
            raise ASREngineError(f"上传响应非JSON, HTTP {resp.status_code}")

        code = int(data.get("code", -1))
        if code != 0:
            msg = str(data.get("message", data.get("descInfo", data.get("desc", "unknown"))))
            raise ASREngineError(f"上传失败 (code={code}): {msg}")

        content = data.get("content", data.get("data", {}))
        order_id = content.get("orderId", "")
        if not order_id:
            raise ASREngineError(f"上传响应未包含 orderId")
        return order_id

    # ========================================================
    # 轮询
    # ========================================================

    def _poll_until_complete(self, order_id: str) -> dict:
        start = time.time()
        retries = 0
        while retries < MAX_RETRIES:
            elapsed = time.time() - start
            if elapsed > POLL_TIMEOUT:
                raise ASREngineError(f"转写超时 ({elapsed:.0f}s)")

            try:
                result = self._get_result(order_id)
            except ASREngineError:
                time.sleep(POLL_INTERVAL)
                retries += 1
                continue

            if result is None:
                print(f"  -> 转写中... ({elapsed:.0f}s)")
                time.sleep(POLL_INTERVAL)
                retries += 1
                continue
            return result

        raise ASREngineError(f"超过最大重试 {MAX_RETRIES} 次")

    def _get_result(self, order_id: str):
        url_params = {
            "appId": self.app_id,
            "accessKeyId": self.access_key_id,
            "dateTime": self._datetime_iso(),
            "signatureRandom": self._random_16(),
            "orderId": order_id,
        }
        signature = self._compute_signature(url_params)
        full_url = self.query_url + "?" + urllib.parse.urlencode(url_params, quote_via=urllib.parse.quote)

        headers = {"signature": signature}

        try:
            resp = requests.get(full_url, headers=headers, timeout=30)
        except requests.RequestException as e:
            raise ASREngineError(f"查询网络错误: {e}")

        try:
            data = resp.json()
        except ValueError:
            raise ASREngineError(f"查询响应非JSON, HTTP {resp.status_code}")

        code = int(data.get("code", -1))
        if code != 0:
            msg = str(data.get("message", data.get("descInfo", data.get("desc", "unknown"))))
            raise ASREngineError(f"查询失败 (code={code}): {msg}")

        content = data.get("content", data.get("data", {}))
        order_info = content.get("orderInfo", {})

        # 大模型版：status=4 表示完成，status=3 表示处理中
        status = order_info.get("status", 0)
        if status == 4:
            # 解析 orderResult
            order_result_str = content.get("orderResult", "")
            if isinstance(order_result_str, str):
                try:
                    return json.loads(order_result_str)
                except (json.JSONDecodeError, TypeError):
                    raise ASREngineError(f"orderResult 解析失败")
            return order_result_str
        elif status < 0:
            raise ASREngineError(f"转写失败: status={status}")
        else:
            return None  # 处理中

    # ========================================================
    # 结果解析（大模型版 lattice2 格式）
    # ========================================================

    def _parse_result(self, order_result: dict) -> List[Utterance]:
        """解析 orderResult，优先使用 lattice2（带说话人信息）"""
        lattice2 = order_result.get("lattice2", [])

        if lattice2:
            return self._parse_lattice2(lattice2)

        # fallback: lattice1 (无说话人)
        lattice1 = order_result.get("lattice", [])
        if lattice1:
            return self._parse_lattice1(lattice1)

        raise ASREngineError("转写结果中没有 lattice 数据")

    def _parse_lattice2(self, lattice2: list) -> List[Utterance]:
        """解析 lattice2 格式（带说话人标注）

        lattice2 元素结构:
        {
          "begin": 0,        // 起始时间（ms）
          "end": 10190,      // 结束时间（ms）
          "spk": "说话人-1",  // 说话人标识
          "lid": 0,
          "json_1best": {    // dict，非 JSON 字符串
            "st": {
              "rt": [
                {"ws": [{"cw": [{"w": "Hello"}]}], "wb": 4, "we": 28},
                ...
              ]
            }
          }
        }
        """
        if not lattice2:
            raise ASREngineError("转写结果中没有内容")

        utterances = []
        for seg in lattice2:
            try:
                # 时间信息（ms → s）
                begin_ms = int(seg.get("begin", 0))
                end_ms = int(seg.get("end", 0))

                # 说话人（"说话人-1" → "说话人1"）
                spk = str(seg.get("spk", "说话人-1"))
                spk = spk.replace("-", "")

                # 文本提取
                text = self._extract_text_from_json_1best(seg.get("json_1best", {}))

                if text:
                    utterances.append(Utterance(
                        start=begin_ms / 1000.0,
                        end=end_ms / 1000.0,
                        speaker=spk,
                        text=text,
                    ))
            except (ValueError, TypeError) as e:
                print(f"[WARN] 跳过 lattice2 片段: {e}")
                continue

        if not utterances:
            raise ASREngineError("解析后没有有效话语")

        utterances.sort(key=lambda u: u.start)
        return utterances

    def _parse_lattice1(self, lattice1: list) -> List[Utterance]:
        """解析 lattice1 格式（无说话人信息时使用）"""
        utterances = []
        for seg in lattice1:
            try:
                begin_ms = int(seg.get("begin", 0))
                end_ms = int(seg.get("end", 0))
                text = self._extract_text_from_json_1best(seg.get("json_1best", {}))
                if text:
                    utterances.append(Utterance(
                        start=begin_ms / 1000.0,
                        end=end_ms / 1000.0,
                        speaker="说话人1",
                        text=text,
                    ))
            except (ValueError, TypeError):
                continue

        if not utterances:
            raise ASREngineError("解析后没有有效话语")
        utterances.sort(key=lambda u: u.start)
        return utterances

    def _extract_text_from_json_1best(self, json_1best) -> str:
        """从 json_1best 结构中提取文本

        json_1best 结构:
        {"st": {"rt": [{"ws": [{"cw": [{"w": "词1"}, ...]}]}, ...]}}

        json_1best 可能是 dict 或 JSON 字符串
        """
        if isinstance(json_1best, str):
            try:
                json_1best = json.loads(json_1best)
            except (json.JSONDecodeError, TypeError):
                return ""

        if not isinstance(json_1best, dict):
            return ""

        rt = json_1best.get("st", {}).get("rt", [])
        words = []
        for token in rt:
            for ws in token.get("ws", []):
                for cw in ws.get("cw", []):
                    w = cw.get("w", "")
                    if w:
                        words.append(w)

        return "".join(words).strip()
