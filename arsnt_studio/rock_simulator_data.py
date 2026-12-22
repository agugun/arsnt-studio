"""Presentation of Core's optional unscaled simulator endpoints; no engineering maths."""
from . import fluid_data as fd, rock_regional_data as rd

GROUPS = {
    'Water saturation': ('SWL', 'SWCR', 'SWU', 'SOWCR'),
    'Gas saturation': ('SGL', 'SGCR', 'SGU', 'SOGCR'),
    'Relative permeability': ('KRW', 'KRWR', 'KRG', 'KRGR', 'KRO', 'KRORW', 'KRORG'),
    'Capillary pressure': ('PCW', 'PCG'),
}
SAT = set(GROUPS['Water saturation'] + GROUPS['Gas saturation'])
ALL = set(k for keys in GROUPS.values() for k in keys)
FAMILY = {'SWOF': ('swof', 'sgof'), 'SWFN': ('swfn', 'sgfn', 'sof3')}
COLORS = ('#007DB8', '#D97706', '#009E73', '#9A65C7', '#C64949', '#557F21', '#65758B')


def require(ok, message):
    if not ok:
        raise ValueError('Invalid simulator endpoint evidence: ' + message)


def coordinate(cell):
    kind, raw = fd._pair(cell)
    n = cell['number']
    require(kind in ('real', 'integer') and fd._finite(n) and
            n == (int(raw) if kind == 'integer' else float(raw)), 'typed value')
    return n


def unit(name, system):
    if name in SAT:
        return 'fraction'
    if name in ('PCW', 'PCG'):
        return 'bar' if system == 'METRIC' else 'psi'
    return 'dimensionless'


def project(data):
    """None = older Core; empty records = supported but no applicable family."""
    if 'simulator_endpoints' not in data:
        return None
    try:
        records = data['simulator_endpoints']
        require(isinstance(records, list), 'record list')
        family = data['saturation_family']
        system = data['revision']['unit_system']
        require(system in ('METRIC', 'FIELD'), 'unit system')
        tables = FAMILY.get(family, ())
        anchors = {fd.row_key(r['ref']): r for t in data['tables']
                   if t['table'] in tables for r in t['rows']}
        identities = {rd.typed_id(r['values']['satnum']) for r in anchors.values()} - {None}
        seen, population = set(), []
        shape = None
        common = None
        for record in records:
            satnum = rd.typed_id(record['satnum'])
            require(satnum in identities and satnum not in seen and record['family'] == family,
                    'SATNUM / family identity')
            seen.add(satnum)
            require(record['basis'] == 'unscaled_table_endpoints' and
                    record['derived_by'] == 'arsnt/validators/rock_endpoints.py::evaluate'
                    and isinstance(record['definitions_source'], str) and bool(record['definitions_source']),
                    'definition provenance')
            constants = record['simulator_constants']
            require(isinstance(constants, list) and len(constants) == 1 and
                    constants[0]['name'] == 'TOLCRIT' and fd._finite(constants[0]['value']) and
                    constants[0]['source'] == 'OPM Flow keyword default', 'TOLCRIT provenance')
            values = record['values']
            require(isinstance(values, dict) and set(values) in (SAT, ALL), 'endpoint population')
            if shape is None:
                shape = set(values)
            require(set(values) == shape, 'inconsistent endpoint population')
            phases = record.get('phase_activity')
            if shape == ALL:
                require(isinstance(phases, dict) and phases['basis'] == 'inferred_from_stored_tables'
                        and all(type(phases[k]) is bool for k in ('water', 'gas', 'oil')), 'phase provenance')
            provenance = (constants, phases, record['definitions_source'])
            if common is None:
                common = provenance
            require(provenance == common, 'inconsistent model-wide provenance')

            def anchor(ref):
                key = fd.row_key(ref)
                require(key in anchors and rd.typed_id(anchors[key]['values']['satnum']) == satnum,
                        'exact source row identity')
                return key
            for name, entry in values.items():
                state, reason = entry['state'], entry['reason']
                require(state in ('evaluated', 'not_applicable', 'not_evaluated') and
                        isinstance(reason, str) and bool(reason) and
                        all(isinstance(entry[k], str) and bool(entry[k])
                            for k in ('definition', 'opm_function')), 'state or definition')
                expected = unit(name, system)
                raw = entry['value']
                refs = entry['source_rows']
                require(isinstance(refs, list), 'source rows')
                unique = {anchor(ref): ref for ref in refs}
                if state == 'evaluated':
                    n = coordinate(raw)
                    require(entry['unit'] == expected and bool(refs), 'evaluated unit or source rows')
                else:
                    n = None
                    require(raw is None and entry['unit'] in (None, expected), 'unavailable value or unit')
                deps = entry.get('depends_on', [])
                require(isinstance(deps, list) and all(d in SAT for d in deps), 'dependency names')
                interpolation = entry.get('interpolation')
                if interpolation is not None:
                    require(state == 'evaluated' and name not in SAT and
                            interpolation['argument_column'] in ('sw', 'sg', 'so') and
                            fd._finite(interpolation['weight1']) and
                            0 <= interpolation['weight1'] <= 1, 'interpolation metadata')
                    coordinate(interpolation['argument'])
                invalid = entry.get('invalid_cells', [])
                require(isinstance(invalid, list), 'invalid cells')
                for item in invalid:
                    key = anchor(item['row'])
                    require(fd._pair(item['observed']) == fd._pair(anchors[key]['values'][item['column']]),
                            'invalid cell evidence')
                    unique.setdefault(key, item['row'])
                population.append({'satnum': satnum, 'name': name, 'number': n,
                                   'entry': entry, 'refs': list(unique.values()),
                                   'phase_activity': phases, 'constants': constants,
                                   'definitions_source': record['definitions_source'],
                                   'derived_by': record['derived_by'], 'family': family})
        require(seen == identities, 'missing SATNUM records')
        return {'rows': sorted(population, key=lambda r: (r['satnum'], r['name'])),
                'system': system, 'family': family, 'shape': shape or set()}
    except (KeyError, TypeError, AttributeError, OverflowError, ValueError) as exc:
        raise ValueError('Invalid simulator endpoint evidence: ' + str(exc)) from exc


