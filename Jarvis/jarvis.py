"""VoiceLab desktop companion for Windows. Start with Jarvis.bat."""
import os
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
import json
import threading
import winsound
from pathlib import Path
from contextlib import suppress,nullcontext

from PySide6.QtCore import Qt, QObject, Signal, QTimer, Slot
from PySide6.QtWidgets import QApplication,QSystemTrayIcon,QMenu,QMessageBox
from PySide6.QtNetwork import QLocalServer,QLocalSocket

from app.models import RUN, LAB, task, Listener, Speech, LocalChat
from app.bridge import Lab
from app.dialogue import Dialogue
from app.capture import Capture,microphones
from app.windows import Selector,MouseHook,CtrlSpace,context,u
from app.wake import WakeInput,split_name,detect_control,mode_command,quick_control,is_ping
from app.codex import Codex,Chats,ChatError,chat_request,explicit_message
from app.speaker import Speaker
from app.enroll import Enrollment
from app.ui import STYLE,Panel,Indicator,icon

CONF=RUN/'settings.json'
log=logging.getLogger('jarvis')
log.setLevel(logging.INFO)
log.addHandler(RotatingFileHandler(RUN/'events.log',maxBytes=200000,backupCount=1,encoding='utf8'))
def event(name):
    log.info('%s %s',time.strftime('%H:%M:%S'),name)


