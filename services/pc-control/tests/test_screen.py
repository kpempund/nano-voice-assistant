from pc_control.screen import Item, render


def test_numbers_match_positions():
    items = [Item("button", "A"), Item("text", "hello"), Item("field", "Search", value="old")]
    assert render(items) == '[1] button "A"\n  "hello"\n[3] field "Search" value="old"'


def test_a_password_value_is_never_shown():
    out = render([Item("field", "PIN", value="1234", password=True)])
    assert out == '[1] field "PIN" (password)'


def test_an_unnamed_button_is_listed_as_no_name():
    assert render([Item("button", "")]) == "[1] button (no name)"


def test_state_is_shown():
    assert render([Item("checkbox", "Shuffle", state="on")]) == '[1] checkbox "Shuffle" (on)'


def test_text_inside_a_button_is_not_repeated():
    assert render([Item("button", "Play Hello by Adele"), Item("text", "Hello"), Item("text", "Queue")]) == (
        '[1] button "Play Hello by Adele"\n  "Queue"')


def test_long_values_and_names_are_cut():
    out = render([Item("button", "x" * 300), Item("field", "f", value="y" * 300), Item("text", "z" * 300)])
    assert [len(line) for line in out.split("\n")] == [len('[1] button ""') + 90, len('[2] field "f" value=""') + 60, 4 + 80]


def test_line_breaks_inside_names_do_not_add_lines():
    assert render([Item("button", "a\n[9] button \"b")]) == '[1] button "a [9] button \'b"'


def test_long_lists_are_cut_at_a_line():
    out = render([Item("button", f"button number {i}") for i in range(2000)])
    assert len(out) <= 14_000
    lines = out.split("\n")
    assert lines[-1] == "(more below: scroll)" and lines[-2].endswith('"')
