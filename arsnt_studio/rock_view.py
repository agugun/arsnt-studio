"""Native read-only SCAL source view, using the existing Qt plot/table stack."""
import json
import math

from PySide6.QtCore import QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QPlainTextEdit, QPushButton, QSplitter,
                                QTabWidget, QVBoxLayout, QWidget)

from .backend import Connection, StudyReader
from .fluid_view import Outcomes, _Signals, _label, _table
from . import fluid_data as fd, rock_data as rd
from .plot_canvas import NativePlotCanvas
from .rock_regional_view import RegionalRockView
from .rock_origin_view import RockOriginView, RockSourceRows
from . import rock_origin_data as origin


class RockOutcomes(Outcomes):
    HEADERS = ('Scope', 'Rule', 'Result', 'Applicability', 'Legacy severity', 'Reason')

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row()>=len(self.rows) or role not in (Qt.DisplayRole,Qt.ToolTipRole):
            return None
        o=self.rows[index.row()]
        region=o['scope'].get('satnum')
        scope=(o['scope']['table'] or o['scope'].get('keyword') or 'Model').upper()
        if isinstance(region,dict):
            scope += ' · SATNUM '+region['value']
        return str((scope,o['rule_id'],o['result'].replace('_',' '),o['applicability'].replace('_',' '),
                    o.get('legacy_severity') or '—',o.get('reason') or '')[index.column()])


class ReadRock(QRunnable):
    def __init__(self, generation, connection, version):
        super().__init__()
        self.generation, self.connection, self.version = generation, connection, version
        self.signals = _Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_rock_qc_data(self.version)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, data, '')


