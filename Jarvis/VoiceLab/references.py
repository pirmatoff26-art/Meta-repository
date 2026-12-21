from studio import *
from pathlib import Path
import numpy as np,soundfile as sf
def cut(x,sr,t,margin):
    n=round(sr*.02)
    energy=(np.mean(np.abs(x[:len(x)//n*n].reshape(-1,n)),axis=1))
    time=np.arange(len(energy))*n/sr
    score=np.convolve(energy,np.ones(6)/6,'same')+abs(time-t)*.002
    score[abs(time-t)>margin]=100
    return n*int(np.argmin(score))
tiny=[dict(id='vera',name='Вера',sex='f',tags=['дикторский','мягкий','радио']),dict(id='anton',name='Антон',sex='m',tags=['дикторский','нейтральный','радио'])]
def reference_text(v):
    if v['id']=='vera':return 'Здравствуйте! Сегодня я расскажу, как начинается обычное утро в нашем городе.'
    if v['id']=='anton':return 'Здравствуйте. Сегодня я расскажу вам о том, как начинается обычное утро в нашем городе.'
    if v['id'] in [s['id'] for s in studio]:return demo(v['sex']).split('? ',1)[1]
    return v.get('reftext',REF)
shared=sorted(studio,key=lambda v:v['id']!='elena')+tiny
if __name__=='__main__':
    for v in studio:
        k=v['id']
        x,sr=sf.read(f'clips/design-{k}.wav')
        pos=cut(x,sr,len(x)/sr*.29,.72)
        sf.write(f'voices/{k}.wav',x[pos:],sr)
        print(k,pos/sr)
    for k,path,tt in [('vera','F3_s0',5.9),('anton','MS1',5.1)]:
        x,sr=sf.read(f'sources/tiny-{path}.wav')
        pos=cut(x,sr,tt,.85)
        sf.write(f'voices/{k}.wav',x[:pos],sr)
        print(k,pos/sr)
