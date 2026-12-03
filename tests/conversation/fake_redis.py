"""dict 기반 가짜 Redis — RedisStore 가 쓰는 명령만 (hash · WATCH/MULTI/EXEC · EXPIRE)
fakeredis 는 .venv 에 없고 의존성 파일은 이번 범위 밖이라 직접 둔다"""
import redis


class FakeRedis:
    def __init__(self):
        self.data: dict[str, dict[str, str]] = {}
        self.ver: dict[str, int] = {}
        self.ttl: dict[str, int] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.strings: dict[str, str] = {}
        self.fail = False

    def _chk(self):
        if self.fail:
            raise redis.ConnectionError("down")

    def _bump(self, k):
        self.ver[k] = self.ver.get(k, 0) + 1

    def hgetall(self, k):
        self._chk()
        return {a.encode(): str(b).encode() for a, b in self.data.get(k, {}).items()}

    def hget(self, k, f):
        self._chk()
        v = self.data.get(k, {}).get(f)
        return None if v is None else str(v).encode()

    def hset(self, k, mapping):
        self._chk()
        self.data.setdefault(k, {}).update({a: str(b) for a, b in mapping.items()})
        self._bump(k)

    def hdel(self, k, *fs):
        self._chk()
        for f in fs:
            self.data.get(k, {}).pop(f, None)
        self._bump(k)

    def expire(self, k, s):
        self.ttl[k] = s

    def set(self, k, v, ex=None):
        self._chk()
        self.strings[k] = str(v)
        if ex:
            self.ttl[k] = ex

    def get(self, k):
        self._chk()
        v = self.strings.get(k)
        return None if v is None else v.encode()

    def hmget(self, k, fields):
        self._chk()
        h = self.data.get(k, {})
        return [None if h.get(f) is None else str(h[f]).encode() for f in fields]

    # sorted set (세션별 채팅방 목록) — {member: score} 를 data 와 따로 둔다
    def zadd(self, k, mapping):
        self._chk()
        self.zsets.setdefault(k, {}).update({m: float(sc) for m, sc in mapping.items()})
        self._bump(k)

    def _zsorted(self, k):
        return sorted(self.zsets.get(k, {}).items(), key=lambda x: (x[1], x[0]))

    def zrevrange(self, k, start, end):
        self._chk()
        items = [m for m, _ in reversed(self._zsorted(k))]
        return [m.encode() for m in (items[start:] if end == -1 else items[start:end + 1])]

    def zremrangebyrank(self, k, start, end):
        self._chk()
        items = self._zsorted(k)
        n = len(items)
        s, e = (start + n if start < 0 else start), (end + n if end < 0 else end)
        for m, _ in items[max(s, 0):e + 1]:
            self.zsets[k].pop(m, None)
        self._bump(k)

    def zrem(self, k, *members):
        self._chk()
        for m in members:
            self.zsets.get(k, {}).pop(m, None)
        self._bump(k)

    def delete(self, k):
        self.data.pop(k, None)
        self.ttl.pop(k, None)
        self._bump(k)

    def pipeline(self):
        return _Pipe(self)


class _Pipe:
    def __init__(self, r):
        self.r, self.watched, self.ops, self.queued = r, {}, [], False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.reset()

    def watch(self, k):
        self.r._chk()
        self.watched[k] = self.r.ver.get(k, 0)

    def hgetall(self, k):
        return self.r.hgetall(k)

    def multi(self):
        self.queued = True

    def reset(self):
        self.watched, self.ops, self.queued = {}, [], False

    def __getattr__(self, name):
        if name in ("hset", "hdel", "expire", "zadd", "zremrangebyrank"):
            return lambda *a, **kw: self.ops.append((name, a, kw))
        raise AttributeError(name)

    def execute(self):
        self.r._chk()
        if any(self.r.ver.get(k, 0) != v for k, v in self.watched.items()):
            self.reset()
            raise redis.WatchError("watched key changed")
        for name, a, kw in self.ops:
            getattr(self.r, name)(*a, **kw)
        self.reset()
