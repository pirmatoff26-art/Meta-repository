from pathlib import Path
import json
import os
import queue
import re
import shutil
import socket
import subprocess as sp
import threading
import time
from http.client import HTTPConnection

import numpy as np
import soxr
from num2words import num2words

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / 'VoiceLab'
RUN = ROOT / 'run'
RUN.mkdir(exist_ok=True)
MODEL = 'qwen3:4b-instruct-2507-q4_K_M'
HOST = '127.0.0.1'


def task(fn, *args):
    th = threading.Thread(target=fn, args=args, daemon=True)
    th.start()
    return th


def terminate(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(2)
        except sp.TimeoutExpired:
            proc.kill()


class Listener:
    def __init__(self):
        self.lock = threading.RLock()
        self.model = None
        self.used = 0
        self.gpu = (ROOT/'models/asr-turbo/model.bin').is_file()
        libs = LAB/'envs/f5/Lib/site-packages/torch/lib'
        if libs.exists():
            self.dll = os.add_dll_directory(str(libs))
            os.environ['PATH'] = str(libs)+os.pathsep+os.environ['PATH']

    def warm(self):
        with self.lock:
            self.used = time.monotonic()
            if self.model is None:
                from faster_whisper import WhisperModel
                if self.gpu:
                    try:
                        self.model = WhisperModel(str(ROOT/'models/asr-turbo'),device='cuda',
                                                  compute_type='int8_float16',local_files_only=True)
                        return
                    except (RuntimeError, ValueError):
                        self.gpu = False
                self.model = WhisperModel(str(LAB/'models/asr'), device='cpu', compute_type='int8',
                                          cpu_threads=6, local_files_only=True)

    def idle(self,seconds=110):
        if self.lock.acquire(False):
            try:
                if self.gpu and self.model is not None and time.monotonic()-self.used>seconds:
                    self.model = None
            finally:
                self.lock.release()

    def decode(self, audio, rate):
        with self.lock:
            try:
                return self.transcribe(audio,rate)
            except RuntimeError:
                if not self.gpu:
                    raise
                self.model = None
                self.gpu = False
                return self.transcribe(audio,rate)

    def transcribe(self,audio,rate):
        if len(audio) < rate * .21:
            return ''
        if audio.ndim == 2:
            audio = audio.mean(axis=1)
        audio = soxr.resample(audio.astype(np.float32), rate, 16000)
        audio -= audio.mean()
        peak = np.max(np.abs(audio))
        if not np.isfinite(peak) or peak < .002 or np.std(audio) < .00025:
            return ''
        audio *= min(24, .87 / peak)
        self.warm()
        segments, _ = self.model.transcribe(
            np.pad(audio, (2000, 4000)), language='ru', beam_size=5 if self.gpu else 3,
            condition_on_previous_text=False, vad_filter=True,
            vad_parameters={'threshold': .36, 'min_speech_duration_ms': 100, 'speech_pad_ms': 240})
        return ' '.join(s.text.strip() for s in segments
                        if s.avg_logprob > -1.12 and s.no_speech_prob < .85).strip()


class LocalChat:
    """A private Ollama server with project-only weights. No default service fallback."""
    def __init__(self):
        self.lock = threading.RLock()
        self.proc = None
        self.closed = False

    def post(self, url, data, timeout=45):
        if not self.proc or self.proc.poll() is not None:
            raise ConnectionError
        conn = HTTPConnection(HOST, self.port, timeout=timeout)
        try:
            conn.request('POST', '/api/'+url, json.dumps(data).encode(), {'Content-Type':'application/json'})
            response = conn.getresponse()
            result = json.loads(response.read())
            if response.status != 200:
                raise RuntimeError(result.get('error', str(response.status)))
            return result
        finally:
            conn.close()

    def ensure(self):
        if self.closed:
            raise RuntimeError('closed')
        if self.proc and self.proc.poll() is None:
            return
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            self.port = sock.getsockname()[1]
        env = dict(os.environ, OLLAMA_HOST=f'{HOST}:{self.port}', OLLAMA_MODELS=str(ROOT/'models'),
                   OLLAMA_NO_CLOUD='1', OLLAMA_NUM_PARALLEL='1', OLLAMA_CONTEXT_LENGTH='4096',
                   OLLAMA_DEBUG='0', OLLAMA_KEEP_ALIVE='2m', OLLAMA_MAX_LOADED_MODELS='1')
        binary = shutil.which('ollama') or str(Path(os.environ['LOCALAPPDATA'])/'Programs/Ollama/ollama.exe')
        self.proc = sp.Popen([binary, 'serve'], stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                             env=env, creationflags=sp.CREATE_NO_WINDOW)
        for _ in range(120):
            if self.proc.poll() is not None:
                raise RuntimeError('Ollama closed')
            try:
                with socket.create_connection((HOST, self.port), timeout=.15):
                    return
            except OSError:
                time.sleep(.1)
        terminate(self.proc)
        raise TimeoutError

    def warm(self):
        with self.lock:
            self.ensure()
            self.post('generate', {'model':MODEL,'stream':False,'keep_alive':'2m'})

    def chat(self, messages):
        with self.lock:
            self.ensure()
            out = self.post('chat', {'model': MODEL, 'messages':messages, 'stream':False,
                'keep_alive':'2m', 'options':{'num_ctx':4096, 'temperature':.38, 'num_predict':128}})
            return out['message']['content'].strip()

    def close(self):
        self.closed = True
        if self.proc and self.proc.poll() is None:
            try:
                self.post('generate', {'model':MODEL,'stream':False,'keep_alive':0}, 2)
            except Exception:
                pass
            terminate(self.proc)


def spoken(text):
    for old, new in [('VoiceLab','Войслаб'),('Jarvis','Джарвис'),('Codex','Кодекс'),
                     ('Windows','Виндоус'),('ChatGPT','Чат Джи Пи Ти'),('F5','Эф пять'),
                     ('Qwen','Квен'),('RTX','Эр тэ икс'),('VRAM','видеопамять')]:
        text = re.sub(r'\b'+old+r'\b',new,text,flags=re.I)
    text = re.sub(r'https?://\S+', 'ссылка на экране', text)
    text = re.sub(r'\b(\d+)%', r'\1 процентов', text)
    text = re.sub(r'\d{1,12}', lambda m:num2words(int(m[0]), lang='ru'), text)
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s,.!?ёЁ…–—\-:]', '', text)).strip()


