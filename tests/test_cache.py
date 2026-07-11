import unittest

from backend.cache import RedisCache


class FakeRedisClient:
    def __init__(self, key_count: int):
        self.keys = [f"mindmirror:item:{index}" for index in range(key_count)]
        self.scan_calls: list[tuple[str, int]] = []
        self.deleted_batches: list[list[str]] = []

    def scan_iter(self, match: str, count: int):
        self.scan_calls.append((match, count))
        yield from self.keys

    def delete(self, *keys: str):
        self.deleted_batches.append(list(keys))


class RedisCacheTests(unittest.TestCase):
    def test_delete_pattern_scans_and_deletes_in_bounded_batches(self):
        client = FakeRedisClient(key_count=250)
        cache = RedisCache()
        cache._client = client

        cache.delete_pattern("item:*")

        self.assertEqual(client.scan_calls, [("mindmirror:item:*", 100)])
        self.assertEqual([len(batch) for batch in client.deleted_batches], [100, 100, 50])
