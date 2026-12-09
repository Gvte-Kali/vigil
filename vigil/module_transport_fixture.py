"""Test-only adapter connecting the trusted Core to the isolated byte transport.

No production approval is registered. This adapter cannot choose a command,
receive an arbitrary path, or accept a target identifier from the child.
"""
import os

from . import module_sandbox

MAX_FIXTURE_BYTES = 16 * 1024**2


class TransportFixture:
    def __init__(self, *, budget=None):
        self.remaining = MAX_FIXTURE_BYTES
        self.budget = budget

    def __call__(self, engine, item, parameters):
        if engine != "transport_fixture" or parameters:
            raise ValueError("unknown fixture engine or parameters")
        if type(item.size) is not int or not 0 <= item.size <= module_sandbox.MAX_INPUT:
            raise ValueError("fixture input exceeds per-file budget")
        if item.size > self.remaining:
            raise ValueError("fixture cumulative input budget exceeded")
        self.remaining -= item.size
        read = self.budget.read if self.budget is not None else os.pread
        data = bytearray()
        while len(data) < item.size:
            block = read(item.descriptor, min(65536, item.size-len(data)), len(data))
            if not block:
                raise ValueError("fixture input ended early")
            data.extend(block)
        size = module_sandbox.run_transport_fixture(bytes(data))
        return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                 "coverage": {"examined": size, "total": item.size}, "fields": {"value": size}}]
