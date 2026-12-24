from streamlit.testing.v1 import AppTest

from conftest import ROOT


def run_app():
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def test_sample_passbook():
    app = run_app()
    assert not app.metric

    app.sidebar.toggle[0].set_value(True).run()

    assert not app.exception
    assert [metric.value for metric in app.metric] == ["₹521.37", "₹50,368.25", "31"]


def test_choosing_columns_keeps_the_results():
    app = run_app()
    app.sidebar.toggle[0].set_value(True).run()
    app.multiselect[0].unselect("Balance").run()
    assert len(app.metric) == 3
    assert "Balance" not in app.dataframe[0].value.columns


def test_upload_and_a_file_that_cannot_be_read():
    app = run_app()
    app.sidebar.file_uploader[0].upload("p.csv", b"Date,Balance\n01-07-2026,3650 DR\n", "text/csv").run()
    assert app.metric[0].value == "₹1.05"

    app = run_app()
    app.sidebar.file_uploader[0].upload("p.csv", b"Date,Balance\n01-07-2026,abc\n", "text/csv").run()
    assert not app.metric
    assert "Could not read the balance" in app.error[0].value
