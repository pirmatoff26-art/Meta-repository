from catalog import *
# Descriptions are artistic targets. Synthesized voices are fictional.
scripts=[
('lidia','Лидия','f','дикторский,бархатный,взрослый','A Russian female professional studio voice-over actress, about 35, with a warm velvety lower register and rounded vowels. Speak intimately to one person. Subtle smile, playful curiosity at the end, very clear diction and gentle pauses.'),
('lev','Лев','m','дикторский,баритон,спокойный','A 42-year-old male Russian documentary narrator. Rich deep resonant baritone, confident mature delivery. Conversational, engaging, relaxed and calm, like a radio host talking personally to one listener.'),
('elena','Елена','f','дикторский,спокойный,зрелый','A mature female Russian national radio presenter with impeccable clear diction. Measured pace, low and poised mezzo-soprano, understated warmth, expressive questions.'),
('mark','Марк','m','дикторский,молодой,живой','Young adult Russian male dubbing actor for a friendly video game companion, energetic and bright with medium-low pitch, relaxed, naturally enthusiastic, curious, smiling slightly.'),
('rita','Маргарита','f','дикторский,молодой,живой','A young professional Russian female voice actress in her late twenties. Bright clear youthful voice, lively conversational rhythm, excited about sharing a secret with a close friend.'),
('vadim','Вадим','m','дикторский,глубокий,зрелый','Male, 53 years old. A sophisticated Russian audiobook reader with a very low bass-baritone voice, rich and textured, measured pacing, subtle grain and a hint of amused curiosity.'),
('alisa','Алиса','f','дикторский,мягкий,спокойный','Russian woman, age 29. Soft, airy yet articulate and full voiced, slightly breathy close microphone podcast presenter, warm and sincere with a reassuring smile.'),
('kirill','Кирилл','m','дикторский,нейтральный,взрослый','A neutral professional Russian male studio announcer in his thirties, mid register, clear smooth broadcast tone, crisp articulation with short pauses, friendly but restrained.'),
('nina','Нина','f','дикторский,эмоциональный,тёплый','An expressive female Russian voice-over artist, age 32, warm slightly husky lower-mid timbre, relaxed intimate tone, brightening into spontaneous excitement in the last question.'),
('artur','Артур','m','дикторский,мягкий,естественный','A quiet male storyteller, age 36, gentle low clear voice, thoughtful warm and kind delivery, with a natural smile and conversational questions.')]
studio=[dict(id=k,name=n,sex=g,tags=t.split(','),style='Native Russian with standard Moscow pronunciation. '+s+' Clean, dry studio recording, no music.') for k,n,g,t,s in scripts]
if __name__=='__main__':
    from batch import run
    run('design',studio)
