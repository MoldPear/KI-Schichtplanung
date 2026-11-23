from streamlit.testing.v1 import AppTest
import pytest
from restaurant_planning.pipeline import ROOT


@pytest.mark.parametrize('section',['Dashboard','Mitarbeitende','Historische Schichtpläne','Bestellzahlen','Datenqualität'])
def test_pages_render(section):
    if not (ROOT/'data/processed/planning.sqlite').exists(): pytest.skip('Zuerst Produktivimport ausführen')
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    app.sidebar.radio[0].set_value(section).run()
    assert not app.exception
    assert not app.error
