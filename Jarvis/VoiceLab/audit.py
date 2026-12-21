from catalog import *
import re,sys,difflib,os
os.chdir(BASE)
from faster_whisper import WhisperModel
model=WhisperModel('models/asr',device='cpu',compute_type='int8',cpu_threads=5,local_files_only=True)
def transcribe(p):
    segments,_=model.transcribe(str(p),language='ru',beam_size=3,condition_on_previous_text=False)
    return ' '.join(s.text.strip() for s in segments).strip()
def norm(t):return re.sub('[^а-я]','',t.lower().replace('ё','е'))
if len(sys.argv)>1:
    print(transcribe(sys.argv[1]),flush=True)
else:
    for m in ['design','rus','f5','fish','chatter','qwen','xtts','silero']:
        for path in sorted(Path('clips').glob(m+'-*.wav')):
            if path.stem.count('.') or not path.with_suffix('.json').exists():continue
            log=Path('logs/audit',path.stem+'.json')
            log.parent.mkdir(exist_ok=True)
            stamp=path.stat().st_mtime_ns
            if (read(log) or {}).get('stamp')==stamp:continue
            txt=read(path.with_suffix('.json'))['text']
            hyp=transcribe(path)
            ratio=round(difflib.SequenceMatcher(None,norm(txt),norm(hyp)).ratio(),3)
            print(path.stem,ratio,hyp,flush=True)
            save(log,dict(stamp=stamp,transcript=hyp,ratio=ratio))
