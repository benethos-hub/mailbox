"""Sizes in bytes."""

from __future__ import annotations

from benethos_mailbox_common.values.sizes import MIB, megabytes, named


def test_megabytes_are_whole() -> None:
    assert megabytes(25 * MIB) == "25 MiB"
    assert megabytes(25 * MIB + MIB - 1) == "25 MiB"
    assert megabytes(0) == "0 MiB"


def test_a_bound_below_one_mib_is_named_in_kib() -> None:
    assert named(64 * 1024) == "64 KiB"
    assert named(MIB - 1) == "1023 KiB"
    assert named(MIB) == "1 MiB"
    assert named(40 * MIB) == "40 MiB"
