"""Reproduce the #37 feasibility checks against a running ResInsight (its gRPC server on PORT).

Start ResInsight on a disposable copy of opm-tests' SPE1CASE1 (EGRID, INIT, UNRST):

    ResInsight --server 0 --portnumberfile port.txt --case <copy>/SPE1CASE1.EGRID

then, with ResInsight's own rips on PYTHONPATH (<ResInsight>/bin/Python) and grpcio and protobuf installed:

    python probe.py PORT drive                # Studio -> ResInsight: step, property, range-filter index base
    python probe.py PORT select               # ResInsight -> Studio: click one cell in the 3D view first
    python probe.py PORT stale <copy2>.EGRID  # case ids reused after the project closes
    python probe.py PORT poll                 # close ResInsight while this polls: the disconnect
Nothing here edits a case's files; `stale` closes the project in ResInsight.
"""
import json
import sys
import time

import rips

port, step = int(sys.argv[1]), sys.argv[2]
ri = rips.Instance(port=port, launched=False)
proj = ri.project


def cells(case):
    return [(c.grid_index, c.ijk.i, c.ijk.j, c.ijk.k) for c in case.selected_cells()]


case = proj.cases()[0]
last = len(case.time_steps()) - 1
out = {'resinsight': ri.version_string(), 'case': [case.id, case.name, case.file_path]}

if step == 'drive':
    view = case.views()[0]
    out['selection_before'] = cells(case)
    view.set_time_step(time_step=last)                     # 0-based; no getter: check the window or a snapshot
    view.apply_cell_result(result_type='DYNAMIC_NATIVE', result_variable='SGAS')
    r = case.views()[0].cell_result()
    out['cell_result'] = [r.result_type, r.result_variable]
    out['selection_after'] = cells(case)                   # unchanged: driving the view doesn't echo a selection
    filters = case.data_filter_collection()                # case-level: no call adds a range filter to the view
    for k in (0, 1, 3, 4):
        f = filters.add_combined_filter(name=f'probe K={k}', combine_mode='AND')
        f.add_range_filter(name=f'K={k}', start_k=k, cell_count_k=1)
        on = [n for n, v in enumerate(case.filtered_cells(f)) if v]
        out[f'range start_k={k}'] = [len(on), on[:1], on[-1:]]
    out['visible_in_view'] = sum(1 for v in case.views()[0].visible_cells(time_step=last) if v)
elif step == 'select':
    out['selected'] = cells(case)                          # polled only; ijk 0-based, grid_index 0 = main grid
    try:
        out['selected_cases'] = [c.name for c in proj.selected_cases()]
    except rips.exception.RipsError as e:                  # raises when none is selected
        out['selected_cases'] = f'RipsError: {e}'
    if out['selected']:
        out['SGAS last step'] = case.selected_cell_property('DYNAMIC_NATIVE', 'SGAS', last)
        out['PORO'] = case.selected_cell_property('STATIC_NATIVE', 'PORO', 0)
elif step == 'stale':
    proj.close()
    try:
        cells(case)
    except rips.exception.RipsError as e:
        out['old handle after close'] = f'RipsError: {e}'
    new = proj.load_case(sys.argv[3])
    out['reloaded'] = [new.id, new.file_path]
    out['old handle after reload'] = cells(case)           # no error: id reused, now the other case
elif step == 'poll':
    t0, n = time.time(), 0
    while time.time() - t0 < 60:
        try:
            cells(case)
            n += 1
        except rips.exception.RipsError as e:
            out['disconnect'] = f'after {n} polls, {time.time() - t0:.1f} s: {str(e)[:120]}'
            break
        time.sleep(0.5)
print(json.dumps(out, indent=1, default=str))