class Speech:
    def __init__(self):
        self.lock = threading.RLock()
        self.proc = None
        self.used = 0
        self.closed = False

    @staticmethod
    def read_worker(proc, out):
        try:
            for line in proc.stdout:
                if line.startswith('@'):
                    out.put(line[1:].strip())
        finally:
            out.put('')

    def receive(self):
        try:
            line = self.out.get(timeout=70)
        except queue.Empty:
            self.stop()
            raise TimeoutError
        if not line:
            self.stop()
            raise RuntimeError('Voice worker stopped')
        return line

    def warm(self):
        with self.lock:
            if self.closed:
                raise RuntimeError('closed')
            self.used = time.monotonic()
            if self.proc and self.proc.poll() is None:
                return
            env = dict(os.environ, PYTHONPATH='', PYTHONUTF8='1', PYTHONNOUSERSITE='1',
                       PATH=str(LAB/'tools')+os.pathsep+os.environ['PATH'])
            self.proc = sp.Popen([str(LAB/'envs/f5/Scripts/python.exe'),'-X','utf8','-u','engine.py','f5'],
                 cwd=LAB, env=env, creationflags=sp.CREATE_NO_WINDOW, stdin=sp.PIPE, stdout=sp.PIPE,
                 stderr=sp.DEVNULL, text=True, encoding='utf8')
            self.out = queue.Queue()
            task(self.read_worker, self.proc, self.out)
            if self.receive() != 'ready':
                self.stop()
                raise RuntimeError('No voice worker')

    def render(self, text, file, voice='Елена'):
        with self.lock:
            self.warm()
            msg = dict(id='elena', text=spoken(text), path=str(file), speed=1., pitch=0, seed=84, pauses=.60, end_margin=.46, nfe_step=16,
                       reftext='Я тут немного подумала над нашей игрой. Кажется, у меня появилась интересная идея. Хочешь, расскажу?')
            if voice == 'Вадим':
                profile = json.loads((LAB/'selection/Vadim.json').read_text('utf8'))
                msg.update({k:profile[k] for k in ('id','speed','pitch','pauses','reftext','seed','emotion')})
                msg['end_margin'] = .32 if len(text)<65 else .16
            self.proc.stdin.write(json.dumps(msg)+'\n')
            self.proc.stdin.flush()
            result = json.loads(self.receive())
            self.used = time.monotonic()
            if 'error' in result:
                self.stop()
                raise RuntimeError(result['error'])
            return result

    def idle(self, seconds=100):
        if self.lock.acquire(False):
            try:
                if self.proc and time.monotonic() - self.used > seconds:
                    self.stop()
            finally:
                self.lock.release()

    def stop(self):
        proc, self.proc = self.proc, None
        terminate(proc)
        if proc:
            proc.stdin.close()
            proc.stdout.close()

    def close(self):
        self.closed = True
        self.stop()
