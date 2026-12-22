"""Read-only illustrative ROCK multiplier display for the pinned Core formula."""
import sys

from . import fluid_data as fd, rock_regional_data as rd

SIM = 'OPM/opm-simulators@851b1548276562d57aa56d574fe3ea5a584c7d3e'
SOURCE = {'repository': SIM, 'file': 'opm/models/blackoil/blackoilintensivequantities.hh',
          'function': 'updatePorosityImpl'}
REF_SOURCE = {'repository': SIM, 'file': 'opm/simulators/flow/FlowProblem.hpp',
              'function': 'rockReferencePressure'}
COLORS = ('#007DB8', '#D97706', '#009E73', '#9A65C7', '#C64949', '#557F21')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def project(data):
    if 'rock_pore_volume' not in data:
        return None
    try:
        obj = data['rock_pore_volume']
        f = obj['formula']
        # Never evaluate a supplied expression. Only the audited Core formula
        # and its exact semantics/source are supported by this display.
        require(f['multiplier'] == '1 + x + x^2/2' and f['x'] == 'cr * (p - p_ref)'
                and f['applies_when'] == 'cr > 0' and f['not_exponential'] is True
                and f['otherwise'] == 'no rock compressibility term (multiplier 1)'
                and f['multiplies'] == 'the reference porosity, before any ROCKTAB/ROCKCOMP compaction multiplier'
                and f['pressure_phase'] == 'oil if active, else water, else gas'
                and f['reference_pressure'] == 'ROCK item 1 (p_ref), unless ROCKOPTS item 2 is STORE: then the cell\'s initial equilibrated pressure'
                and f['source'] == SOURCE and f['reference_pressure_source'] == REF_SOURCE,
                'unsupported formula or provenance')
        selector = obj['record_selection']
        require((selector['res_version_basis'] == 'not_determined' and 'stored_selector' not in selector
                 and data['stored_source_fingerprint']['format'] == 'arsnt.rock_qc_source.v1'
                 or selector['res_version_basis'] == 'stored_selector'
                 and data['stored_source_fingerprint']['format'] == 'arsnt.rock_qc_source.v2'
                 and selector['stored_selector'] == data['revision']['rock_selector']
                 and selector['stored_selector'] in ('PVTNUM', 'ROCKNUM'))
                and selector['stored_region_key'] == 'rock.region'
                and selector['default_selector'] == 'PVTNUM'
                and all(isinstance(selector[k], str) and bool(selector[k])
                        for k in ('opm_rule', 'note', 'arsnt_built_decks'))
                and selector['source']['repository'] ==
                'OPM/opm-common@c5d350e7fa29e4515d72707c2092bb05928d5542',
                'record selector provenance')
        system = data['revision']['unit_system']
        require(system in ('METRIC', 'FIELD'), 'unit system')
        units = {'p_ref': 'bar' if system == 'METRIC' else 'psia',
                 'cr': '1/bar' if system == 'METRIC' else '1/psi'}
        source = next(t for t in data['tables'] if t['table'] == 'rock')
        anchors = {fd.row_key(row['ref']): row for row in source['rows']}
        records, seen = [], set()
        require(isinstance(obj['records'], list), 'record population')
        for entry in obj['records']:
            key = fd.row_key(entry['source_row'])
            require(key in anchors and key not in seen, 'source identity')
            seen.add(key)
            vals = anchors[key]['values']
            require(fd._pair(entry['region']) == fd._pair(vals['region'])
                    and entry['units'] == units and all(entry[k] == vals[k] for k in units),
                    'coefficient identity or units')
            state, reason = entry['state'], entry['reason']
            require((state, reason) in (('applied', 'cr_positive'), ('not_applied', 'cr_not_positive'),
                                         ('not_evaluated', 'invalid_input')), 'state or reason')
            p, cr = entry['p_ref']['number'], entry['cr']['number']
            if state != 'not_evaluated':
                require(fd._finite(p) and p > 0 and fd._finite(cr)
                        and (cr > 0 if state == 'applied' else cr == 0), 'unsupported coefficient state')
            invalid = entry.get('invalid_cells', [])
            require(isinstance(invalid, list) and bool(invalid) == (state == 'not_evaluated')
                    and all(c['column'] in units and isinstance(c['failure'], str) for c in invalid),
                    'invalid-cell evidence')
            records.append({'entry': entry, 'region': rd.typed_id(entry['region']),
                            'label': fd.cell_text(vals['region']), 'ref': entry['source_row']})
        require(seen == set(anchors), 'missing ROCK records')
        return {'formula': f, 'selector': selector, 'records': records, 'units': units}
    except (KeyError, TypeError, AttributeError, StopIteration, OverflowError, ValueError) as exc:
        raise ValueError('Invalid pore-volume evidence: ' + str(exc)) from exc


def pressure_range(low, high):
    try:
        a, b = float(low), float(high)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError('Enter both absolute pressure bounds.') from exc
    require(fd._finite(a) and fd._finite(b) and 0 < a < b and fd._finite(b-a),
            'Enter finite positive pressures with maximum greater than minimum.')
    # Bound numerical display arithmetic, not engineering pressure criteria.
    require((b-a)/5 >= sys.float_info.min and fd._finite(b + (b-a)),
            'Pressure interval not representable on the linear display axis.')
    return a, b


def curve(row, lo, hi):
    """Evaluate only a display curve for caller-supplied pressure, never a rule."""
    e = row['entry']
    if row['region'] is None or e['state'] == 'not_evaluated':
        return None
    p, cr = e['p_ref']['number'], e['cr']['number']
    # Constant number of illustrative samples. Include p_ref when in range.
    xs = sorted(set([lo, hi, *(lo + (hi-lo)*(i/100) for i in range(1, 100)),
                     *([p] if lo <= p <= hi else [])]))
    ys = []
    for z in xs:
        if e['state'] == 'not_applied':
            y = 1.0
        else:
            x = cr * (z-p)
            y = 1.0 + x + 0.5*x*x
        if not fd._finite(z) or not fd._finite(y):
            return None
        ys.append(y)
    return xs, ys


def figure(projection, lo, hi, record=None, selected=None):
    traces, omitted = [], []
    for i, r in enumerate(projection['records']):
        if record is not None and i != record:
            continue
        points = curve(r, lo, hi)
        if points is None:
            omitted.append(i)
            continue
        xs, ys = points
        traces.append({'type': 'scatter', 'mode': 'lines', 'name': 'ROCK record ' + r['label'],
                       'x': xs, 'y': ys, 'customdata': [i]*len(xs),
                       'meta': {'role': 'pore_volume'}, 'line': {
                           'color': '#E33C8D' if i == selected else COLORS[i % len(COLORS)],
                           'width': 3 if i == selected else 2}})
    if not traces:
        return None, omitted
    return {'data': traces, 'layout': {'title': {'text': 'Illustrative ROCK pore-volume multiplier'},
             'xaxis': {'title': {'text': f"Absolute pressure ({projection['units']['p_ref']})"},
                       'range': [lo, hi]},
             'yaxis': {'title': {'text': 'Multiplier (dimensionless)'}}}}, omitted
