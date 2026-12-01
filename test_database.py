"""Internal tests exercising persistence and the public CLI."""
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

from database import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = pathlib.Path(self.temp.name) / 'data.db'
        self.db = Database(self.path)

    def run_cmd(self, command):
        return self.db.execute(command.split())

    def check(self, pairs):
        for command, expected in pairs:
            self.assertEqual(self.run_cmd(command), expected, command)

    def test_strings(self):
        self.check([('SET a one', 'OK'), ('SET a two', 'OK'), ('GET a', 'two'),
                    ('GET missing', '(nil)'), ('EXISTS a', '1'), ('DEL a', '1'),
                    ('EXISTS a', '0'), ('MSET b 2 a 1', 'OK'),
                    ('MGET a b missing', '1 2 (nil)'), ('RANGE a b', 'a b')])
        self.db = Database(self.path)
        self.assertEqual(self.run_cmd('GET a'), '1')

    def test_expiry(self):
        self.check([('SET a 1', 'OK'), ('TTL a', '-1'), ('EXPIRE a 1', '1'),
                    ('TTL a', '1')])
        time.sleep(1.05)
        self.db = Database(self.path)
        self.check([('GET a', '(nil)'), ('TTL a', '-2')])

    def test_transactions(self):
        self.check([('SET a 1', 'OK'), ('BEGIN', 'OK'), ('SET a 2', 'OK'),
                    ('GET a', '2'), ('ABORT', 'OK'), ('GET a', '1'),
                    ('BEGIN', 'OK'), ('SET a 3', 'OK'), ('COMMIT', 'OK')])
        self.db = Database(self.path)
        self.assertEqual(self.run_cmd('GET a'), '3')
        self.run_cmd('BEGIN')
        self.run_cmd('SET a 4')
        self.assertEqual(Database(self.path).execute(['GET', 'a']), '3')

    def test_collections(self):
        self.check([('HSET h x 1', '1'), ('HSET h x 2', '0'), ('HSET h y 3', '1'),
                    ('HGET h x', '2'), ('HGETALL h', 'x 2 y 3'),
                    ('LPUSH l b', '1'), ('LPUSH l a', '2'), ('RPUSH l c', '3'),
                    ('LRANGE l 0 -1', 'a b c'), ('LRANGE l -2 -1', 'b c')])
        self.db = Database(self.path)
        self.assertEqual(self.run_cmd('LRANGE l 0 -1'), 'a b c')
        self.assertEqual(self.run_cmd('HGET h y'), '3')

    def test_counters_flush(self):
        self.check([('INCR n', '1'), ('INCR n', '2'), ('DECR n', '1'),
                    ('FLUSHDB', 'OK'), ('GET n', '(nil)')])
        self.db = Database(self.path)
        self.assertEqual(self.run_cmd('GET n'), '(nil)')

    def test_cli(self):
        script = pathlib.Path(__file__).with_name('database.py').resolve()
        result = subprocess.run([sys.executable, str(script)], cwd=self.temp.name,
                                input='SET a hello\nGET a\nEXIT\n', text=True,
                                capture_output=True, check=True)
        self.assertEqual(result.stdout, 'OK\nhello\n')
        self.assertTrue(self.path.exists())

    def test_partial_log(self):
        self.run_cmd('SET a 1')
        with self.path.open('ab') as log:
            log.write(b'[["put"')
        self.db = Database(self.path)
        self.assertEqual(self.run_cmd('GET a'), '1')
        self.run_cmd('SET b 2')
        self.assertEqual(Database(self.path).execute(['GET', 'b']), '2')


if __name__ == '__main__':
    unittest.main()
