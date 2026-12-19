"""Local verification of the residual DAR queue, on archival originals only."""
import os
os.environ['OMP_THREAD_LIMIT']='1'
os.environ['OPENBLAS_NUM_THREADS']='1'
from pathlib import Path
import collections,sqlite3,ctypes as c,hashlib,json,time,sys,re
import cv2,numpy as np,pypdfium2 as pdf
from experiments.preservation.reconcile import read_tsv,align,connect
from experiments.preservation.read_regions import positions
cv2.setNumThreads(1)
BASE=""" FROM queue_result q JOIN science_diffs x USING(id) JOIN queue_reads v USING(id,page_id)
       JOIN region_reads g USING(id) JOIN pages p USING(page_id) """
OPEN=" WHERE decision IN ('uncertain','unplaced','unresolved','single') "
SCHEMA="""CREATE TABLE IF NOT EXISTS reruns(id INTEGER PRIMARY KEY, bounds TEXT, image_sha TEXT,
     line TEXT, focus TEXT, certainty REAL, method TEXT);
CREATE TABLE IF NOT EXISTS finished(serial INTEGER PRIMARY KEY, sha TEXT, signals INTEGER, seconds REAL);"""


class Tesseract:
    def __init__(self,path,model):
        if os.name=='nt':
            self.handle=os.add_dll_directory(str(path.resolve().parent))
        lib=c.CDLL(str(path.resolve()))
        ptr=c.c_void_p
        def fn(name,out,*args):
            f=getattr(lib,'Tess'+name)
            f.argtypes=args
            f.restype=out
            return f
        self.api=fn('BaseAPICreate',ptr)()
        if fn('BaseAPIInit3',c.c_int,ptr,c.c_char_p,c.c_char_p)(self.api,bytes(model.resolve()),b'rus'):
            raise RuntimeError('Model failed to load')
        self.psm=fn('BaseAPISetPageSegMode',None,ptr,c.c_int)
        self.setimage=fn('BaseAPISetImage',None,ptr,ptr,*([c.c_int]*4))
        self.tsv=fn('BaseAPIGetTsvText',ptr,ptr,c.c_int)
        self.free=fn('DeleteText',None,ptr)
        self.clear=fn('BaseAPIClear',None,ptr)
        self.end=fn('BaseAPIDelete',None,ptr)
    def read(self,im,psm):
        data=np.ascontiguousarray(im,dtype='uint8')
        h,w=data.shape
        self.psm(self.api,psm)
        self.setimage(self.api,data.ctypes.data,w,h,1,w)
        result=self.tsv(self.api,0)
        if not result:raise RuntimeError('Missing OCR output')
        decoded=c.string_at(result).decode('utf8')
        self.free(result)
        self.clear(self.api)
        return [v for line in decoded.splitlines() if line.startswith('5\t') and len(v:=line.split('\t',11))==12]
    def close(self):
        self.end(self.api)


