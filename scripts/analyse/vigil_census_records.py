"""Read GNU find's NUL-delimited inventory records without decoding paths."""

import sys
from itertools import islice


FIELD_COUNT = 9


def nul_fields(stream):
    pending = b""
    while chunk := stream.read(1 << 16):
        *fields, pending = (pending + chunk).split(b"\0")
        yield from fields
    if pending:
        raise ValueError("unterminated inventory field")


def records(stream, width=FIELD_COUNT):
    fields = nul_fields(stream)
    while row := tuple(islice(fields, width)):
        if len(row) != width:
            raise ValueError("incomplete inventory record")
        yield row


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as inventory:
        for path, *_ in records(inventory):
            sys.stdout.buffer.write(path + b"\0")
