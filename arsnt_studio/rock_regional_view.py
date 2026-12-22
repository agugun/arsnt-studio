"""Native read-only SCAL endpoint, SATNUM and ROCK regional evidence panels."""
import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QSplitter,
                                QTabWidget, QVBoxLayout, QWidget)
from . import fluid_data as fd, rock_regional_data as rd, rock_simulator_data as sd, rock_pore_volume_data as pv
from . import rock_selection_data as selection
from .fluid_view import _label, _table
from .plot_canvas import NativePlotCanvas


class EvidenceRows(QAbstractTableModel):
    def __init__(self,parent):
        super().__init__(parent)
        self.headers=[];self.rows=[]

    def replace(self,headers,rows):
        self.beginResetModel();self.headers=headers;self.rows=rows;self.endResetModel()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role==Qt.DisplayRole:return self.headers[section]

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole,Qt.ToolTipRole):return None
        value=self.rows[index.row()][index.column()]
        if value is None:return '—'
        if isinstance(value,float):return format(value,'.12g') if role==Qt.DisplayRole else repr(value)
        return str(value)


def selected_index(table):
    rows=table.selectionModel().selectedRows()
    return rows[0].row() if rows else None


def show_json(widget,value):
    widget.setPlainText(json.dumps(value,indent=2,ensure_ascii=False) if value is not None else '')


def draw(canvas,figure,preserve=False):
    ranges=canvas.view_ranges() if preserve else None
    if not figure:
        canvas.clear('No supported finite observations; inspect recorded evidence.')
        return None
    ys=[float(y) for t in figure['data'] for y in t['y']]
    lo,hi=canvas._compute_bounds(ys,None,False)
    if not(math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi>lo):
        canvas.clear('Axis not representable; original evidence remains in the table.')
        return None
    canvas.set_figure(figure)
    if ranges:canvas.restore_ranges(ranges)
    return figure


