from app.models import LAB
import subprocess as sp
import json
styles = [
 (326,'Mature man, 50. Mid-low baritone with a slightly grainy chest resonance. Smooth, intelligent, amused and very conversational. Relaxed fast phrasing, lively pitch accents and witty dry understatement. A slight wry smile.'),
 (702,'Russian male, 46, charismatic conversational voice. Clear, warm medium baritone with a subtly nasal forward ring and a trace of huskiness. Casual, expressive, quick and very natural. Quietly sarcastic like telling an inside joke.'),
 (457,'A 55 year old Russian man with rich, round, slightly rough baritone. Deep but agile, self-assured, restrained and gently teasing. Crisp consonants, varied melody, natural quick pauses. Speak to one close friend, unforced and realistic.')]
if __name__ == '__main__':
    proc=sp.Popen([str(LAB/'envs/qwen/Scripts/python.exe'),'-X','utf8','-u','engine.py','design'],cwd=LAB,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,encoding='utf8')
    print(proc.stdout.readline())
    for num,(seed,style) in enumerate(styles,1):
        params=dict(id='dialog'+str(num),style='Native Russian from Moscow, standard Russian pronunciation. '+style+' Dry close microphone. No music, no background. Not a commercial or narration.',text='Привет, Шухрат! Я тут немного подумал над нашей игрой. Представляешь, мы дали роботу выходной, а он за это время построил второй город.',path='selection/dialogue/try'+str(num)+'.wav',pauses=.6,seed=seed)
        proc.stdin.write(json.dumps(params)+'\n')
        proc.stdin.flush()
        print(num,proc.stdout.readline(),flush=True)
    proc.stdin.close()
    proc.wait()
