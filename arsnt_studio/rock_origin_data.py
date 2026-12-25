"""Validate and project Core-declared per-SATNUM origin evidence (no fitting or inference)."""
import json

from . import fluid_data as fd

SAT_TABLES = ('swof', 'sgof', 'swfn', 'sgfn', 'sof3')
PC_KEYS = {'swof': ('sw', 'pcow'), 'sgof': ('sg', 'pcog')}
PARAMETERS = ('swc', 'sorw', 'sorg', 'sgc', 'nw', 'now', 'ng', 'nog', 'krw_max', 'krg_max')
ORIGINS = {'corey': 'Corey-generated', 'measured_tables': 'Measured tables (stored spec)',
           'imported_deck': 'Imported deck', 'not_recorded': 'Not recorded', 'invalid': 'Invalid Core evidence'}
BLANK = ('name', 'source', 'corey', 'pc_not_given', 'pc_not_given_unmatched')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def typed_number(value):
    kind, raw = fd._pair(value)
    require(kind in ('integer', 'real'), 'parameter number')
    number = int(raw) if kind == 'integer' else float(raw)
    require(fd._finite(number), 'finite parameter')
    return number


def label(value):
    require(isinstance(value, dict) and
            ((value['state'] == 'not_given' and value['value'] is None) or
             (value['state'] == 'given' and isinstance(value['value'], str) and value['value'].strip())),
            'name/source state')


def validate_entry(entry, ident, rows, origin):
    state = entry['origin']
    require(state in ORIGINS and isinstance(entry['reason'], str) and entry['reason'], 'origin/reason')
    require((state == 'imported_deck') == (origin == 'imported'), 'import identity')
    if state not in ('corey', 'measured_tables'):
        require(all(entry[k] is None for k in BLANK), 'unexpected origin fields')
        return set()
    require(ident[0] == 'integer', 'SATNUM identity')
    label(entry['name'])
    label(entry['source'])
    if state == 'corey':
        require(entry['pc_not_given'] is None and entry['pc_not_given_unmatched'] is None, 'Corey Pc fields')
        params = entry['corey']
        require(isinstance(params, list) and len(params) == len(PARAMETERS) and
                {p['parameter'] for p in params} == set(PARAMETERS), 'Corey parameter population')
        for p in params:
            value, default = typed_number(p['value']), typed_number(p['default'])
            require(p['state'] in ('given', 'defaulted') and
                    (p['state'] != 'defaulted' or value == default), 'parameter state')
        return set()
    require(entry['corey'] is None and isinstance(entry['pc_not_given'], list)
            and isinstance(entry['pc_not_given_unmatched'], list), 'tabulated Pc fields')
    anchors = {fd.row_key(r['ref']): r for r in rows}
    refs = set()
    for ref in entry['pc_not_given']:
        key = fd.row_key(ref)
        require(key in anchors and key[0] in PC_KEYS and key not in refs, 'blank Pc source identity')
        require(anchors[key]['values'][PC_KEYS[key[0]][1]]['number'] == 0, 'blank Pc stored zero')
        refs.add(key)
    for unmatched in entry['pc_not_given_unmatched']:
        table = unmatched['table']
        require(table in PC_KEYS and set(unmatched) == {'table', PC_KEYS[table][0]}, 'unmatched Pc entry')
        # The recorded unmatched coordinate is a source-spec value, not a source row.
        value = unmatched[PC_KEYS[table][0]]
        require(value is None or isinstance(value, (str, int, float, bool)), 'unmatched Pc coordinate')
        require(not isinstance(value, float) or fd._finite(value), 'finite unmatched coordinate')
    return refs


def project(data):
    """Per-region projection; corrupted entries never poison valid neighbouring regions."""
    rows = {}
    for table in data['tables']:
        if table['table'] in SAT_TABLES:
            for r in table['rows']:
                rows.setdefault(fd._pair(r['values']['satnum']), []).append(r)
    raw = data.get('rock_table_origin')
    buckets, orphan = {}, 0
    supplied = 'rock_table_origin' in data
    malformed = supplied and not isinstance(raw, list)
    if isinstance(raw, list):
        for entry in raw:
            try:
                ident = fd._pair(entry['satnum'])
                require(ident in rows, 'unknown SATNUM')
            except (KeyError, TypeError, ValueError, AttributeError):
                orphan += 1
                continue
            buckets.setdefault(ident, []).append(entry)
    result = {}
    for ident, source_rows in rows.items():
        item = {'id': ident, 'rows': source_rows, 'entry': None, 'blanks': set(),
                'state': 'unavailable', 'reason': 'Table origin not supplied by this Core.'}
        if supplied:
            try:
                require(not malformed, 'invalid origin population')
                require(len(buckets.get(ident, [])) == 1, 'missing or duplicate SATNUM entry')
                e = buckets[ident][0]
                item['blanks'] = validate_entry(e, ident, source_rows, data['revision']['origin'])
                item.update(entry=e, state=e['origin'], reason=e['reason'])
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
                item.update(state='refused', reason='Origin evidence refused: ' + str(exc))
        result[ident] = item
    return {'regions': result, 'supplied': supplied, 'orphan': orphan, 'malformed': malformed}


def item_for_row(projection, row):
    return (projection or {}).get('regions', {}).get(fd._pair(row['values']['satnum']))


def pc_basis(item, row):
    if not item:
        return 'Origin unavailable; stored Pc only'
    state = item['state']
    if fd.row_key(row['ref']) in item['blanks']:
        return 'Pc not given — stored zero'
    if state == 'corey':
        return 'Corey-generated table; stored Pc'
    if state == 'measured_tables' and row['ref']['table'] in PC_KEYS:
        return 'Table-supplied Pc'
    if state == 'imported_deck':
        return 'Imported deck; stored Pc'
    return 'Origin ' + state.replace('_', ' ') + '; stored Pc'


def source_basis(item, row):
    if row['ref']['table'] in ('swof', 'sgof', 'swfn', 'sgfn'):
        return pc_basis(item, row)
    return ORIGINS.get(item['state'], item['state']) if item else 'Origin unavailable'


def coordinate_text(value):
    return json.dumps(value, ensure_ascii=False)