class RegionalRockView(QWidget):
    inspect_ref=Signal(object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self._updating=False
        self._projection=None
        self._endpoint_figure=self._rock_figure=None
        root=QVBoxLayout(self)
        self.context=_label()
        root.addWidget(self.context)
        self.pages=QTabWidget();root.addWidget(self.pages,1)

        endpoints=QWidget();el=QVBoxLayout(endpoints)
        el.addWidget(_label('Core-derived notebook endpoints, not stored table rows or acceptance criteria. '
                            'Missing observations are not filled. Dashed guide: Core notebook diagnostic, not acceptance. Pink: selected SATNUM.'))
        self.group=QComboBox();self.group.addItems(rd.GROUPS)
        el.addWidget(self.group)
        self.endpoint_canvas=NativePlotCanvas(self)
        split=QSplitter(Qt.Vertical);split.addWidget(self.endpoint_canvas)
        panel=QWidget();pl=QVBoxLayout(panel)
        self.ep_model=EvidenceRows(self);self.ep_table=_table(self.ep_model)
        self.ep_detail=QPlainTextEdit();self.ep_detail.setReadOnly(True)
        lower=QSplitter(Qt.Horizontal);lower.addWidget(self.ep_table);lower.addWidget(self.ep_detail)
        lower.setSizes([800,400]);pl.addWidget(lower)
        self.ep_refs=QComboBox();self.ep_inspect=QPushButton('Inspect original source row')
        line=QHBoxLayout();line.addWidget(self.ep_refs,1);line.addWidget(self.ep_inspect);pl.addLayout(line)
        split.addWidget(panel);split.setSizes([320,260]);el.addWidget(split,1)
        self.pages.addTab(endpoints,'Derived endpoints')

        regions=QWidget();rl=QVBoxLayout(regions)
        self.region_context=_label();rl.addWidget(self.region_context)
        self.region_model=EvidenceRows(self);self.region_table=_table(self.region_model)
        self.cover_model=EvidenceRows(self);self.cover_table=_table(self.cover_model)
        self.region_detail=QPlainTextEdit();self.region_detail.setReadOnly(True)
        rs=QSplitter(Qt.Vertical);rs.addWidget(self.region_table);rs.addWidget(self.cover_table)
        rs.addWidget(self.region_detail);rs.setSizes([140,270,170]);rl.addWidget(rs,1)
        self.pages.addTab(regions,'SATNUM / ROCKNUM evidence')

        rock=QWidget();kl=QVBoxLayout(rock)
        self.rock_context=_label();kl.addWidget(self.rock_context)
        self.rock_property=QComboBox()
        self.rock_property.addItem('Reference pressure','p_ref')
        self.rock_property.addItem('Compressibility','cr')
        kl.addWidget(self.rock_property)
        self.rock_canvas=NativePlotCanvas(self)
        ks=QSplitter(Qt.Vertical);ks.addWidget(self.rock_canvas)
        kp=QWidget();kpl=QVBoxLayout(kp)
        self.rock_model=EvidenceRows(self);self.rock_table=_table(self.rock_model)
        self.rock_detail=QPlainTextEdit();self.rock_detail.setReadOnly(True)
        kdetail=QSplitter(Qt.Horizontal);kdetail.addWidget(self.rock_table);kdetail.addWidget(self.rock_detail)
        kdetail.setSizes([800,400]);kpl.addWidget(kdetail)
        self.rock_inspect=QPushButton('Inspect original ROCK row');kpl.addWidget(self.rock_inspect)
        ks.addWidget(kp);ks.setSizes([320,260]);kl.addWidget(ks,1)
        self.pages.addTab(rock,'ROCK reference properties')
        self.simulator = SimulatorEndpointView(self)
        self.pages.addTab(self.simulator, 'OPM unscaled endpoints')
        self.simulator.inspect_ref.connect(self.inspect_ref)
        self.pore_volume = PoreVolumeView(self)
        self.pages.addTab(self.pore_volume, 'Pore-volume multiplier')
        self.pore_volume.inspect_ref.connect(self.inspect_ref)
        self.selector = RockSelectorView(self)
        self.pages.addTab(self.selector, "ROCK record selection")
        self.selector.inspect_ref.connect(self.inspect_ref)
        self.group.currentIndexChanged.connect(self._endpoint_group)
        self.ep_table.selectionModel().selectionChanged.connect(self._endpoint_selected)
        self.endpoint_canvas.point_clicked.connect(self._endpoint_clicked)
        self.ep_inspect.clicked.connect(lambda:self.inspect_ref.emit(self.ep_refs.currentData())
                                        if self.ep_refs.currentData() is not None else None)
        self.region_table.selectionModel().selectionChanged.connect(self._region_selected)
        self.cover_table.selectionModel().selectionChanged.connect(self._coverage_selected)
        self.rock_property.currentIndexChanged.connect(self._draw_rock)
        self.rock_table.selectionModel().selectionChanged.connect(self._rock_selected)
        self.rock_canvas.point_clicked.connect(self._rock_clicked)
        self.rock_inspect.clicked.connect(self._inspect_rock)
        self.clear()

    def set_theme(self,theme):
        self.endpoint_canvas.set_theme(theme);self.rock_canvas.set_theme(theme)
        self.simulator.canvas.set_theme(theme)
        self.pore_volume.canvas.set_theme(theme)

    def reset_zoom(self):
        if self.pages.currentIndex()==0:self.endpoint_canvas.reset_view()
        elif self.pages.currentIndex()==2:self.rock_canvas.reset_view()
        elif self.pages.currentWidget() is self.simulator:self.simulator.canvas.reset_view()
        elif self.pages.currentWidget() is self.pore_volume:self.pore_volume.canvas.reset_view()

    def clear(self,message='No regional rock evidence loaded.'):
        self._updating=True
        self._projection=self._endpoint_figure=self._rock_figure=None
        self.context.setText(message)
        for model in (self.ep_model,self.region_model,self.cover_model,self.rock_model):model.replace([],[])
        self.ep_refs.clear();self.ep_refs.setEnabled(False);self.ep_inspect.setEnabled(False)
        self.rock_inspect.setEnabled(False)
        for detail in (self.ep_detail,self.region_detail,self.rock_detail):detail.clear()
        self.region_context.clear();self.rock_context.clear()
        self.group.setEnabled(False);self.rock_property.setEnabled(False)
        self.endpoint_canvas.clear(message);self.rock_canvas.clear(message)
        self.simulator.clear()
        self.pore_volume.clear()
        self.selector.clear()
        self.pages.setCurrentIndex(0)
        self._updating=False

    def set_dataset(self,data):
        self.clear()
        try:self._projection=rd.projection(data)
        except ValueError as exc:
            self.clear(str(exc)+' · Stored source view remains available.');return
        p=self._projection
        self.context.setText(f"Revision {data['revision']['id']} · {p['system']} · family: {data['saturation_family']} · engineering eligibility not evaluated")
        self.group.setEnabled(True);self.rock_property.setEnabled(True)
        self.region_context.setText(f"Core region population: every geo-grid cell ({p['grid_cells']} recorded); "
                                    'not Flow active-cell coverage. Absent/refused arrays do not supply measured counts.')
        self._updating=True
        self.region_model.replace(['Keyword','Source','Array state','Reason','Distinct values / cells'],
            [(r['keyword'],r['source'],r['array']['state'],r['array']['reason'],
              ', '.join(f"{v['value']['value']}: {v['cells']}" for v in r['distinct_values'])
              if r['distinct_values'] is not None else 'Not supplied') for r in p['regions']])
        self.cover_model.replace(['Keyword family','Predicate','State','Reason','Max SATNUM (Core)','Stored tables','Missing tables','Above max'],
            [(o['scope']['table'],o['rule_id'].split('.')[-2],rd.state(o),o['reason'],
              o['evidence'].get('max_satnum'),o['evidence'].get('tables'),o['evidence'].get('missing_tables'),
              o['evidence'].get('tables_above_max_satnum')) for o in p['coverage']])
        b=p['rocknum'];vals=b['rocknum_values']
        self.rock_context.setText(f"ROCKNUM basis: {b['rocknum_basis']} · {b['rocknum_array_state']} · recorded values: "+
            (', '.join(v['value']['value'] for v in vals) if vals is not None else 'Not supplied')+
            ' · '+b['note']+'. Notebook compressibility ranges are diagnostics, not acceptance limits.')
        pu='bar' if p['system']=='METRIC' else 'psia';cu='1/bar' if p['system']=='METRIC' else '1/psi'
        self.rock_model.replace(['ROCK region',f'P ref ({pu})',f'Cr ({cu})','Core low','Core high','Diagnostic','Reason'],
            [(fd.cell_text(r['source']['values']['region']),fd.cell_text(r['source']['values']['p_ref']),
              fd.cell_text(r['source']['values']['cr']),(r['outcome'] or {}).get('evidence',{}).get('low'),
              (r['outcome'] or {}).get('evidence',{}).get('high'),rd.state(r['outcome']),
              (r['outcome'] or {}).get('reason')) for r in p['rock']])
        self._updating=False
        self._endpoint_group();self._draw_rock()
        self.simulator.set_dataset(data)
        self.pore_volume.set_dataset(data)
        self.selector.set_dataset(data)

    def _endpoint_group(self,*_):
        if self._updating or not self._projection:return
        group=self.group.currentText();keys=rd.GROUPS[group];p=self._projection
        self._updating=True
        self.ep_refs.clear();self.ep_refs.setEnabled(False);self.ep_inspect.setEnabled(False);self.ep_detail.clear()
        self.ep_model.replace(['SATNUM','Derived basis',*[f'{rd.LABELS[k]} ({rd.unit(group,p["system"])})' for k in keys],
                               'Mobile oil state','Core guide','Reason'],
            [(r['satnum'],r['record']['basis'] if r['record'] else 'No derived record',
              *[(r['record'] or {}).get('values',{}).get(k) for k in keys],
              rd.state(rd.mobile_outcome(r)),rd.mobile_guide(r),
              (rd.mobile_outcome(r) or {}).get('reason','No recorded diagnostic'))
             for r in p['endpoints']])
        widths=(80,230,*([125]*len(keys)),115,100,130)
        for i,width in enumerate(widths):
            self.ep_table.setColumnWidth(i,width)
        self._updating=False
        self._draw_endpoint()

    def _draw_endpoint(self,preserve=False):
        if not self._projection:return
        rows=self._projection['endpoints'];i=selected_index(self.ep_table)
        f=rd.endpoint_figure(rows,self.group.currentText(),self._projection['system'],rows[i]['satnum'] if i is not None else None)
        self._endpoint_figure=draw(self.endpoint_canvas,f,preserve)

    def _endpoint_selected(self,*_):
        if self._updating or not self._projection:return
        self.ep_refs.clear();i=selected_index(self.ep_table)
        row=self._projection['endpoints'][i] if i is not None else None
        show_json(self.ep_detail,row)
        for ref in (row['source_rows'] if row else []):
            self.ep_refs.addItem(ref['table'].upper()+' · '+', '.join(f"{k['column']}={k['value']}" for k in ref['key']),ref)
        self.ep_refs.setEnabled(bool(self.ep_refs.count()));self.ep_inspect.setEnabled(bool(self.ep_refs.count()))
        self._draw_endpoint(True)

    def _endpoint_clicked(self,role,point):
        if role!='rock_endpoint' or self._endpoint_figure is None:return
        ref=self._point_ref(self._endpoint_figure,point)
        if ref is None:return
        i=next((i for i,r in enumerate(self._projection['endpoints']) if r['satnum']==ref),None)
        if i is not None:self.ep_table.selectRow(i);self.ep_table.scrollTo(self.ep_model.index(i,0))

    @staticmethod
    def _point_ref(figure,point):
        c,p=point.get('curveNumber'),point.get('pointNumber')
        if type(c) is not int or type(p) is not int or not 0<=c<len(figure['data']):return None
        refs=figure['data'][c].get('customdata',[])
        return refs[p] if 0<=p<len(refs) else None

    def _region_selected(self,*_):
        if self._updating or not self._projection:return
        i=selected_index(self.region_table)
        if i is not None:
            self._updating=True;self.cover_table.clearSelection();self._updating=False
            show_json(self.region_detail,self._projection['regions'][i])

    def _coverage_selected(self,*_):
        if self._updating or not self._projection:return
        i=selected_index(self.cover_table)
        if i is not None:
            self._updating=True;self.region_table.clearSelection();self._updating=False
            show_json(self.region_detail,self._projection['coverage'][i])

    def _draw_rock(self,*_,preserve=False):
        if self._updating or not self._projection:return
        f=rd.rock_figure(self._projection['rock'],self.rock_property.currentData(),self._projection['system'],selected_index(self.rock_table))
        self._rock_figure=draw(self.rock_canvas,f,preserve)

    def _rock_selected(self,*_):
        if self._updating or not self._projection:return
        i=selected_index(self.rock_table)
        show_json(self.rock_detail,self._projection['rock'][i] if i is not None else None)
        self.rock_inspect.setEnabled(i is not None)
        self._draw_rock(preserve=True)

    def _rock_clicked(self,role,point):
        if role!='rock_reference' or self._rock_figure is None:return
        ref=self._point_ref(self._rock_figure,point)
        if ref is not None:self.rock_table.selectRow(ref);self.rock_table.scrollTo(self.rock_model.index(ref,0))

    def _inspect_rock(self):
        i=selected_index(self.rock_table)
        if i is not None:self.inspect_ref.emit(self._projection['rock'][i]['source']['ref'])


class SimulatorEndpointView(QWidget):
    """One selected Core endpoint and its original source refs per evidence row."""
    inspect_ref = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._updating = False
        root = QVBoxLayout(self)
        self.status = _label()
        root.addWidget(self.status)
        root.addWidget(_label('Unscaled table evidence using Core-recorded OPM default TOLCRIT; deck scaling / '
                               'deck TOLCRIT not read. Not notebook endpoints or acceptance criteria.'))
        self.group = QComboBox()
        self.group.addItems(sd.GROUPS)
        root.addWidget(self.group)
        self.canvas = NativePlotCanvas(self)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.canvas)
        panel = QWidget()
        pl = QVBoxLayout(panel)
        self.model = EvidenceRows(self)
        self.table = _table(self.model)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        lower = QSplitter(Qt.Horizontal)
        lower.addWidget(self.table)
        lower.addWidget(self.detail)
        lower.setSizes([800, 440])
        pl.addWidget(lower)
        self.refs = QComboBox()
        self.inspect = QPushButton('Inspect original source row')
        line = QHBoxLayout()
        line.addWidget(self.refs, 1)
        line.addWidget(self.inspect)
        pl.addLayout(line)
        split.addWidget(panel)
        split.setSizes([330, 270])
        root.addWidget(split, 1)
        self.group.currentIndexChanged.connect(self._group)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.canvas.point_clicked.connect(self._clicked)
        self.inspect.clicked.connect(lambda: self.inspect_ref.emit(self.refs.currentData())
                                     if self.refs.currentData() is not None else None)
        self.clear()

    def clear(self, message='No simulator endpoint evidence loaded.'):
        self._updating = True
        self.projection = self.figure = None
        self.rows = []
        self.status.setText(message)
        self.model.replace([], [])
        self.detail.clear()
        self.refs.clear()
        self.refs.setEnabled(False)
        self.inspect.setEnabled(False)
        self.group.setEnabled(False)
        self.canvas.clear(message)
        self._updating = False

    def set_dataset(self, data):
        self.clear()
        try:
            self.projection = sd.project(data)
        except ValueError as exc:
            self.clear(str(exc) + ' · Stored and notebook evidence remain available.')
            return
        if self.projection is None:
            self.clear('Simulator endpoint evidence not supplied by this Core.')
            return
        if not self.projection['rows']:
            self.clear('Core supplied no simulator endpoints for this saturation family.')
            return
        self.group.setEnabled(True)
        self._group()

    def _group(self, *_):
        if self._updating or not self.projection:
            return
        self._updating = True
        group = self.group.currentText()
        self.rows = sd.group_rows(self.projection, group)
        self.refs.clear()
        self.refs.setEnabled(False)
        self.inspect.setEnabled(False)
        self.detail.clear()
        self.model.replace(['SATNUM', 'Endpoint', 'Value', 'Unit', 'State', 'Core reason'],
                           [(r['satnum'], r['name'], r['number'], r['entry']['unit'],
                             r['entry']['state'].replace('_', ' '), r['entry']['reason']) for r in self.rows])
        for i, width in enumerate((80, 90, 110, 100, 120, 210)):
            self.table.setColumnWidth(i, width)
        count = sum(r['number'] is not None for r in self.rows)
        if self.rows:
            first = self.rows[0]
            phase = first['phase_activity']
            phase_note = (' · '.join(f"{k}: {'active' if phase[k] else 'inactive'}"
                                      for k in ('water', 'oil', 'gas'))
                          if phase else 'Phase activity not supplied')
            tolcrit = first['constants'][0]['value']
            self.status.setText(f'{count}/{len(self.rows)} evaluated · default TOLCRIT: {tolcrit:g} · '
                                f'{phase_note} (stored-table basis, not deck phases)')
        else:
            self.status.setText('This endpoint group is not supplied by this Core.')
        self._updating = False
        self._draw()

    def _draw(self, preserve=False):
        if self.projection is not None:
            self.figure = draw(self.canvas, sd.figure(self.rows, self.group.currentText(),
                               self.projection['system'], selected_index(self.table)), preserve)

    def _selected(self, *_):
        if self._updating or self.projection is None:
            return
        i = selected_index(self.table)
        row = self.rows[i] if i is not None else None
        if row:
            entry = row['entry']
            lines = [f"SATNUM {row['satnum']} · {row['name']} · {row['family']}",
                     f"Value: {fd.cell_text(entry['value']) if entry['value'] is not None else 'Not supplied'} "
                     f"{entry['unit'] or ''}",
                     f"State: {entry['state'].replace('_', ' ')} · {entry['reason']}",
                     f"Definition: {entry['definition']}", f"OPM function: {entry['opm_function']}"]
            if entry.get('depends_on'):
                lines.append('Dependencies: ' + ', '.join(entry['depends_on']))
            if entry.get('interpolation'):
                it = entry['interpolation']
                lines.append(f"Core interpolation: {it['argument_column']} = {fd.cell_text(it['argument'])}; "
                             f"weight1 = {it['weight1']!r}")
            lines.extend(['', 'Exact Core evidence:', json.dumps(row, indent=2, ensure_ascii=False)])
            self.detail.setPlainText('\n'.join(lines))
        else:
            self.detail.clear()
        self.refs.clear()
        for ref in row['refs'] if row else []:
            self.refs.addItem(ref['table'].upper() + ' · ' +
                              ', '.join(f"{k['column']}={k['value']}" for k in ref['key']), ref)
        self.refs.setEnabled(bool(self.refs.count()))
        self.inspect.setEnabled(bool(self.refs.count()))
        self._draw(True)

    def _clicked(self, role, point):
        if role != 'simulator_endpoint' or self.figure is None:
            return
        i = RegionalRockView._point_ref(self.figure, point)
        if i is not None:
            self.table.selectRow(i)
            self.table.scrollTo(self.model.index(i, 0))


