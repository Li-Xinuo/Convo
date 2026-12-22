"""embed.py 的测试：API Key 读取、请求构造与响应解析（mock 网络，不联网）。"""

import json
import os
import tempfile
import unittest
from unittest import mock

import embed
from config import CONFIG

DIM = CONFIG["embedding_dim"]


class TestApiKey(unittest.TestCase):
    def test_api_key_from_env(self):
        with mock.patch.dict(os.environ, {"SILICONFLOW_API_KEY": "env-key"}):
            self.assertEqual(embed._api_key(), "env-key")

    def test_api_key_from_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, ".env")
            with open(p, "w", encoding="utf-8") as f:
                f.write("# comment\nSILICONFLOW_API_KEY=pk-file-key\n")
            old = embed.ENV_PATH
            embed.ENV_PATH = p
            try:
                with mock.patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(embed._api_key(), "pk-file-key")
            finally:
                embed.ENV_PATH = old

    def test_api_key_empty_when_missing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(embed.os.path, "isfile", return_value=False):
                self.assertEqual(embed._api_key(), "")


class TestEmbedBatch(unittest.TestCase):
    def _fake_urlopen(self, resp_data):
        cm = mock.MagicMock()
        cm.__enter__.return_value = cm
        cm.read.return_value = json.dumps(resp_data).encode("utf-8")
        return cm

    @mock.patch("embed._api_key", return_value="")
    def test_without_key_raises(self, _key):
        with self.assertRaises(RuntimeError):
            embed.embed_batch(["a"])

    @mock.patch("embed.urllib.request.urlopen")
    @mock.patch("embed._api_key", return_value="test-key")
    def test_returns_vectors_sorted_by_index(self, _key, mock_urlopen):
        resp = {
            "data": [
                {"index": 1, "embedding": [0.0] * DIM},
                {"index": 0, "embedding": [1.0] * DIM},
            ]
        }
        mock_urlopen.return_value = self._fake_urlopen(resp)
        vectors = embed.embed_batch(["x", "y"])
        self.assertEqual(vectors[0], [1.0] * DIM)
        self.assertEqual(vectors[1], [0.0] * DIM)
        req = mock_urlopen.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["model"], CONFIG["embedding_model"])
        self.assertEqual(payload["input"], ["x", "y"])

    @mock.patch("embed.urllib.request.urlopen")
    @mock.patch("embed._api_key", return_value="test-key")
    def test_dimension_mismatch_raises(self, _key, mock_urlopen):
        resp = {"data": [{"index": 0, "embedding": [0.0, 1.0]}]}
        mock_urlopen.return_value = self._fake_urlopen(resp)
        with self.assertRaises(ValueError):
            embed.embed_batch(["x"])


class TestEmbed(unittest.TestCase):
    @mock.patch("embed.embed_batch", return_value=[[0.1, 0.2]])
    def test_embed_returns_first_vector(self, _batch):
        self.assertEqual(embed.embed("x"), [0.1, 0.2])
        _batch.assert_called_once_with(["x"])


if __name__ == "__main__":
    unittest.main()
