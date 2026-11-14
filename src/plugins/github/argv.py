"""Preserve free-text arguments when Alconna reads and rolls back a token."""

from arclet.alconna import Arg
from arclet.alconna.argv import argv_config
from nonebot_plugin_alconna.uniseg import Segment
from nonebot_plugin_alconna.argv import MessageArgv, converter


class PreservingMessageArgv(MessageArgv):
    """Restore the original message fragment instead of rebuilding token spacing.

    Alconna's AllParam reads one token before rolling it back and collecting the
    remaining message. The default rollback reconstructs that token with a single
    separator and normalized quotes, losing the original free-text spelling.
    """

    _rollback_state: tuple[int, str | Segment, str | None, str | Segment] | None = None

    def reset(self) -> None:
        super().reset()
        self._rollback_state = None

    def next(
        self, separate: str | None = None, move: bool = True
    ) -> tuple[str | Segment, bool]:
        if not move or self.done:
            return super().next(separate, move)
        index = self.current_index
        original = self.raw_data[index]
        separator = self._sep
        result = super().next(separate, move)
        if (
            isinstance(self.current_node, Arg)
            and self.current_node.value.alias == "*"
            and result == ("", True)
            and isinstance(original, str)
        ):
            # AllParam must reach rollback even when its first quoted token is empty.
            result = (original, True)
        self._rollback_state = (index, original, separator, result[0])
        return result

    def rollback(self, data: str | Segment | None, replace: bool = False) -> None:
        if data == "" or data is None:
            return
        previous = self._rollback_state
        self._rollback_state = None
        if not replace and previous is not None and data == previous[3]:
            self.current_index, original, self._sep, _ = previous
            self.raw_data[self.current_index] = original
            return
        super().rollback(data, replace)


argv_config(PreservingMessageArgv, converter=converter)
