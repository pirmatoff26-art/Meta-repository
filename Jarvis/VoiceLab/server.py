from __future__ import annotations
from catalog import *
from references import studio,shared,reference_text
from batch import start,exchange
from timing import pauses
import sys,os,uuid,re,subprocess,threading,queue,time,io,contextlib,functools,traceback,webbrowser,urllib.request
import numpy as np,soundfile as sf
from fastapi import FastAPI,Request,Form,File,UploadFile,HTTPException
from fastapi.responses import FileResponse,PlainTextResponse
from pydantic import BaseModel,Field
import uvicorn
os.chdir(BASE)
PORT=8784
URL='http://127.0.0.1:'+str(PORT)
IDLE=90
NAMES={'design':'Qwen3 VoiceDesign','rus':'Qwen3 RU','f5':'F5-TTS RU','chatter':'Chatterbox Multilingual','fish':'Fish Speech 1.5','qwen':'Qwen3 CustomVoice','silero':'Silero CIS','xtts':'Coqui XTTS v2'}
CLONE=['f5','rus','chatter','fish','xtts']
def engines():
    return [k for k in NAMES if Path('envs',k,'Scripts/python.exe').exists() and Path('models',k).is_dir()
            and (k!='xtts' or (Path('models/xtts/model.pth').exists() and Path('models/xtts/tos_agreed.txt').exists()))]
def uid():return uuid.uuid4().hex[:16]
def err(msg):raise HTTPException(400,msg)
def log_error():
    with open('logs/errors.log','a',encoding='utf8') as f:traceback.print_exc(file=f)
class Worker:
    def __init__(self):
        self.p=None
        self.model=None
        self.active=''
        self.last=0
        self.guard=threading.Lock()
    def stop(self):
        p=self.p
        self.p=self.model=None
        if p:
            with contextlib.suppress(Exception):p.stdin.close()
            try:p.wait(4)
            except subprocess.TimeoutExpired:p.kill();p.wait()
    def render(self,k,job):
        with self.guard:
            self.active='Запуск модели'
            try:
                if self.model!=k or self.p.poll() is not None:
                    self.stop()
                    self.p=start(k)
                    self.model=k
                    timer=threading.Timer(180,self.p.kill)
                    timer.start()
                    try:
                        if exchange(self.p)!='@ready':raise RuntimeError('Сбой запуска')
                    finally:timer.cancel()
                self.active='Синтез речи'
                timer=threading.Timer(420,self.p.kill)
                timer.start()
                try:r=exchange(self.p,job)
                finally:timer.cancel()
                if r.get('error'):raise RuntimeError(r['error'])
                return r
            except Exception:
                self.stop()
                raise
            finally:
                self.last=time.monotonic()
                self.active=''
    def release(self):
        with self.guard:self.stop()
worker=Worker()
def housekeeping():
    while True:
        time.sleep(3)
        if worker.p and not worker.active and time.monotonic()-worker.last>IDLE:
            with worker.guard:
                if time.monotonic()-worker.last>IDLE:worker.stop()
@contextlib.asynccontextmanager
async def lifespan(app):
    threading.Thread(target=housekeeping,daemon=True).start()
    yield
    worker.release()
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def guard(req:Request,nextcall):
    if req.headers.get('host') not in ('127.0.0.1:'+str(PORT),'localhost:'+str(PORT)):return PlainTextResponse('Local only',403)
    if req.method=='POST':
        if req.headers.get('origin') not in (None,URL,'http://localhost:'+str(PORT)) or req.headers.get('X-VoiceLab')!='1':return PlainTextResponse('Forbidden',403)
        if not req.headers.get('content-length','').isdigit() or int(req.headers.get('content-length','0'))>24*1024**2:return PlainTextResponse('Размер файла превышает 24 МБ',413)
    out=await nextcall(req)
    out.headers['X-Content-Type-Options']='nosniff'
    out.headers['Referrer-Policy']='no-referrer'
    out.headers['X-Frame-Options']='DENY'
    if not req.url.path.endswith('.wav'):out.headers['Cache-Control']='no-store'
    return out
@app.get('/')
def index():return FileResponse('web/index.html')
@app.get('/ui/{name}')
def ui(name:str):
    if name not in ['lab.css','lab.js','icon.svg','licenses.html']:raise HTTPException(404)
    return FileResponse('web/'+name)
