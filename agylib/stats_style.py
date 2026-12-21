"""How much colour a usage report may use, and the colours of the four heatmap palettes.

Meaning never rests on colour alone: the heatmap's intensity is also a shade of block, and a
terminal that wants no colour gets the same report as plain text.

[INPUT]
- agylib.stats_query::Palette (POS: 用量报告的选项)
[OUTPUT]
- Color: 颜色能力（无 / 基本 8 色 / 256 色）
- Look: 一份报告的颜色能力与配色，及给文字上色的方法
- detect_color: 从环境判断终端能用多少颜色
[POS] 用量报告的配色。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from agylib.stats_query import Palette

_RESET = "\033[0m"


class Color(Enum):
    NONE = "none"
    # The eight colours every terminal has.
    BASIC = "basic"
    # The 256-colour palette.
    RICH = "rich"


# Heatmap cells from the least to the most busy, as 256-colour numbers.
_RAMPS: Mapping[Palette, tuple[int, int, int, int]] = {
    Palette.PURPLE: (61, 98, 135, 177),
    Palette.GREEN: (28, 34, 40, 46),
    Palette.CYAN: (30, 37, 44, 51),
    Palette.AMBER: (130, 172, 214, 220),
}
_BASIC_HUES: Mapping[Palette, int] = {
    Palette.PURPLE: 35,
    Palette.GREEN: 32,
    Palette.CYAN: 36,
    Palette.AMBER: 33,
}
_EMPTY_RICH = 240
_WARNING_RICH, _WARNING_BASIC = 214, 33
# Which step of a palette's ramp headings and bars use: bright, but not the brightest.
_ACCENT_STEP = 2


@dataclass(frozen=True, slots=True)
class Look:
    color: Color
    palette: Palette = Palette.PURPLE

    def _paint(
        self,
        text: str,
        *,
        rich: int | None = None,
        basic: int | None = None,
        bold: bool = False,
        dim: bool = False,
    ) -> str:
        if self.color is Color.NONE or not text:
            return text
        codes = (["1"] if bold else []) + (["2"] if dim else [])
        if self.color is Color.RICH and rich is not None:
            codes.append(f"38;5;{rich}")
        elif self.color is Color.BASIC and basic is not None:
            codes.append(str(basic))
        return f"\033[{';'.join(codes)}m{text}{_RESET}" if codes else text

    def bold(self, text: str) -> str:
        return self._paint(text, bold=True)

    def dim(self, text: str) -> str:
        return self._paint(text, dim=True)

    def accent(self, text: str, *, bold: bool = False) -> str:
        """`text` in the palette's own colour."""
        return self._paint(
            text,
            rich=_RAMPS[self.palette][_ACCENT_STEP],
            basic=_BASIC_HUES[self.palette],
            bold=bold,
        )

    def warning(self, text: str) -> str:
        return self._paint(text, rich=_WARNING_RICH, basic=_WARNING_BASIC)

    def level(self, text: str, level: int) -> str:
        """A heatmap cell of intensity `level`: 0 is a day with no use, 4 the busiest kind."""
        if level == 0:
            return self._paint(text, rich=_EMPTY_RICH, dim=True)
        return self._paint(
            text,
            rich=_RAMPS[self.palette][level - 1],
            basic=_BASIC_HUES[self.palette],
            bold=self.color is Color.BASIC and level == len(_RAMPS[self.palette]),
        )


def detect_color(environ: Mapping[str, str], is_tty: bool) -> Color:
    """The colour a terminal can show: none when it is not one, or `NO_COLOR` asks for none."""
    if not is_tty or environ.get("NO_COLOR") or environ.get("TERM") == "dumb":
        return Color.NONE
    if environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return Color.RICH
    return Color.RICH if "256color" in environ.get("TERM", "") else Color.BASIC
