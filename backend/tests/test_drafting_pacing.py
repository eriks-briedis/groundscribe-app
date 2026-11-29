"""Handing a stream on in pieces, and asking about cancellation no more than needed."""

from __future__ import annotations

from groundscribe.drafting.limits import CANCEL_CHECK_SECONDS, DELTA_CHARS, DELTA_SECONDS
from groundscribe.drafting.pacing import Deltas, throttled


class Ticks:
    """A clock that moves only when told to."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_text_is_held_until_enough_has_come_and_then_handed_on_as_one_piece() -> None:
    clock, pieces = Ticks(), list[str]()
    deltas = Deltas(pieces.append, clock=clock)

    for _ in range(DELTA_CHARS - 1):
        deltas.add("a")
    assert pieces == []

    deltas.add("b")
    assert pieces == ["a" * (DELTA_CHARS - 1) + "b"]


def test_text_that_has_waited_long_enough_goes_with_the_next_piece_to_arrive() -> None:
    clock, pieces = Ticks(), list[str]()
    deltas = Deltas(pieces.append, clock=clock)

    deltas.add("Slow ")
    clock.now += DELTA_SECONDS - 0.01
    deltas.add("text ")
    assert pieces == []
    clock.now += 0.01
    deltas.add("here.")

    assert pieces == ["Slow text here."]


def test_the_wait_is_counted_from_the_last_piece_handed_on() -> None:
    clock, pieces = Ticks(), list[str]()
    deltas = Deltas(pieces.append, clock=clock)
    clock.now += 5
    deltas.add("first")
    clock.now += DELTA_SECONDS / 2
    deltas.add(" second")

    assert pieces == ["first"]


def test_flush_hands_on_what_is_left_and_nothing_twice() -> None:
    pieces: list[str] = []
    deltas = Deltas(pieces.append, clock=Ticks())

    deltas.flush()
    deltas.add("The end.")
    deltas.flush()
    deltas.flush()

    assert pieces == ["The end."]


def test_pieces_in_order_are_the_text_that_arrived() -> None:
    clock, pieces = Ticks(), list[str]()
    deltas = Deltas(pieces.append, clock=clock)
    arrived = [f"word{number} " for number in range(400)]

    for number, text in enumerate(arrived):
        clock.now += 0.01 * (number % 7)
        deltas.add(text)
    deltas.flush()

    assert "".join(pieces) == "".join(arrived)
    assert len(pieces) < len(arrived) / 10


def test_a_question_is_asked_again_only_after_the_interval() -> None:
    clock, asked = Ticks(), list[float]()

    def check() -> bool:
        asked.append(clock.now)
        return False

    ask = throttled(check, clock=clock)
    assert [ask(), ask()] == [False, False]
    clock.now += CANCEL_CHECK_SECONDS - 0.01
    ask()
    clock.now += 0.01
    ask()

    assert asked == [100.0, 100.0 + CANCEL_CHECK_SECONDS]


def test_once_the_answer_is_yes_it_stays_yes_without_asking_again() -> None:
    clock, asked = Ticks(), list[float]()

    def check() -> bool:
        asked.append(clock.now)
        return True

    ask = throttled(check, clock=clock)
    clock.now += 60

    assert [ask(), ask(), ask()] == [True, True, True]
    assert len(asked) == 1
