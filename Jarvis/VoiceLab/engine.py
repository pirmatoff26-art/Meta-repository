"""Model subprocess, JSON lines on stdin/stdout. Each process owns one model."""
import os,sys,traceback,re,subprocess,time,contextlib
from catalog import *
os.chdir(BASE)
os.environ.update(HF_HOME=str(BASE/'models/hf'),TORCH_HOME=str(BASE/'models/torch'),
    HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',TRANSFORMERS_OFFLINE='1',
    WANDB_MODE='disabled',GRADIO_ANALYTICS_ENABLED='False',TOKENIZERS_PARALLELISM='false',
    NUMBA_CACHE_DIR=str(BASE/'.cache/numba'),MPLCONFIGDIR=str(BASE/'.cache/mpl'),
    TTS_HOME=str(BASE/'models/xtts'),TEMP=str(BASE/'tmp'),TMP=str(BASE/'tmp'))
import torch,numpy as np,soundfile as sf
from pathlib import Path
torch.set_num_threads(4)
kind=sys.argv[1]
device='cpu' if kind=='silero' else 'cuda'
root=Path('models',kind)
def split(text,limit):
    parts=[]
    while len(text)>limit:
        pos=max([p.end() for p in re.finditer(r'[.!?…]\s+',text[:limit])] or [text.rfind(' ',0,limit)])
        if pos<limit//4:pos=limit
        parts.append(text[:pos].strip())
        text=text[pos:].strip()
    if text:parts.append(text)
    return parts

def load():
    global model,vocoder,decode,generate,rate,ref_engine
    if kind=='silero':
        model=torch.package.PackageImporter(str(root/'v5_cis_base_nostress.pt')).load_pickle('tts_models','model')
        rate=48000
    elif kind=='chatter':
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        from chatterbox.models.tokenizers import tokenizer
        # The Chinese segmenter otherwise downloads data on every cold start. This app only accepts Russian.
        tokenizer.ChineseCangjieConverter=lambda *args:None
        model=ChatterboxMultilingualTTS.from_local(root,device=device)
        rate=model.sr
    elif kind=='f5':
        sys.path.insert(0,str(BASE/'sources/f5/src'))
        from f5_tts.infer.utils_infer import load_model,load_vocoder,infer_batch_process
        from f5_tts.model import DiT
        import yaml
        arch=yaml.safe_load(Path('sources/f5/src/f5_tts/configs/F5TTS_v1_Base.yaml').read_text('utf8'))['model']['arch']
        model=load_model(DiT,arch,str(root/'F5TTS_v1_Base_v2/model_last_inference.safetensors'),vocab_file=str(root/'F5TTS_v1_Base/vocab.txt'),device=device).eval()
        vocoder=load_vocoder(is_local=True,local_path='models/vocos',device=device)
        generate=infer_batch_process
        rate=24000
    elif kind=='fish':
        sys.path.insert(0,str(BASE/'sources/fish'))
        from fish_speech.models.text2semantic.inference import load_model,generate_long
        from fish_speech.models.vqgan.inference import load_model as codec
        model,decode=load_model(root,device,torch.bfloat16)
        with torch.device(device):
            model.setup_caches(max_batch_size=1,max_seq_len=2048,dtype=torch.bfloat16)
        vocoder=codec('firefly_gan_vq',next(root.glob('firefly*.pth')),device=device)
        rate=vocoder.spec_transform.sample_rate
        generate=generate_long
    elif kind in ('qwen','design','rus'):
        from qwen_tts import Qwen3TTSModel
        model=Qwen3TTSModel.from_pretrained(str(root.resolve()),device_map='cuda:0',dtype=torch.bfloat16,attn_implementation='sdpa')
        rate=24000
    elif kind=='xtts':
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts
        cfg=XttsConfig()
        cfg.load_json(str(root/'config.json'))
        model=Xtts.init_from_config(cfg)
        model.load_checkpoint(cfg,checkpoint_dir=str(root),eval=True)
        model.cuda()
        rate=24000
    else:raise ValueError(kind)

def f5accent(text):
    return text.replace('Шухрат','Шухр+ат').replace('подумал','под+умал').replace('появилась','появ+илась').replace('интересная','интер+есная').replace('расскажу','расскаж+у').replace('игрой','игр+ой')