class Assistant(QObject):
    heard=Signal(int,str)
    session_change=Signal(int,str,str)
    destinations=Signal()
    summary=Signal(str,str,str)
    rejected=Signal(int)
    key=Signal(bool)
    chord=Signal(bool)
    keyboard=Signal(bool)
    wake_event=Signal(object,str,object)
    hooked=Signal(bool)
    display=Signal(int,str,str,str)
    play=Signal(int,str,str,str,float)
    release=Signal(int,object,int)
    ready=Signal(str)
    error=Signal(int,str)

    def __init__(self, app):
        super().__init__()
        self.app=app
        self.id=0
        self.active=False
        self.listening=None
        self.source=''
        self.wake=None
        self.wake_requested=False
        self.wake_turn=False
        self.conversation=False
        self.enrolling=False
        self.owner=Speaker()
        self.chats=Chats(Codex())
        self.summary_job=None
        self.last_query=''
        self.last_heard=''
        self.fragment=''
        self.input_silent=False
        self.last_text=''
        self.line=threading.Lock()
        self.closed=False
        self.file=None
        self.hook_ok=False
        self.tasks=[]
        self.engines_ready=False
        try:
            config=json.loads(CONF.read_text('utf8'))
        except (ValueError,OSError):
            config={}
        self.devices=microphones()
        self.panel=Panel(config,self.devices)
        self.hud=Indicator()
        self.hud.gear.clicked.connect(self.open)
        self.recognizer=Listener()
        self.speech=Speech()
        self.chat=LocalChat()
        self.lab=Lab()
        try:
            self.lab.start()
        except OSError:
            event('VoiceLab port busy')
        self.dialogue=Dialogue(self.chat,self.lab)
        self.tray=QSystemTrayIcon(app.windowIcon(),self)
        self.menu=QMenu()
        self.menu.addAction('Настройки Jarvis', self.open)
        self.wake_toggle=self.menu.addAction('Слушать «Джарвис»')
        self.wake_toggle.setCheckable(True)
        self.wake_toggle.triggered.connect(self.panel.wake.setChecked)
        self.end_action=self.menu.addAction('Завершить диалог',self.end_conversation)
        self.menu.addAction('Настроить мой голос',self.enroll)
        self.forget_action=self.menu.addAction('Удалить мой голосовой профиль',self.forget)
        self.panel.enroll.clicked.connect(self.enroll)
        self.panel.dest.currentIndexChanged.connect(self.choose_chat)
        self.panel.briefs.toggled.connect(self.toggle_briefs)
        self.destinations.connect(self.update_chats)
        self.summary.connect(self.say_summary)
        self.panel.end_session.clicked.connect(self.toggle_conversation)
        self.session_change.connect(self.mode_action)
        self.rejected.connect(self.ignore_turn)
        self.menu.addAction('Остановить ответ', self.cancel)
        self.menu.addSeparator()
        self.menu.addAction('Выйти из Jarvis', app.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_action)
        self.tray.show()
        self.selector=Selector(0,self.key.emit)
        self.hook=MouseHook(self.selector,self.hooked.emit)
        self.ctrl=CtrlSpace(self.chord.emit,self.keyboard.emit)
        self.chord.connect(self.hot_key,Qt.QueuedConnection)
        self.keyboard.connect(self.key_status,Qt.QueuedConnection)
        self.wake_event.connect(self.on_wake,Qt.QueuedConnection)
        self.key.connect(self.side,Qt.QueuedConnection)
        self.hooked.connect(self.hook_status,Qt.QueuedConnection)
        self.display.connect(self.show_state)
        self.heard.connect(self.show_heard)
        self.release.connect(self.captured)
        self.error.connect(self.fail)
        self.play.connect(self.output)
        self.ready.connect(self.models_ready)
        for ctrl in (self.panel.side,self.panel.mic,self.panel.voice,self.panel.mode):
            ctrl.currentIndexChanged.connect(self.configure)
        self.panel.use_window.toggled.connect(self.configure)
        self.panel.hotkey.toggled.connect(self.configure)
        self.panel.wake.toggled.connect(self.configure)
        self.panel.hold.pressed.connect(lambda:self.press('panel'))
        self.panel.hold.released.connect(lambda:self.up('panel'))
        self.panel.test.clicked.connect(self.preview)
        self.panel.line.returnPressed.connect(self.typed)
        self.hider=QTimer(self)
        self.hider.setSingleShot(True)
        self.hider.timeout.connect(self.hud.hide)
        self.tick=QTimer(self)
        self.tick.timeout.connect(self.monitor)
        self.tick.start(40)
        self.housekeeping=QTimer(self)
        self.housekeeping.timeout.connect(self.idle)
        self.housekeeping.start(5000)
        self.configure()
        self.hook.start()
        self.ctrl.start()
        self.app.aboutToQuit.connect(self.close)
        self.open()
        self.tasks.append(task(self.warm))
        self.tasks.append(task(self.load_chats))
        event('started')

    def load_chats(self):
        try:
            self.chats.refresh()
            event('Codex connected')
        except Exception as exc:
            event('Codex unavailable '+type(exc).__name__)
        self.destinations.emit()

    def update_chats(self):
        box=self.panel.dest
        box.blockSignals(True)
        box.clear()
        box.addItem('Локально   ·   без отправки в чат','')
        for item in self.chats.items:
            name=item['name']
            if item['id']==self.chats.home:
                name='Этот чат   ·   '+name
            box.addItem(name,item['id'])
        box.setCurrentIndex(max(0,box.findData(self.chats.current)))
        box.blockSignals(False)
        self.panel.briefs.blockSignals(True)
        self.panel.briefs.setChecked(self.chats.briefs)
        self.panel.briefs.blockSignals(False)
        self.panel.briefs.setEnabled(bool(self.chats.current or self.chats.home))
        if self.engines_ready:
            self.panel.ready.setText('●  Готов  ·  чат Codex' if self.chats.current else '●  Готов  ·  локально')

    def choose_chat(self):
        if self.active:
            self.cancel()
        self.chats.select(self.panel.dest.currentData() or '')
        self.update_chats()

    def toggle_briefs(self,enabled):
        if not enabled:
            self.chats.briefs=False
            self.update_chats()
            return
        self.panel.briefs.setEnabled(False)
        task(self.enable_briefs)

    def enable_briefs(self):
        try:
            self.chats.listen_summaries()
        except Exception:
            self.error.emit(self.id,'Не удалось включить сводки. Проверь чат Codex.')
        self.destinations.emit()

    def check_summary(self):
        try:
            result=self.chats.poll()
            if result and not self.closed:
                self.summary.emit(*result)
        except Exception as exc:
            event('summary check failed '+type(exc).__name__)

    def say_summary(self,target,stamp,text):
        if self.active or self.enrolling or not self.chats.briefs or self.chats.current!=target or self.lab.snapshot().get('playing'):
            return
        if self.wake and self.wake.continuing:
            return
        token=self.begin()
        self.chats.last_id=stamp
        self.t0=time.monotonic()
        if self.mode=='Тихо':
            self.output(token,'Краткая сводка',text,'',0.)
            return
        self.hud.display('Сводка',text)
        def render():
            path=RUN/f'answer-{os.getpid()}-{token}.wav'
            try:
                info=self.speech.render(text,path,self.voice)
                self.play.emit(token,'Краткая сводка',text,str(path),info['duration'])
            except Exception:
                self.error.emit(token,'Не удалось озвучить сводку.')
        task(render)

    def configure(self):
        p=self.panel
        button=(1,2,0)[p.side.currentIndex()]
        self.selector.button=button
        self.voice=p.voice.currentText()
        self.mode=p.mode.currentText()
        self.include_window=p.use_window.isChecked()
        self.mic=self.devices[p.mic.currentIndex()] if self.devices else None
        name=p.side.currentText().split()[0]
        self.ctrl.enabled=p.hotkey.isChecked()
        p.hint.setText((f'Зажми «{name}», скажи фразу и отпусти.' if button else 'Используй кнопку в этом окне.')+
                       ' Esc отменяет запись или ответ.')
        p.profile.setText('Скорость 1,2×   ·   Паузы 80%   ·   Тон −0,5' if self.voice=='Вадим'
                          else 'Скорость 1×   ·   Паузы 60%   ·   Тон 0')
        self.wake_requested=p.wake.isChecked()
        reset_audio=self.wake is not None and (not self.wake_requested or self.wake.device!=self.mic)
        if self.conversation and reset_audio:
            self.end_conversation()
        self.wake_toggle.setChecked(self.wake_requested)
        data=dict(button=button,mic=p.mic.currentText(),voice=self.voice,mode=self.mode,window=self.include_window,
                  hotkey=self.ctrl.enabled,wake=self.wake_requested)
        CONF.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
        if self.active and (reset_audio or self.source):
            self.cancel()
        if self.wake and (not self.wake_requested or self.wake.device!=self.mic):
            self.wake.close()
            self.wake=None
        if self.wake_requested and not self.wake:
            self.wake=WakeInput(self.mic,self.wake_event.emit,self.owner)
        self.indicate()

    def show_mode(self):
        on=self.conversation
        p=self.panel
        p.owner.setText('Только мой голос' if self.owner.ready else 'Настрой голос для диалога')
        p.enroll.setText('Обновить голос' if self.owner.ready else 'Настроить мой голос')
        self.forget_action.setEnabled(self.owner.ready or self.owner.invalid)
        p.end_session.setText('Стоп' if on else 'Включить диалог')
        p.end_session.setEnabled(on or bool(self.wake and self.wake.online and self.owner.ready))
        p.end_session.setToolTip('Говори без имени до команды «Джарвис, стоп»' if not on else 'Завершить разговор')
        self.end_action.setEnabled(on)
        p.heading.setText('Диалог включён' if on else 'Разовый режим' if self.wake_requested else 'Нажми и говори')
        if on:
            p.hint.setText('Говори без имени. Для выхода скажи «Джарвис, стоп» или «Джарвис, отключайся».')
        elif self.wake_requested:
            p.hint.setText('«Джарвис» и вопрос — один ответ. «Джарвис, включайся» — разговор без повторения имени.')
        if self.last_heard:
            p.hint.setText('Распознано  ·  '+self.last_heard[:93]+('…' if len(self.last_heard)>93 else ''))
            p.hint.setToolTip(self.last_heard)

    @Slot(int,str)
    def show_heard(self,token,text):
        if self.id==token and text:
            self.last_heard=text
            self.show_mode()

    def enroll(self):
        if self.enrolling:
            return
        self.enrolling=True
        self.end_conversation()
        if self.wake:
            self.wake.prevent(True)
        try:
            win=Enrollment(self.owner,self.mic,self.panel)
            win.exec()
        finally:
            self.enrolling=False
            if self.wake:
                self.wake.prevent(False)
            self.indicate()

    def forget(self):
        if QMessageBox.question(self.panel,'Удалить профиль?','Удалить локальный профиль? Для диалога придётся снова прочитать три фразы.')==QMessageBox.Yes:
            self.end_conversation()
            self.owner.forget()
            self.indicate()

    def set_conversation(self,on):
        self.conversation=on
        self.dialogue.windows.pop('conversation',None)
        self.dialogue.pending=None
        self.dialogue.pair=None
        if self.wake:
            self.wake.converse(on)
        self.indicate()
        event('conversation on' if on else 'conversation off')

    def end_conversation(self):
        self.reset()
        self.chats.briefs=False
        self.update_chats()
        if self.conversation:
            self.set_conversation(False)
            self.finish(self.id,'Диалог завершён. Жду «Джарвис».')

    def toggle_conversation(self):
        if self.conversation:
            self.end_conversation()
        elif not self.enrolling:
            token=self.begin()
            self.t0=time.monotonic()
            self.mode_action(token,'start','')

    @Slot(int,str,str)
    def mode_action(self,token,action,tail):
        if token!=self.id or self.closed:
            return
        if action=='stop':
            self.chats.briefs=False
            self.update_chats()
            if self.conversation:
                self.end_conversation()
            else:
                self.finish(token,'Разовый режим. Жду «Джарвис».')
            return
        if action=='normal':
            self.chats.briefs=False
            self.update_chats()
            self.finish(token,'Сводки выключены. '+('Диалог продолжается.' if self.conversation else 'Разовый режим.'))
            return
        if not self.owner.ready:
            self.finish(token,'Для диалога настрой свой голос в окне Jarvis.',6500)
            self.open()
            return
        if not self.wake or not self.wake.online:
            self.finish(token,'Включи «Слушать Джарвис в фоне» для голосового диалога.',6500)
            return
        if not self.conversation:
            self.set_conversation(True)
        if action=='briefs':
            self.toggle_briefs(True)
        if tail:
            self.display.emit(token,'Диалог включён','',tail)
            self.run(token,None,0,tail)
            return
        path=LAB/'selection'/('vadim-start.wav' if self.voice=='Вадим' else 'elena-start.wav')
        note='Диалог включён. Можешь говорить без имени.'
        if self.mode!='Тихо' and path.exists() and not self.lab.snapshot().get('playing'):
            self.output(token,'',note,str(path),1.08 if self.voice=='Вадим' else 1.18)
        else:
            self.finish(token,note,3200)

    @Slot(int)
    def ignore_turn(self,token):
        if self.id==token:
            event('voice profile mismatch')
            self.reset()
            if self.panel.isVisible():
                self.panel.light.setText('Голос не совпал с профилем. Скажи фразу ещё раз.')
                QTimer.singleShot(2300,self.indicate)

    def interrupt(self,token,x):
        if self.owner.accepts(x,16000):
            self.session_change.emit(token,'stop','')

    def indicate(self,error=False):
        self.show_mode()
        on=self.wake and self.wake.online
        self.input_silent=bool(on and self.wake.silent())
        note=('●  Микрофон включён  ·  Жду «Джарвис»' if on else 'Подключаю микрофон…' if self.wake_requested
              else 'Микрофон включается только при удержании')
        if on and self.conversation:
            note='●  Диалог  ·  Слушаю твой голос без обращения'
        if self.input_silent:
            note='Нет сигнала. Проверь микрофон и кнопку отключения звука.'
        if error:
            note='Нет доступа к микрофону. Проверь устройство.'
        self.panel.light.setText(note)
        self.panel.light.setStyleSheet('color:'+('#ffbaaa' if error or self.input_silent else '#b6edac' if on else '#acb6cb'))
        self.panel.level.setVisible(bool(on))
        self.tray.setToolTip(f'Jarvis  ·  {self.voice}  ·  {self.mode}\n{note}')

    @Slot(bool)
    def key_status(self,ok):
        event('Ctrl+Space '+('registered' if ok else 'poll' if self.ctrl.enabled else 'off'))
        self.panel.hotkey.setText('Удерживать Ctrl + Пробел для записи'+('  ·  общее' if not ok and self.ctrl.enabled else ''))

    @Slot(bool)
    def hot_key(self,down):
        if down and self.ctrl.enabled:
            self.press('keyboard')
        else:
            self.up('keyboard')

    @Slot(object,str,object)
    def on_wake(self,sender,stage,info):
        if sender is not self.wake or self.closed or self.enrolling:
            return
        if stage=='ready':
            event('wake detector ready')
            self.indicate()
        elif stage=='failure':
            event('wake detector failed '+info)
            if self.conversation:
                self.end_conversation()
            if self.source or self.wake_turn:
                self.cancel()
            self.indicate(error=True)
            self.hud.display('Микрофон недоступен','Проверь выбранный микрофон в Jarvis.')
            self.hider.start(6000)
        elif stage=='interrupt' and self.conversation and sender.generation==info[0]:
            task(self.interrupt,self.id,info[1])
        elif stage=='unmatched' and self.conversation and sender.generation==info and not self.active:
            event('dialogue voice profile mismatch')
            self.panel.light.setText('Диалог включён  ·  Голос не совпал с профилем')
            QTimer.singleShot(2300,self.indicate)
        elif stage=='turn' and self.conversation and sender.generation==info[0] and not self.file and not self.source:
            extra=self.last_query if self.active and not self.chats.current else ''
            self.begin(woken=True)
            self.fragment=extra
            self.t0=time.monotonic()
            self.hud.display('Диалог включён','Распознаю…')
            self.run(self.id,info[1],16000,'',True,info[2])
        elif stage=='heard' and info==sender.generation and not self.active:
            event('wake detected')
            self.begin(woken=True)
            self.wake_turn=True
            self.hud.display('Слушаю','Говори, я на связи',meter=True)
            task(self.preload_recognizer)
            task(self.preload_voice)
        elif stage=='end' and info[0]==sender.generation and self.wake_turn:
            self.wake_turn=False
            self.t0=time.monotonic()
            self.hud.display('Распознаю','Секунду…')
            self.run(self.id,info[1],16000,'',True,info[2])

    def open(self):
        self.panel.showNormal()
        self.panel.raise_()
        self.panel.activateWindow()

    def tray_action(self,reason):
        if reason in (QSystemTrayIcon.Trigger,QSystemTrayIcon.DoubleClick):
            self.open()

    def warm(self):
        errors=[]
        def one(engine, name):
            try:
                engine.warm()
                event(name+' ready')
            except Exception as exc:
                errors.append(name)
                event(name+' warm failed '+type(exc).__name__)
        threads=[task(one,e,n) for e,n in ((self.recognizer,'ASR'),(self.speech,'F5'),(self.chat,'Qwen'))]
        for th in threads:
            th.join()
        if not self.closed:
            self.ready.emit(', '.join(errors))

    def models_ready(self, errors):
        self.engines_ready=not errors and self.hook_ok and bool(self.lab.server)
        self.panel.ready.setText('Ошибка · '+errors if errors else '●  Готов  ·  чат Codex' if self.chats.current else '●  Готов  ·  локально')
        if not self.hook_ok:
            self.panel.ready.setText('Не подключена мышь')
        if not self.lab.server:
            self.panel.ready.setText('Без связи с VoiceLab')

    def hook_status(self,ok):
        self.hook_ok=ok
        event('mouse hook '+('ready' if ok else 'failed'))
        if not ok:
            self.panel.ready.setText('Не подключена мышь')

    @Slot(bool)
    def side(self,down):
        if down:
            self.press('mouse')
        else:
            self.up('mouse')

    def reset(self,woken=False):
        self.id+=1
        self.hider.stop()
        self.hud.hide()
        if self.listening:
            if self.listening is self.wake:
                self.wake.release()
            else:
                self.listening.stop()
            self.listening=None
        if self.wake and not woken:
            self.wake.prevent(False)
        self.wake_turn=False
        self.last_query=''
        self.fragment=''
        self.source=''
        self.active=False
        self.stop_output()
        return self.id

    def stop_output(self):
        if self.wake:
            self.wake.speaking=False
        if self.file:
            winsound.PlaySound(None,0)
            if self.file.parent==RUN:
                with suppress(OSError):
                    self.file.unlink(missing_ok=True)
            self.file=None

    def cancel(self):
        self.reset()
        event('cancelled')

    def begin(self,woken=False):
        token=self.reset(woken)
        if self.wake and not woken:
            self.wake.prevent(True)
        self.active=True
        self.ctx=context() if self.include_window else {'app':'Jarvis','title':''}
        self.snap=self.lab.snapshot() if self.include_window else {}
        return token

    def press(self,src):
        if self.closed or self.listening or self.enrolling:
            return
        token=self.begin()
        self.source=src
        event('down '+src)
        self.down_at=time.monotonic()
        if self.wake and self.wake.hold():
            self.listening=self.wake
            self.hud.display('Слушаю','Говори, затем отпусти кнопку',meter=True)
        else:
            self.listening=Capture(self.mic,
                lambda:self.display.emit(token,'Слушаю','Говори, затем отпусти кнопку',''),
                lambda x,sr:self.release.emit(token,x,sr),lambda t:self.error.emit(token,t))
            self.hud.display('Микрофон','Подключаю микрофон…')
        if self.voice and self.mode!='Тихо':
            task(self.preload_voice)

    def preload_voice(self):
        with suppress(Exception):
            self.speech.warm()

    def preload_recognizer(self):
        with suppress(Exception):
            self.recognizer.warm()

    def up(self,src):
        if self.source!=src or not self.listening:
            return
        self.source=''
        self.t0=time.monotonic()
        event('up '+src)
        self.hud.display('Распознаю','Секунду…')
        if self.listening is self.wake:
            self.captured(self.id,*self.wake.release())
        else:
            self.listening.stop()

    @Slot(int,object,int)
    def captured(self,token,x,rate):
        if token!=self.id:
            return
        self.listening=None
        if len(x)<.21*rate:
            self.finish(token,'Зажми кнопку чуть дольше')
            return
        self.run(token,x,rate,'')

    def typed(self):
        line=self.panel.line.text().strip()
        if line:
            self.panel.line.clear()
            token=self.begin()
            self.t0=time.monotonic()
            self.run(token,None,0,line)

    def run(self,token,x,rate,text,woken=False,hint=''):
        self.tasks=[th for th in self.tasks if th.is_alive()]
        self.tasks.append(task(self.process,token,x,rate,text,self.ctx,self.snap,self.voice,self.mode,self.t0,woken,self.conversation,hint))

    def process(self,token,x,rate,text,ctx,snap,voice,mode,t0,woken,session,hint=''):
        def valid():
            return not self.closed and token==self.id
        stage='Распознавание'
        reply=None
        fast=woken and x is not None and quick_control(hint,session)
        with nullcontext() if fast else self.line:
            if not valid():
                return
            try:
                if x is not None:
                    if (session or (woken and (self.owner.ready or self.owner.invalid))) and not self.owner.accepts(x,rate):
                        self.rejected.emit(token)
                        return
                    text=hint if fast else self.recognizer.decode(x,rate)
                    event(f'ASR {"command" if fast else "dictation"} {time.monotonic()-t0:.2f}s')
                    self.heard.emit(token,text)
                if not valid():
                    return
                action,tail=detect_control(text,hint,session)
                if action:
                    event('control '+action+(' recovered' if not mode_command(text) else '')+(' with request' if tail else ''))
                    if action in ('start','briefs') and x is None:
                        self.error.emit(token,'Для запуска диалога произнеси «Джарвис, включайся».')
                    elif action in ('start','briefs') and not woken and not session and self.owner.ready and not self.owner.accepts(x,rate):
                        self.rejected.emit(token)
                    else:
                        self.session_change.emit(token,action,tail)
                    return
                command=split_name(text)
                if woken and not session and command is None:
                    event('wake not confirmed')
                    self.error.emit(token,'Не разобрал обращение. Повтори «Джарвис» или зажми Ctrl + Пробел.')
                    return
                if command is not None:
                    text=command or 'Ты на связи?'
                if woken and not session:
                    event('wake phrase confirmed')
                elif session:
                    event('owner turn accepted')
                if not text:
                    self.error.emit(token,'Не расслышал. Проверь микрофон и повтори фразу.')
                    return
                if is_ping(text):
                    start=LAB/'selection'/('vadim-start.wav' if voice=='Вадим' else 'elena-start.wav')
                    audible=mode!='Тихо' and start.is_file() and not self.lab.snapshot().get('playing')
                    event(f'connection check {time.monotonic()-t0:.2f}s')
                    self.play.emit(token,text,'Да, я слушаю.',str(start) if audible else '',1.08 if voice=='Вадим' else 1.18)
                    return
                switching=chat_request(text) is not None
                direct=explicit_message(text) is not None
                if self.fragment and session and not switching and not direct and command is None:
                    history=self.dialogue.windows.get('conversation',([],0))[0]
                    if len(history)>=2 and history[-2]['content']==self.fragment:
                        del history[-2:]
                    text=self.fragment+' '+text
                    self.fragment=''
                self.last_query='' if switching or direct else text
                stage='Диалог'
                self.display.emit(token,'Думаю','',text)
                self.dialogue.voice=voice
                if woken and not self.owner.ready and (self.chats.current or direct):
                    raise ChatError('Для голосовой отправки в чат настрой свой голос.')
                while not switching and session and self.wake and self.wake.continuing and valid():
                    time.sleep(.04)
                if not valid():
                    return
                route_time=time.monotonic()
                previous=self.chats.current
                reply=self.chats.handle(text,valid)
                if switching:
                    event('chat selection '+('ok' if reply and reply.text.startswith('Выбран чат') else 'unresolved'))
                if previous!=self.chats.current or switching:
                    self.destinations.emit()
                if reply is None:
                    event('local dialogue')
                    reply=self.dialogue.turn(text,ctx,snap,mode,valid,session=session)
                else:
                    event('chat command'+(' delivered' if reply.text.startswith(('В очереди Codex','Передано в Codex')) else ''))
                    if mode=='Тихо':
                        reply.say=False
                if not valid():
                    return
                self.last_query=''
                event(f'text ready {time.monotonic()-route_time:.2f}s')
                if not reply.say:
                    self.play.emit(token,text,reply.text,'',0.)
                    event('text-only response')
                    return
                self.display.emit(token,voice+'  ·  Озвучиваю…',reply.text,text)
                self.tasks.append(task(self.render_answer,token,text,reply.text,voice,t0))
            except ChatError as exc:
                self.error.emit(token,str(exc))
            except Exception as exc:
                event(stage+' error '+type(exc).__name__)
                self.error.emit(token,'Диалог сейчас недоступен. Повтори попытку.' if stage=='Диалог' else 'Не удалось распознать речь.')

    def render_answer(self,token,query,answer,voice,t0):
        path=RUN/f'answer-{os.getpid()}-{token}.wav'
        started=time.monotonic()
        try:
            with self.speech.lock:
                if self.closed or token!=self.id:
                    return
                info=self.speech.render(answer,path,voice)
            event(f'TTS {voice} {time.monotonic()-started:.2f}s total {time.monotonic()-t0:.2f}s')
            if self.closed or token!=self.id or self.lab.snapshot().get('playing'):
                path.unlink(missing_ok=True)
                if not self.closed and token==self.id:
                    self.play.emit(token,query,answer,'',0.)
                return
            self.play.emit(token,query,answer,str(path),float(info['duration']))
        except Exception as exc:
            event('TTS error '+type(exc).__name__)
            self.error.emit(token,answer+'\nОзвучка сейчас недоступна.')

    @Slot(int,str,str,str)
    def show_state(self,token,stage,detail,query):
        if token==self.id and (stage!='Слушаю' or self.source):
            self.hud.display(stage,detail,query,stage=='Слушаю')

    def preview(self):
        token=self.reset()
        if self.wake:
            self.wake.prevent(True)
        self.active=True
        name='Vadim.wav' if self.voice=='Вадим' else 'Elena-60.wav'
        self.output(token,'',self.panel.profile.text(),str(LAB/'selection'/name),8.14 if self.voice=='Вадим' else 9.66)

    @Slot(int,str,str,str,float)
    def output(self,token,query,answer,path,duration):
        if token!=self.id:
            if path and Path(path).parent==RUN:
                Path(path).unlink(missing_ok=True)
            return
        if self.conversation and self.wake and self.wake.continuing and not self.chats.current:
            QTimer.singleShot(90,lambda:self.output(token,query,answer,path,duration))
            return
        self.hud.display(self.voice if path else 'Ответ',answer,query)
        if path:
            self.file=Path(path)
            if self.wake and self.conversation:
                self.wake.speaking=True
                self.wake.prevent(True)
            try:
                winsound.PlaySound(path,winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
                event('playback started')
            except RuntimeError:
                self.fail(token,answer+'\nНе удалось включить звук.')
                return
            QTimer.singleShot(int(duration*1000)+350,lambda:self.finish(token))
        else:
            self.finish(token,delay=min(14000,max(4000,len(answer)*80)))

    def finish(self,token,note=None,delay=2200):
        if token!=self.id:
            return
        self.stop_output()
        self.active=False
        if self.wake:
            self.wake.prevent(False)
        if note:
            self.hud.display('Jarvis',note)
        self.hider.start(delay)

    def fail(self,token,note):
        if token!=self.id:
            return
        self.reset()
        if note:
            self.finish(self.id,note,6800)
            event('turn failed')

    def monitor(self):
        if self.wake and self.wake.online:
            if self.wake.silent()!=self.input_silent:
                self.indicate()
                event('no microphone signal' if self.input_silent else 'microphone signal restored')
            if self.panel.isVisible():
                self.panel.level.setValue(int(100*self.wake.level**.5))
        if self.active and u.GetAsyncKeyState(0x1B)&0x8000:
            self.cancel()
        if self.listening and self.source:
            self.hud.meter.setValue(int(100*self.listening.level))
            if time.monotonic()-self.down_at>45:
                self.fail(self.id,'Лимит 45 секунд. Отпусти кнопку и начни заново.')
        elif self.wake_turn and self.wake:
            self.hud.meter.setValue(int(100*self.wake.level))

    def idle(self):
        if self.chats.briefs and not self.active and not (self.summary_job and self.summary_job.is_alive()):
            self.summary_job=task(self.check_summary)
        if not self.active:
            self.speech.idle()
            self.recognizer.idle()

    def close(self):
        self.closed=True
        self.reset()
        self.hook.shutdown()
        self.ctrl.shutdown()
        if self.wake:
            self.wake.close()
        self.tray.hide()
        self.chats.api.close()
        self.lab.close()
        self.chat.close()
        self.speech.close()
        for th in self.tasks:
            th.join(timeout=1)
        event('stopped')


def main():
    app=QApplication(sys.argv)
    app.setApplicationName('Jarvis')
    app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon())
    key='Jarvis-VoiceLab-v1'
    client=QLocalSocket()
    client.connectToServer(key)
    if client.waitForConnected(500):
        client.disconnectFromServer()
        return 0
    ipc=QLocalServer()
    ipc.setSocketOptions(QLocalServer.UserAccessOption)
    if not ipc.listen(key):
        return 1
    for wav in RUN.glob('answer-*.wav'):
        with suppress(OSError):
            wav.unlink()
    assistant=Assistant(app)
    def activate():
        connection=ipc.nextPendingConnection()
        if connection:
            connection.deleteLater()
        assistant.open()
    ipc.newConnection.connect(activate)
    return app.exec()

if __name__=='__main__':
    sys.exit(main())
