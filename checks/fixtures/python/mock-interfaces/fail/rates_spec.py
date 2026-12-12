from unittest.mock import Mock

from rates import doubled


def should_double_the_rate_of_the_zone():
    source = Mock()
    source.rate.return_value = 21

    assert doubled("domestic", source) == 42