@app.get('/clips/index.json')
def transition():return PlainTextResponse('VoiceLab')
@app.get('/clips/elena.html')
def duo():return FileResponse('clips/elena.html')
@app.get('/clips/{filename}')
def wav(filename:str):
    if not re.fullmatch('[a-zA-Z0-9_-]+[.]wav',filename):raise HTTPException(404)
    for folder in ('clips','recordings','voices'):
        p=Path(folder,filename)
        if p.is_file():return FileResponse(p,media_type='audio/wav')
    raise HTTPException(404)

@functools.lru_cache(maxsize=500)
def peaks(path,stamp):
    x,s=sf.read(path,dtype='float32')
    x=x[:len(x)//112*112].reshape(112,-1)
    y=np.sqrt(np.mean(x*x,axis=1))
    return np.clip(np.round(100*(y/max(y.max(),.00001))**.62),4,100).astype(int).tolist()
def decorated(v):
    v={k:x for k,x in v.items() if k not in ('style','reftext')}
    file=Path('recordings' if v.get('created') else 'clips',v['key']+'.wav')
    if not file.exists():file=Path('voices',v['id']+'.wav')
    if file.exists():v['wave']=peaks(str(file),file.stat().st_mtime_ns)
    return v
def catalogue():
    deck=[]
    for k in engines():
        vs={'design':studio,'silero':sil,'qwen':qw,'rus':shared}.get(k,shared+sil[:8])
        for v in vs:
            c=read('clips/'+k+'-'+v['id']+'.json')
            if not c:continue
            if k=='design' and v['id']=='elena':
                deck.insert(0,{**c,'key':'elena-short','tags':['дикторский','короткие паузы'],'duration':9.66,'pauses':.60})
            if not c['tags']:
                c['tags']=['размеренный' if c['duration']>10.9 else 'быстрый' if c['duration']<9.3 else 'ровный']
            deck.append(c)
    if 'design' not in engines() and 'f5' in engines():
        base=read('clips/design-elena.json')
        if base:
            deck.insert(0,{**base,'key':'elena-short','model':'f5','user':True,
                'tags':['дикторский','короткие паузы'],'duration':9.66,'pauses':.60})
    for f in Path('voices').glob('u-*.json'):
        if (v:=read(f)):deck.append(v)
    return {v['key']:v for v in deck}
def records():
    return [v for p in sorted(Path('recordings').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True) if (v:=read(p))]
@app.get('/api/state')
def state():
    return dict(models={k:NAMES[k] for k in engines()},clone=[k for k in CLONE if k in engines()],
        library=[decorated(x) for x in catalogue().values()],records=[decorated(x) for x in records()],
        favorites=read('favorites.json',[]),demo=TEXT)
@app.get('/api/status')
def status():
    return dict(app='VoiceLab',model=worker.model,activity=worker.active,idle=IDLE,queue=jobs.qsize(),count=len(list(Path('clips').glob('*-*.json'))))
@app.post('/api/unload')
def unload():
    worker.release()
    return {'ok':True}
@app.post('/api/favorites')
def favorite(keys:list[str]):
    good=set(catalogue())
    save('favorites.json',list(dict.fromkeys(k for k in keys if k in good)))
    return {'ok':True}
class Render(BaseModel):
    key:str
    model:str
    text:str=Field(min_length=1,max_length=500)
    speed:float=Field(default=1,ge=.75,le=1.3)
    pitch:float=Field(default=0,ge=-3,le=3)
    emotion:float=Field(default=.5,ge=.15,le=1.)
    pauses:float=Field(default=1,ge=.4,le=1.6)
    seed:int=Field(default=84,ge=0,le=999999)
def produce(spec,v):
    k=spec.model
    values=spec.model_dump(exclude={'key','model'})
    data=dict(id=v['id'],reftext=reference_text(v),**values)
    if v.get('style') and k=='design':data['style']=v['style']
    key='r-'+str(int(time.time()))+'-'+uid()
    out=Path('recordings',key+'.wav')
    data['path']=str(out)
    # Adjust pauses on the original performance without resynthesizing or modifying voiced frames.
    use_clip=(not v.get('user') and spec.text==demo(v['sex']) and spec.emotion==.5 and spec.speed==1 and spec.pitch==0 and spec.seed==v.get('seed',84))
    source=Path('clips',k+'-'+v['id']+'.wav')
    t=time.perf_counter()
    if use_clip and source.exists():
        x,sr=sf.read(source)
        y=pauses(x,sr,spec.pauses)
        sf.write(out,y,sr)
        result=dict(duration=round(len(y)/sr,2),seconds=round(time.perf_counter()-t,3),vram=0,rate=sr,edited=True)
    else:
        result=worker.render(k,data)
    result.update(key=key,source=v['key'],id=v['id'],sex=v['sex'],name=v['name'],model=k,
        created=int(time.time()),tags=v['tags'],total=round(time.perf_counter()-t,2),**values)
    save(out.with_suffix('.json'),result)
    return decorated(result)
jobs=queue.Queue(10)
results={}
def consume():
    while True:
        key,spec,v=jobs.get()
        try:
            results[key]={'status':'running'}
            r=produce(spec,v)
            results[key]={'status':'done','record':r}
        except Exception as e:
            log_error()
            results[key]={'status':'error','message':'Сбой синтеза. Подробности в logs/'+spec.model+'.log. '+str(e)[:135]}
        finally:jobs.task_done()
        while len(results)>100:results.pop(next(iter(results)))
threading.Thread(target=consume,daemon=True).start()
@app.post('/api/render')
def render(spec:Render):
    v=catalogue().get(spec.key)
    if not v or spec.model not in engines():err('Голос или модель недоступны')
    if spec.model!=v['model'] and not (v.get('user') and spec.model in CLONE):err('Выберите другую модель для этого голоса')
    spec.text=spec.text.strip()
    if not re.search('[a-zA-Zа-яА-ЯёЁ]',spec.text):err('Введите текст для чтения')
    key=uid()
    results[key]={'status':'queued'}
    try:jobs.put_nowait((key,spec,v))
    except queue.Full:
        results.pop(key,None)
        err('Очередь заполнена. Повторите через минуту.')
    return {'job':key}
@app.get('/api/job/{key}')
def job_status(key:str):
    if key not in results:raise HTTPException(404,'Задание не найдено')
    return results[key]
@app.post('/api/upload')
def upload(file:UploadFile=File(...),name:str=Form(...),sex:str=Form(...),transcript:str=Form('')):
    if sex not in ('m','f') or not name.strip() or len(name)>36:err('Проверьте имя и пол')
    if len(transcript)>400:err('Слишком длинная расшифровка')
    key='u-'+uid()
    dest=Path('voices',key+'.wav')
    try:
        # Audio decoding from memory only. Do not follow external playlists or URLs.
        data=file.file.read(24*1024**2)
        p=subprocess.run(['ffmpeg','-hide_banner','-v','error','-protocol_whitelist','pipe','-i','pipe:0','-t','22','-vn','-ar','24000','-ac','1','-f','f32le','pipe:1'],input=data,capture_output=True,timeout=22,creationflags=subprocess.CREATE_NO_WINDOW)
        x=np.frombuffer(p.stdout,dtype='<f4')
        if p.returncode or not 3*24000<=len(x)<=20*24000:err('Подойдёт запись от 3 до 20 секунд в WAV, MP3, FLAC, M4A или OGG.')
        if not np.isfinite(x).all() or np.std(x)<.001:err('Слишком тихая запись')
        sf.write(dest,x*.92/np.max(abs(x)),24000)
        if not transcript.strip():
            proc=subprocess.run([str(BASE/'envs/asr/Scripts/python.exe'),'-X','utf8','audit.py',str(dest)],encoding='utf8',capture_output=True,timeout=100,creationflags=subprocess.CREATE_NO_WINDOW)
            transcript=proc.stdout.strip()
            if proc.returncode or not transcript:err('Не удалось распознать речь. Введите расшифровку вручную.')
        v=dict(id=key,key=key,sex=sex,name=name.strip(),model='f5',user=True,tags=['мой голос'],duration=round(len(x)/24000,2),reftext=transcript.strip(),text=demo(sex),seconds=0,vram=0)
        save(dest.with_suffix('.json'),v)
        return {'voice':decorated(v),'transcript':transcript.strip()}
    except Exception as ex:
        dest.unlink(missing_ok=True)
        if isinstance(ex,HTTPException):raise
        log_error()
        err('Не удалось открыть файл. Попробуйте WAV или MP3.')
def running():
    try:
        with urllib.request.urlopen(URL+'/api/status',timeout=1) as stream:
            return json.load(stream).get('app')=='VoiceLab'
    except Exception:return False
def launch():
    for _ in range(60):
        if running():
            webbrowser.open(URL)
            return
        time.sleep(.25)
if __name__=='__main__':
    if running():
        if '--no-browser' not in sys.argv:webbrowser.open(URL)
    else:
        if '--no-browser' not in sys.argv:threading.Thread(target=launch,daemon=True).start()
        print('VoiceLab • '+URL+'   |   Ctrl+C — остановить сервер')
        uvicorn.run(app,host='127.0.0.1',port=PORT,access_log=False)
