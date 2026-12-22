"""Local wake word. The rolling buffer and the utterance live only in RAM."""
import json
import queue
import re
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
import soxr
import webrtcvad
from app.models import ROOT,task

NAME = re.compile(r'^\W*(?:(?:эй|окей|привет|слушай|ну|так|а|да|hey)[\W_]+){0,2}(?:д?ж[аэео]р[\s-]*[вф][иеы][сз]с?|jarvis|джавис|джарвис)(?![а-яa-z])[\W_]*',re.I)


def split_name(text):
    match=NAME.match(text)
    if not match:
        return None
    tail=text[match.end():].strip()
    while (again:=NAME.match(tail)):
        tail=tail[again.end():].strip()
    return tail


def is_ping(text):
    words=' '.join(re.findall('[а-яa-z]+',text.lower().replace('ё','е')))
    return bool(re.fullmatch(r'(?:алло |ну |ты |меня |как )*(?:на связи|слышишь(?: меня)?|слышно(?: меня)?|здесь|тут|проверка связи)',words))


def quick_control(hint,session):
    """Use local acoustic recognition only for short controls, never for dictation."""
    tail=split_name(hint)
    if not hint or (tail is None and not session):
        return False
    command=tail if tail is not None else hint
    action=mode_command(hint)
    if action=='stop' or (action=='start' and not after_start(hint)):
        return True
    return is_ping(command) or (session and command=='')


LEAD=r'(?:(?:ну|а|да|давай|пожалуйста|теперь|ты|уже|ка|эй)[\W_]+){0,4}'
BEGIN=re.compile(r'^'+LEAD+r'(?:в[\s-]*ключай[\s-]*с[яь]|включись|включаемся|'
                 r'(?:включай|включи|начни|запусти)(?: режим)? (?:диалога?|разговора?)|'
                 r'давай поговорим|поговорим с тобой)\b(?:-ка\b)?[\W_]*',re.I)
SHORT=re.compile(r'^(?:(?:включи|включай|давай|только|режим)\W+)?кратк(?:ие|их)\s+свод(?:ки|ок)\b[\W_]*',re.I)
LINK=re.compile(r'^(?:(?:пожалуйста|и|уже|ка)\b[\W_]*){0,3}',re.I)


def _after_begin(tail):
    match=BEGIN.match(tail)
    if not match:
        return None
    rest=tail[match.end():]
    return LINK.sub('',rest)


def mode_command(text):
    tail=split_name(text)
    if tail is None:
        return ''
    words=' '.join(re.findall('[а-яa-z]+',tail.lower().replace('ё','е')))
    words=words.removeprefix('пожалуйста ').removesuffix(' пожалуйста')
    rest=_after_begin(tail)
    if rest is not None:
        return 'briefs' if SHORT.match(rest) else 'start'
    if SHORT.match(tail):
        return 'briefs'
    if words in ('верни диалог','обычный режим','обычный диалог','вернись к диалогу','выключи сводки','отключи сводки','без сводок'):
        return 'normal'
    if words in ('отключайся','выключайся','отключись','выключись','стоп','закончи диалог','stop','отключайся джарвис'):
        return 'stop'
    return ''


def after_start(text):
    tail=split_name(text) or ''
    rest=_after_begin(tail)
    return LINK.sub('',SHORT.sub('',tail if rest is None else rest)).strip()


def detect_control(text,hint='',session=False):
    """Whisper supplies the actual request. A second recognition can only recover controls."""
    action=mode_command(text)
    if action:
        return action,after_start(text) if action in ('start','briefs') else ''
    if session and split_name(text) is None and mode_command('Джарвис '+text)=='normal':
        return 'normal',''
    if not session and hint:
        # A pause can split the name from the rest of the same captured utterance.
        if split_name(text) is None and split_name(hint) is not None:
            recovered='Джарвис '+text
            action=mode_command(recovered)
            if action in ('start','briefs'):
                return action,after_start(recovered)
        if mode_command(hint)=='start' and not after_start(hint):
            tail=split_name(text)
            # Do not let a conflicting command, negation or question trigger the microphone.
            if not text or tail=='' or (tail is not None and
                    re.fullmatch(LEAD+r'(?:включа[йеию]\w*|включи|ключайся|включай ся)[\W_]*',tail,re.I)):
                return 'start',''
    return '',''


class SpeechGate:
    """Run the packaged Silero voice detector on consecutive 32 ms frames."""
    def __init__(self):
        from importlib.util import find_spec
        from pathlib import Path
        import onnxruntime as rt
        path=Path(find_spec('faster_whisper').origin).parent/'assets/silero_vad_v6.onnx'
        cfg=rt.SessionOptions()
        cfg.intra_op_num_threads=cfg.inter_op_num_threads=1
        cfg.add_session_config_entry('session.intra_op.allow_spinning','0')
        self.net=rt.InferenceSession(str(path),sess_options=cfg,providers=['CPUExecutionProvider'])
        self.clear()

    def clear(self):
        self.h=np.zeros((1,1,128),'float32')
        self.c=np.zeros_like(self.h)
        self.buf=bytes(128)
        self.score=0.

    def speech(self,pcm):
        self.buf+=pcm
        if len(self.buf)>=1152:
            x=np.frombuffer(self.buf[:1152],'<i2').astype('float32')[None]/32768
            self.buf=self.buf[1024:]
            p,self.h,self.c=self.net.run(None,dict(input=x,h=self.h,c=self.c))
            self.score=float(p.flat[0])
        return self.score>.42


