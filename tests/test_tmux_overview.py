"""Tests for tmux-overview (dot_local/bin/executable_tmux-overview).

Covers the pure utility functions used for terminal rendering: character width
measurement, ANSI stripping/cropping, box styling, grid navigation, hit testing,
and legend layout.
"""

import importlib.util
import re
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

_SCRIPT = str(Path(__file__).resolve().parent.parent / "dot_local" / "bin" / "executable_tmux-overview")
_spec = importlib.util.spec_from_loader("tmux_overview", SourceFileLoader("tmux_overview", _SCRIPT))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

char_width = mod.char_width
vis_width = mod.vis_width
strip_ansi = mod.strip_ansi
crop_plain = mod.crop_plain
cell_ansi = mod.cell_ansi
box_style = mod.box_style
move = mod.move
hit_test = mod.hit_test
legend = mod.legend

ESC = mod.ESC
RESET = mod.RESET
BLUE = mod.BLUE
RED = mod.RED
YELLOW = mod.YELLOW
GREEN = mod.GREEN
DIM = mod.DIM
INK = mod.INK
SNOW = mod.SNOW
BOLD = mod.BOLD
STATE = mod.STATE
OTHER = mod.OTHER


# ── char_width ───────────────────────────────────────────────────────────────


class TestCharWidth:
    def test_ascii(self):
        assert char_width("a") == 1
        assert char_width(" ") == 1
        assert char_width("Z") == 1

    def test_cjk_wide(self):
        assert char_width("漢") == 2
        assert char_width("あ") == 2

    def test_combining_mark(self):
        assert char_width("\u0301") == 0  # combining acute accent

    def test_fullwidth_latin(self):
        assert char_width("\uff21") == 2  # Ａ (fullwidth A)


# ── vis_width ────────────────────────────────────────────────────────────────


class TestVisWidth:
    def test_ascii_string(self):
        assert vis_width("hello") == 5

    def test_empty(self):
        assert vis_width("") == 0

    def test_mixed_cjk(self):
        assert vis_width("hi漢") == 4  # 2 + 2

    def test_combining(self):
        # e + combining acute = 1 visible column
        assert vis_width("e\u0301") == 1


# ── strip_ansi ───────────────────────────────────────────────────────────────


class TestStripAnsi:
    def test_no_escapes(self):
        assert strip_ansi("hello") == "hello"

    def test_sgr_reset(self):
        assert strip_ansi(f"{ESC}[0mhello{ESC}[0m") == "hello"

    def test_color_codes(self):
        assert strip_ansi(f"{ESC}[38;2;100;200;50mtext{ESC}[0m") == "text"

    def test_empty(self):
        assert strip_ansi("") == ""


# ── crop_plain ───────────────────────────────────────────────────────────────


class TestCropPlain:
    def test_within_limit(self):
        assert crop_plain("abc", 5) == "abc"

    def test_exact_limit(self):
        assert crop_plain("abcde", 5) == "abcde"

    def test_over_limit(self):
        assert crop_plain("abcdefgh", 3) == "abc"

    def test_wide_char_boundary(self):
        # "漢" is 2 cols; fitting 3 cols → one wide char + one ASCII
        assert crop_plain("漢x", 3) == "漢x"
        # only 1 col left → wide char doesn't fit
        assert crop_plain("漢x", 1) == ""

    def test_empty(self):
        assert crop_plain("", 10) == ""


# ── cell_ansi ────────────────────────────────────────────────────────────────


class TestCellAnsi:
    def test_pads_short_string(self):
        result = cell_ansi("ab", 5)
        plain = strip_ansi(result)
        assert vis_width(plain) == 5
        assert plain.startswith("ab")

    def test_crops_long_string(self):
        result = cell_ansi("abcdefghij", 4)
        plain = strip_ansi(result)
        assert vis_width(plain) == 4
        assert plain == "abcd"

    def test_preserves_sgr(self):
        colored = f"{ESC}[31mred{ESC}[0m"
        result = cell_ansi(colored, 10)
        # The SGR sequences should still be present
        assert f"{ESC}[31m" in result
        plain = strip_ansi(result)
        assert vis_width(plain) == 10
        assert plain.startswith("red")

    def test_skips_control_chars(self):
        result = cell_ansi("a\tb\nc", 5)
        plain = strip_ansi(result)
        assert "\t" not in plain
        assert "\n" not in plain

    def test_exact_width(self):
        result = cell_ansi("abcde", 5)
        plain = strip_ansi(result)
        assert vis_width(plain) == 5


# ── box_style ────────────────────────────────────────────────────────────────


