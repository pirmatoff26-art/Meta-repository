"""Local Codex App Server protocol. No API keys, clipboard use or writes to app databases."""
import json
import queue
import re
import shutil
import subprocess as sp
import threading
import time
import uuid
from pathlib import Path
from app.models import ROOT,RUN,task
from app.dialogue import Reply,tidy


class ChatError(Exception):
    pass


class Codex:
    def __init__(self):
        self.lock=threading.RLock()
        self.process=None
        self.serial=0
        self.closed=False

    @staticmethod
    def read(proc,results):
        try:
            for line in proc.stdout:
                try:
                    msg=json.loads(line)
                except ValueError:
                    continue
                if 'id' in msg and 'method' not in msg:
                    results.put(msg)
                elif 'id' in msg and 'method' in msg:
                    # No approvals, sign-in or tool requests are answered by this client.
                    proc.stdin.write(json.dumps({'id':msg['id'],'error':{'code':-32601,'message':'Open Codex to approve'}})+'\n')
                    proc.stdin.flush()
        finally:
            results.put(None)

    def start(self):
        if self.closed:
            raise ChatError('Подключение к Codex закрыто.')
        if self.process and self.process.poll() is None:
            return
        binary=shutil.which('codex.exe')
        if not binary:
            paths=sorted((Path.home()/'AppData/Local/OpenAI/Codex/bin').glob('*/codex.exe'),
                         key=lambda p:p.stat().st_mtime,reverse=True)
            if not paths:
                raise ChatError('Не найден Codex для Windows.')
            binary=str(paths[0])
        self.process=sp.Popen([binary,'app-server','--stdio'],cwd=ROOT,stdin=sp.PIPE,stdout=sp.PIPE,
            stderr=sp.DEVNULL,text=True,encoding='utf8',creationflags=sp.CREATE_NO_WINDOW)
        self.results=queue.Queue()
        task(self.read,self.process,self.results)
        self.rpc('initialize',clientInfo=dict(name='jarvis_voice',version='0.1.0'),capabilities=dict(experimentalApi=True))
        self.process.stdin.write('{"method":"initialized","params":{}}\n')
        self.process.stdin.flush()
        account=self.rpc('account/read',refreshToken=False).get('account') or {}
        if account.get('type')!='chatgpt':
            self.close()
            raise ChatError('Войди в Codex через ChatGPT. API-ключи не используются.')

    def rpc(self,method,**params):
        with self.lock:
            self.start()
            self.serial+=1
            self.process.stdin.write(json.dumps(dict(id=self.serial,method=method,params=params))+'\n')
            self.process.stdin.flush()
            while True:
                try:
                    response=self.results.get(timeout=18)
                except queue.Empty:
                    raise ChatError('Нет ответа от Codex. Проверь выбранный чат.')
                if response is None:
                    raise ChatError('Codex закрыл соединение.')
                if response['id']==self.serial:
                    if response.get('error'):
                        raise ChatError('Codex не подтвердил операцию '+method+'.')
                    return response['result']

    def threads(self):
        pages=[]
        cursor=None
        for _ in range(8):
            batch=self.rpc('thread/list',archived=False,limit=70,cursor=cursor,
                           sourceKinds=['vscode','appServer','cli'])
            for item in batch['data']:
                name=item.get('name') or ''
                if name.strip():
                    pages.append({'id':item['id'],'name':name[:120],'folder':Path(item['cwd']).name})
            cursor=batch.get('nextCursor')
            if not cursor:
                break
        return pages

    def turns(self,thread,limit=6):
        return self.rpc('thread/turns/list',threadId=thread,limit=limit,
                        sortDirection='desc',itemsView='summary',deferImages=True)['data']

    def latest(self,thread):
        for turn in self.turns(thread):
            if turn['status']!='completed':
                continue
            for item in reversed(turn['items']):
                if item['type']=='agentMessage' and item.get('phase') in (None,'final_answer','finalAnswer') and item.get('text'):
                    return turn['id'],item['text']
        return None,''

    def enqueue(self,thread,text):
        if not text.strip() or len(text)>4000:
            raise ChatError('Пустое или слишком длинное сообщение.')
        ident=str(uuid.uuid4())
        result=self.rpc('thread/queue/add',threadId=thread,clientUserMessageId=ident,
                        input=[dict(type='text',text=text,text_elements=[])])
        return result['queuedSubmission']

    def deliver(self,thread,text):
        # A live desktop turn can appear "interrupted" from a separate stdio client.
        # Never start a second turn on top of it. Add exactly one message to its queue.
        turns=self.turns(thread,1)
        busy=bool(turns and turns[0]['status']!='completed')
        queued=self.enqueue(thread,text)
        if busy:
            return 'В очереди Codex'
        try:
            items=self.rpc('thread/queue/list',threadId=thread)['data']
            if not any(x['id']==queued['id'] for x in items):
                return 'Передано в Codex'
            if not items or items[0]['id']!=queued['id']:
                return 'В очереди Codex'
            r=self.rpc('thread/resume',threadId=thread,excludeTurns=True)['thread']
            if r.get('status',{}).get('type')=='idle':
                self.rpc('thread/queue/start',threadId=thread,queuedSubmissionId=queued['id'])
                return 'Передано в Codex'
        except Exception:
            pass
        return 'В очереди Codex'

    def close(self):
        self.closed=True
        if self.process:
            try:
                self.process.stdin.close()
                self.process.wait(timeout=2)
            except Exception:
                self.process.terminate()