class PoreVolumeView(QWidget):
    inspect_ref = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._updating = False
        root = QVBoxLayout(self)
        self.status = _label()
        self.context = _label()
        root.addWidget(self.status)
        root.addWidget(self.context)
        root.addWidget(_label('Illustrative: M = 1 + x + x²/2, x = Cr × (P − P ref), for Cr > 0; '
                              'otherwise M = 1. Uses stored P ref only; not a cell or simulation result.'))
        root.addWidget(_label('Pressure phase and STORE reference pressure are not determined here. '
                              'No ROCKTAB/ROCKCOMP compaction or transmissibility multiplier.'))
        controls = QHBoxLayout()
        self.low, self.high = QLineEdit(), QLineEdit()
        self.low.setPlaceholderText('Minimum pressure')
        self.high.setPlaceholderText('Maximum pressure')
        self.unit_label = _label()
        self.record = QComboBox()
        self.plot = QPushButton('Plot selected range')
        for widget in (self.unit_label, self.low, self.high, self.record, self.plot):
            controls.addWidget(widget)
        root.addLayout(controls)
        self.canvas = NativePlotCanvas(self)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.canvas)
        panel = QWidget()
        pl = QVBoxLayout(panel)
        self.model = EvidenceRows(self)
        self.table = _table(self.model)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        lower = QSplitter(Qt.Horizontal)
        lower.addWidget(self.table)
        lower.addWidget(self.detail)
        lower.setSizes([800, 440])
        pl.addWidget(lower)
        self.inspect = QPushButton('Inspect original ROCK row')
        pl.addWidget(self.inspect)
        split.addWidget(panel)
        split.setSizes([340, 260])
        root.addWidget(split, 1)
        self.low.textChanged.connect(self._range_changed)
        self.high.textChanged.connect(self._range_changed)
        self.plot.clicked.connect(self._plot)
        self.record.currentIndexChanged.connect(self._filter)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.canvas.point_clicked.connect(self._clicked)
        self.inspect.clicked.connect(self._inspect)
        self.clear()

    def clear(self, message='No pore-volume evidence loaded.'):
        self._updating = True
        self.projection = self.figure = self.bounds = None
        self.status.setText(message)
        self.status.setToolTip('')
        self.context.clear()
        self.context.setToolTip('')
        self.unit_label.clear()
        self.model.replace([], [])
        self.detail.clear()
        self.low.clear()
        self.high.clear()
        self.record.clear()
        for widget in (self.low, self.high, self.record, self.plot, self.inspect):
            widget.setEnabled(False)
        self.canvas.clear(message)
        self._updating = False

    def set_dataset(self, data):
        self.clear()
        try:
            self.projection = pv.project(data)
        except ValueError as exc:
            self.clear(str(exc) + ' · Other rock evidence remains available.')
            return
        if self.projection is None:
            self.clear('Pore-volume evidence not supplied by this Core.')
            return
        p = self.projection
        stored = p['selector'].get('stored_selector')
        self.context.setText((f'Stored ROCK selector: {stored}. ' if stored else
                              'Stored ROCK selector not supplied by this Core. PVTNUM is the OPM default. ')
                             + 'Actual deck selection is not determined here.')
        self.context.setToolTip(p['selector']['opm_rule'] + '\n' + p['selector']['arsnt_built_decks'])
        pu, cu = p['units']['p_ref'], p['units']['cr']
        self.unit_label.setText(f'Absolute pressure ({pu})')
        self._updating = True
        self.model.replace(['ROCK record', f'P ref ({pu})', f'Cr ({cu})', 'Core state', 'Core reason'],
                           [(r['label'], fd.cell_text(r['entry']['p_ref']), fd.cell_text(r['entry']['cr']),
                             r['entry']['state'].replace('_', ' '), r['entry']['reason'])
                            for r in p['records']])
        for i, width in enumerate((105, 130, 130, 150, 190)):
            self.table.setColumnWidth(i, width)
        self.record.addItem('All ROCK records', None)
        for i, row in enumerate(p['records']):
            self.record.addItem('ROCK record ' + row['label'], i)
        for widget in (self.low, self.high, self.record, self.plot):
            widget.setEnabled(bool(p['records']))
        self._updating = False
        self._range_changed()
        if not p['records']:
            self.status.setText('No stored ROCK records supplied.')

    def _range_changed(self, *_):
        if self._updating or self.projection is None:
            return
        self.bounds = self.figure = None
        self.status.setToolTip('')
        self.status.setText('Enter an absolute pressure range and select Plot. No default range assumed.')
        self.canvas.clear('Choose a pressure range; no illustrative values calculated.')

    def _plot(self):
        self.bounds = self.figure = None
        try:
            self.bounds = pv.pressure_range(self.low.text(), self.high.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            self.canvas.clear(str(exc))
            return
        self._draw()

    def _filter(self, *_):
        if not self._updating and self.bounds is not None:
            self._draw()

    def _draw(self, preserve=False):
        if self.bounds is None or self.projection is None:
            return
        lo, hi = self.bounds
        fig, omitted = pv.figure(self.projection, lo, hi, self.record.currentData(), selected_index(self.table))
        labels = [self.projection['records'][i]['label'] for i in omitted]
        self.figure = draw(self.canvas, fig, preserve)
        n = len(fig['data']) if fig else 0
        if self.figure is None and n:
            self.status.setText('Illustrative axis not representable. Original coefficients remain available.')
        else:
            self.status.setText(f'{n} illustrative curves · {len(labels)} omitted (invalid/unavailable or nonrepresentable)'
                                + (': ' + ', '.join(labels) if labels else ''))
        self.status.setToolTip('Omitted ROCK records: ' + ', '.join(labels) if labels else '')

    def _selected(self, *_):
        if self._updating or self.projection is None:
            return
        i = selected_index(self.table)
        self.inspect.setEnabled(i is not None)
        row = self.projection['records'][i] if i is not None else None
        if row:
            e = row['entry']
            self.detail.setPlainText(f"ROCK record {row['label']} · {e['state'].replace('_', ' ')}\n"
                f"P ref: {fd.cell_text(e['p_ref'])} {e['units']['p_ref']}\n"
                f"Cr: {fd.cell_text(e['cr'])} {e['units']['cr']}\n"
                f"Core reason: {e['reason']}\n\nExact coefficient, formula and selector evidence:\n"
                + json.dumps({'record': e, 'formula': self.projection['formula'],
                              'record_selection': self.projection['selector']}, indent=2, ensure_ascii=False))
        else:
            self.detail.clear()
        self._draw(True)

    def _clicked(self, role, point):
        if role != 'pore_volume' or self.figure is None:
            return
        i = RegionalRockView._point_ref(self.figure, point)
        if i is not None:
            trace = self.figure['data'][point['curveNumber']]
            pressure, multiplier = trace['x'][point['pointNumber']], trace['y'][point['pointNumber']]
            self.table.selectRow(i)
            self.table.scrollTo(self.model.index(i, 0))
            self._selected()
            self.detail.setPlainText(f"Illustrative sample: P = {pressure!r} "
                                     f"{self.projection['units']['p_ref']} · M = {multiplier!r}\n\n"
                                     + self.detail.toPlainText())

    def _inspect(self):
        i = selected_index(self.table)
        if i is not None and self.projection:
            self.inspect_ref.emit(self.projection['records'][i]['ref'])


class RockSelectorView(QWidget):
    """Native evidence and exact source navigation; no engineering decision."""
    inspect_ref = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        self.status = _label()
        self.context = _label()
        root.addWidget(self.status)
        root.addWidget(self.context)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.model = EvidenceRows(self)
        self.table = _table(self.model)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.details)
        split.addWidget(self.table)
        split.setSizes([330, 180])
        self.inspect = QPushButton('Inspect original ROCK row')
        root.addWidget(self.inspect)
        root.addWidget(split, 1)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.inspect.clicked.connect(self._inspect)
        self.clear()

    def clear(self, message='No ROCK selector evidence loaded.'):
        self.projection = None
        self.status.setText(message)
        self.context.clear()
        self.details.clear()
        self.model.replace([], [])
        self.inspect.setEnabled(False)

    def set_dataset(self, data):
        self.clear()
        try:
            p = selection.project(data)
        except ValueError as exc:
            self.clear(str(exc) + ' · Other rock evidence remains available.')
            return
        if p is None:
            self.clear('ROCK selector evidence not supplied by this Core.')
            return
        self.projection = p
        b = p['block']
        c, pr, deck = b['coverage'], b['provenance'], b['deck_behaviour']
        self.status.setText(f"Stored selector: {b['stored_selector']} · Core coverage: {c['state'].replace('_', ' ')} · Reported problems: {len(c['problems'])}")
        self.context.setText('Actual deck selection: not determined · Evidence only, not engineering acceptance.')
        lines = ['SELECTOR PROVENANCE', pr['basis'].replace('_', ' '), pr['reason']]
        if pr['spec_rock_regions'] is not None:
            lines.append('Recorded spec rock_regions: ' + pr['spec_rock_regions'])
        lines += ['', 'REGIONAL COVERAGE', c['reason'] or 'Core evaluated the available evidence.']
        if c['array'] is not None:
            a = c['array']
            lines += ['ROCK record numbering: ' + c['numbering'].replace('_', ' '),
                      f"ROCKNUM source: {a['source']} · {a['state']} · {a['reason']}"]
        vc = c['value_coverage']
        if vc is not None:
            lines.append('Region value coverage: ' + vc['state'].replace('_', ' '))
            if vc['reason']:
                lines.append(vc['reason'])
            for title, key in [('Used region values', 'region_values'), ('Missing ROCK records', 'missing_records'),
                               ('Records not referenced (information only)', 'records_not_referenced')]:
                vals = vc[key]
                lines.append(title + ': ' + ('Not supplied' if vals is None else
                                             ', '.join(map(str, vals)) if vals else 'None reported'))
        lines += ['', 'CORE REPORTED PROBLEMS']
        lines += [v['code'] + ': ' + v['message'] for v in c['problems']] or ['None reported; not a pass verdict.']
        lines += ['', 'DECK BEHAVIOUR — NOT DETERMINED', deck['reason'], deck['rockopts'], deck['rockcomp']]
        checks = deck['deck_build_checks']
        lines += [checks['source'], 'Built models: ' + checks['built_models'],
                  'Imported models: ' + checks['imported_models'],
                  'Applies to this version: ' + checks['applies_to_this_version'], b['note']]
        self.details.setPlainText('\n'.join(lines))
        self.model.replace(['ROCK record', 'Reference pressure (' +
                            ('bar' if data['revision']['unit_system'] == 'METRIC' else 'psia') + ')',
                            'Compressibility (' +
                            ('1/bar' if data['revision']['unit_system'] == 'METRIC' else '1/psi') + ')'],
                           [(fd.cell_text(r['values']['region']), fd.cell_text(r['values']['p_ref']),
                             fd.cell_text(r['values']['cr'])) for r in p['rows']])
        for i, width in enumerate((130, 230, 230)):
            self.table.setColumnWidth(i, width)

    def _selected(self, *_):
        self.inspect.setEnabled(self.projection is not None and selected_index(self.table) is not None)

    def _inspect(self):
        i = selected_index(self.table)
        if self.projection is not None and i is not None:
            self.inspect_ref.emit(self.projection['rows'][i]['ref'])