@torch.inference_mode()
def synth(job):
    t0=time.perf_counter()
    if device=='cuda':torch.cuda.reset_peak_memory_stats()
    speed=job.get('speed',1.)
    pitch=job.get('pitch',0)
    emotion=job.get('emotion',.5)
    seed=job.get('seed',84)
    torch.manual_seed(seed)
    np.random.seed(seed)
    speaker=job['id']
    ref=job.get('reference','voices/'+speaker+'.wav')
    reftext=job.get('reftext',REF)
    text=job['text'].strip()
    parts=split(text,{'chatter':160,'f5':145,'fish':155,'silero':410,'xtts':165}.get(kind,240))
    if kind in ('f5','fish'):
        import torchaudio
        audio,sr=sf.read(ref,dtype='float32')
        audio=torch.from_numpy(audio.copy()).reshape(1,-1)
        if kind=='fish':
            wav=torchaudio.functional.resample(audio,sr,rate)[None].to(device)
            indices=vocoder.encode(wav,torch.tensor([wav.shape[-1]],device=device))[0][0]
    waves=[]
    for part in parts:
        if kind=='silero':
            x=model.apply_tts(text=part.replace('Шухрат','Шухр+ат'),speaker='ru_'+speaker,sample_rate=rate).numpy()
        elif kind=='f5':
            t=f5accent(part)
            # Guard very slow and very fast references against duration drift.
            seconds=audio.shape[-1]/sr
            chars_per_sec=len(reftext)/seconds
            duration=max(.85,len(part)/min(15.6,max(11.4,chars_per_sec))/speed)+job.get('end_margin',0.)
            steps=job.get('nfe_step',32)
            if steps not in (16,24,32):
                raise ValueError('Недопустимое число шагов синтеза')
            x=next(generate((audio,sr),reftext,[t],model,vocoder,progress=None,fix_duration=seconds+duration,nfe_step=steps,device=device))[0]
        elif kind=='chatter':
            x=model.generate(part,language_id='ru',audio_prompt_path=ref,exaggeration=emotion,cfg_weight=.38,temperature=.72).squeeze().cpu().numpy()
        elif kind=='fish':
            pieces=[]
            for item in generate(model=model,device=device,decode_one_token=decode,text=part,prompt_text=reftext,prompt_tokens=indices,
                    max_new_tokens=min(610,85+len(part)*3),temperature=.72,top_p=.78,repetition_penalty=1.2,iterative_prompt=False):
                if item.action=='sample':
                    codes=item.codes
                    y,_=vocoder.decode(indices=codes[None],feature_lengths=torch.tensor([codes.shape[1]],device=device))
                    pieces.append(y[0,0].float().cpu().numpy())
            x=np.concatenate(pieces)
        elif kind=='rus':
            txt=part.replace('Шухрат','Шухра́т')
            y,sr=model.generate_voice_clone(text=txt,language='Russian',ref_audio=ref,ref_text=reftext,
                temperature=.78,max_new_tokens=min(740,100+len(txt)*2))
            assert sr==rate
            x=y[0]
        elif kind in ('qwen','design'):
            style=job.get('style') or ('Speak softly and calmly, with a warm, intimate delivery.' if emotion<.34 else
                'Speak with happy excitement, lively and playful, varying your intonation.' if emotion>.66 else
                'Speak natural conversational Russian to a close friend, warm and curious, with short pauses.')
            if kind=='design' and emotion!=.5:
                style+=' Speak with expressive excitement and varied intonation.' if emotion>.5 else ' Use calm, gentle, even intonation.'
            args=dict(text=part,language='Russian',instruct=style,max_new_tokens=min(720,100+len(part)*2),temperature=.79)
            if kind=='qwen':y,sample_rate=model.generate_custom_voice(speaker=speaker,**args)
            else:y,sample_rate=model.generate_voice_design(**args)
            assert sample_rate==rate
            x=y[0]
        elif kind=='xtts':
            x=model.synthesize(part,model.config,speaker_wav=ref,language='ru',speed=speed,temperature=.68)['wav']
        if waves:waves.append(np.zeros(int(rate*.17),dtype='float32'))
        waves.append(np.asarray(x,dtype='float32').flatten())
    x=np.concatenate(waves)
    if len(x)<.18*rate or not np.isfinite(x).all() or x.std()<.0003:raise ValueError('Пустой звуковой сигнал')
    nz=np.flatnonzero(abs(x)>max(.001,abs(x).max()*.008))
    x=x[max(0,nz[0]-int(.09*rate)):nz[-1]+int(.20*rate)]
    x*=min(.94/np.max(np.abs(x)),.105/x.std())
    from timing import pauses
    x=pauses(x,rate,job.get('pauses',1.))
    out=Path(job['path'])
    tmp=out.with_suffix('.writing.wav')
    sf.write(tmp,x,rate,subtype='PCM_16')
    tempo=1 if kind in ('f5','xtts') else speed
    if pitch or tempo!=1:
        factor=2**(pitch/12)
        cooked=out.with_suffix('.filtered.wav')
        subprocess.run(['ffmpeg','-loglevel','error','-y','-i',str(tmp),'-af',f'asetrate={rate*factor:.2f},aresample={rate},atempo={tempo/factor:.5f}',str(cooked)],check=True)
        tmp.unlink()
        tmp=cooked
    duration=round(sf.info(tmp).duration,2)
    if job.get('preview') and not 5.3<=duration<=21:
        tmp.unlink()
        raise ValueError(f'Некорректная длительность {duration}')
    tmp.replace(out)
    peak=round(torch.cuda.max_memory_allocated()/2**20) if device=='cuda' else 0
    return dict(duration=duration,seconds=round(time.perf_counter()-t0,2),vram=peak,seed=seed,rate=rate)

def run(job):
    result=synth(job)
    if job.get('preview'):
        path=Path(job['path'])
        info={**job['voice'],**result,'key':path.stem,'model':kind,'text':job['text']}
        save(path.with_suffix('.json'),info)
    return result
if __name__=='__main__':
    out=sys.stdout
    sys.stdout=sys.stderr
    load()
    print('@ready',file=out,flush=True)
    for line in sys.stdin:
        try:res=run(json.loads(line))
        except Exception as e:
            traceback.print_exc()
            res={'error':str(e)[:320]}
        print('@'+json.dumps(res,ensure_ascii=False),file=out,flush=True)