class TestBoxStyle:
    def test_server_running(self):
        style = box_style("idle", "running")
        assert f"{GREEN[0]};{GREEN[1]};{GREEN[2]}m" in style

    def test_running_state(self):
        style = box_style("running", "off")
        assert f"{BLUE[0]};{BLUE[1]};{BLUE[2]}m" in style

    def test_needs_input_state(self):
        style = box_style("needs-input", "off")
        assert f"{RED[0]};{RED[1]};{RED[2]}m" in style

    def test_idle_state(self):
        style = box_style("idle", "off")
        assert f"{YELLOW[0]};{YELLOW[1]};{YELLOW[2]}m" in style

    def test_unknown_state(self):
        style = box_style("", "off")
        assert f"{OTHER[0]};{OTHER[1]};{OTHER[2]}m" in style

    def test_server_overrides_agent_state(self):
        # Even with "running" agent state, a running server should show green
        style = box_style("running", "running")
        assert f"{GREEN[0]};{GREEN[1]};{GREEN[2]}m" in style


# ── move ─────────────────────────────────────────────────────────────────────


class TestMove:
    @pytest.fixture
    def grid_2x3(self):
        """2 sessions, 3 windows each."""
        return [
            [("s1", "1"), ("s1", "2"), ("s1", "3")],
            [("s2", "1"), ("s2", "2"), ("s2", "3")],
        ]

    @pytest.fixture
    def grid_uneven(self):
        """2 sessions: first has 3 windows, second has 1."""
        return [
            [("s1", "1"), ("s1", "2"), ("s1", "3")],
            [("s2", "1")],
        ]

    def test_empty_grid(self):
        assert move(None, "l", []) is None

    def test_initial_l(self, grid_2x3):
        assert move(None, "l", grid_2x3) == (0, 0)

    def test_initial_h(self, grid_2x3):
        assert move(None, "h", grid_2x3) == (0, 2)

    def test_initial_j(self, grid_2x3):
        assert move(None, "j", grid_2x3) == (1, 0)

    def test_initial_k(self, grid_2x3):
        assert move(None, "k", grid_2x3) == (1, 0)

    def test_h_wraps(self, grid_2x3):
        assert move((0, 0), "h", grid_2x3) == (0, 2)

    def test_l_wraps(self, grid_2x3):
        assert move((0, 2), "l", grid_2x3) == (0, 0)

    def test_j_wraps(self, grid_2x3):
        assert move((1, 0), "j", grid_2x3) == (0, 0)

    def test_k_wraps(self, grid_2x3):
        assert move((0, 0), "k", grid_2x3) == (1, 0)

    def test_j_clamps_col_to_shorter_row(self, grid_uneven):
        # From (0, 2) move down: row 1 has only 1 col, so clamp to (1, 0)
        assert move((0, 2), "j", grid_uneven) == (1, 0)

    def test_k_clamps_col_to_shorter_row(self, grid_uneven):
        # From (1, 0) move up: row 0 has 3 cols, col stays 0
        assert move((1, 0), "k", grid_uneven) == (0, 0)

    def test_normal_h(self, grid_2x3):
        assert move((0, 1), "h", grid_2x3) == (0, 0)

    def test_normal_l(self, grid_2x3):
        assert move((0, 0), "l", grid_2x3) == (0, 1)

    def test_initial_j_single_row(self):
        grid = [[("s1", "1"), ("s1", "2")]]
        assert move(None, "j", grid) == (0, 0)


# ── hit_test ─────────────────────────────────────────────────────────────────


class TestHitTest:
    def test_inside_box(self):
        hitboxes = [(5, 10, 15, 30, ("s1", "1"))]
        assert hit_test(hitboxes, 20, 10) == ("s1", "1")

    def test_on_boundary(self):
        hitboxes = [(5, 10, 15, 30, ("s1", "1"))]
        assert hit_test(hitboxes, 10, 5) == ("s1", "1")
        assert hit_test(hitboxes, 30, 15) == ("s1", "1")

    def test_outside_box(self):
        hitboxes = [(5, 10, 15, 30, ("s1", "1"))]
        assert hit_test(hitboxes, 9, 10) is None
        assert hit_test(hitboxes, 31, 10) is None
        assert hit_test(hitboxes, 20, 4) is None
        assert hit_test(hitboxes, 20, 16) is None

    def test_multiple_boxes_first_match(self):
        hitboxes = [
            (1, 1, 5, 5, ("s1", "1")),
            (1, 6, 5, 10, ("s1", "2")),
        ]
        assert hit_test(hitboxes, 3, 3) == ("s1", "1")
        assert hit_test(hitboxes, 8, 3) == ("s1", "2")

    def test_empty_hitboxes(self):
        assert hit_test([], 5, 5) is None


# ── legend ───────────────────────────────────────────────────────────────────


class TestLegend:
    def test_contains_all_states(self):
        text = strip_ansi(legend(120))
        assert "running" in text
        assert "waiting" in text
        assert "idle" in text
        assert "server" in text

    def test_contains_hints(self):
        text = strip_ansi(legend(120))
        assert "hjkl" in text
        assert "quit" in text

    def test_narrow_cols_no_crash(self):
        # Should not raise even at very narrow widths
        legend(20)
        legend(1)
