from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QIcon, QPainter, QColor, QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QFrame,QVBoxLayout,QHBoxLayout,QComboBox,
                               QPushButton,QProgressBar,QLineEdit,QCheckBox,QSizePolicy)

STYLE = """
QWidget { color:#f0f3f5; font: 10.5pt "Segoe UI"; }
QWidget#panel {background:#12161e}
QFrame#guide {background:#1b222e;border:1px solid #303b4f;border-radius:14px;}
QLabel#command {color:#eef2fa;font:600 10.5pt "Segoe UI"}
QLabel#meaning {color:#aebbd0;font:9.5pt "Segoe UI"}
QLabel#guidehead {color:#b6edac;font:600 12pt "Segoe UI"}
QFrame#card {background:#171c26; border:1px solid #383f50; border-radius:17px}
QLabel#brand {color:#b6edac; font: 700 10pt "Segoe UI"; letter-spacing:2px}
QLabel#head {font:600 16pt "Segoe UI";color:white}
QLabel#label {color:#acb6cb; font:10pt "Segoe UI"}
QLabel#speech {font:600 12pt "Segoe UI"}
QComboBox, QLineEdit {background:#252c39; border:1px solid #394355; border-radius:7px; padding:7px 9px;min-height:21px}
QComboBox:focus,QLineEdit:focus {border:1px solid #aeb9fe}
QComboBox QAbstractItemView {background:#202734;color:white;selection-background-color:#444f6a}
QPushButton {background:#2b3548;color:#f0f3f5; border:none; border-radius:8px; padding:8px 13px;font-weight:600}
QPushButton:hover {background:#3a465e}
QPushButton#primary {background:#b6edac;color:#13251b;padding:12px}
QPushButton#primary:hover {background:#c9f9bf}
QPushButton#primary:pressed {background:#88c790}
QPushButton#quiet {background:transparent;color:#aab8cf;padding:6px}
QPushButton#quiet:hover {color:#fff;background:#2c3548}
QProgressBar {background:#343e51; border-radius:3px; border:none}
QProgressBar::chunk {background:#b6edac; border-radius:3px}
QCheckBox {spacing:8px}
QMenu {background:#202734;border:1px solid #48526a;padding:6px}
QMenu::item {padding:7px 18px}
QMenu::item:selected {background:#414b63}
QToolTip {color:white;background:#202734}
"""


