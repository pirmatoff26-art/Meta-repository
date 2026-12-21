from catalog import *
from references import reference_text
import subprocess,sys,os,time
os.chdir(BASE)
def start(k):
    return subprocess.Popen([str(BASE/'envs'/k/'Scripts/python.exe'),'-X','utf8','-u','engine.py',k],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=open('logs/'+k+'.log','a',encoding='utf8'),encoding='utf8',creationflags=subprocess.CREATE_NO_WINDOW)
def exchange(p,data=None):
    if data:
        p.stdin.write(json.dumps(data,ensure_ascii=False)+'\n')
        p.stdin.flush()
    while True:
        reply=p.stdout.readline()
        if not reply:raise RuntimeError('Процесс модели остановлен. Проверьте журнал.')
        if reply.startswith('@'):return json.loads(reply[1:]) if data else reply.strip()
def request(k,v,seed=84):
    return dict(id=v['id'],path=f"clips/{k}-{v['id']}.wav",text=demo(v['sex']),voice=v,preview=True,seed=seed,reftext=reference_text(v),**({'style':v['style']} if 'style' in v else {}))
def run(k,voices):
    p=start(k)
    try:
        assert exchange(p)=='@ready'
        for v in voices:
            job=request(k,v)
            if Path(job['path']).with_suffix('.json').exists():continue
            for seed in [84,151]:
                job['seed']=seed
                r=exchange(p,job)
                print(k,v['name'],r,flush=True)
                if not r.get('error'):break
            if 'error' in r and 'длительность' not in r['error']:break
    finally:
        p.stdin.close()
        try:p.wait(15)
        except subprocess.TimeoutExpired:p.kill()
if __name__=='__main__':
    for k in sys.argv[1:]:
        try:
            print('Starting',k,flush=True)
            run(k,qw if k=='qwen' else sil[:8])
        except Exception as e:print(k,e,flush=True)
