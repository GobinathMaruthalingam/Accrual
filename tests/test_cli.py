from datetime import date

import pytest

import od_cc_calculator
from conftest import ROOT

SAMPLE = str(ROOT / "sample" / "passbook.csv")


def test_sample_passbook_matches_the_readme(capsys):
    assert od_cc_calculator.main([SAMPLE, "10.5"]) == 0
    output = capsys.readouterr().out
    assert "01 Oct 2026 to 31 Oct 2026 (31 days)" in output
    assert "50,368.25" in output
    assert "521.37" in output


def test_end_date_can_be_today(capsys):
    assert od_cc_calculator.main([SAMPLE, "10.5", "--to", "today"]) == 0
    assert f"to {date.today():%d %b %Y}" in capsys.readouterr().out


@pytest.mark.parametrize("arguments, message", [
    (["missing.csv", "10"], "missing.csv"),
    ([SAMPLE, "-9.5"], "rate"),
    ([SAMPLE, "10", "--to", "someday"], "end date"),
    ([SAMPLE, "10", "--to", "30-09-2026"], "before the first entry"),
])
def test_mistakes_give_a_plain_error(arguments, message, capsys):
    assert od_cc_calculator.main(arguments) == 1
    assert message in capsys.readouterr().err