def clean(text):
    t=re.sub(r'[\x60]{3}.*?[\x60]{3}|::[a-z-]+\{[^\n]*\}', ' ',text,flags=re.S)
    t=re.sub(r'!?\[([^\]]*)\]\([^)]+\)',r'\1',t)
    t=re.sub(r'(?:https?://|[a-zA-Z]:[\\/])\S+', ' ',t)
    return ' '.join(re.sub(r'[\x60#*_<>|~]','',t).split())


def brief(text):
    """Extract completed sentences from the actual answer, without generating new facts."""
    t=clean(text)
    bits=[v.strip(' •–-') for v in re.split(r'(?<=[.!?])\s+',t) if len(v)>3]
    if not bits:
        return 'В ответе нет текста для озвучки.'
    first=bits[0]
    if len(first)>205:
        return first[:198].rsplit(' ',1)[0].rstrip(',:')+'…'
    rest=bits[1:]
    problem=next((v for v in rest if re.search(r'не удалось|ошибк|не смог|не провер|остал[оа]|заблокир|требуется',v,re.I)),None)
    second=problem or next((v for v in rest if re.search(r'провер|готов|прош[её]л|тест|сохран|исправ',v,re.I)),None)
    if not second and rest:
        second=rest[0]
    return first+(' '+second if second and len(first)+len(second)<212 else '')


_CHAT_REQUEST=re.compile(
    r'(?:(?:ну|а|и|теперь|давай|пожалуйста|можешь|можно|хочу|нужно|надо|мне|нам) ){0,5}'
    r'(?:(?:выбери|выбрать|выбираю|открой|открыть|подключи|подключись|подключиться|включи|'
    r'переключись|переключи|переключиться|переключимся|перейди|перейти|перейдем|перейдет|переходи|зайди|зайти|вернись) )?'
    r'(?:(?:меня|нас|пожалуйста) ){0,2}(?:(?:в|на|к) )?(?:(?:этот|текущий|наш|мой|твой|свой|этот самый) )?'
    r'(?:чат|чату|чате|chat)(?: (.+))?')
_MISHEARD_CHAT=re.compile(
    r'(?:(?:давай|и|теперь|пожалуйста) ){0,2}(?:перейти|перейди|перейдем|перейдет|переходи|переключись) '
    r'(?:в|на) (?:счет|чад|чет|чят) (.+)')


def chat_request(text):
    """Return None for ordinary speech, '' for a command missing its destination."""
    n=tidy(text).removesuffix(' пожалуйста')
    match=_CHAT_REQUEST.fullmatch(n)
    if match is None:
        # A misheard "чат" needs both an explicit navigation verb and a multiword title.
        near=_MISHEARD_CHAT.fullmatch(n)
        if not near:
            return None
        return near[1] if len(spoken_title(near[1]).split())>=2 else ''
    if not match[1] and re.search(r'\b(?:этот|текущий|твой|свой|наш|этот самый) (?:чат|chat)$',n):
        return 'этот'
    return (match[1] or '').removeprefix('под названием ').removeprefix('с названием ')


_WRITE=r'^(?:(?:пожалуйста|теперь|и|просто)[,\s]+){0,2}(?:передай|напиши|отправь)[,:\s]+'
_TO_CHAT=re.compile(_WRITE+r'(?:в\s+)?(?:(этот|текущий|выбранный|твой|свой|наш|этом|текущем|твоем|твоём|нашем|своем|своём)\s+)?чат(?:е)?[,:.!?\s—-]+(.+)',re.I)
_AT_END=re.compile(_WRITE+r'(.+?)\s+в\s+(этом|этот|текущем|текущий|твоем|твоём|твой|нашем|наш|своём|своем|свой|выбранном|выбранный)\s+чат(?:е)?[.!?…\s]*$',re.I)


