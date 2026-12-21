"""Presentation-only inventory of validated captured experiment pressures."""
from . import fluid_lab_data as ld

UNIT = 'bar absolute'
POPULATIONS = ('Lab paired', 'Lab excluded', 'EOS observations')
COLORS = ('#007DB8', '#D97706', '#009E73')


def inventory(series):
    """Property-specific populations; never combine DL duplicate row identities."""
    rows = []
    for pair in series['pairs']:
        rows.append({'population': POPULATIONS[0 if pair['state'] == 'matched' else 1],
                     'observation': pair['lab'], 'state': pair['state'],
                     'reason': pair['reason'], 'evidence': pair})
    for obs in series['model_observations']:
        rows.append({'population': POPULATIONS[2], 'observation': obs,
                     'state': 'captured EOS', 'reason': obs['pressure_issue'] or obs['value_issue'],
                     'evidence': obs})
    return rows


def summary(rows):
    result = []
    for pop in POPULATIONS:
        group = [r for r in rows if r['population'] == pop]
        finite = [r['observation']['pressure_bar'] for r in group
                  if r['observation']['pressure_bar'] is not None]
        result.append((pop, len(group), len(finite), len(group)-len(finite),
                       min(finite) if finite else None, max(finite) if finite else None, UNIT))
    return result


def figure(rows, selected=None):
    traces = []
    for i, pop in enumerate(POPULATIONS):
        points = [(j, r['observation']['pressure_bar']) for j, r in enumerate(rows)
                  if r['population'] == pop and r['observation']['pressure_bar'] is not None]
        if not points:
            continue
        traces.append({'type': 'scatter', 'mode': 'markers', 'name': pop,
                       'x': [p for _, p in points], 'y': [i]*len(points),
                       'customdata': [j for j, _ in points],
                       'meta': {'role': 'lab_pressure_point'},
                       'marker': {'color': COLORS[i], 'symbol': 'diamond' if i == 2 else 'circle', 'size': 8},
                       'showlegend': False})
    if not traces:
        return None
    if selected is not None and rows[selected]['observation']['pressure_bar'] is not None:
        r = rows[selected]
        traces.append({'type': 'scatter', 'mode': 'markers', 'name': 'Selected source',
                       'x': [r['observation']['pressure_bar']], 'y': [POPULATIONS.index(r['population'])],
                       'customdata': [selected], 'meta': {'role': 'lab_pressure_point'},
                       'marker': {'color': '#E33C8D', 'symbol': 'diamond', 'size': 12},
                       'showlegend': False})
    return {'data': traces, 'layout': {'title': {'text': 'Captured pressure observations'},
            'xaxis': {'title': {'text': f'Pressure ({UNIT})'}},
            'yaxis': {'category_labels': ['Paired', 'Excluded', 'EOS'], 'range': [-.5, 2.5], 'autorange': 'reversed'}}}


def source_values(row):
    o = row['observation']
    return (row['population'], o['pointer'], ld.raw(o['pressure']), ld.raw(o['value']),
            row['state'], row['reason'], o['pressure_issue'], o['value_issue'])
