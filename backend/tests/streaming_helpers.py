"""A fake model whose answer arrives in the pieces a test scripts."""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from groundscribe.llm.errors import LLMError
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.protocol import LLMRequest, StreamChunk, TokenUsage


@dataclass(frozen=True)
class _Stream:
    pieces: tuple[str, ...]
    #: Raised after the pieces, as a stream that breaks.
    fail_with: LLMError | None
    usage: TokenUsage
    stop_reason: str | None
    refusal: str | None


class StreamingClient(FakeLLMClient):
    """A fake that streams what was scripted with :meth:`script_stream`.

    A call with nothing scripted for it streams as the plain fake does, so the
    plain script (``script_text``) still answers the call made without streaming.
    """

    def __init__(self, *, after_piece: Callable[[int], None] | None = None) -> None:
        super().__init__()
        #: Every streamed request that had a script of its own.
        self.streams: list[LLMRequest] = []
        #: Called after each piece was handed on, with how many have been.
        self.after_piece = after_piece
        #: Whether the last scripted stream was closed by its reader before it ended.
        self.closed_early = False
        self._scripted: dict[str, deque[_Stream]] = {}

    def script_stream(
        self,
        call_key: str,
        *pieces: str,
        fail_with: LLMError | None = None,
        usage: TokenUsage | None = None,
        stop_reason: str | None = None,
        refusal: str | None = None,
    ) -> None:
        self._scripted.setdefault(call_key, deque()).append(
            _Stream(pieces, fail_with, usage or TokenUsage(), stop_reason, refusal)
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        scripted = self._scripted.get(request.call_key)
        if not scripted:
            async for chunk in super().stream(request):
                yield chunk
            return
        self.streams.append(request)
        step = scripted.popleft()
        self.closed_early = True
        for number, piece in enumerate(step.pieces, start=1):
            yield StreamChunk(text=piece)
            if self.after_piece is not None:
                self.after_piece(number)
        self.closed_early = False
        if step.fail_with is not None:
            raise step.fail_with
        yield StreamChunk(usage=step.usage, stop_reason=step.stop_reason, refusal=step.refusal)


__all__ = ["StreamingClient"]