class ConversationTurn:
    """Split continuous conversation at pauses. Never run dialogue on unverified turns."""
    def __init__(self,acoustic=None):
        self.vad=SpeechGate()
        self.rec=None
        self.last_hint=''
        if acoustic is not None:
            import vosk
            self.rec=vosk.KaldiRecognizer(acoustic,16000)
        self.clear()

    def clear(self):
        self.vad.clear()
        if self.rec:
            self.rec.Reset()
        self.parts=[]
        self.pre=deque(maxlen=13)
        self.votes=deque(maxlen=7)
        self.blocks=None
        self.quiet=0

    def feed(self,pcm):
        voice=self.vad.speech(pcm)
        if self.blocks is None:
            self.pre.append(pcm)
            self.votes.append(voice)
            if sum(self.votes)>=5:
                self.blocks=list(self.pre)
                if self.rec:
                    self.rec.AcceptWaveform(b''.join(self.blocks))
            return None
        self.blocks.append(pcm)
        if self.rec and self.rec.AcceptWaveform(pcm):
            self.parts.append(json.loads(self.rec.Result()).get('text',''))
        self.quiet=0 if voice else self.quiet+1
        if self.rec and self.quiet==27:
            partial=json.loads(self.rec.PartialResult()).get('partial','')
            if quick_control(' '.join(self.parts+[partial]).strip(),True):
                self.quiet=49
        if self.quiet>=49 or len(self.blocks)>=1600:
            if self.rec:
                self.parts.append(json.loads(self.rec.FinalResult()).get('text',''))
                self.last_hint=' '.join(s for s in self.parts if s).strip()
            raw=b''.join(self.blocks)
            self.clear()
            return np.frombuffer(raw,'<i2').astype('float32')/32768
        return None


class Interrupt:
    """While the assistant speaks, only listen for an explicit named stop."""
    def __init__(self,acoustic):
        import vosk
        self.rec=vosk.KaldiRecognizer(acoustic,16000)
        self.clear()

    def clear(self):
        self.rec.Reset()
        self.pre=deque(maxlen=108)
        self.n=0

    def feed(self,pcm):
        self.pre.append(pcm)
        self.n+=1
        final=self.rec.AcceptWaveform(pcm)
        if not final and self.n%4:
            return
        text=json.loads(self.rec.Result())['text'] if final else json.loads(self.rec.PartialResult())['partial']
        if mode_command(text)=='stop':
            result=np.frombuffer(b''.join(self.pre),'<i2').astype('float32')/32768
            self.clear()
            return result


def model():
    import vosk
    vosk.SetLogLevel(-1)
    return vosk.Model(str(ROOT/'models/vosk-model-small-ru-0.22'))


class Detector:
    def __init__(self, acoustic):
        import vosk
        self.vad=SpeechGate()
        self.rec=vosk.KaldiRecognizer(acoustic,16000)
        self.pre=deque(maxlen=65)
        self.last_hint=''
        self.clear()

    def clear(self):
        self.rec.Reset()
        self.vad.clear()
        self.pre.clear()
        self.active=None
        self.parts=[]
        self.hits=self.ticks=self.silence=self.elapsed=self.voiced=0

    def feed(self, pcm):
        # One block = 30 ms, mono signed 16-bit, 16 kHz.
        if self.active is None:
            self.pre.append(pcm)
            self.ticks+=1
            final=self.rec.AcceptWaveform(pcm)
            if final:
                hyp=json.loads(self.rec.Result()).get('text','')
            elif self.ticks%3==0:
                hyp=json.loads(self.rec.PartialResult()).get('partial','')
            else:
                return None
            if split_name(hyp) is not None:
                self.hits+=1
                if self.hits>=2 or final:
                    if final:
                        self.parts.append(hyp)
                    self.active=list(self.pre)
                    for frame in self.active:
                        self.vad.speech(frame)
                    self.silence=self.elapsed=self.voiced=0
                    return 'start'
            else:
                self.hits=0
            return None
        self.active.append(pcm)
        if self.rec.AcceptWaveform(pcm):
            self.parts.append(json.loads(self.rec.Result()).get('text',''))
        self.elapsed+=1
        if self.vad.speech(pcm):
            self.silence=0
            self.voiced+=1
        else:
            self.silence+=1
        if self.elapsed>=1500 or self.silence>=(48 if self.voiced>=6 else 110):
            if self.elapsed<1500 and self.silence<150:
                partial=json.loads(self.rec.PartialResult()).get('partial','')
                if split_name(' '.join(self.parts+[partial]).strip())=='':
                    # A name alone gives the speaker 4.5 seconds to continue.
                    return None
            self.parts.append(json.loads(self.rec.FinalResult()).get('text',''))
            self.last_hint=' '.join(s for s in self.parts if s).strip()
            raw=b''.join(self.active)
            self.clear()
            return np.frombuffer(raw,'<i2').astype('float32')/32768
        return None


