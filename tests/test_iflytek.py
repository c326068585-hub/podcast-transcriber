"""ASR 讯飞引擎（大模型版）— 单元测试"""

import pytest
from core.models import Utterance, ASREngineError, ConfigError
from engines.iflytek import IflytekEngine
from engines.factory import EngineFactory


class TestParseLattice2:
    """Lattice2 格式解析测试"""

    def test_normal_lattice2(self):
        engine = IflytekEngine("test_id", "test_key", "test_secret")
        order_result = {
            "lattice2": [
                {
                    "begin": 0, "end": 10190, "spk": "说话人-1", "lid": 0,
                    "json_1best": {
                        "st": {"rt": [{"ws": [{"cw": [{"w": "大家好"}]}]}]}
                    }
                },
                {
                    "begin": 10520, "end": 16250, "spk": "说话人-2", "lid": 0,
                    "json_1best": {
                        "st": {"rt": [{"ws": [{"cw": [{"w": "欢迎收听"}]}]}]}
                    }
                },
            ]
        }
        utterances = engine._parse_result(order_result)
        assert len(utterances) == 2
        assert utterances[0].speaker == "说话人1"
        assert utterances[0].start == 0.0
        assert utterances[0].end == 10.19
        assert utterances[0].text == "大家好"
        assert utterances[1].speaker == "说话人2"
        assert utterances[1].text == "欢迎收听"

    def test_json_1best_as_string(self):
        """json_1best 可能是 JSON 字符串"""
        import json
        engine = IflytekEngine("test_id", "test_key", "test_secret")
        j1b_str = json.dumps({
            "st": {"rt": [{"ws": [{"cw": [{"w": "测试"}]}]}]}
        })
        order_result = {
            "lattice2": [{
                "begin": 0, "end": 5000, "spk": "说话人-1", "lid": 0,
                "json_1best": j1b_str,
            }]
        }
        utterances = engine._parse_result(order_result)
        assert len(utterances) == 1
        assert utterances[0].text == "测试"

    def test_empty_lattice_raises(self):
        engine = IflytekEngine("test_id", "test_key", "test_secret")
        order_result = {"lattice2": []}
        with pytest.raises(ASREngineError):
            engine._parse_result(order_result)


class TestSignature:
    """HMAC-SHA1 签名测试"""

    def test_signature_generated(self):
        engine = IflytekEngine("my_app", "my_key", "my_secret")
        params = {
            "appId": "my_app",
            "accessKeyId": "my_key",
            "dateTime": "2026-06-10T12:00:00+0800",
            "signatureRandom": "abc123def456ghi7",
            "fileSize": "1000",
            "fileName": "test.wav",
        }
        sig = engine._compute_signature(params)
        assert len(sig) > 0
        assert isinstance(sig, str)

    def test_signature_different_params(self):
        engine = IflytekEngine("app", "key", "secret")
        s1 = engine._compute_signature({"appId": "app", "fileSize": "100"})
        s2 = engine._compute_signature({"appId": "app", "fileSize": "200"})
        assert s1 != s2


class TestFactoryConfig:
    def test_engine_not_registered(self):
        with pytest.raises(ConfigError, match="不支持的引擎"):
            EngineFactory.create("nonexistent", {})

    def test_placeholder_app_id_rejected(self):
        config = {"engines": {"iflytek": {"app_id": "YOUR_APP_ID", "api_key": "k", "api_secret": "s"}}}
        with pytest.raises(ConfigError, match="app_id"):
            EngineFactory.create("iflytek", config)

    def test_placeholder_api_key_rejected(self):
        config = {"engines": {"iflytek": {"app_id": "x", "api_key": "YOUR_API_KEY", "api_secret": "s"}}}
        with pytest.raises(ConfigError, match="api_key"):
            EngineFactory.create("iflytek", config)

    def test_valid_config_creates_engine(self):
        config = {"engines": {"iflytek": {"app_id": "x", "api_key": "y", "api_secret": "z"}}}
        engine = EngineFactory.create("iflytek", config)
        assert isinstance(engine, IflytekEngine)
