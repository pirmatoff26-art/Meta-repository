"""Repeatable local installer for Windows x64. No account or license prompts accepted."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
LAB=ROOT/'VoiceLab'
UV=LAB/'tools/uv.exe'
WORK=ROOT/'run/restore'
MODELS=ROOT/'models'
LOCK=json.loads(Path('models.lock.json').read_text('utf8'))
VERIFY='--verify' in sys.argv
STUDIO='--studio' in sys.argv
CUDA='https://download.pytorch.org/whl/cu124'
SOURCES={
'f5':('mikhail2013ru/F5-TTS-RUS','252139e0f1b6a04a262fe63c185c87c8e6a79b65','e35cac57ad3abdc4f6c9aea9f573da9823128a71272d91195b085bb8ce230fdd'),
'fish':('fishaudio/fish-speech','58046eaa1a4cefb0c8cc3a3a667b34186ea02dde','8f4f71c95e7f7738119eb9ad42d9137536bdf7c28accbd86123c179db92f28cf')}


def require(ok,info):
    if not ok:
        raise RuntimeError(str(info))


def digest(path):
    with open(path,'rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()


def fetch(url,file,h):
    if file.is_file() and digest(file)==h:
        return
    require(not VERIFY,'Missing or different file: '+str(file))
    print('Download',file.name,flush=True)
    file.parent.mkdir(exist_ok=True,parents=True)
    temp=file.with_name(file.name+'.partial')
    subprocess.run(['curl.exe','-fSL','--retry','4','--connect-timeout','20','--speed-time','100','--speed-limit','1000',url,'-o',temp],check=True)
    require(digest(temp)==h,'SHA-256 mismatch '+file.name)
    temp.replace(file)


def env(key):
    venv=ROOT/'.venv' if key=='main' else LAB/'envs'/key
    exe=venv/'Scripts/python.exe'
    req=ROOT/'requirements.txt' if key=='main' else LAB/'lock'/f'{key}.txt'
    if not exe.exists():
        require(not VERIFY,exe)
        subprocess.run([UV,'venv','--managed-python','--python','3.11',venv],check=True)
    if not VERIFY:
        cmd=[UV,'pip','install','--python',exe,'--no-deps','-r',req]
        if '+cu124' in req.read_text('utf8'):
            cmd+=['--index',CUDA,'--index-strategy','unsafe-best-match']
        subprocess.run(cmd,check=True)
    return exe


def hf(key):
    m=LOCK[key]
    base=MODELS if key in ['speaker','asr-turbo'] else LAB/'models'
    for name,h in m['files'].items():
        url='https://huggingface.co/'+m['repo']+'/resolve/'+m['rev']+'/'+name+'?download=true'
        fetch(url,base/key/name,h)
    print('Verified',key,flush=True)


def extract(file,dest):
    with zipfile.ZipFile(file) as z:
        for name in z.namelist():
            require((dest/name).resolve().is_relative_to(dest.resolve()),name)
        z.extractall(dest)


def source(key):
    dest=LAB/'sources'/key
    if not dest.exists():
        require(not VERIFY,dest)
        repo,rev,h=SOURCES[key]
        zipfile_path=WORK/(key+'.zip')
        fetch('https://codeload.github.com/'+repo+'/zip/'+rev,zipfile_path,h)
        extract(zipfile_path,WORK)
        src=WORK/(repo.split('/')[-1]+'-'+rev)
        require(src.is_dir(),src)
        dest.parent.mkdir(parents=True,exist_ok=True)
        src.rename(dest)
    require((dest/('src/f5_tts' if key=='f5' else 'fish_speech')).is_dir(),dest)


def local_chat():
    target=LAB/'tools/ollama'
    if not (shutil.which('ollama') or (target/'ollama.exe').exists() or
            (Path(os.environ['LOCALAPPDATA'])/'Programs/Ollama/ollama.exe').is_file()):
        path=WORK/'ollama.zip'
        fetch('https://github.com/ollama/ollama/releases/download/v0.40.16/ollama-windows-amd64.zip',
              path,'50fcf5ad54277f2fa5d173ebfc93bcb017adbc0c9ef2314daabc96ca9e6aa64e')
        extract(path,target)
    src=ROOT/'qwen.manifest.json'
    m=json.loads(src.read_text('utf8'))
    for entry in [m['config'],*m['layers']]:
        d=entry['digest']
        fetch('https://registry.ollama.ai/v2/library/qwen3/blobs/'+d,MODELS/'blobs'/d.replace(':','-'),d.split(':')[1])
    target=MODELS/'manifests/registry.ollama.ai/library/qwen3/4b-instruct-2507-q4_K_M'
    if not VERIFY:
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target)
    require(json.loads(target.read_text('utf8'))==m,target)


def setup():
    if not VERIFY:
        for d in [WORK,MODELS,*[LAB/sub for sub in ('tmp','logs','recordings','voices','models','sources','clips','selection')]]:
            d.mkdir(exist_ok=True,parents=True)
        for preset,out in [('settings.default.json','run/settings.json'),('favorites.default.json','VoiceLab/favorites.json')]:
            if not Path(out).exists():
                shutil.copyfile(preset,out)
    if not (LAB/'tools/ffmpeg.exe').exists() and not shutil.which('ffmpeg'):
        path=WORK/'ffmpeg.zip'
        fetch('https://files.pythonhosted.org/packages/2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl',
              path,'02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a')
        with zipfile.ZipFile(path) as z:
            name=next(s for s in z.namelist() if s.endswith('.exe') and 'ffmpeg' in s)
            (LAB/'tools/ffmpeg.exe').write_bytes(z.read(name))
    for key in ['main','f5','asr','server']:
        env(key)
    for key in ['asr-turbo','speaker','asr','vocos','f5']:
        hf(key)
    source('f5')
    vosk=MODELS/'vosk-model-small-ru-0.22'
    if not (vosk/'am/final.mdl').is_file():
        path=WORK/'vosk.zip'
        fetch('https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip',
              path,'961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4')
        extract(path,MODELS)
    local_chat()
    if STUDIO:
        source('fish')
        for key in ['qwen','rus','silero','chatter','design','fish']:
            env(key)
            hf(key)
    subprocess.run([sys.executable,'-m','unittest','discover','-s','tests'],check=True)
    print('Jarvis ready.')


if __name__=='__main__':
    setup()