class WakeInput:
    def __init__(self,device,notify,owner=None):
        self.device=device
        self.notify=notify
        self.owner=owner
        self.continuing=False
        self.speaking=False
        self.exit=threading.Event()
        self.gate=threading.Lock()
        self.frames=queue.Queue(40)
        self.online=False
        self.manual=None
        self.level=0.
        self.last_signal=time.monotonic()
        self.blocked=False
        self.conversation=False
        self.generation=0
        self.worker=task(self.run)

    def prevent(self,on):
        if self.conversation and not on and self.manual is None and not self.speaking:
            self.blocked=False
            return
        self.blocked=on
        self.continuing=False
        self.generation+=1

    def converse(self,on):
        self.conversation=on
        self.continuing=False
        self.generation+=1

    def callback(self,x,count,ts,status):
        if self.exit.is_set():
            return
        peak=float(np.max(np.abs(x)))
        if peak>1e-6:
            self.last_signal=time.monotonic()
        self.level=min(1.,max(self.level*.8,peak*6))
        with self.gate:
            if self.manual is not None:
                self.manual.append(x.copy())
                return
        if not self.blocked or self.conversation:
            try:
                self.frames.put_nowait((self.generation,x.copy()))
            except queue.Full:
                pass

    def hold(self):
        with self.gate:
            if not self.online:
                return False
            self.prevent(True)
            self.manual=[]
            return True

    def silent(self):
        return self.online and time.monotonic()-self.last_signal>3

    def release(self):
        with self.gate:
            blocks,self.manual=self.manual,None
        return (np.concatenate(blocks) if blocks else np.zeros(0),self.device[2])

    def run(self):
        try:
            if not self.device:
                raise RuntimeError('No device')
            _,index,rate,channels=self.device
            acoustic=model()
            detector=Detector(acoustic)
            turn=ConversationTurn(acoustic)
            interrupt=Interrupt(acoustic)
            resampler=soxr.ResampleStream(rate,16000,1,dtype='float32')
            epoch=self.generation
            buf=b''
            with sd.InputStream(device=index,channels=channels,samplerate=rate,blocksize=round(rate*.03),
                                dtype='float32',latency='low',callback=self.callback) as stream:
                self.last_signal=time.monotonic()
                self.online=True
                self.notify(self,'ready',None)
                while not self.exit.is_set():
                    try:
                        tag,x=self.frames.get(timeout=.15)
                    except queue.Empty:
                        if not stream.active:
                            raise RuntimeError('Microphone disconnected')
                        if epoch!=self.generation:
                            detector.clear()
                            turn.clear()
                            interrupt.clear()
                            buf=b''
                            epoch=self.generation
                            resampler.clear()
                        continue
                    if tag!=self.generation or (self.blocked and not self.conversation):
                        continue
                    if tag!=epoch:
                        detector.clear()
                        turn.clear()
                        interrupt.clear()
                        buf=b''
                        epoch=tag
                        resampler.clear()
                    audio=resampler.resample_chunk(x.mean(axis=1))
                    buf+=np.clip(audio*32767,-32768,32767).astype('<i2').tobytes()
                    while len(buf)>=960:
                        talking=self.conversation
                        busy=self.blocked
                        active=interrupt if talking and self.speaking else turn if talking else detector
                        result=active.feed(buf[:960])
                        buf=buf[960:]
                        if active is turn and self.generation==tag:
                            self.continuing=turn.blocks is not None or result is not None
                        if result is None or self.generation!=tag:
                            continue
                        if active is interrupt:
                            self.notify(self,'interrupt',(tag,result))
                        elif talking:
                            if self.owner is None or not self.owner.accepts(result,16000):
                                self.continuing=False
                                self.notify(self,'unmatched',tag)
                                continue
                            self.blocked=True
                            self.continuing=False
                            self.notify(self,'turn',(tag,result,turn.last_hint))
                            break
                        elif isinstance(result,str):
                            self.notify(self,'heard',tag)
                        else:
                            self.blocked=True
                            self.notify(self,'end',(tag,result,detector.last_hint))
                            break
        except Exception as exc:
            self.online=False
            if not self.exit.is_set():
                self.notify(self,'failure',type(exc).__name__)
        finally:
            self.online=False

    def close(self):
        self.exit.set()
        self.prevent(True)
        self.worker.join(timeout=1)
