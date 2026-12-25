from harbour.boats import count


class DescribeCount:
    def should_count_the_boats(self):
        assert count(["Anna", "Berta"]) == 2
