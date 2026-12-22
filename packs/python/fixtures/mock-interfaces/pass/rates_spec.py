from unittest.mock import Mock

from rates import RateSource, doubled


def should_double_the_rate_of_the_zone():
    source = Mock(spec=RateSource)
    source.rate.return_value = 21

    assert doubled("domestic", source) == 42
