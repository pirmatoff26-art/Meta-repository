import json
import threading
import time
import unittest
from unittest.mock import patch, Mock
import numpy as np
from app.bridge import Lab
from app.dialogue import Dialogue
from app.windows import Selector
from app.capture import Capture
from app.models import Listener,LAB


class DummyLab:
    def __init__(self):
        self.log=[]
        self.elena={'key':'design-elena','name':'Елена','duration':11.2}
        self.short={'key':'elena-short','name':'Елена','duration':9.66}
        self.state=dict(tab='front',selected={'key':'u-vadim','name':'Вадим','duration':8.14},
            pins=[self.elena,self.short],favorites=[self.elena,self.short],pauses=.8,
            playing=False,recent=[self.elena,self.short])
    def command(self,snap,op,**kwargs):
        self.log.append((op,kwargs))
        return dict(note='Готово')
    def snapshot(self):
        return self.state


class JarvisTest(unittest.TestCase):
    def setUp(self):
        self.lab=DummyLab()
        self.model=Mock()
        self.model.chat.return_value='Короткий ответ.'
        self.bot=Dialogue(self.model,self.lab,'Вадим')

    def voice(self,text,mode='По делу'):
        return self.bot.turn(text,{},self.lab.state,mode)

    def test_mouse(self):
        sent=[]
        sel=Selector(1,sent.append)
        for msg in (0x20b,0x20c):
            self.assertFalse(sel.event(msg,2,0))
            self.assertFalse(sel.event(msg,1,1))
        self.assertTrue(sel.event(0x20b,1,0))
        self.assertTrue(sel.event(0x20b,1,0))
        sel.button=2
        self.assertTrue(sel.event(0x20c,1,0))
        self.assertEqual(sent,[True,False])
        sel.button=0
        self.assertFalse(sel.event(0x20b,1,0))

    def test_capture(self):
        with patch('app.capture.sd.InputStream') as stream:
            ready=threading.Event()
            output=[]
            self.assertFalse(stream.called)
            cap=Capture(('demo',1,48000,1),ready.set,lambda x,sr:output.append(x),self.fail)
            self.assertTrue(ready.wait(1))
            callback=stream.call_args.kwargs['callback']
            callback(np.ones((2000,1)),0,None,None)
            cap.stop()
            callback(np.ones((300,1)),0,None,None)
            cap.worker.join(1)
            self.assertEqual(len(output[0]),2000)
            stream.return_value.__exit__.assert_called_once()

    def test_silence(self):
        self.assertFalse(Listener().decode(np.zeros(16000),16000))

    def test_comparison(self):
        self.assertTrue(self.voice('Сравни этот голос с тем, который я лайкнул.').say)
        self.assertFalse(self.voice('С короткими.').say)
        self.assertEqual(self.lab.log,[('compare',{'first':'u-vadim','second':'elena-short'})])
        self.assertIn('паузы',self.voice('В чём разница?').text)
        self.voice('Сравни со второй')
        self.assertEqual(self.lab.log[-1][1]['second'],'elena-short')

    def test_pauses(self):
        self.assertFalse(self.voice('Сделай паузы чуть короче').say)
        self.assertEqual(self.lab.log[-1],('pauses',{'value':.7}))
        self.voice('Верни назад')
        self.assertEqual(self.lab.log[-1][0],'undo')

    def test_voice_commands(self):
        for phrase,cmd in [('Следующий голос','next'),('Предыдущий','prev'),('Включи эту запись','play'),
                           ('Добавь в избранное','favorite')]:
            self.voice(phrase)
            self.assertEqual(self.lab.log[-1][0],cmd)
        self.lab.state['playing']=True
        self.assertFalse(self.voice('Остановись').say)
        self.assertEqual(self.lab.log[-1][0],'pause')

    def test_modes(self):
        self.assertFalse(self.voice('Привет','Тихо').say)
        self.assertFalse(self.voice('Спасибо').say)
        self.assertTrue(self.voice('Спасибо','Всегда').say)
        self.assertFalse(self.voice('Включи голос','Всегда').say)
        self.assertFalse(self.voice('Только текстом подскажи идею').say)

    def test_memory(self):
        self.bot.turn('У меня есть кот. Его зовут Персик.',{'app':'A'},{})
        self.assertIn('Персик',self.bot.turn('Как зовут моего кота?',{'app':'A'},{}).text)
        self.assertNotIn('Персик',self.bot.turn('Как зовут моего кота?',{'app':'B'},{}).text)
        self.bot.turn('Забудь всё',{'app':'A'},{})
        self.assertFalse(self.bot.windows)

    def test_context(self):
        self.assertIn('VoiceLab',self.voice('Что у меня открыто?').text)
        self.voice('Запусти командную строку')
        self.assertFalse(self.model.chat.called)
        self.assertFalse(self.lab.log)
        self.voice('Я думаю над игрой')
        self.voice('А что добавить?')
        self.assertIn('Я думаю над игрой',[m['content'] for m in self.model.chat.call_args.args[0]])

    def test_bridge(self):
        lab=Lab()
        state={**self.lab.state,'focused':True}
        lab.poll(state)
        replies=[]
        t=threading.Thread(target=lambda:replies.append(lab.command(lab.snapshot(),'play')))
        t.start()
        for _ in range(50):
            cmd=lab.poll(state)
            if cmd:break
            time.sleep(.005)
        self.assertEqual(cmd['op'],'play')
        self.assertFalse(lab.poll(state))
        lab.poll(dict(state,ack=dict(id=cmd['id'],note='OK')))
        t.join(1)
        self.assertEqual(replies[0]['note'],'OK')
        lab.poll(dict(tab='front',focused=False))
        self.assertFalse(lab.snapshot())
        self.assertFalse(lab.command(state,'delete'))

    def test_vadim(self):
        profile=json.loads((LAB/'selection/Vadim.json').read_text('utf8'))
        self.assertEqual([profile[k] for k in ('speed','pauses','pitch')],[1.2,.8,-.5])
        self.assertEqual((LAB/'selection/Vadim.wav').read_bytes(),(LAB/'clips/u-vadim.wav').read_bytes())


if __name__=='__main__':
    unittest.main()
