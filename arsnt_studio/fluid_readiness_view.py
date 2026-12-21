"""Readiness evidence in the selected stored fluid snapshot, not a run gate."""
from __future__ import annotations

import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                                QPushButton, QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget)

from . import fluid_data as fd, fluid_readiness as fr
from .plot_canvas import NativePlotCanvas


def label(text=''):
    w=QLabel(text)
    w.setWordWrap(True)
    w.setTextFormat(Qt.PlainText)
    return w


class Rows(QAbstractTableModel):
    PRESSURE=('Row','Keyword','PVTNUM','Rs branch / basis','Rows','Finite plotted','Omitted','Min','Max','Unit')
    CHECKS=('Keyword','Core predicate','Stored rows','State','Applicability','Violation severity','Reason',
            'Observed regions','Expected stored regions')

    def __init__(self, pressure, parent):
        super().__init__(parent)
        self.pressure=pressure
        self.rows=[]

    def replace(self, rows):
        self.beginResetModel()
        self.rows=rows
        self.endResetModel()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.PRESSURE if self.pressure else self.CHECKS)

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if role==Qt.DisplayRole and orientation==Qt.Horizontal:
            return (self.PRESSURE if self.pressure else self.CHECKS)[section]
        return None

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole,Qt.ToolTipRole):
            return None
        r=self.rows[index.row()]
        if self.pressure:
            vals=(r['number'],r['table'].upper(),r['region'] if r['identity_valid'] else 'Invalid identity',
                  r['branch'] if r['table']=='pvto' else r['kind'] if r['table']=='pvtw' else r['branch'],
                  len(r['rows']),len(r['points']),r['omitted'],r['minimum'],r['maximum'],r['unit'])
        else:
            o=r['outcome'] or {}
            e=o.get('evidence',{})
            name = ('Table presence' if r['rule'].startswith('fluid.table_presence.') else
                    'Contiguous stored regions' if r['rule']=='fluid.region.contiguous' else 'Stored-region coverage')
            vals=(r['table'].upper(),name,r['count'],fr.state(r),o.get('applicability','').replace('_',' ') or None,
                  o.get('legacy_severity') if o.get('result')=='fail' else None,
                  (o.get('reason') or 'No supported Core evidence').replace('_',' '),
                  e.get('observed'),e.get('expected'))
            if role==Qt.ToolTipRole and o:
                return json.dumps(o,indent=2,ensure_ascii=False)
        return fr.format_value(vals[index.column()])


def table(model):
    w=QTableView()
    w.setModel(model)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setAlternatingRowColors(True)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    w.horizontalHeader().setDefaultSectionSize(125)
    w.horizontalHeader().setStretchLastSection(True)
    return w


