"""Presentation validation for Core #491 ROCK selection evidence, never a coverage calculation."""
from . import fluid_data as fd


def require(ok, message):
    if not ok:
        raise ValueError(message)


def string(value):
    return isinstance(value, str) and bool(value)


def ids(value):
    return isinstance(value, list) and all(type(v) is int and v > 0 for v in value)


def project(data):
    if 'rock_record_selection_qc' not in data:
        return None
    try:
        block = data['rock_record_selection_qc']
        selected = block['stored_selector']
        require(data['stored_source_fingerprint']['format'] == 'arsnt.rock_qc_source.v2'
                and selected in ('PVTNUM', 'ROCKNUM')
                and selected == data['revision']['rock_selector']
                and selected == data['rocknum_rock_evidence']['rock_selector'],
                'stored selector identity')
        prov = block['provenance']
        require(prov['basis'] in ('res_spec_rock_regions', 'imported_deck_rockopts',
                                  'default_pvtnum', 'not_determined')
                and string(prov['reason'])
                and (prov['spec_rock_regions'] is None or isinstance(prov['spec_rock_regions'], str)),
                'selector provenance')
        if prov['basis'] == 'res_spec_rock_regions':
            require(string(prov['spec_rock_regions']) and prov['spec_rock_regions'].strip().upper() == selected,
                    'spec selector identity')
        if prov['basis'] == 'default_pvtnum':
            require(selected == 'PVTNUM', 'default selector identity')
        if prov['basis'] == 'imported_deck_rockopts':
            require(selected == 'ROCKNUM' and data['revision']['origin'] == 'imported', 'imported selector identity')
        coverage = block['coverage']
        rows = next(t['rows'] for t in data['tables'] if t['table'] == 'rock')
        require(coverage['selected_array'] == selected and
                [fd._pair(v) for v in coverage['records']] == [fd._pair(r['values']['region']) for r in rows],
                'ROCK record identity')
        require(block['rule'] is None and string(block['note']), 'evidence only')
        problems = coverage['problems']
        require(isinstance(problems, list) and all(p['code'] in (
            'records_not_numbered_1_to_n', 'no_rocknum_array', 'rocknum_value_without_record')
            and string(p['message']) for p in problems), 'Core problems')
        require(len({p['code'] for p in problems}) == len(problems), 'duplicate problems')
        vc = coverage['value_coverage']
        if selected == 'PVTNUM':
            require(coverage['state'] == 'not_determined' and string(coverage['reason'])
                    and all(coverage[k] is None for k in ('numbering', 'array', 'value_coverage'))
                    and not problems, 'PVTNUM coverage state')
        else:
            require(coverage['state'] in ('evaluated', 'not_evaluated') and
                    coverage['numbering'] in ('contiguous_from_1', 'gaps_or_repeats'),
                    'ROCKNUM coverage state')
            require((coverage['reason'] is None if coverage['state'] == 'evaluated' else string(coverage['reason'])),
                    'coverage reason')
            src = next(r for r in data['region_sources'] if r['keyword'] == 'ROCKNUM')
            require(coverage['array'] == {'source': src['source'], 'file_id': src['file_id'],
                    'state': src['array']['state'], 'reason': src['array']['reason']}, 'array evidence identity')
            require(vc['state'] in ('evaluated', 'not_evaluated'), 'value coverage state')
            if vc['state'] == 'evaluated':
                require(src['source'] == 'constant' or src['array']['state'] == 'verified',
                        'evaluated array identity')
                require(vc['reason'] is None and ids(vc['region_values']) and ids(vc['missing_records'])
                        and isinstance(vc['records_not_referenced'], list)
                        and all(type(v) in (float, int) for v in vc['records_not_referenced'])
                        and coverage['state'] == 'evaluated', 'evaluated value population')
                require(isinstance(src['distinct_values'], list) and
                        all(fd._pair(v['value'])[0] in ('integer', 'real') for v in src['distinct_values']) and
                        {float(v['value']['value']) for v in src['distinct_values']} == set(vc['region_values']),
                        'used region identity')
                # Only validate reference membership; do not derive coverage or numbering.
                require(set(vc['missing_records']) <= set(vc['region_values']), 'missing record reference')
                require(all(v in [r['values']['region']['number'] for r in rows]
                            for v in vc['records_not_referenced']), 'unreferenced record identity')
            else:
                require(string(vc['reason']) and all(vc[k] is None for k in
                        ('region_values', 'missing_records', 'records_not_referenced')), 'unknown value population')
        deck = block['deck_behaviour']
        checks = deck['deck_build_checks']
        require(deck['state'] == 'not_determined' and all(string(deck[k]) for k in
                ('reason', 'rockopts', 'rockcomp')) and all(string(checks[k]) for k in
                ('source', 'built_models', 'imported_models')) and checks['applies_to_this_version'] ==
                ('imported_models' if data['revision']['origin'] == 'imported' else 'built_models'), 'deck behaviour')
        return {'block': block, 'rows': rows}
    except (KeyError, TypeError, AttributeError, StopIteration, OverflowError, ValueError) as exc:
        raise ValueError('Invalid ROCK selector evidence: ' + str(exc)) from exc
