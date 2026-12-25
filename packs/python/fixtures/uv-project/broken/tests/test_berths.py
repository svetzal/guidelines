import unittest
from unittest.mock import Mock

import pytest

from harbour.berths import total


@pytest.fixture
def station():
    return "north"


class TestTotal(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total([1, 2]), 3)


def test_total_of_nothing():
    total([])


def test_total_of_one():
    assert total([1]) == 1


def test_total_of_two():
    assert total([2]) == 2


def test_total_of_three():
    assert total([3]) == 3


def test_total_of_four():
    assert total([4]) == 4


def test_total_of_five():
    assert total([5]) == 5


def test_ring():
    ring = Mock()
    ring(1)
    ring.assert_called_once_with(1)
