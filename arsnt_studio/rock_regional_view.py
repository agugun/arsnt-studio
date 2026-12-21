"""Native read-only SCAL endpoint, SATNUM and ROCK regional evidence panels."""
import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QPlainTextEdit, QPushButton, QSplitter,
                                QTabWidget, QVBoxLayout, QWidget)
from . import fluid_data as fd, rock_regional_data as rd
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
                            'Missing observations are not filled. Pink: selected SATNUM; coincident points remain in the table.'))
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

    def reset_zoom(self):
        if self.pages.currentIndex()==0:self.endpoint_canvas.reset_view()
        elif self.pages.currentIndex()==2:self.rock_canvas.reset_view()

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
        self.cover_model.replace(['Keyword family','Predicate','State','Reason','Core expected max SATNUM','Stored tables','Missing tables','Above max'],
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

    def _endpoint_group(self,*_):
        if self._updating or not self._projection:return
        group=self.group.currentText();keys=rd.GROUPS[group];p=self._projection
        self._updating=True
        self.ep_refs.clear();self.ep_refs.setEnabled(False);self.ep_inspect.setEnabled(False);self.ep_detail.clear()
        self.ep_model.replace(['SATNUM','Derived basis',*[f'{rd.LABELS[k]} ({rd.unit(group,p["system"])})' for k in keys],
                               'Mobile oil state','Reason'],
            [(r['satnum'],r['record']['basis'] if r['record'] else 'No derived record',
              *[(r['record'] or {}).get('values',{}).get(k) for k in keys],
              rd.state(next((o for o in r['diagnostics'] if o['rule_id']=='rock.notebook.scal.mobile_oil_window'),None)),
              next((o['reason'] for o in r['diagnostics'] if o['rule_id']=='rock.notebook.scal.mobile_oil_window'),'No recorded diagnostic'))
             for r in p['endpoints']])
        for i,width in enumerate((80,260,125,125,125,115,130)):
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
        for ref in (row['record']['source_rows'] if row and row['record'] else []):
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
        refs=figure['data'][c]['customdata']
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
