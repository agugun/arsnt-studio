"""Synthetic Core #476 SCAL endpoint/region evidence; no field data."""
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from arsnt.core import db, models, files

def main():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);database=p/'study.sqlite';store=p/'store';store.mkdir()
        db.init_db(database)
        config=p/'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
        with closing(db.connect(database)) as con:
            geo=models.create_version(con,'geo','Synthetic region grid',dict(unit_system='FIELD',grid_type='cartesian',
                  nx=2,ny=2,nz=2,dx=100,dy=100,dz=10,tops=2600))['version_id']
            vid=models.create_version(con,'res','Synthetic endpoints and region evidence',dict(unit_system='FIELD',geo_version_id=geo))['version_id']
            def rows(table,cols,population):
                con.executemany(f"INSERT INTO {table}(version_id,{cols}) VALUES ({','.join('?' for _ in range(1+len(cols.split(','))))})",
                                [(vid,*r) for r in population])
            rows('swof','satnum,sw,krw,krow,pcow',[(1,.2,0.,1.,3.),(1,.5,.1,.4,1.),(1,.8,.5,0.,-.5),
                (2,.4,0.,.8,4.),(2,.5,.2,.4,1.),(2,.55,.5,0.,-.3)])
            rows('sgof','satnum,sg,krg,krog,pcog',[(1,0.,0.,1.,0.),(1,.3,.2,.3,.1),(1,.8,.7,0.,.5)])
            rows('rock','region,p_ref,cr',[(1,260.,4.5e-5),(2,280.,.001),(3,300.,.00001)])
            for kw in ('SATNUM','ROCKNUM'):
                path=store/(kw.lower()+'.inc');path.write_text(f'{kw}\n 4*1 4*2 /\n')
                fid=files.register_file(con,path,'property')
                rows('res_properties','keyword,file_id',[(kw,fid)])
            con.commit()
        def digest():
            return (hashlib.sha256(database.read_bytes()).hexdigest(),
                    {str(f.relative_to(store)):hashlib.sha256(f.read_bytes()).hexdigest()
                     for f in store.rglob('*') if f.is_file()})
        before=digest()
        result=subprocess.run([sys.executable,'-m','arsnt.cli','--config',str(config),'res','qc-data',str(vid),'--json'],
                              capture_output=True,text=True,check=True)
        payload=json.dumps(json.loads(result.stdout),ensure_ascii=True,separators=(',',':'),allow_nan=False)
        assert str(p) not in payload
        (Path(__file__).parent/'rock-regional-v1-field.json.gz').write_bytes(gzip.compress(payload.encode(),mtime=0))
        assert before==digest()
        print('Core CLI synthetic two-SATNUM, ROCKNUM verified, ROCK diagnostic fixture; DB/files unchanged')

if __name__=='__main__':main()