def localize(engine,im,rows,body):
    scale=1430/1984
    small=cv2.resize(im,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    lines=engine.read(small,3)
    tsv='\n'.join('\t'.join(s) for s in lines)
    words,boxes=read_tsv(tsv)
    locate=positions(body,words,boxes)
    found={}
    for row,t in zip(rows,align(body,tsv,rows),strict=True):
        if t[-1] in ('exact','weak','wrap') and t[7]:
            x,y,X,Y=map(int,t[7].split(','))
        else:
            pair=locate(row)
            if not pair:continue
            u,v=pair
            x,y,X,Y=boxes[u][:4]
            if boxes[v][4]==boxes[u][4]:
                X=max(X,boxes[v][2])
                Y=max(Y,boxes[v][3])
        if 5<=Y-y<=90 and X-x<700:
            x,y,X,Y=[round(a/scale) for a in (x,y,X,Y)]
            found[row['id']]=[x-310,y-8,X+310,Y+8,x,X]
    return found


def read_region(engine,im,row,bounds,method):
    k=row['id']
    if not bounds:
        return (k,'','','','',0,'no_anchor')
    a,b,c1,d,x,X=bounds
    h,w=im.shape
    # Include the target and a short flank even when TSV has a one-word line.
    l=max(0,min(a,x-158),x-360)
    r=min(w,max(c1,X+158),X+360)
    top=max(0,b-2)
    bottom=min(h,d+2)
    crop=im[top:bottom,l:r]
    if crop.size<160 or crop.shape[0]<10 or crop.shape[1]<10:
        return (k,'','','','',0,'geometry')
    digest=hashlib.sha256(crop.tobytes()).hexdigest()
    lo,hi=np.percentile(crop,[4,89])
    if hi-lo>28:
        crop=cv2.convertScaleAbs(np.maximum(crop,int(lo)),alpha=224/(hi-lo),beta=25-224*lo/(hi-lo))
    factor=min(1.7,max(.55,52/crop.shape[0]))
    img=cv2.resize(crop,None,fx=factor,fy=factor,interpolation=cv2.INTER_CUBIC)
    records=engine.read(cv2.copyMakeBorder(img,8,8,8,8,cv2.BORDER_CONSTANT,value=255),7)
    line=' '.join(s[11] for s in records)
    hit=[]
    for s in records:
        xx=(int(s[6])-8)/factor+l
        ww=int(s[8])/factor
        if min(X,xx+ww)-max(x,xx)>.38*min(ww,X-x):
            hit.append(s)
    focus=' '.join(s[11] for s in hit)
    conf=min((float(s[10]) for s in hit),default=0)
    return (k,json.dumps([l,top,r,bottom,x,X]),digest,line,focus,round(conf,2),method)

def run(db,folder,engine,limit=0):
    db.row_factory=sqlite3.Row
    data=sqlite3.connect(folder/'evidence.sqlite',timeout=60)
    data.executescript(SCHEMA)
    db.execute('pragma temp_store=memory')
    raw=dict(db.execute("select page_id,corpus_text from corpus_at_science_v1"))
    files={s:(sha,n) for s,sha,n in db.execute('select serial,received_sha256,pdf_pages from reports')}
    jobs=collections.defaultdict(lambda:collections.defaultdict(list))
    for row in db.execute("SELECT x.*,g.bounds,q.decision,p.serial,p.pdf_page"+BASE+OPEN+" ORDER BY x.id"):
        jobs[row['serial']][row['pdf_page']].append(row)
    start=time.time()
    total=0
    while True:
        done={r[0] for r in data.execute('SELECT serial FROM finished')}
        if len(done)==len(jobs) or (folder/'stop').exists():break
        remaining=[s for s in jobs if s not in done and (folder/f'{s}.pdf').exists() and not (folder/f'{s}.busy').exists()]
        if not remaining:
            if (folder/'downloaded').exists() and not list(folder.glob('*.busy')):break
            time.sleep(5)
            continue
        sid=min(remaining,key=lambda s:(folder/f'{s}.pdf').stat().st_mtime)
        claim=folder/f'{sid}.busy'
        try:claim.touch(exist_ok=False)
        except FileExistsError:continue
        try:
            if data.execute('SELECT 1 FROM finished WHERE serial=?',(sid,)).fetchone():continue
            path=folder/f'{sid}.pdf'
            st=time.time()
            with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
            if sha!=files[sid][0]:raise ValueError(f'Hash mismatch {sid}')
            results=[]
            with pdf.PdfDocument(path) as doc:
                if len(doc)!=files[sid][1]:raise ValueError(f'Page count {sid}')
                for num,rows in sorted(jobs[sid].items()):
                    pg=doc[num-1]
                    bm=pg.render(scale=1984/pg.get_width(),grayscale=True)
                    im=bm.to_numpy().reshape(bm.height,bm.width)
                    missing=[r for r in rows if not r['bounds']]
                    new=localize(engine,im,missing,raw[rows[0]['page_id']]) if missing else {}
                    for row in rows:
                        k=row['id']
                        bounds=json.loads(row['bounds']) if row['bounds'] else new.get(k)
                        out=read_region(engine,im,row,bounds,'reuse' if row['bounds'] else 'new')
                        results.append(out)
                        total+=1
                        if limit and total>=limit:
                            print(total,round(time.time()-start,1),[v[3:6] for v in results[-5:]])
                            return
                    bm.close()
                    pg.close()
            with data:
                data.executemany('INSERT INTO reruns VALUES (?,?,?,?,?,?,?)',results)
                data.execute('INSERT INTO finished VALUES (?,?,?,?)',(sid,sha,len(results),round(time.time()-st,1)))
            print(sid,total,round(time.time()-start,1),flush=True)
        finally:
            claim.unlink()
    data.close()


if __name__=='__main__':
    engine=Tesseract(Path(sys.argv[3]),Path(sys.argv[4]))
    try:
        run(connect(sys.argv[1]),Path(sys.argv[2]),engine,int(sys.argv[5]) if len(sys.argv)>5 else 0)
    finally:
        engine.close()
