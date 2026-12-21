from pathlib import Path
import json
BASE=Path(__file__).resolve().parent
TEXT='Привет, Шухрат! Как прошёл твой день? Я тут немного подумала над нашей игрой. Кажется, у меня появилась интересная идея. Хочешь, расскажу?'
REF='Я люблю гулять по утреннему городу. Воздух такой свежий, а в окнах уже загорается свет. Давай пройдёмся вместе?'
def demo(g):return TEXT.replace('подумала','подумал') if g=='m' else TEXT
SIL='''vika Вика f
dmitriy Дмитрий m
karina Карина f
roman Роман m
ekaterina Екатерина f
igor Игорь m
albina Альбина f
alexandr Александр m
aigul Айгуль f
alfia Альфия f
alfia2 Альфия-2 f
bogdan Богдан m
gamat Гамат m
kejilgan Кейлган m
kermen Кермен f
marat Марат m
miyau Мияу m
nurgul Нургуль f
oksana Оксана f
onaoy Онаой f
ramilia Рамиля f
safarhuja Сафархуджа m
saida Саида f
sibday Сибдей m
zara Зара f
zhadyra Жадыра f
zhazira Жазира f
zinaida Зинаида f
eduard Эдуард m'''
QW='''Serena Серена f мягкий,молодой
Ryan Райан m энергичный,ритмичный
Vivian Вивиан f яркий,молодой
Uncle_Fu Фу m глубокий,зрелый
Sohee Сохи f тёплый,эмоциональный
Aiden Эйден m ясный,молодой
Ono_Anna Анна f лёгкий,игривый
Eric Эрик m живой,хрипловатый
Dylan Дилан m молодой,естественный'''
def parse(rows):
    for line in rows.splitlines():
        key,name,sex,*tags=line.split()
        yield dict(id=key,name=name,sex=sex,tags=tags[0].split(',') if tags else [])
sil=list(parse(SIL))
qw=list(parse(QW))
def save(p,data):
    p=Path(p)
    tmp=p.with_suffix('.part')
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    tmp.replace(p)
def read(p,d=None):
    try:return json.loads(Path(p).read_text('utf8'))
    except (OSError,ValueError):return d
