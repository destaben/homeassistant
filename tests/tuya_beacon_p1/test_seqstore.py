"""Sequence store: monotonic, persisted before use, fails closed."""

import json
import os
import tempfile
import threading
import time
import unittest

from tuya_beacon_p1.codec import MAX_SEQUENCE
from tuya_beacon_p1.seqstore import SeqStore, SeqStoreError


class SeqStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "seq.json")
        self.store = SeqStore(self.path)

    def tearDown(self):
        self._tmp.cleanup()

    def test_starts_at_floor_and_increments(self):
        self.assertEqual([self.store.reserve("a", 100) for _ in range(3)], [100, 101, 102])

    def test_number_is_persisted_before_it_is_returned(self):
        seq = self.store.reserve("a", 100)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["a"], seq + 1)

    def test_survives_a_new_instance(self):
        self.store.reserve("a", 100)
        self.store.reserve("a", 100)
        self.assertEqual(SeqStore(self.path).reserve("a", 100), 102)

    def test_floor_above_stored_wins(self):
        self.store.reserve("a", 100)
        self.assertEqual(self.store.reserve("a", 500), 500)
        self.assertEqual(self.store.reserve("a", 500), 501)

    def test_stored_above_floor_wins(self):
        self.store.reserve("a", 500)
        self.assertEqual(self.store.reserve("a", 10), 501)

    def test_devices_are_independent(self):
        self.store.reserve("a", 100)
        self.store.reserve("a", 100)
        self.assertEqual(self.store.reserve("b", 7), 7)
        self.assertEqual(self.store.reserve("a", 100), 102)

    def test_last_valid_number_then_exhausted(self):
        self.assertEqual(self.store.reserve("a", MAX_SEQUENCE), MAX_SEQUENCE)
        with self.assertRaises(SeqStoreError):
            self.store.reserve("a", 0)

    def test_corrupt_file_fails_closed(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        with self.assertRaises(SeqStoreError):
            self.store.reserve("a", 100)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{not json")

    def test_unexpected_format_fails_closed(self):
        for content in ('["a"]', '{"a": "1"}', '{"a": true}'):
            with open(self.path, "w", encoding="utf-8") as handle:
                handle.write(content)
            with self.subTest(content=content), self.assertRaises(SeqStoreError):
                self.store.reserve("a", 100)

    def test_write_failure_returns_no_number(self):
        os.mkdir(self.path)  # the target path is a directory, so replace() fails
        with self.assertRaises(SeqStoreError):
            self.store.reserve("a", 100)
        self.assertEqual(
            [n for n in os.listdir(self._tmp.name) if n.startswith(".tuya_beacon_p1.")], []
        )


class SlowLoadStore(SeqStore):
    """Widens the read-modify-write window so a missing lock shows up reliably."""

    def _load(self):
        data = super()._load()
        time.sleep(0.005)
        return data


class SharedFileTest(unittest.TestCase):
    def test_two_stores_on_one_file_never_reuse_a_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "seq.json")
            stores = [SlowLoadStore(path), SlowLoadStore(path)]
            got = {"a": [], "b": []}
            lock = threading.Lock()

            def worker(store, device):
                for _ in range(5):
                    seq = store.reserve(device, 100)
                    with lock:
                        got[device].append(seq)

            threads = [
                threading.Thread(target=worker, args=(stores[i % 2], device))
                for i, device in enumerate(["a", "b", "a", "b"])
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(sorted(got["a"]), list(range(100, 110)))
            self.assertEqual(sorted(got["b"]), list(range(100, 110)))
            self.assertEqual(SeqStore(path).peek("a"), 110)
            self.assertEqual(SeqStore(path).peek("b"), 110)


if __name__ == "__main__":
    unittest.main()
