from unittest import TestCase
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory
import numpy as np
from pathlib import Path
from app.wake import mode_command,after_start,ConversationTurn
from app.codex import Chats,brief,ChatError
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

    def test_context_survives_change_of_window_and_voice(self):
        bot=Dialogue(Mock(),Mock(),'Вадим')
        bot.turn('Запомни, моего кота зовут Персик.',{'app':'Первое'},{},session=True)
        bot.voice='Елена'
        reply=bot.turn('Как зовут моего кота?',{'app':'Второе'},{},session=True)
        self.assertIn('Персик',reply.text)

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
