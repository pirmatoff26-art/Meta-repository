from app.wake import *
from app.models import RUN,Listener
import soundfile as sf
from app.windows import CtrlSpace
import unittest


def test_recordings():
    kw=model()
    asr=Listener()
    for path in sorted(RUN.glob('hot??.wav')):
        detector=Detector(kw)
        x,s=sf.read(path)
        audio=np.pad(soxr.resample(x,s,16000),(11200,78000))
        raw=(audio*32767).astype('<i2').tobytes()
        onset=None
        for i in range(0,len(raw)-959,960):
            item=detector.feed(raw[i:i+960])
            if isinstance(item,str):
                onset=round(i/32000-.7,2)
            elif item is not None:
                text=asr.decode(item,16000)
                print(path.stem,onset,round(i/32000-.7,2),text,split_name(text))
                break
        else:
            print(path.stem,'-')


class WakeTests(unittest.TestCase):
    def test_ctrl(self):
        clicks=[]
        ctrl=CtrlSpace(clicks.append,lambda status:None)
        for flag in (False,True,True,True,False,False):
            ctrl.transition(flag)
        self.assertEqual(clicks,[True,False])
    def test_name(self):
        self.assertEqual(split_name('Джарвис, ты на связи?'),'ты на связи?')
        self.assertEqual(split_name('Jarvis!'),'')
        self.assertIsNone(split_name('Мы обсуждали Джарвиса в фильме.'))


if __name__=='__main__':
    test_recordings()
