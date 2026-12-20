"""The protobuf reader underneath the usage statistics."""

from __future__ import annotations

import unittest

from agylib.stats_wire import WireError, decode, message, number
from tests.stats_fixture import field, varint


class DecodeTest(unittest.TestCase):
    def test_an_empty_message_has_no_fields(self) -> None:
        self.assertEqual(decode(b""), {})

    def test_numbers_text_and_nested_messages_are_found_by_field_number(self) -> None:
        data = field(1, 7) + field(2, "hi") + field(3, field(1, 9))
        self.assertEqual(decode(data), {1: 7, 2: b"hi", 3: field(1, 9)})

    def test_a_number_of_several_bytes_is_read_whole(self) -> None:
        self.assertEqual(decode(field(1, 300)), {1: 300})
        self.assertEqual(decode(field(1, 2**63 + 5)), {1: 2**63 + 5})

    def test_the_first_value_of_a_field_that_comes_twice_wins(self) -> None:
        self.assertEqual(decode(field(1, 5) + field(1, 6)), {1: 5})

    def test_fixed_width_values_are_bytes_and_never_pass_for_numbers(self) -> None:
        fixed32 = varint(1 << 3 | 5) + b"\x01\x00\x00\x00"
        fixed64 = varint(2 << 3 | 1) + b"\x02" + b"\x00" * 7
        fields = decode(fixed32 + fixed64)
        self.assertEqual(fields, {1: b"\x01\x00\x00\x00", 2: b"\x02" + b"\x00" * 7})
        self.assertEqual((number(fields, 1), number(fields, 2)), (0, 0))

    def test_a_message_that_stops_inside_a_value_is_an_error(self) -> None:
        for broken in (
            field(1, 300)[:-1],
            field(1, "hello")[:-1],
            varint(1 << 3 | 1) + b"\x00" * 7,
            varint(1 << 3 | 5) + b"\x00" * 3,
            varint(1 << 3),
        ):
            with self.subTest(broken=broken), self.assertRaises(WireError):
                decode(broken)

    def test_a_field_number_of_zero_is_an_error(self) -> None:
        with self.assertRaises(WireError):
            decode(varint(0 << 3) + varint(1))

    def test_a_field_type_that_is_not_used_is_an_error(self) -> None:
        for kind in (3, 4, 6, 7):
            with self.subTest(kind=kind), self.assertRaises(WireError):
                decode(varint(1 << 3 | kind))

    def test_a_number_longer_than_sixty_four_bits_is_an_error(self) -> None:
        with self.assertRaises(WireError):
            decode(varint(1 << 3) + b"\xff" * 10 + b"\x01")

    def test_a_declared_length_beyond_the_data_is_an_error_not_a_huge_read(self) -> None:
        with self.assertRaises(WireError):
            decode(varint(1 << 3 | 2) + varint(2**40) + b"x")


class AccessTest(unittest.TestCase):
    def test_number_gives_zero_for_a_missing_field_or_one_that_holds_bytes(self) -> None:
        fields = decode(field(1, 5) + field(2, "text"))
        self.assertEqual(number(fields, 1), 5)
        self.assertEqual(number(fields, 2), 0)
        self.assertEqual(number(fields, 3), 0)

    def test_message_reads_a_nested_message_and_nothing_else(self) -> None:
        fields = decode(field(1, field(2, 8)) + field(2, 4))
        self.assertEqual(message(fields, 1), {2: 8})
        self.assertIsNone(message(fields, 2))
        self.assertIsNone(message(fields, 3))

    def test_a_nested_message_that_is_damaged_is_an_error_when_it_is_asked_for(self) -> None:
        fields = decode(field(1, b"\x08"))
        with self.assertRaises(WireError):
            message(fields, 1)


if __name__ == "__main__":
    unittest.main()