def group_rows(projection, group):
    keys = GROUPS[group]
    return sorted((r for r in projection['rows'] if r['name'] in keys),
                  key=lambda r: (r['satnum'], keys.index(r['name'])))


def figure(rows, group, system, selected=None):
    satnums = sorted({r['satnum'] for r in rows})
    traces = []
    keys = GROUPS[group]
    # Categorical positions only: separate coincident endpoints within each SATNUM.
    offsets = {k: .48 * (i / (len(keys)-1) - .5) for i, k in enumerate(keys)}
    for color, name in zip(COLORS, keys):
        points = [(i, r) for i, r in enumerate(rows) if r['name'] == name and r['number'] is not None]
        if points:
            traces.append({'type': 'scatter', 'mode': 'markers', 'name': name,
                           'x': [satnums.index(r['satnum']) + offsets[name] for i, r in points],
                           'y': [r['number'] for i, r in points],
                           'customdata': [i for i, r in points], 'meta': {'role': 'simulator_endpoint'},
                           'marker': {'color': color, 'size': 9}})
    if not traces:
        return None
    if selected is not None and rows[selected]['number'] is not None:
        r = rows[selected]
        traces.append({'type': 'scatter', 'mode': 'markers', 'name': 'Selected endpoint',
                       'x': [satnums.index(r['satnum']) + offsets[r['name']]], 'y': [r['number']],
                       'customdata': [selected], 'meta': {'role': 'simulator_endpoint'},
                       'marker': {'color': '#E33C8D', 'size': 13, 'symbol': 'diamond'}, 'showlegend': False})
    return {'data': traces, 'layout': {'title': {'text': 'OPM unscaled ' + group.lower() + ' endpoints'},
            'xaxis': {'title': {'text': 'SATNUM (markers offset within region)'}, 'category_labels': list(map(str, satnums)),
                      'range': [-.5, len(satnums)-.5]},
            'yaxis': {'title': {'text': unit(GROUPS[group][0], system)}}}}