class ReadinessView(QWidget):
    inspect_ref = Signal(object)
    inspect_outcome = Signal(object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self._updating=False
        self._groups=[]
        self._figure=None
        root=QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        self.context=label('No readiness evidence loaded.')
        root.addWidget(self.context)
        root.addWidget(label('Expected simulation pressure: not evaluated · Extrapolation: not evaluated · '
                             'Grid-cell PVTNUM assignment: not evaluated · Export/run eligibility: not evaluated'))
        self.lab=label()
        root.addWidget(self.lab)
        self.pages=QTabWidget()
        root.addWidget(self.pages,1)
        pressure=QWidget()
        pl=QVBoxLayout(pressure)
        filters=QHBoxLayout()
        self.family=QComboBox()
        self.region=QComboBox()
        self.page=QComboBox()
        for name,w in (('Keyword',self.family),('PVTNUM',self.region),('Page',self.page)):
            filters.addWidget(label(name));filters.addWidget(w,1)
        self.reset=QPushButton('Reset pressure zoom')
        filters.addWidget(self.reset)
        pl.addLayout(filters)
        self.note=label('Pressure markers are actual stored coordinates (including finite bound violations), not continuous or accepted coverage. '
                        'Amber: water reference pressure only; pink: selected inventory row. Select a row to inspect original source values.')
        pl.addWidget(self.note)
        split=QSplitter(Qt.Vertical)
        self.canvas=NativePlotCanvas(self)
        split.addWidget(self.canvas)
        self.reset.clicked.connect(self.canvas.reset_view)
        panel=QWidget()
        layout=QVBoxLayout(panel)
        layout.setContentsMargins(0,0,0,0)
        self.pressure_model=Rows(True,self)
        self.pressure_table=table(self.pressure_model)
        layout.addWidget(self.pressure_table,1)
        line=QHBoxLayout()
        self.sources=QComboBox()
        self.sources.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sources.setMinimumContentsLength(15)
        self.open_source=QPushButton('Inspect source row')
        line.addWidget(self.sources,1);line.addWidget(self.open_source)
        layout.addLayout(line)
        split.addWidget(panel)
        split.setSizes([360,230])
        pl.addWidget(split,1)
        self.pages.addTab(pressure,'Pressure inventory')
        checks=QWidget()
        cl=QVBoxLayout(checks)
        cl.addWidget(label('Recorded keyword presence and stored-region predicates only. Expected stored regions '
                           'are Core’s table reference population, not grid assignments or simulator export readiness.'))
        self.check_model=Rows(False,self)
        self.check_table=table(self.check_model)
        for i,width in enumerate((80,190,92,170,118,115,185,135,150)):
            self.check_table.setColumnWidth(i,width)
        cl.addWidget(self.check_table,1)
        self.open_check=QPushButton('Inspect Core diagnostic')
        cl.addWidget(self.open_check)
        self.pages.addTab(checks,'Keywords and stored regions')
        self.family.currentIndexChanged.connect(self._filter)
        self.region.currentIndexChanged.connect(self._filter)
        self.page.currentIndexChanged.connect(self._load_page)
        self.pressure_table.selectionModel().selectionChanged.connect(self._selected)
        self.check_table.selectionModel().selectionChanged.connect(self._check_selected)
        self.canvas.point_clicked.connect(self._point_clicked)
        self.open_source.clicked.connect(lambda: self.inspect_ref.emit(self.sources.currentData())
                                         if self.sources.currentData() is not None else None)
        self.open_check.clicked.connect(self._inspect_check)
        self.clear()

    def clear(self):
        self._updating=True
        self._groups=[]; self._figure=None; self._filtered=[]
        self.pressure_model.replace([]);self.check_model.replace([])
        for combo in (self.family,self.region,self.page,self.sources):
            combo.clear();combo.setEnabled(False)
        self.open_source.setEnabled(False);self.open_check.setEnabled(False)
        self.context.setText('No readiness evidence loaded.')
        self.lab.clear()
        self.canvas.clear('No pressure inventory loaded.')
        self.pages.setCurrentIndex(0)
        self._updating=False

    def set_dataset(self,d):
        self.clear()
        self._updating=True
        self._groups=fr.pressure_inventory(d)
        rev=d['revision']
        def flag(name):
            v=rev.get(name)
            return v.get('value','unknown') if isinstance(v,dict) else 'unknown'
        self.context.setText(f"Revision ID {rev['id']} · {rev['unit_system']} · phases: {rev.get('phases','not recorded')} · "
                             f"DISGAS: {flag('has_disgas')} · "
                             f"VAPOIL: {flag('has_vapoil')} · engineering eligibility not evaluated.")
        lab=d.get('laboratory_matching')
        sel=lab.get('artifact_selection') if isinstance(lab,dict) else None
        if isinstance(sel,dict) and sel.get('state') in ('verified','refused','unavailable'):
            self.lab.setText(f"Captured lab artifact: {sel['state']} — {sel.get('reason','unknown')}. "
                             'Experiment pressure comparison not evaluated in this view.')
        else:
            self.lab.setText('Captured lab artifact evidence unavailable; experiment coverage not evaluated.')
        self.check_model.replace(fr.keyword_evidence(d))
        self.family.addItem('All',None)
        for keyword in fr.PRESSURE_TABLES:
            self.family.addItem(keyword.upper(),keyword)
        self.region.addItem('All',None)
        for r in sorted({g['region'] for g in self._groups if g['identity_valid']}):
            self.region.addItem(str(r),r)
        if any(not g['identity_valid'] for g in self._groups):
            self.region.addItem('Invalid identities','invalid')
        self.family.setEnabled(True);self.region.setEnabled(True)
        self._updating=False
        self._filter()

    def _filter(self,*_):
        if self._updating:return
        keyword=self.family.currentData();region=self.region.currentData()
        self._filtered=[g for g in self._groups if (keyword is None or keyword==g['table'])
                        and (region is None or region=='invalid' and not g['identity_valid']
                             or region==g['region'])]
        self._updating=True
        self.page.clear()
        for i in range(0,len(self._filtered),fr.PAGE_SIZE):
            self.page.addItem(f'{i+1}–{min(i+fr.PAGE_SIZE,len(self._filtered))} / {len(self._filtered)}',i)
        self.page.setEnabled(self.page.count()>1)
        self._updating=False
        self._load_page()

    def _load_page(self,*_):
        if self._updating:return
        self._updating=True
        start=self.page.currentData() or 0
        self.pressure_model.replace(self._filtered[start:start+fr.PAGE_SIZE])
        self.sources.clear();self.sources.setEnabled(False);self.open_source.setEnabled(False)
        self._updating=False
        self._draw()

    def _selected(self,*_):
        if self._updating:return
        selection=self.pressure_table.selectionModel().selectedRows()
        self.sources.clear()
        if selection:
            g=self.pressure_model.rows[selection[0].row()]
            for row in g['rows']:
                raw=row['values'][g['column']]
                parts=', '.join(f"{k['column']}={k['value']}" for k in row['ref']['key'] if k['column']!='version_id')
                endpoint = (' (min/max)' if g['minimum'] is not None and raw['number']==g['minimum']==g['maximum'] else
                            ' (min)' if g['minimum'] is not None and raw['number']==g['minimum'] else
                            ' (max)' if g['maximum'] is not None and raw['number']==g['maximum'] else '')
                self.sources.addItem(f"{parts} · pressure {fd.cell_text(raw)} {g['unit']}{endpoint}",row['ref'])
        self.sources.setEnabled(self.sources.count()>0);self.open_source.setEnabled(self.sources.count()>0)
        self._draw(preserve=True)

    def _draw(self,preserve=False):
        selection=self.pressure_table.selectionModel().selectedRows()
        chosen=self.pressure_model.rows[selection[0].row()]['number'] if selection else None
        ranges=self.canvas.view_ranges() if preserve else None
        figure=fr.figure(self.pressure_model.rows,chosen)
        self._figure=figure
        if figure is None:
            self.canvas.clear('No finite stored pressure points in this selection (or incompatible units).')
            return
        xs=[float(x) for t in figure['data'] for x in t['x']]
        lo,hi=self.canvas._compute_bounds(xs,None,False)
        if not(math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi>lo):
            self._figure=None;self.canvas.clear('Pressure axis not representable; source rows remain available.');return
        self.canvas.set_figure(figure)
        if ranges:self.canvas.restore_ranges(ranges)

    def _point_clicked(self,role,point):
        if role!='pressure_inventory' or self._figure is None:return
        ci,pi=point.get('curveNumber'),point.get('pointNumber')
        if type(ci) is not int or type(pi) is not int or not 0<=ci<len(self._figure['data']):return
        t=self._figure['data'][ci]
        if not 0<=pi<len(t['customdata']):return
        ref=t['customdata'][pi]
        index=next((i for i,g in enumerate(self.pressure_model.rows) if g['number']==t['meta']['group']),None)
        if index is None:return
        self.pressure_table.selectRow(index)
        self.pressure_table.scrollTo(self.pressure_model.index(index,0))
        for i in range(self.sources.count()):
            if fd.row_key(self.sources.itemData(i))==fd.row_key(ref):
                self.sources.setCurrentIndex(i);break

    def _check_selected(self,*_):
        sel=self.check_table.selectionModel().selectedRows()
        self.open_check.setEnabled(bool(sel and self.check_model.rows[sel[0].row()]['outcome']))

    def _inspect_check(self):
        sel=self.check_table.selectionModel().selectedRows()
        if sel:
            o=self.check_model.rows[sel[0].row()]['outcome']
            if o:self.inspect_outcome.emit(o)
