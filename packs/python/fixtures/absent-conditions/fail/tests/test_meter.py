import unittest
from unittest.mock import patch

from meter import cost, read


class MeterTest(unittest.TestCase):
    def test_nothing(self):
        self.assertEqual(cost(0), 0)

    def test_one(self):
        self.assertEqual(cost(1), 0.12)

    def test_ten(self):
        self.assertEqual(cost(10), 1.2)

    def test_the_last_low_one(self):
        self.assertEqual(cost(99), 11.88)

    def test_the_first_high_one(self):
        self.assertEqual(cost(100), 31)

    @patch("httpx.AsyncClient")
    async def test_read(self, client):
        self.assertEqual(await read("http://127.0.0.1"), [])
