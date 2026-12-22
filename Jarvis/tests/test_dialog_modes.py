from unittest import TestCase
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory
import numpy as np
from pathlib import Path
from app.wake import mode_command,after_start,ConversationTurn,detect_control,quick_control,split_name,is_ping
from app.codex import Chats,brief,ChatError,chat_request,explicit_message
from app.dialogue import Dialogue
from app.speaker import Speaker


class ModeTests(TestCase):
    def test_enter_with_question(self):
        for phrase in ['Джарвис, включайся!','Jarvis, включайся.','Джарвис включись']:
            self.assertEqual(mode_command(phrase),'start')
        phrase='Джарвис, включайся. Ты меня слышишь?'
        self.assertEqual(mode_command(phrase),'start')
        self.assertEqual(after_start(phrase),'Ты меня слышишь?')
        self.assertFalse(mode_command('Как включить диалог?'))

    def test_controls(self):
        for phrase in ['Джарвис, стоп!','Jarvis stop','Джарвис, отключайся']:
            self.assertEqual(mode_command(phrase),'stop')
        for phrase in ['Джарвис, включайся, краткие сводки','Джарвис, краткие сводки']:
            self.assertEqual(mode_command(phrase),'briefs')
            self.assertEqual(after_start(phrase),'')
        self.assertEqual(mode_command('Джарвис верни диалог'),'normal')
        self.assertFalse(mode_command('Джарвис, краткая сводка'))
        self.assertFalse(mode_command('А потом Джарвис, стоп'))

    def test_spoken_start_and_second_recognition(self):
        for phrase in ('Джервис, ну включайся.', 'Джарвис, давай включайся!',
                       'Джарвис, включайся, пожалуйста.', 'Jarvis, в ключайся',
                       'Джарвис, включайся-ка', 'Джарвис, включи режим диалога'):
            self.assertEqual(detect_control(phrase),('start',''),phrase)
        hint='джарвис включайся'
        self.assertEqual(detect_control('Джарвис',hint),('start',''))
        self.assertEqual(detect_control('Включайся!',hint),('start',''))
        self.assertEqual(detect_control('Включайся!'),('',''))
        self.assertEqual(detect_control('Джарвис, не включайся',hint),('',''))
        self.assertEqual(detect_control('Джарвис, отключайся',hint),('stop',''))
        self.assertEqual(detect_control('Джарвис, который час?',hint),('',''))
        self.assertEqual(detect_control('Джарвис, включи свет',hint),('',''))
        self.assertEqual(detect_control('Джарвис, включайся и краткие сводки'),('briefs',''))

    def test_context_survives_change_of_window_and_voice(self):
        bot=Dialogue(Mock(),Mock(),'Вадим')
        bot.turn('Запомни, моего кота зовут Персик.',{'app':'Первое'},{},session=True)
        bot.voice='Елена'
        reply=bot.turn('Как зовут моего кота?',{'app':'Второе'},{},session=True)
        self.assertIn('Персик',reply.text)

    def test_repeated_name_and_connection(self):
        phrase='Джарвис. Джарвис, Джарвис! Ты на связи?'
        self.assertEqual(split_name(phrase),'Ты на связи?')
        self.assertTrue(is_ping(split_name(phrase)))
        self.assertTrue(quick_control(phrase,True))
        self.assertTrue(quick_control('джарвис джарвис',True))
        self.assertTrue(quick_control('джарвис включайся',False))
        self.assertFalse(quick_control('Ты на связи?',False))
        self.assertFalse(quick_control('Джарвис, включайся и перейди в твой чат',False))
        self.assertFalse(quick_control('Джарвис, напиши в этот чат я на связи',True))
        self.assertFalse(quick_control('Джарвис, ты на связи с другом?',True))

    def test_phrase_boundary(self):
        turn=ConversationTurn()
        turn.vad=Mock()
        frame=bytes(960)
        for count,voice in [(15,True),(35,False),(15,True),(48,False)]:
            turn.vad.speech.return_value=voice
            for _ in range(count):
                self.assertIsNone(turn.feed(frame))
        self.assertIsNotNone(turn.feed(frame))

    def test_protected_profile(self):
        with TemporaryDirectory() as folder,patch('app.speaker.FILE',Path(folder)/'test.dpapi'):
            s=Speaker()
            self.assertFalse(s.ready)
            v=np.zeros((3,256),dtype='float32')
            v[:,0]=1
            s.save(v)
            copy=Speaker()
            self.assertTrue(copy.ready)
            np.testing.assert_array_equal(copy.vectors,v)
            with patch.object(copy,'vector',return_value=(v[0],2.)):
                self.assertTrue(copy.accepts(None,16000))
            with patch.object(copy,'vector',return_value=(-v[0],2.)):
                self.assertFalse(copy.accepts(None,16000))
            copy.forget()
            self.assertFalse(Speaker().ready)


