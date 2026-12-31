"""Negative controls for the real simulation run check (#314): it must refuse results that differ from Flow's."""
import copy
import runpy
import sys
import types
from pathlib import Path

import pytest

compare = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools' / 'verify-spe-run-pair.py'))['compare']
FLOW = {'TIME': [1.0, 2.0], 'YEARS': [0.0, 0.0], 'FOPR': [5.0, 4.0], 'ROEW:7': [float('nan'), float('nan')],
        'FPR': [float('nan'), 9.0]}
GOOD = {'series': {'FOPR': {'time_days': [1.0, 2.0], 'values': [5.0, 4.0]},
                   'FPR': {'time_days': [2.0], 'values': [9.0]}}}


@pytest.fixture(autouse=True)
def summary(monkeypatch):
    ecl = types.ModuleType('opm.io.ecl')
    ecl.ESmry = lambda path: FLOW
    for name, module in (('opm', types.ModuleType('opm')), ('opm.io', types.ModuleType('opm.io')), ('opm.io.ecl', ecl)):
        monkeypatch.setitem(sys.modules, name, module)


def test_what_flow_wrote_is_accepted_and_undefined_values_are_left_out():
    assert compare(GOOD, 'x') == (2, 3)


@pytest.mark.parametrize('change', [
    lambda s: s['FOPR'].update(values=[5.0, 4.1]),
    lambda s: s['FOPR'].update(time_days=[1.0, 2.5]),
    lambda s: s['FOPR'].update(time_days=[1.0], values=[5.0]),
    lambda s: s.pop('FPR'),
])
def test_a_changed_or_missing_value_is_refused(change):
    data = copy.deepcopy(GOOD)
    change(data['series'])
    with pytest.raises(AssertionError):
        compare(data, 'x')
