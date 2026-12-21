"""Local speaker matching. Saves only embeddings protected by Windows DPAPI."""
import threading
import ctypes as c
import numpy as np
import soxr
import webrtcvad
from app.models import ROOT, RUN

FILE=RUN/'owner.dpapi'
RATE=16000


class Blob(c.Structure):
    _fields_=[('size',c.c_uint32),('data',c.c_void_p)]


def protected(data,encrypt=True):
    raw=c.create_string_buffer(data)
    src=Blob(len(data),c.cast(raw,c.c_void_p))
    out=Blob()
    crypt=c.WinDLL('crypt32',use_last_error=True)
    call=crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    if not call(c.byref(src),None,None,None,None,1,c.byref(out)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(out.data,out.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(out.data))


def unit(x):
    length=np.linalg.norm(x)
    if not np.isfinite(length) or length<1.e-7:
        raise ValueError('Не удалось выделить голос.')
    return x/length


def speech_only(audio,rate):
    if audio.ndim==2:
        audio=audio.mean(axis=1)
    x=soxr.resample(audio.astype(np.float32),rate,RATE) if rate!=RATE else audio.astype(np.float32)
    if x.size<4000 or not np.isfinite(x).all():
        raise ValueError('Слишком короткая запись.')
    x-=x.mean()
    peak=np.max(np.abs(x))
    if peak<.003:
        raise ValueError('Слишком тихо. Проверь микрофон.')
    x*=min(16.,.85/peak)
    n=len(x)//480
    frames=x[:n*480].reshape(n,480)
    raw=(frames*32767).astype('<i2')
    vad=webrtcvad.Vad(2)
    mask=np.array([vad.is_speech(b.tobytes(),RATE) for b in raw])
    power=np.mean(frames**2,axis=1)
    mask &= power>max(1e-6,np.percentile(power,95)*.003)
    seconds=float(mask.sum()*.03)
    if seconds<.24:
        raise ValueError('Речи почти не слышно.')
    keep=np.convolve(mask.astype(int),[1,1,1,1,1],mode='same')>0
    return frames[keep].flatten(), seconds


class Speaker:
    def __init__(self):
        self.lock=threading.RLock()
        self.session=None
        self.vectors=None
        self.invalid=False
        if FILE.exists():
            try:
                data=protected(FILE.read_bytes(),False)
                vec=np.frombuffer(data,dtype='<f4').reshape(3,256)
                if not np.all(np.isfinite(vec)):
                    raise ValueError
                self.vectors=vec
            except Exception:
                self.invalid=True

    @property
    def ready(self):
        return self.vectors is not None

    def vector(self,audio,rate,min_seconds=.24):
        import kaldi_native_fbank as knf
        import onnxruntime as rt
        signal,seconds=speech_only(audio,rate)
        if seconds<min_seconds:
            raise ValueError('Прочитай всю фразу чуть медленнее.')
        opts=knf.FbankOptions()
        opts.frame_opts.dither=0.
        opts.frame_opts.window_type='hamming'
        opts.mel_opts.num_bins=80
        fb=knf.OnlineFbank(opts)
        fb.accept_waveform(RATE,(signal*32768).tolist())
        fb.input_finished()
        feat=np.array([fb.get_frame(i) for i in range(fb.num_frames_ready)],dtype=np.float32)
        feat-=feat.mean(axis=0)
        with self.lock:
            if self.session is None:
                opt=rt.SessionOptions()
                opt.intra_op_num_threads=3
                opt.inter_op_num_threads=1
                opt.add_session_config_entry('session.intra_op.allow_spinning','0')
                self.session=rt.InferenceSession(str(ROOT/'models/speaker/voxceleb_resnet34.onnx'),
                                                sess_options=opt,providers=['CPUExecutionProvider'])
            result=self.session.run(['embs'],{'feats':feat[None]})[0][0]
        return unit(result),seconds

    def save(self,vectors):
        data=np.asarray(vectors,dtype='<f4').reshape(3,256)
        encrypted=protected(data.tobytes())
        tmp=FILE.with_suffix('.tmp')
        tmp.write_bytes(encrypted)
        tmp.replace(FILE)
        self.vectors=data
        self.invalid=False

    def forget(self):
        FILE.unlink(missing_ok=True)
        self.vectors=None
        self.invalid=False

    def score(self,vec):
        ref=self.vectors
        if ref is None:
            return -1.
        return float(np.dot(unit(ref.mean(axis=0)),vec))

    def accepts(self,audio,rate):
        if not self.ready:
            return False
        try:
            vec,seconds=self.vector(audio,rate)
        except ValueError:
            return False
        consistency=float(np.mean((self.vectors@self.vectors.T)[np.triu_indices(3,1)]))
        threshold=max(.43,min(.56,consistency*.71))
        return self.score(vec)>=threshold-(.055 if seconds<1.1 else 0.)
