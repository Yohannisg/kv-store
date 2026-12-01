"""Persistent command-line key-value database using a linear index."""
import copy
import json
import math
import os
import sys
import time


class Database:
    def __init__(self, path='data.db'):
        self.path = path
        self.rows = []  # Each record: [key, type, value, expiration].
        self.pending = None
        self.snapshot = None
        with open(path, 'a+b') as log:
            log.seek(0)
            for line in log:
                if line.endswith(b'\n'):
                    for change in json.loads(line):
                        self.apply(change)
            # Discard an incomplete final record after an interrupted write.
            log.seek(0)
            raw = log.read()
            if raw and not raw.endswith(b'\n'):
                log.truncate(raw.rfind(b'\n') + 1)

    def apply(self, change):
        action, key, record = change
        if action == 'clear':
            self.rows.clear()
        else:
            self.rows[:] = [row for row in self.rows if row[0] != key]
            if action == 'put':
                self.rows.append(record)

    def persist(self, changes):
        with open(self.path, 'a', encoding='utf-8') as log:
            log.write(json.dumps(changes, separators=(',', ':')) + '\n')
            log.flush()
            os.fsync(log.fileno())

    def write(self, changes):
        if self.pending is None:
            self.persist(changes)
        else:
            self.pending.extend(copy.deepcopy(changes))
        for change in changes:
            self.apply(change)

    def get(self, key):
        for row in self.rows:
            if row[0] == key and (row[3] is None or row[3] > time.time()):
                return row
        return None

    def put(self, key, kind, value, expiry=None):
        self.write([['put', key, [key, kind, value, expiry]]])

    def typed(self, key, kind, default=None):
        row = self.get(key)
        if row is None:
            return default, None
        if row[1] != kind:
            raise ValueError('wrong type')
        return copy.deepcopy(row[2]), row[3]

    def execute(self, parts):
        cmd, *a = parts
        cmd = cmd.upper()
        fixed = [('SET', 2), ('GET', 1), ('DEL', 1), ('EXISTS', 1),
                 ('EXPIRE', 2), ('TTL', 1), ('RANGE', 2), ('BEGIN', 0),
                 ('COMMIT', 0), ('ABORT', 0), ('HSET', 3), ('HGET', 2),
                 ('HGETALL', 1), ('LPUSH', 2), ('RPUSH', 2), ('LRANGE', 3), ('LPOP', 1), ('RPOP', 1),
                 ('INCR', 1), ('DECR', 1), ('FLUSHDB', 0), ('EXIT', 0)]
        for name, count in fixed:
            if cmd == name and len(a) != count:
                raise ValueError('wrong number of arguments')
        if cmd == 'SET':
            self.put(a[0], 'string', a[1])
            return 'OK'
        if cmd == 'GET':
            return self.typed(a[0], 'string', '')[0]
        if cmd == 'EXISTS':
            return str(int(self.get(a[0]) is not None))
        if cmd == 'DEL':
            exists = self.get(a[0]) is not None
            self.write([['del', a[0], None]])
            return str(int(exists))
        if cmd == 'MSET':
            if not a or len(a) % 2:
                raise ValueError('expected key/value pairs')
            self.write([['put', k, [k, 'string', v, None]]
                        for k, v in zip(a[::2], a[1::2])])
            return 'OK'
        if cmd == 'MGET':
            if not a:
                raise ValueError('expected keys')
            return '\n'.join(self.typed(k, 'string', 'nil')[0] for k in a)
        if cmd == 'EXPIRE':
            seconds = int(a[1])
            row = self.get(a[0])
            if row is None:
                return '0'
            if seconds <= 0:
                self.write([['del', a[0], None]])
            else:
                self.put(row[0], row[1], row[2], time.time() + seconds)
            return '1'
        if cmd == 'TTL':
            row = self.get(a[0])
            if row is None:
                return '-2'
            return '-1' if row[3] is None else str(max(0, math.ceil(row[3] - time.time())))
        if cmd == 'RANGE':
            lower, upper = a
            lower = lower.strip('"')
            upper = upper.strip('"')
            keys = sorted(
                r[0] for r in self.rows
                if self.get(r[0]) is not None
                and (not lower or r[0] >= lower)
                and (not upper or r[0] <= upper)
            )
            return '\n'.join(keys + ['END'])
        if cmd == 'BEGIN':
            if self.pending is not None:
                raise ValueError('transaction already active')
            self.snapshot = copy.deepcopy(self.rows)
            self.pending = []
            return 'OK'
        if cmd in ('COMMIT', 'ABORT'):
            if self.pending is None:
                raise ValueError('no active transaction')
            if cmd == 'COMMIT':
                self.persist(self.pending)
            else:
                self.rows = self.snapshot
            self.pending = self.snapshot = None
            return 'OK'
        if cmd == 'HSET':
            fields, expiry = self.typed(a[0], 'hash', [])
            new = not any(f[0] == a[1] for f in fields)
            for field in fields:
                if field[0] == a[1]:
                    field[1] = a[2]
                    break
            else:
                fields.append(a[1:])
            self.put(a[0], 'hash', fields, expiry)
            return str(int(new))
        if cmd in ('HGET', 'HGETALL'):
            fields, _ = self.typed(a[0], 'hash', [])
            if cmd == 'HGET':
                return next((v for k, v in fields if k == a[1]), '(nil)')
            return ' '.join(item for field in fields for item in field)
        if cmd in ('LPUSH', 'RPUSH'):
            values, expiry = self.typed(a[0], 'list', [])
            if cmd == 'LPUSH':
                values.insert(0, a[1])
            else:
                values.append(a[1])
            self.put(a[0], 'list', values, expiry)
            return str(len(values))
        if cmd in ('LPOP', 'RPOP'):
            values, expiry = self.typed(a[0], 'list', [])
            if not values:
                return 'nil'
            value = values.pop(0 if cmd == 'LPOP' else -1)
            self.put(a[0], 'list', values, expiry)
            return value
        if cmd == 'LRANGE':
            values, _ = self.typed(a[0], 'list', [])
            start, stop = int(a[1]), int(a[2])
            n = len(values)
            start = max(0, start + n if start < 0 else start)
            stop = stop + n if stop < 0 else stop
            return '\n'.join(values[start:stop + 1]) if stop >= start else ''
        if cmd in ('INCR', 'DECR'):
            value, expiry = self.typed(a[0], 'string', '0')
            value = str(int(value) + (1 if cmd == 'INCR' else -1))
            self.put(a[0], 'string', value, expiry)
            return value
        if cmd == 'FLUSHDB':
            self.write([['clear', '', None]])
            return 'OK'
        raise ValueError('unknown command')


def main():
    db = Database()
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        if parts[0].upper() == 'EXIT' and len(parts) == 1:
            break
        try:
            print(db.execute(parts), flush=True)
        except (ValueError, IndexError) as exc:
            print(f'ERR {exc}', flush=True)


if __name__ == '__main__':
    main()
