"""Voice setup. No speech recordings leave memory."""
import json
from PySide6.QtCore import QTimer,Signal,Qt
from PySide6.QtWidgets import QApplication,QDialog,QVBoxLayout,QHBoxLayout,QProgressBar
from app.ui import label,button,STYLE,icon
from app.capture import Capture,microphones
from app.speaker import Speaker,unit,np,RUN

LINES=[
    'Сейчас я настраиваю своего помощника. Хочу поговорить с ним о нашей игре.',
    'Как прошёл твой день? У меня появилось несколько идей для следующего уровня.',
    'Давай обсудим всё по порядку, а потом выберем самый интересный вариант.'
]


class Enrollment(QDialog):
    sample=Signal(object,int)
    failed=Signal(str)
    def __init__(self,owner,device,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Jarvis  ·  Мой голос')
        self.setObjectName('panel')
        self.setMinimumWidth(505)
        self.setMaximumWidth(540)
        self.setStyleSheet('QDialog#panel {background:#12161e}')
        self.setWindowModality(Qt.ApplicationModal)
        self.owner,self.device=owner,device
        self.vectors=[]
        self.cap=None
        self.done_ok=False
        box=QVBoxLayout(self)
        box.setContentsMargins(26,24,26,24)
        box.setSpacing(16)
        box.addWidget(label('JARVIS    /    МОЙ ГОЛОС','brand'))
        self.step=label('','head')
        box.addWidget(self.step)
        box.addWidget(label('Зажми зелёную кнопку, прочитай фразу своим обычным голосом и отпусти. Повтори для трёх фраз в тихой комнате.'))
        self.phrase=label('','speech')
        self.phrase.setMinimumHeight(78)
        box.addWidget(self.phrase)
        self.info=label()
        box.addWidget(self.info)
        self.meter=QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(7)
        box.addWidget(self.meter)
        self.record=button('Удерживать и читать','primary')
        self.record.setAutoDefault(False)
        box.addWidget(self.record)
        box.addWidget(label('Сохраняется только числовой профиль в этой учётной записи Windows. Записи не сохраняются. Профиль можно заменить или удалить в Jarvis.'))
        self.cancel=button('Отмена')
        self.cancel.setAutoDefault(False)
        box.addWidget(self.cancel)
        self.cancel.clicked.connect(self.reject)
        self.record.pressed.connect(self.start)
        self.record.released.connect(self.stop)
        self.sample.connect(self.accept_sample)
        self.failed.connect(self.failure)
        self.tick=QTimer(self)
        self.tick.timeout.connect(self.update_level)
        self.tick.start(45)
        self.advance()

    def advance(self):
        self.step.setText(f'Фраза {len(self.vectors)+1} из 3')
        self.phrase.setText(LINES[len(self.vectors)])
        self.info.setText(self.device[0] if self.device else 'Микрофон недоступен')
        self.record.setText('Удерживать и читать')
        self.record.setEnabled(bool(self.device))

    def start(self):
        if self.cap or self.done_ok:
            return
        self.info.setText('Говори, затем отпусти кнопку')
        self.record.setText('Слушаю…')
        self.cap=Capture(self.device,lambda:None,self.sample.emit,self.failed.emit)

    def update_level(self):
        self.meter.setValue(int(self.cap.level**.5*100) if self.cap else 0)

    def stop(self):
        if self.cap:
            self.cap.stop()
            self.record.setEnabled(False)
            self.record.setText('Проверяю…')

    def failure(self,msg):
        self.cap=None
        self.advance()
        self.info.setText(msg)

    def accept_sample(self,x,sr):
        if not self.isVisible() or self.done_ok:
            return
        self.cap=None
        try:
            v,seconds=self.owner.vector(x,sr,min_seconds=1.6)
            if self.vectors and float(unit(np.mean(self.vectors,axis=0))@v)<.44:
                self.failure('Голоса отличаются. Повтори эту фразу без посторонних звуков.')
                return
            if len(self.vectors)==2:
                self.owner.save(self.vectors+[v])
                self.done_ok=True
                self.vectors.clear()
                self.step.setText('Голос настроен')
                self.phrase.setText('Профиль сохранён на этом компьютере.')
                self.info.setText('Готово')
                self.record.hide()
                self.meter.hide()
                self.cancel.setText('Закрыть')
                QTimer.singleShot(1300,self.accept)
                return
            self.vectors.append(v)
            self.advance()
        except ValueError as ex:
            self.failure(str(ex))
        except Exception as ex:
            self.failure('Не удалось создать профиль. '+type(ex).__name__)

    def reject(self):
        if self.cap:
            self.cap.stop()
        self.vectors.clear()
        if self.done_ok:
            self.accept()
        else:
            super().reject()


if __name__=='__main__':
    app=QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon())
    devices=microphones()
    config=json.loads((RUN/'settings.json').read_text('utf8'))
    device=next((x for x in devices if x[0]==config.get('mic')),None)
    window=Enrollment(Speaker(),device)
    window.exec()