def icon():
    pm = QPixmap(64,64)
    pm.fill(Qt.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#18202c'))
    p.drawRoundedRect(0,0,64,64,16,16)
    p.setBrush(QColor('#b6edac'))
    for i,h in enumerate([14,29,44,23,12]):
        p.drawRoundedRect(9+i*10,(64-h)//2,6,h,3,3)
    p.end()
    return QIcon(pm)


def label(text='',style='label'):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(style)
    item.setWordWrap(True)
    return item


def button(text,style='quiet'):
    b=QPushButton(text)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    return b


class Indicator(QWidget):
    def __init__(self):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(386)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        card=QFrame()
        card.setObjectName('card')
        outer.addWidget(card)
        v=QVBoxLayout(card)
        v.setContentsMargins(18,10,14,15)
        top=QHBoxLayout()
        top.addWidget(label('JARVIS','brand'))
        top.addStretch()
        self.status=label()
        top.addWidget(self.status)
        self.gear=button('•••')
        self.gear.setToolTip('Открыть настройки')
        top.addWidget(self.gear)
        v.addLayout(top)
        self.query=label()
        self.answer=label('','speech')
        v.addWidget(self.query)
        v.addWidget(self.answer)
        self.meter=QProgressBar()
        self.meter.setFixedHeight(6)
        self.meter.setTextVisible(False)
        v.addWidget(self.meter)

    def display(self,stage,detail,query='',meter=False):
        self.status.setText(stage)
        self.query.setVisible(bool(query))
        self.query.setText(query[:130]+('…' if len(query)>130 else ''))
        self.answer.setText(detail)
        self.answer.setVisible(bool(detail))
        self.meter.setVisible(meter)
        self.layout().activate()
        self.adjustSize()
        area=QApplication.primaryScreen().availableGeometry()
        self.move(area.right()-self.width()-24,area.bottom()-self.height()-20)
        self.show()


class Panel(QWidget):
    def __init__(self,config,devices):
        super().__init__()
        self.setWindowTitle('Jarvis  ·  Голосовой помощник')
        self.setObjectName('panel')
        self.setMinimumWidth(745)
        self.resize(811,750)
        outer=QHBoxLayout(self)
        outer.setContentsMargins(22,17,18,16)
        outer.setSpacing(21)
        box=QVBoxLayout()
        outer.addLayout(box,1)
        guide=QFrame()
        guide.setObjectName('guide')
        guide.setFixedWidth(288)
        outer.addWidget(guide)
        tips=QVBoxLayout(guide)
        tips.setContentsMargins(18,18,16,18)
        tips.setSpacing(4)
        tips.addWidget(label('Голосовые команды','guidehead'))
        for phrase,meaning in [
            ('«Джарвис» + вопрос','Один ответ. Для нового вопроса снова назови имя.'),
            ('«Джарвис, включайся»','Продолжай разговор без имени. Можно сразу задать первый вопрос.'),
            ('«Джарвис, выбери чат …»','Назови чат Codex. Чтобы вернуться к местной модели, скажи «Джарвис, локальный режим».'),
            ('«Джарвис, краткая сводка»','Один раз озвучить итог последнего готового ответа.'),
            ('«Джарвис, краткие сводки»','Включить диалог и озвучивать итоги новых ответов выбранного чата.'),
            ('«Джарвис, верни диалог»','Отключить автосводки. Разговор продолжится.'),
            ('«Джарвис, стоп»','Завершить диалог и автосводки. Также можно сказать «Джарвис, отключайся».')]:
            tips.addStretch()
            tips.addWidget(label(phrase,'command'))
            tips.addWidget(label(meaning,'meaning'))
        tips.addStretch()
        tips.addWidget(label('Esc  ·  Прервать ответ','brand'))
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(6)
        head=QHBoxLayout()
        head.addWidget(label('JARVIS','brand'))
        self.ready=label('Подготовка моделей')
        self.ready.setWordWrap(False)
        head.addStretch()
        head.addWidget(self.ready)
        box.addLayout(head)
        self.heading=label('Нажми и говори','head')
        box.addWidget(self.heading)
        self.hint=label()
        box.addWidget(self.hint)
        self.hotkey=QCheckBox('Удерживать Ctrl + Пробел для записи')
        self.hotkey.setChecked(config.get('hotkey',True))
        box.addWidget(self.hotkey)
        self.wake=QCheckBox('Слушать «Джарвис» в фоне')
        self.wake.setChecked(config.get('wake',True))
        box.addWidget(self.wake)
        self.light=label()
        box.addWidget(self.light)
        self.level=QProgressBar()
        self.level.setRange(0,100)
        self.level.setValue(0)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        self.level.setToolTip('Уровень звука с выбранного микрофона')
        box.addWidget(self.level)
        def combo(title,options,value):
            box.addWidget(label(title))
            c=QComboBox()
            c.setMinimumContentsLength(12)
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.addItems(options)
            c.setCurrentText(value)
            box.addWidget(c)
            return c
        self.side=combo('Боковая кнопка мыши',['Назад   ·   X1','Вперёд   ·   X2','Отключена'],'')
        self.side.setCurrentIndex({1:0,2:1,0:2}.get(config.get('button'),0))
        self.mic=combo('Микрофон',[d[0] for d in devices] or ['Нет устройств'],config.get('mic',''))
        profile_row=QHBoxLayout()
        self.owner=label('Профиль не настроен')
        self.enroll=button('Настроить мой голос','secondary')
        self.end_session=button('Стоп','secondary')
        self.end_session.hide()
        profile_row.addWidget(self.owner,1)
        profile_row.addWidget(self.end_session)
        profile_row.addWidget(self.enroll)
        box.addLayout(profile_row)
        self.dest=combo('Куда отправлять фразы',['Локально   ·   без отправки в чат'],'')
        self.dest.setToolTip('Выбери чат Codex, чтобы передавать туда распознанный текст')
        self.briefs=QCheckBox('Озвучивать краткие сводки новых ответов')
        box.addWidget(self.briefs)
        row=QHBoxLayout()
        self.voice=QComboBox()
        self.voice.addItems(['Вадим','Елена'])
        self.voice.setCurrentText(config.get('voice','Вадим'))
        self.mode=QComboBox()
        self.mode.addItems(['По делу','Тихо','Всегда'])
        self.mode.setCurrentText(config.get('mode','По делу'))
        for title,widget in [('Голос',self.voice),('Отвечать вслух',self.mode)]:
            col=QVBoxLayout()
            col.addWidget(label(title))
            col.addWidget(widget)
            row.addLayout(col,1)
        box.addLayout(row)
        self.profile=label()
        box.addWidget(self.profile)
        self.use_window=QCheckBox('Учитывать активное окно и выбор в VoiceLab')
        self.use_window.setChecked(config.get('window',True))
        box.addWidget(self.use_window)
        self.hold=button('Удерживать для разговора','primary')
        box.addWidget(self.hold)
        self.line=QLineEdit()
        self.line.setPlaceholderText('Можно ввести вопрос и нажать Enter')
        self.line.setMaxLength(800)
        box.addWidget(self.line)
        row=QHBoxLayout()
        self.test=button('Послушать голос')
        self.hide_button=button('Свернуть в трей','secondary')
        row.addWidget(self.test)
        row.addStretch()
        row.addWidget(self.hide_button)
        box.addLayout(row)
        self.hide_button.clicked.connect(self.hide)

    def closeEvent(self,e):
        self.hide()
        e.ignore()