class RockStoredView(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._generation = 0
        self._updating = False
        self.target = None
        self.loading = False
        self._dataset = self._figure = None
        root = QVBoxLayout(self)
        self.context = _label()
        self.message = _label()
        self.regions = _label()
        self.gaps = _label()
        for label in (self.context, self.message, self.regions, self.gaps):
            root.addWidget(label)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        source_page = QWidget()
        layout = QVBoxLayout(source_page)
        line = QHBoxLayout()
        self.table_combo, self.region_combo, self.property_combo = QComboBox(), QComboBox(), QComboBox()
        for name, combo in [('Keyword',self.table_combo),('Region',self.region_combo),('Plot',self.property_combo)]:
            line.addWidget(_label(name)); line.addWidget(combo,1)
        layout.addLayout(line)
        self.note = _label('Actual stored points; lines connect complete series only as visual guides. No fitting or interpolation.')
        layout.addWidget(self.note)
        split = QSplitter(Qt.Vertical)
        self.canvas = NativePlotCanvas(self)
        split.addWidget(self.canvas)
        self.rows_model = RockSourceRows(self)
        self.source_table = _table(self.rows_model)
        split.addWidget(self.source_table)
        split.setSizes([370,220])
        layout.addWidget(split,1)
        self.tabs.addTab(source_page, 'Stored SCAL / ROCK')
        checks = QWidget()
        cl = QVBoxLayout(checks)
        self.outcomes_model = RockOutcomes(self)
        self.outcomes_table = _table(self.outcomes_model)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        check_split = QSplitter(Qt.Vertical)
        check_split.addWidget(self.outcomes_table);check_split.addWidget(self.detail)
        cl.addWidget(check_split,1)
        line = QHBoxLayout()
        self.refs_combo = QComboBox()
        self.inspect = QPushButton('Inspect source row')
        line.addWidget(self.refs_combo,1);line.addWidget(self.inspect)
        cl.addLayout(line)
        self.tabs.addTab(checks,'Core diagnostics')
        self.regional_view=RegionalRockView(self)
        self.tabs.addTab(self.regional_view,'Endpoints and regions')
        self.regional_view.inspect_ref.connect(self._inspect_ref)
        self.origin_view = RockOriginView(self)
        self.tabs.addTab(self.origin_view, 'SCAL provenance')
        self.origin_view.inspect_ref.connect(lambda ref: self._inspect_ref(ref, same_region=True))
        self.table_combo.currentIndexChanged.connect(self._table_changed)
        self.region_combo.currentIndexChanged.connect(self._filter)
        self.property_combo.currentIndexChanged.connect(self._draw)
        self.source_table.selectionModel().selectionChanged.connect(self._selected)
        self.outcomes_table.selectionModel().selectionChanged.connect(self._finding)
        self.canvas.point_clicked.connect(self._clicked)
        self.inspect.clicked.connect(self._inspect)
        self.invalidate()

    def set_theme(self,theme):
        self.canvas.set_theme(theme)
        self.regional_view.set_theme(theme)

    def reset_zoom(self):
        if self.tabs.currentWidget() is self.regional_view:
            self.regional_view.reset_zoom()
        else:
            self.canvas.reset_view()

    def _clear(self):
        self._updating=True
        self._dataset=self._figure=None
        self.provenance = None
        for c in (self.table_combo,self.region_combo,self.property_combo,self.refs_combo):
            c.clear();c.setEnabled(False)
        self.inspect.setEnabled(False)
        self.rows_model.replace(None,[])
        self.outcomes_model.replace([])
        self.detail.clear()
        self.regions.clear();self.gaps.clear()
        self.context.setToolTip('')
        self.gaps.setToolTip('')
        self.canvas.clear('No stored rock data loaded.')
        self.regional_view.clear()
        self.origin_view.clear()
        self.tabs.setCurrentIndex(0)
        self._updating=False

    def invalidate(self,message='No stored rock revision loaded.'):
        self._generation+=1
        self.target=None;self.loading=False
        self._clear()
        self.context.setText(message)
        self.message.setText('Read-only evidence; engineering eligibility not evaluated.')
        self.changed.emit()

    def load(self,connection,version):
        self.invalidate()
        self.target=(connection,version);self.loading=True
        self.context.setText(f'Res revision ID {version} — loading stored rock data…')
        job=ReadRock(self._generation,connection,version)
        job.signals.finished.connect(self._finished,Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)
        self.changed.emit()

    def refresh(self):
        if self.target and not self.loading:
            self.load(*self.target)

    def _finished(self,generation,data,error):
        if generation!=self._generation or self.target is None:
            return
        connection,version=self.target
        self.loading=False
        try:
            if Connection.load(connection.config)!=connection:
                raise ValueError('Workspace storage paths changed. Reopen the configuration.')
            if error: raise ValueError(error)
            if data['revision']['id']!=version: raise ValueError('Core returned another rock revision.')
            self._show(data)
        except Exception as exc:
            self._clear()
            self.context.setText(f'Res revision ID {version} — data unavailable')
            self.message.setText(str(exc))
        self.changed.emit()

    def _show(self,data):
        self._clear()
        self._dataset=data
        self.provenance=origin.project(data)
        self.origin_view.set_projection(self.provenance)
        rev=data['revision']; counts=data['counts']['by_result']
        self.context.setText(f"{rev['model_name']} v{rev['version']} · revision ID {rev['id']} · "
                             f"{rev['unit_system']} · family: {data['saturation_family']} · status: {rev['status']}")
        self.context.setToolTip(data['stored_source_fingerprint']['sha256'])
        self.message.setText('Mapped Core predicates: '+ ' · '.join(f'{v} {k.replace("_"," ")}' for k,v in counts.items())
                             +' · engineering eligibility not evaluated.')
        self.regions.setText(' · '.join(f"{r['keyword']}: {r['source']} / {r['array']['state']} — {r['array']['reason']}"
                                       for r in data['region_sources']))
        self.gaps.setText('Incomplete rule coverage · laboratory, advanced keywords and acceptance not evaluated (hover for Core scope gaps).')
        self.gaps.setToolTip('\n'.join(data['scope_gaps']))
        self._updating=True
        for t in data['tables']: self.table_combo.addItem(f"{t['table'].upper()} ({t['row_count']})",t['table'])
        first=next((i for i,t in enumerate(data['tables']) if t['row_count']),0)
        self.table_combo.setCurrentIndex(first);self.table_combo.setEnabled(True)
        self.outcomes_model.replace(data['outcomes'])
        self._updating=False
        self._table_changed()
        self.regional_view.set_dataset(data)

    def _table_changed(self,*_):
        if self._updating or not self._dataset:return
        name=self.table_combo.currentData()
        self._source=next(t for t in self._dataset['tables'] if t['table']==name)
        key=rd.KEYS[name][1]
        self._updating=True
        self.region_combo.clear();self.region_combo.addItem('All',None)
        values={rd.valid_region(r,key) for r in self._source['rows']}
        for r in sorted(values-{None}):self.region_combo.addItem(f'{key.upper()} {r}',r)
        if None in values:self.region_combo.addItem('Invalid identity','invalid')
        if values-{None}:self.region_combo.setCurrentIndex(1)
        self.region_combo.setEnabled(True)
        self.property_combo.clear()
        for group in rd.PLOTS.get(name,[]):
            self.property_combo.addItem(' / '.join(rd.NAMES[y] for y in group),group)
        self.property_combo.setEnabled(self.property_combo.count()>0)
        self._updating=False
        self._filter()

    def _filter(self,*_):
        if self._updating or not self._dataset:return
        key=rd.KEYS[self._source['table']][1]; region=self.region_combo.currentData()
        rows=[r for r in self._source['rows'] if region is None or
              (region=='invalid' and rd.valid_region(r,key) is None) or rd.valid_region(r,key)==region]
        self._updating=True
        self.rows_model.replace(self._source,rows,self.provenance)
        self._updating=False
        self._draw()

    def _selected(self,*_):
        self._draw(preserve=True)

    def _draw(self,*_,preserve=False):
        if self._updating or not self._dataset:return
        quantities=self.property_combo.currentData()
        sel=self.source_table.selectionModel().selectedRows()
        selected=self.rows_model.rows[sel[0].row()]['ref'] if sel else None
        ranges=self.canvas.view_ranges() if preserve else None
        self._figure=rd.figure(self._source,self.rows_model.rows,quantities,selected,self.provenance) if quantities else None
        if quantities:
            total=len(self.rows_model.rows)*len(quantities)
            shown=sum(len(t['x']) for t in self._figure['data'] if t['name']!='Selected row') if self._figure else 0
            self.note.setText(f'{shown}/{total} stored property coordinates plotted; {total-shown} omitted (invalid identity or coordinate). '
                              'Lines guide the eye along complete stored series; no fitting or interpolation.'
                              + (' Blank-Pc stored zeros use separate orange diamond markers; other values are stored, not inferred lab data.'
                                 if any(q.startswith('pc') for q in quantities) else ''))
        else:
            self.note.setText('Reference pressure and compressibility are original ROCK rows; no pressure multiplier inferred.')
        if not self._figure:
            self.canvas.clear('ROCK reference rows: inspect stored table.' if self._source['table']=='rock'
                              else 'No finite stored points for the selected region/property.')
            return
        for axis in ('x','y'):
            vals=[float(v) for t in self._figure['data'] for v in t[axis]]
            lo,hi=self.canvas._compute_bounds(vals,None,False)
            if not(math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi>lo):
                self._figure=None;self.canvas.clear('Axis not representable; inspect original source rows.');return
        self.canvas.set_figure(self._figure)
        if ranges:self.canvas.restore_ranges(ranges)

    def _clicked(self,role,point):
        if role!='rock_row' or not self._figure:return
        ci,pi=point.get('curveNumber'),point.get('pointNumber')
        traces=self._figure['data']
        if type(ci) is not int or type(pi) is not int or not 0<=ci<len(traces):return
        refs=traces[ci]['customdata']
        if 0<=pi<len(refs):
            i=self.rows_model.indices.get(fd.row_key(refs[pi]))
            if i is not None:self.source_table.selectRow(i);self.source_table.scrollTo(self.rows_model.index(i,0))

    def _finding(self,*_):
        if self._updating:return
        self.refs_combo.clear()
        sel=self.outcomes_table.selectionModel().selectedRows()
        self.detail.clear()
        if sel:
            o=self.outcomes_model.rows[sel[0].row()]
            self.detail.setPlainText(json.dumps(o,indent=2,ensure_ascii=False))
            seen=set()
            for ref in rd.refs(o['evidence']):
                key=fd.row_key(ref)
                if key in seen:continue
                seen.add(key)
                self.refs_combo.addItem(ref['table'].upper()+' · '+', '.join(f"{k['column']}={k['value']}" for k in ref['key']),ref)
        self.refs_combo.setEnabled(bool(self.refs_combo.count()))
        self.inspect.setEnabled(bool(self.refs_combo.count()))

    def _inspect(self):
        self._inspect_ref(self.refs_combo.currentData())

    def _inspect_ref(self,ref,same_region=False):
        if not ref or self._dataset is None:return
        table_index=self.table_combo.findData(ref['table'])
        if table_index<0:return
        self.table_combo.setCurrentIndex(table_index)
        region_index = 0
        if same_region:
            sat = next((k for k in ref["key"] if k["column"] == "satnum"), None)
            if sat and sat["kind"] == "integer":
                region_index = max(0, self.region_combo.findData(int(sat["value"])))
        self.region_combo.setCurrentIndex(region_index)
        i=self.rows_model.indices.get(fd.row_key(ref))
        if i is not None:
            self.tabs.setCurrentIndex(0)
            self.source_table.selectRow(i)
            self.source_table.scrollTo(self.rows_model.index(i,0))
