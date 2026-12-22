"""Reads a meter, and works out what the reading costs."""

import threading

LOW, HIGH = 0.12, 0.31


class Meter:
    def __init__(self, line):
        self.line = line

    async def label(self):
        return self.line.name

    def stop(self):
        self.line.close()


def cost(units):
    if units < 0:
        raise ValueError("a meter does not count down")
    return units * (LOW if units < 100 else HIGH)


def watch(meter):
    threading.Thread(target=meter.line.listen).start()
