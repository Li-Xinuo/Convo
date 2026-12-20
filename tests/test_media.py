"""media.py 的测试：图片缓存的存、取、冲突更新、使用计数。"""

import base64
import os
import tempfile
import unittest

import media


class TestMedia(unittest.TestCase):
    def setUp(self):
        self.old_db = media.DB_PATH
        self.tmp = tempfile.TemporaryDirectory()
        media.DB_PATH = os.path.join(self.tmp.name, "media.db")
        media.init_db()

    def tearDown(self):
        media.DB_PATH = self.old_db
        self.tmp.cleanup()

    def test_save_then_get_roundtrip(self):
        media.save("abc", "image/png", b"123", "描述")
        rec = media.get("abc")
        self.assertEqual(rec["md5"], "abc")
        self.assertEqual(rec["mime"], "image/png")
        self.assertEqual(rec["data"], b"123")
        self.assertEqual(rec["description"], "描述")

    def test_get_missing_returns_none(self):
        self.assertIsNone(media.get("does-not-exist"))

    def test_save_conflict_updates_description_only(self):
        media.save("abc", "image/png", b"old-bytes", "old")
        media.save("abc", "image/png", b"new-bytes", "new")
        rec = media.get("abc")
        self.assertEqual(rec["description"], "new")
        self.assertEqual(rec["data"], b"old-bytes")

    def test_to_data_uri(self):
        uri = media.to_data_uri({"data": b"hello", "mime": "image/png"})
        prefix = "data:image/png;base64,"
        self.assertTrue(uri.startswith(prefix))
        self.assertEqual(base64.b64decode(uri[len(prefix):]), b"hello")

    def test_to_data_uri_none_cases(self):
        self.assertIsNone(media.to_data_uri(None))
        self.assertIsNone(media.to_data_uri({"data": b"", "mime": "image/png"}))

    def test_record_usage_increments_counts(self):
        media.save("abc", "image/png", b"x", "d")
        media.record_usage("abc", "u1")
        media.record_usage("abc", "u1")
        conn = media._connect()
        total = conn.execute(
            "SELECT use_count FROM media WHERE md5 = ?", ("abc",)
        ).fetchone()[0]
        per_user = conn.execute(
            "SELECT use_count FROM media_usage WHERE md5 = ? AND user_id = ?",
            ("abc", "u1"),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(total, 2)
        self.assertEqual(per_user, 2)


if __name__ == "__main__":
    unittest.main()