class BridgeTests(TestCase):
    def setUp(self):
        self.api=Mock()
        self.api.threads.return_value=[{'name':'Работа — Анимации','id':'a','folder':'Art'},
                                        {'name':'Jarvis','id':'b','folder':'Jarvis'}]
        self.chats=Chats(self.api)
        self.chats.home='b'
        self.chats.refresh()
        self.api.deliver.return_value='В очереди Codex'

    def test_message(self):
        self.assertIsNone(self.chats.handle('Вопрос',lambda:True))
        self.chats.handle('Передай в этот чат проверка связи',lambda:True)
        self.api.deliver.assert_called_once_with('b','проверка связи')
        self.assertEqual(self.chats.current,'')
        self.chats.handle('Выбери чат Анимации',lambda:True)
        self.chats.handle('Как дела?',lambda:True)
        self.api.deliver.assert_called_with('a','Как дела?')
        self.chats.handle('Локальный режим',lambda:True)
        self.assertFalse(self.chats.current)

    def test_no_ambiguous_destination(self):
        self.chats.items.append(dict(id='c',name='Другие анимации',folder='D'))
        self.chats.handle('Выбери чат анимации',lambda:True)
        self.assertFalse(self.chats.current)
        self.api.deliver.assert_not_called()

    def test_home_aliases_and_explicit_message(self):
        for phrase in ('Перейти в твой чат', 'Перейди в свой чат.', 'Переключись на наш чат',
                       'Давай перейдём в этот чат', 'Перейди в текущий чат', 'Открой твой чат'):
            self.chats.select('a')
            self.chats.handle(phrase,lambda:True)
            self.assertEqual(self.chats.current,'b',phrase)
        self.api.deliver.assert_not_called()
        self.chats.select('')
        self.chats.handle('Напиши, что ты меня услышишь в этом чате.',lambda:True)
        self.api.deliver.assert_called_once_with('b','что ты меня услышишь')
        self.api.deliver.reset_mock()
        self.chats.handle('Напиши в твоём чате: проверка связи',lambda:True)
        self.api.deliver.assert_called_once_with('b','проверка связи')
        self.assertFalse(self.chats.current)
        self.assertIsNone(explicit_message('Я сказал напиши, что ты меня услышишь в этом чате'))
        self.assertIsNone(explicit_message('Что ты видишь в этом чате?'))
        self.assertIsNone(explicit_message('Не пиши ничего в этот чат'))
        self.chats.home=''
        self.chats.select('a')
        self.api.deliver.reset_mock()
        self.chats.handle('Отправь тест в этот чат',lambda:True)
        self.api.deliver.assert_not_called()

    def test_switch_by_spoken_title(self):
        self.chats.items.extend([dict(id='maps',name='Проект 3 — карты, баланс и тесты',folder='Game'),
                                 dict(id='energy',name='Энергия на карте',folder='Game')])
        for text in ('перейти в чат-карты баланс теста','перейди в чат Карты баланс тест',
                     'Перейти в счёт карты баланс теста.', 'Перейдёт в чат карты баланс и тесты',
                     'Переключись на чат карты, баланс и тесты', 'Давай перейдём в чат Карты баланс тест.',
                     'Переходи в чат «Карты, баланс-тест»'):
            self.chats.select('a')
            self.chats.handle(text,lambda:True)
            self.assertEqual(self.chats.current,'maps',text)
        action,tail=detect_control('Джервис, включайся и перейди в чат карта баланс-тест.')
        self.assertEqual(action,'start')
        self.chats.select('')
        self.chats.handle(tail,lambda:True)
        self.assertEqual(self.chats.current,'maps')
        self.api.deliver.assert_not_called()
        self.chats.handle('Какой последний результат?',lambda:True)
        self.api.deliver.assert_called_once_with('maps','Какой последний результат?')

    def test_never_forward_unresolved_selection(self):
        self.chats.items.extend([dict(id='x',name='Один — карты, баланс и тесты',folder='Game'),
                                 dict(id='y',name='Два — карты баланс тест',folder='Game')])
        self.chats.select('a')
        for text in ('перейти в чат карты баланс теста','перейди в чат', 'перейти в чат неизвестный',
                     'перейти в счет карты', 'перейти в чат карты баланс тесты'):
            self.assertIsNotNone(self.chats.handle(text,lambda:True))
            self.assertEqual(self.chats.current,'a')
        self.api.deliver.assert_not_called()
        for text in ('Как перейти в чат?', 'Покажи баланс карты','Какой чат выбран?','Как проверить счет карты?'):
            self.assertIsNone(chat_request(text))

    def test_summaries(self):
        self.api.latest.return_value=('1','Движение исправлено. Проверены кадры.')
        self.assertTrue(self.chats.handle('Краткая сводка',lambda:True).say)
        self.assertFalse(self.chats.briefs)
        self.chats.listen_summaries()
        self.assertIsNone(self.chats.poll())
        self.api.latest.return_value=('2','Обновил спрайт. Больше ничего. Не удалось собрать проект.')
        self.assertEqual(self.chats.poll(),('b','2','Обновил спрайт. Не удалось собрать проект.'))
        self.chats.last_id='2'
        self.assertIsNone(self.chats.poll())
        self.api.deliver.assert_not_called()