def explicit_message(text):
    """Only an imperative with an explicit chat destination is a one-off send."""
    match=_TO_CHAT.fullmatch(text.strip())
    if match:
        which,body=match.groups()
    else:
        match=_AT_END.fullmatch(text.strip())
        if not match:
            return None
        body,which=match.groups()
    home=bool(which and not tidy(which).startswith('выбран'))
    return home,body.strip()


_TITLE_WORDS={form:base for base,forms in (
    ('карта','карта карты карту карте карт картам картой картах'),
    ('баланс','баланс баланса балансу балансе балансом'),
    ('тест','тест теста тесты тестов тесту тесте тестам тестом'),
    ('анимация','анимация анимации анимацию анимаций')
) for form in forms.split()}


def spoken_title(text):
    # Keep word order, numbers and all meaningful tokens. Never guess a target by distance.
    return ' '.join(_TITLE_WORDS.get(w,w) for w in tidy(text).split() if w!='и')


class Chats:
    def __init__(self,client):
        self.api=client
        self.items=[]
        self.current=''
        self.briefs=False
        self.last_id=None
        self.lock=threading.Lock()
        try:
            self.home=json.loads((RUN/'this-chat.json').read_text('utf8'))['thread']
        except (OSError,ValueError,KeyError):
            self.home=''

    def refresh(self):
        self.items=self.api.threads()
        if self.home and not self.find(self.home):
            self.home=''
        if not self.home:
            local=[t for t in self.items if t['folder'].lower()==ROOT.name.lower()]
            if len(local)==1:
                self.home=local[0]['id']
        return self.items

    def find(self,key):
        return next((t for t in self.items if t['id']==key),None)

    def choose(self,query):
        q=tidy(query)
        if q in ('этот','этот чат','текущий','текущий чат','джарвис','голосовой','войслаб','voice lab'):
            return self.home
        if len(q)<3:
            return ''
        pairs=[(t['id'],tidy(t['name'])) for t in self.items]
        exact=[i for i,n in pairs if n==q]
        words=spoken_title(q)
        if not words:
            return ''
        matches=exact or [i for i,n in pairs if ' '+words+' ' in ' '+spoken_title(n)+' ']
        return matches[0] if len(matches)==1 else ''

    def select(self,key):
        if key and not self.find(key):
            raise ChatError('Чат недоступен. Выбери его в окне Jarvis.')
        self.current=key
        self.last_id=None
        self.briefs=False

    def listen_summaries(self):
        target=self.current or self.home
        if not target:
            raise ChatError('Выбери чат в окне Jarvis.')
        self.last_id=self.api.latest(target)[0]
        self.current=target
        self.briefs=True

    def poll(self):
        target=self.current
        if not self.briefs or not target or not self.lock.acquire(False):
            return
        try:
            stamp,text=self.api.latest(target)
            if self.briefs and self.current==target and stamp and stamp!=self.last_id:
                return target,stamp,brief(text)
        finally:
            self.lock.release()

    def handle(self,text,valid):
        n=tidy(text)
        if n in ('выйди из чата','отключи чат','локальный режим','перейди в локальный режим'):
            self.select('')
            return Reply('Локальный режим. Передача в чаты отключена.',False)
        query=chat_request(text)
        if query is not None:
            key=self.choose(query)
            if not key:
                return Reply('Не удалось однозначно выбрать чат. Уточни название или выбери чат в окне Jarvis.',False)
            if not valid():
                return Reply('Выбор чата отменён.',False)
            self.select(key)
            return Reply('Выбран чат «'+self.find(key)['name']+'».',False)
        if n in ('какой чат','в каком мы чате','какой чат выбран'):
            return Reply(self.find(self.current)['name'] if self.current else 'Локальный режим.',False)
        summary=n in ('краткая сводка','сводка','краткий итог','дай краткую сводку','озвучь краткую сводку','озвучь сводку','кратко')
        read=n in ('озвучь ответ','прочитай ответ','озвучь последний ответ','прочитай последний ответ')
        if summary or read:
            key=self.current or self.home
            if not key:
                return Reply('Сначала выбери чат.',False)
            stamp,body=self.api.latest(key)
            if not body:
                return Reply('В чате пока нет готового ответа.',False)
            if self.briefs and self.current==key:
                self.last_id=stamp
            return Reply(brief(body) if summary else clean(body)[:560])
        target=self.current
        explicit=explicit_message(text)
        if explicit:
            home,text=explicit
            if home:
                target=self.home
            if not target or not text:
                return Reply('Чат не выбран. Сообщение не отправлено.',False)
        if not target:
            return None
        item=self.find(target)
        if not item or not valid():
            return Reply('Сообщение не отправлено.',False)
        result=self.api.deliver(target,text)
        return Reply(result+' · '+item['name'],False)
