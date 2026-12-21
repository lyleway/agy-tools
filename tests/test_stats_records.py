"""What one of agy's records says: a model request's time, model and tokens, and a model's name."""

from __future__ import annotations

import unittest

from agylib.stats_records import ModelName, read_call, read_model_name, unknown_model
from agylib.stats_wire import WireError
from tests.stats_fixture import NOON_MS, call, field, generation, step_metadata, timestamp, usage


class ReadCallTest(unittest.TestCase):
    def test_a_request_is_read_with_its_time_model_and_tokens(self) -> None:
        sent = call(NOON_MS, model=1559, input=10, output=40, cache_read=300, thinking=25)
        self.assertEqual(read_call(step_metadata(sent)), sent)

    def test_the_time_a_request_was_done_counts_not_the_time_it_began(self) -> None:
        sent = call(NOON_MS)
        self.assertEqual(read_call(step_metadata(sent, started_ms=NOON_MS - 60_000)), sent)

    def test_the_time_is_taken_from_the_first_stamp_the_step_has(self) -> None:
        body = field(9, usage(call()))
        cases = {
            "done": field(8, timestamp(NOON_MS)) + field(1, timestamp(1)),
            "text ended": field(7, timestamp(NOON_MS)) + field(1, timestamp(1)),
            "only began": field(1, timestamp(NOON_MS)),
            "done at zero": field(8, field(1, 0)) + field(1, timestamp(NOON_MS)),
        }
        for name, stamps in cases.items():
            with self.subTest(name):
                read = read_call(stamps + body)
                self.assertIsNotNone(read)
                assert read is not None
                self.assertEqual(read.time_ms, NOON_MS)

    def test_a_time_keeps_its_milliseconds_and_drops_what_is_finer(self) -> None:
        stamp = field(1, NOON_MS // 1000) + field(2, 123_999_999)
        read = read_call(field(8, stamp) + field(9, usage(call())))
        assert read is not None
        self.assertEqual(read.time_ms, NOON_MS // 1000 * 1000 + 123)

    def test_a_step_without_usage_or_with_no_tokens_records_no_request(self) -> None:
        self.assertIsNone(read_call(field(8, timestamp(NOON_MS))))
        self.assertIsNone(read_call(b""))
        self.assertIsNone(read_call(step_metadata(call(input=0, output=0, cache_read=0))))

    def test_a_request_of_cache_reads_alone_counts(self) -> None:
        read = read_call(step_metadata(call(input=0, output=0, cache_read=5)))
        assert read is not None
        self.assertEqual(read.cache_read, 5)

    def test_thinking_is_part_of_the_output_and_never_more_than_it(self) -> None:
        body = field(1, 5) + field(2, 1) + field(3, 20) + field(10, 99)
        read = read_call(field(8, timestamp(NOON_MS)) + field(9, body))
        assert read is not None
        self.assertEqual((read.output, read.thinking), (20, 20))

    def test_usage_that_cannot_be_placed_in_time_is_unreadable(self) -> None:
        body = field(9, usage(call()))
        cases = {
            "no stamp": body,
            "before 2020": field(8, timestamp(1_500_000_000_000)) + body,
            "after 2100": field(8, timestamp(4_200_000_000_000)) + body,
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(WireError):
                read_call(data)

    def test_a_count_no_request_can_reach_is_unreadable(self) -> None:
        for huge in (call(input=10**9 + 1), call(output=10**12), call(cache_read=2**62)):
            with self.subTest(huge=huge), self.assertRaises(WireError):
                read_call(step_metadata(huge))

    def test_bytes_that_are_no_message_are_unreadable(self) -> None:
        for broken in (b"\xff\xff", step_metadata(call())[:-3], field(9, b"\x08")):
            with self.subTest(broken=broken), self.assertRaises(WireError):
                read_call(broken)


def stepped(
    first: int | None = None, ended: int | None = None, done: int | None = None, output: int = 100
) -> bytes:
    """A step that began at `NOON_MS`; the other times are in milliseconds after that."""
    stamps = {1: 0, 6: first, 7: ended, 8: done}
    return b"".join(
        field(number, timestamp(NOON_MS + after))
        for number, after in stamps.items()
        if after is not None
    ) + field(9, usage(call(output=output)))


def timing(data: bytes) -> tuple[int, int]:
    read = read_call(data)
    assert read is not None
    return read.wait_ms, read.stream_ms


class TimingTest(unittest.TestCase):
    def test_the_wait_runs_to_the_first_text_and_the_stream_from_there_to_the_end_of_the_text(
        self,
    ) -> None:
        self.assertEqual(timing(stepped(first=3000, ended=5000, done=5500)), (3000, 2000))

    def test_the_stream_runs_to_the_end_of_the_step_when_the_text_has_no_end_of_its_own(
        self,
    ) -> None:
        self.assertEqual(timing(stepped(first=1000, done=3000)), (1000, 2000))

    def test_the_timing_survives_the_trip_through_a_record(self) -> None:
        sent = call(NOON_MS, output=100, wait_ms=4200, stream_ms=1300)
        self.assertEqual(read_call(step_metadata(sent)), sent)

    def test_a_step_with_no_first_text_has_neither_a_wait_nor_a_stream(self) -> None:
        self.assertEqual(timing(stepped(ended=2000, done=2000)), (0, 0))

    def test_a_first_text_before_the_request_began_is_a_wrong_clock_so_has_neither(self) -> None:
        self.assertEqual(timing(stepped(first=-100, ended=2000, done=2000)), (0, 0))

    def test_a_first_text_the_moment_the_request_began_is_no_wait_but_has_a_stream(self) -> None:
        self.assertEqual(timing(stepped(first=0, ended=2000, done=2000)), (0, 2000))

    def test_more_than_ten_minutes_is_a_damaged_clock_not_a_slow_model(self) -> None:
        self.assertEqual(timing(stepped(first=600_001, ended=601_001)), (0, 1000))
        self.assertEqual(timing(stepped(first=1000, ended=601_000)), (1000, 600_000))
        self.assertEqual(timing(stepped(first=1000, ended=601_001)), (1000, 0))

    def test_text_that_came_in_a_moment_was_not_streamed_so_has_no_stream(self) -> None:
        self.assertEqual(timing(stepped(first=1000, ended=1399, output=10)), (1000, 0))
        self.assertEqual(timing(stepped(first=1000, ended=1400, output=10)), (1000, 400))

    def test_a_speed_no_model_reaches_is_text_that_came_all_at_once_so_has_no_stream(self) -> None:
        self.assertEqual(timing(stepped(first=0, ended=400, output=239)), (0, 400))
        self.assertEqual(timing(stepped(first=0, ended=400, output=240)), (0, 0))

    def test_a_request_that_wrote_nothing_has_no_stream(self) -> None:
        self.assertEqual(timing(stepped(first=1000, ended=3000, output=0)), (1000, 0))


class ReadModelNameTest(unittest.TestCase):
    def read(self, label: str = "", model_id: str = "", model: int = 1405) -> ModelName | None:
        found = read_model_name(generation(model, label, model_id))
        if found is None:
            return None
        self.assertEqual(found[0], model)
        return found[1]

    def test_the_name_is_the_display_name_without_its_effort_level(self) -> None:
        cases = {
            "Claude Sonnet 5.5 (High)": "Claude Sonnet 5.5",
            "Gemini Helium (XHigh)": "Gemini Helium",
            "Gemini 4 Neon (low)": "Gemini 4 Neon",
            "Orchestrator (Neon)": "Orchestrator (Neon)",
            "GPT-OSS 120B": "GPT-OSS 120B",
        }
        for label, shown in cases.items():
            with self.subTest(label):
                found = self.read(label, "x")
                assert found is not None
                self.assertEqual(found.label, shown)

    def test_the_key_is_the_model_id_without_its_effort_level(self) -> None:
        cases = {
            "claude-sonnet-5-5-high": "claude-sonnet-5-5",
            "Gemini-4-Neon-XHigh": "gemini-4-neon",
            "gemini-4-neon": "gemini-4-neon",
            "gemini-3.8-flash-tiered-medium": "gemini-3.8-flash",
            "claude-opus-4-6-thinking": "claude-opus-4-6-thinking",
        }
        for model_id, key in cases.items():
            with self.subTest(model_id):
                found = self.read("Some Model", model_id)
                assert found is not None
                self.assertEqual(found.key, key)

    def test_a_record_with_only_an_id_is_named_by_it_and_with_only_a_name_has_no_key(self) -> None:
        self.assertEqual(
            self.read("", "gemini-4-neon-high"), ModelName("gemini-4-neon", "gemini-4-neon")
        )
        self.assertEqual(self.read("Gemini Helium (High)"), ModelName("Gemini Helium", ""))

    def test_the_model_number_may_come_from_the_usage_inside_the_record(self) -> None:
        body = field(4, field(1, 1537)) + field(21, "Orchestrator (Neon)")
        self.assertEqual(
            read_model_name(field(1, body)), (1537, ModelName("Orchestrator (Neon)", ""))
        )

    def test_a_record_that_names_nothing_useful_gives_nothing(self) -> None:
        cases = {
            "no name": generation(1405),
            "placeholder": generation(1405, "MODEL_PLACEHOLDER_7", "MODEL_PLACEHOLDER_7"),
            "unresolved": generation(1405, "Model #1405"),
            "unknown": generation(1405, "unknown"),
            "no number": field(1, field(21, "Gemini")),
            "no body": field(2, "x"),
            "control": generation(1405, "Gemini\x07"),
            "too long": generation(1405, "G" * 161),
            "damaged": b"\x0a\x05abc",
            "empty": b"",
        }
        for name, data in cases.items():
            with self.subTest(name):
                self.assertIsNone(read_model_name(data))


class UnknownModelTest(unittest.TestCase):
    def test_an_unnamed_model_is_shown_by_its_number_and_cannot_be_priced(self) -> None:
        self.assertEqual(unknown_model(1559), ModelName("未知模型 #1559", ""))


if __name__ == "__main__":
    unittest.main()
