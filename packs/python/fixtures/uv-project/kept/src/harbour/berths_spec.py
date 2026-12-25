from pathlib import Path
from unittest.mock import Mock

import pytest

from harbour.berths import Berth, UnknownBerth, bells, length_of


class DescribeLengthOf:
    @pytest.mark.parametrize(("number", "length"), [(1, 9.5), (2, 12.0)])
    def should_give_the_length_of_a_berth(self, number, length):
        berths = {1: Berth(number=1, length=9.5), 2: Berth(number=2, length=12.0)}

        assert length_of(berths, number) == length

    def should_refuse_an_unknown_berth(self):
        with pytest.raises(UnknownBerth):
            length_of({}, 4)


class DescribeBells:
    def should_ring_the_bell_of_each_berth(self):
        ring = Mock(spec=Path.touch)

        for bell in bells([1, 2], ring):
            bell()

        assert [call.args for call in ring.call_args_list] == [(1,), (2,)]
