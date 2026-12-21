'use strict';
const $=id=>document.getElementById(id), q=(selector,root=document)=>[...root.querySelectorAll(selector)];
const paths={
grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
heart:'M12 21 3.8 13C-2 6 6 0 12 6.5 18 0 26 6 20.2 13Z',
history:'M4 10A8.5 8.5 0 1 1 5 17 M4 4v6h6 M12 7v5l3 2',
vs:'M3 7h17l-4-4 M21 17H4l4 4 M7 12h10',
plus:'M12 4v16 M4 12h16',search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0M16 16l5 5',
sliders:'M3 6h4m4 0h10m-18 6h10m4 0h4M3 18h6m4 0h8M7 4v4h4V4zM13 10v4h4v-4zM9 16v4h4v-4z',
reset:'M4 11a8 8 0 1 1 2 7M4 4v7h7',
play:'M6 4v16l14-8z',pause:'M6 4h4v16H6z M14 4h4v16h-4z',prev:'M6 5v14 M19 5 8 12l11 7z',next:'M18 5v14M5 5l11 7-11 7z',
waves:'M3 10v4m4-8v12m5-15v18m5-14v10m4-8v6',cpu:'M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
down:'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',x:'M5 5l14 14M19 5 5 19',check:'M4 12l5 5L20 6'
};
function icon(n){return '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path '+(['play','prev','next','pause'].includes(n)?'fill="currentColor" ':'')+'d="'+paths[n]+'"/></svg>'}
q('[data-i]').forEach(x=>x.insertAdjacentHTML('afterbegin',icon(x.dataset.i)));
const esc=s=>String(s??'').replace(/[<>"'&]/g,c=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[c]));
const fmt=x=>String(x).replace('.',','), clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const sex=v=>v.sex==='f'?'Женский':'Мужской', short=v=>v.key==='elena-short', song=$('sound');
const title={voices:'Библиотека голосов',fav:'Избранное',vs:'Сравнение',history:'Мои записи'};
let data,favs,pins=[],page='voices',filter='radio',current,selected,visible=[],playlist=[],timer,modelChoice,all,jobRunning=false;
function name(v){return v.name+(short(v)?' · 60%':'')}
function engine(v){return v.user?'Мой образец':data.models[v.model].replace(' Multilingual','').replace('CustomVoice','Custom')}
function hue(v){return v.id==='elena'?264:([...v.id].reduce((a,c)=>a*17+c.charCodeAt(0),11)%340+12)}
function message(s){$('toast').hidden=false;$('toast').textContent=s;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,4000)}
async function api(url,body){
 const upload=body instanceof FormData;
 let res=await fetch('/api/'+url,body===undefined?{}:{method:'POST',headers:{'X-VoiceLab':'1',...(upload?{}:{'Content-Type':'application/json'})},body:upload?body:JSON.stringify(body)});
 let json=await res.json().catch(()=>({detail:'Проверьте выбранный файл или текст.'}));
 if(!res.ok)throw Error(typeof json.detail==='string'?json.detail:'Проверьте введённые данные');return json
}
function get(key){return all.get(key)}
function reindex(){all=new Map([...data.library,...data.records].map(v=>[v.key,v]))}
function favorite(v){return v.created?v.source:v.key}
async function saveFav(){localStorage.fav=JSON.stringify([...favs]);try{await api('favorites',[...favs])}catch(e){message(e.message)}}
function pin(v){if(pins.includes(v.key))pins=pins.filter(x=>x!==v.key);else{if(pins.length>=6)return message('В сравнении уже шесть записей. Уберите одну из них.');pins.push(v.key);message('Добавлено в «Сравнение»')}localStorage.vs=JSON.stringify(pins);draw()}
function draw(){
 $('fcount').textContent=favs.size||'';$('vcount').textContent=pins.length||'';$('pageTitle').textContent=title[page];
 q('#tabs button').forEach(b=>b.classList.toggle('active',b.dataset.page===page));
 $('filters').hidden=$('chips').hidden=page==='vs'||page==='history';$('comparison').hidden=page!=='vs';
 $('sequence').disabled=pins.length===0;
 q('#chips button').forEach(b=>b.classList.toggle('active',b.dataset.filter===filter));
 const term=$('query').value.toLowerCase().trim(),mod=$('model').value;
 let list=page==='history'?data.records:page==='vs'?pins.map(get).filter(Boolean):data.library.filter(v=>
   (page!=='fav'||favs.has(v.key))&&(!mod||v.model===mod||v.user&&data.clone.includes(mod))&&
   (filter==='all'||filter===v.sex||filter==='radio'&&v.tags.includes('дикторский')||filter==='own'&&v.user)&&
   [v.name,...v.tags,engine(v),v.created?v.text:''].join(' ').toLowerCase().includes(term));
 if(page==='voices'&&!mod)list=list.map((v,i)=>[v,i]).sort(([a,i],[b,j])=>((a.id==='elena'?0:1)-(b.id==='elena'?0:1))||i-j).map(x=>x[0]);
 visible=list;
 $('results').textContent=page==='history'?'Записей на диске · '+list.length:page==='vs'?'Для сравнения · '+list.length:'Голосов · '+new Set(list.map(v=>v.id)).size+'     /     Вариантов · '+list.length;
 $('cards').innerHTML=list.map((v,i)=>{
 const liked=favs.has(favorite(v)),pinned=pins.includes(v.key);
 const tag=v.created?new Date(v.created*1000).toLocaleString('ru-RU')+' · '+v.text:sex(v)+' · '+v.tags.filter(t=>t!=='дикторский').join(' · ');
 return '<article class="card'+(selected?.key===v.key?' selected':'')+'" data-key="'+v.key+'">'+
 (page==='vs'?'<span class="letter">'+String.fromCharCode(65+i)+'</span>':'')+
 '<button class="orb play" data-act="play" style="--h:'+hue(v)+'" title="Слушать '+esc(name(v))+'">'+icon('play')+'</button>'+
 '<div class="meta"><div class="who"><strong>'+esc(name(v))+'</strong></div><div class="tags" title="'+esc(tag)+'">'+esc(tag)+'</div></div>'+
 '<div class="modelInfo">'+esc(engine(v))+'<small>'+fmt(v.duration)+' с'+(v.created?' · '+fmt(v.seconds)+' с синтез':'')+'</small></div>'+
 '<div class="actions"><button data-act="fav" title="'+(liked?'Убрать из избранного':'В избранное')+'" class="'+(liked?'liked':'')+'">'+icon('heart')+'</button>'+
 '<button data-act="pin" title="'+(pinned?'Убрать из сравнения':'Сравнить')+'" class="'+(pinned?'pinned':'')+'">'+icon(pinned?'check':'vs')+'</button></div></article>'}).join('')||
 '<div class="empty">'+({vs:'Нажмите на стрелки рядом с голосом, чтобы добавить его сюда.',fav:'Сохраняйте понравившиеся голоса сердечком.',history:'Здесь появятся озвученные вами тексты. WAV сохраняется автоматически.',voices:'Ничего не найдено. Измените фильтры или поиск.'})[page]+'</div>';
 refreshPlay()
}
function navigate(p){page=p;filter='all';$('query').value='';$('model').value='';draw();window.scrollTo({top:0,behavior:'smooth'})}
$('tabs').onclick=e=>{const b=e.target.closest('button');if(b)navigate(b.dataset.page)};
$('chips').onclick=e=>{const b=e.target.closest('button');if(b){filter=b.dataset.filter;draw()}};
$('query').oninput=draw;$('model').onchange=()=>{filter='all';draw()};
$('cards').onclick=e=>{
 const card=e.target.closest('[data-key]');if(!card)return;
 const v=get(card.dataset.key),act=e.target.closest('button')?.dataset.act;
 if(act==='pin')return pin(v);
 if(act==='fav'){const key=favorite(v);if(favs.has(key))favs.delete(key);else favs.add(key);saveFav();return draw()}
 playlist=[];
 if(act==='play'){if(current.key===v.key)return play(v);select(v);play(v)}
 else{select(v);loadTrack(v)}
};
function playing(v){return current?.key===v?.key&&!song.paused}
function refreshPlay(){
 if(!current)return;
 $('toggle').innerHTML=icon(song.paused?'play':'pause');
 $('playSelected').innerHTML=icon(playing(selected)?'pause':'play');
 q('.card').forEach(el=>{el.querySelector('.play').innerHTML=icon(playing(get(el.dataset.key))?'pause':'play')});
 $('pin').classList.toggle('pinned',pins.includes(current.key))
}
function wave(){
 let ratio=song.currentTime/(song.duration||1);
 $('elapsed').textContent=clock(song.currentTime||0);
 const bars=$('scrub').children;
 for(let i=0;i<bars.length;i++)bars[i].classList.toggle('past',i/bars.length<ratio)
}
function loadTrack(v){
 current=v;song.src='/clips/'+v.key+'.wav';
 $('track').innerHTML='<div class="orb" style="--h:'+hue(v)+'">'+icon('waves')+'</div><div class="meta"><strong>'+esc(name(v))+'</strong><span class="trackmeta">'+esc(engine(v))+'</span></div>';
 $('duration').textContent=clock(v.duration);
 $('scrub').innerHTML=(v.wave||[]).map(n=>'<i style="height:'+n+'%"></i>').join('');
 $('save').href=song.src;$('save').download='VoiceLab-'+v.name+'-'+v.key+'.wav';
 wave();refreshPlay()
}
function play(v,fromStart=false){
 if(current?.key!==v.key)loadTrack(v);
 else if(fromStart)song.currentTime=0;
 else if(!song.paused){song.pause();return}
 song.play().catch(()=>message('Нажмите ▶ для воспроизведения.'))
}
song.ontimeupdate=wave;song.onplay=song.onpause=refreshPlay;
song.onended=()=>{refreshPlay();if(playlist.length){const v=get(playlist.shift());select(v);play(v,true)}};
$('scrub').onclick=e=>{const r=$('scrub').getBoundingClientRect();if(song.duration)song.currentTime=song.duration*Math.min(1,Math.max(0,(e.clientX-r.left)/r.width))};
$('toggle').onclick=()=>play(current);$('pin').onclick=()=>pin(current);
$('playSelected').onclick=()=>{playlist=[];play(selected)};
function skip(d){if(!visible.length)return;playlist=[];let i=visible.findIndex(v=>v.key===current.key);const v=visible[(i+d+visible.length)%visible.length];select(v);play(v,true)}
$('next').onclick=()=>skip(1);$('prev').onclick=()=>skip(-1);
$('sequence').onclick=()=>{playlist=pins.slice();const v=get(playlist.shift());select(v);play(v,true)};
$('emptyVs').onclick=()=>{pins=[];playlist=[];localStorage.vs='[]';draw()};
function art(v){
 let h=hue(v);$('hero').style.setProperty('--h',h);let paths='';
 for(let i=0;i<35;i++){
   let f=i/34,d='';
   for(let x=0;x<=444;x+=3){
     const u=x/440,amp=11+54*Math.exp(-Math.pow((u-.72)/.25,2));
     const y=82+amp*Math.sin(u*10.4+f*3.1+h/90)*Math.cos(1.7*u+f*1.1)+(f-.5)*(28+52*u)+Math.cos(u*17-f*3)*amp*.47;
     d+=(x?'L':'M')+x+' '+y.toFixed(1)
   }
   paths+='<path d="'+d+'" stroke="hsl('+(h+f*56)+' 92% '+(68+f*18)+'%)" fill="none" stroke-width=".92" opacity=".8"/>'
 }
 $('art').innerHTML='<defs><linearGradient id="fade"><stop stop-color="#000" offset="0%"/><stop stop-color="#222" offset="32%"/><stop stop-color="white" offset="68%"/></linearGradient><mask id="veil"><rect width="100%" height="100%" fill="url(#fade)"/></mask></defs><g mask="url(#veil)">'+paths+'</g>'
}
const sliders=[['speed','Скорость',.75,1.3,.05,1,x=>fmt(+x.toFixed(2))+'×'],['pauses','Паузы',.4,1.6,.05,1,x=>Math.round(x*100)+'%'],['pitch','Тон',-3,3,.5,0,x=>(x>0?'+':'')+fmt(x)+' пт'],['emotion','Эмоции',.15,1,.05,.5,x=>Math.round(x*100)+'%']];
function controls(v){
 $('sliders').innerHTML=sliders.filter(([id])=>id!=='emotion'||['design','chatter','qwen'].includes(modelChoice)).map(([id,label,min,max,step,def])=>'<label>'+label+'<input id="'+id+'" type="range" min="'+min+'" max="'+max+'" step="'+step+'" value="'+(v[id]??def)+'"><output id="o'+id+'"></output></label>').join('');
 for(const [id,,min,max,,,show] of sliders){
    const x=$(id);if(!x)continue;
    x.oninput=()=>{$('o'+id).textContent=show(+x.value);x.style.setProperty('--progress',100*(x.value-min)/(max-min)+'%')};x.oninput()
 }
 const advice={design:'Тембр на новом тексте может меняться. Для сохранения голоса выберите Qwen3 RU или F5.',rus:'Синтез по образцу. Ударение можно поставить знаком ´ над гласной.',f5:'Ударение можно указать плюсом перед гласной, например Шухр+ат.',chatter:'Эмоции управляют выразительностью Chatterbox.',fish:'Русская речь по образцу. Только некоммерческое использование.',silero:'Синтез на процессоре. У некоторых голосов есть региональный акцент.',qwen:'Встроенный голос. Эмоции задают спокойную, обычную или живую подачу.',xtts:'Локальный некоммерческий синтез по образцу.'};
 $('hint').textContent=advice[modelChoice];$('hint').title='Тон изменяется в полутонах. Паузы меняют только тихие участки длиной от 0,26 секунды.';
}
function example(v){return v.sex==='m'?data.demo.replace('подумала','подумал'):data.demo}
function select(v,force=false,keep=false){
 const t=$('words'),prev=selected;
 if(force||!prev||v.created||t.value===example(prev)||!t.value.trim())t.value=v.created?v.text:example(v);
 selected=v;modelChoice=v.model;
 const base=v.created?get(v.source):v;
 const variants=base.user?data.clone:[...new Set(data.library.filter(x=>x.id===v.id).map(x=>x.model))];
 $('engine').innerHTML=variants.map(k=>'<option value="'+k+'">'+esc(data.models[k])+'</option>').join('');
 $('engine').value=modelChoice;$('engine').disabled=variants.length<2;
 $('who').textContent=v.name;$('detail').textContent=sex(v)+' · '+v.tags.filter(t=>t!=='дикторский').join(' · ');
 art(v);controls(v);t.oninput();draw();showMetrics(v)
}
function showMetrics(v){$('outcome').textContent=v.user?'Выбран ваш образец':(v.edited?'Обработка':short(v)?'Исходный синтез':'Синтез')+' '+fmt(v.seconds)+' с  ·  '+(v.vram?'Пик VRAM '+v.vram+' МБ':'CPU · 0 МБ VRAM')}
$('engine').onchange=()=>{
 const model=$('engine').value;
 const base=selected.created?get(selected.source):selected;
 if(base.user){modelChoice=model;controls(base);return}
 const v=data.library.find(x=>x.id===base.id&&x.model===model&&!short(x));
 if(v){playlist=[];select(v);loadTrack(v)}
};
$('words').oninput=()=>{$('length').textContent=$('words').value.length+' / 500'};
$('example').onclick=()=>{$('words').value=example(selected);$('words').oninput()};
$('reset').onclick=()=>{controls({});$('example').click()};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function monitor(key){
 jobRunning=true;localStorage.pending=key;
 $('synthesize').disabled=true;const start=Date.now();
 try{
  for(;;){
   const info=await api('job/'+key);
   if(info.status==='error')throw Error(info.message);
   if(info.status==='done'){
    const v=info.record;data.records.unshift(v);reindex();playlist=[];loadTrack(v);showMetrics(v);draw();play(v,true);message('WAV сохранён в «Записях»');break
   }
   $('synthesize').textContent=(info.status==='queued'?'В очереди':'Озвучиваю')+' · '+Math.floor((Date.now()-start)/1000)+' с';
   await pause(700)
  }
 }finally{jobRunning=false;delete localStorage.pending;$('synthesize').disabled=false;$('synthesize').innerHTML=icon('waves')+'Озвучить текст'}
}
$('synthesize').onclick=async()=>{
 if(jobRunning)return;
 const spec={key:selected.created?selected.source:selected.key,model:modelChoice,text:$('words').value.trim()};
 for(const [id] of sliders)if($(id))spec[id]=+$(id).value;
 if(!spec.text)return message('Введите текст');
 try{const r=await api('render',spec);await monitor(r.job)}catch(e){message(e.message)}
};
$('add').onclick=()=>{$('dialog').showModal();$('uploadInfo').textContent=''};
$('close').onclick=()=>$('dialog').close();
$('upload').onsubmit=async e=>{
 e.preventDefault();$('submitUpload').disabled=true;$('uploadInfo').textContent='Проверяю запись…';
 try{
   const {voice,transcript}=await api('upload',new FormData(e.target));data.library.push(voice);reindex();
   $('dialog').close();$('upload').reset();navigate('voices');filter='own';select(voice,true);loadTrack(voice);
   message('Образец добавлен. '+transcript.slice(0,90))
 }catch(err){$('uploadInfo').textContent=err.message}finally{$('submitUpload').disabled=false}
};
async function poll(){
 try{const s=await api('status');$('gpu').textContent=s.model?(data.models[s.model]+' · '+(s.activity||'выгрузка через 90 с')):'Локально · автовыгрузка через 90 с';$('unload').hidden=!s.model||!!s.activity;
 if(data&&s.count>data.library.filter(x=>!x.user&&!short(x)).length){data=await api('state');reindex();draw()}
 }catch{$('gpu').textContent='Сервер недоступен. Запустите VoiceLab.bat'}
}
$('unload').onclick=async()=>{await api('unload',{});poll()};
async function init(){
 data=await api('state');reindex();favs=new Set([...data.favorites,...JSON.parse(localStorage.fav||'[]')].filter(k=>get(k)));
 if(!localStorage.hasOwnProperty('labVersion')){favs.add('elena-short');localStorage.labVersion=1}
 await saveFav();
 pins=JSON.parse(localStorage.vs||'["elena-short","design-elena","f5-elena","rus-elena"]').filter(get);
 $('model').insertAdjacentHTML('beforeend',Object.entries(data.models).map(([k,n])=>'<option value="'+k+'">'+esc(n)+'</option>').join(''));
 const compareSet={'#dialogue':['u-dialog1','u-dialog2','u-dialog3'],'#mark-elena':['u-dialog1','elena-short']}[location.hash];
 if(compareSet&&compareSet.every(get)){
   pins=compareSet;page='vs';filter='all';select(get(pins[0]));
 }else if(location.hash==='#vadim'&&get('u-vadim')){
   pins=['u-vadim','u-dialog3','elena-short'];page='vs';filter='all';select(get(pins[0]));
 }else select(get('elena-short')||data.library[0]);
 loadTrack(selected);poll();setInterval(poll,5000);
 if(localStorage.pending)monitor(localStorage.pending).catch(e=>message(e.message))
}
init().then(connectJarvis).catch(e=>message(e.message));

// Only track names and settings from the focused VoiceLab tab. No text or audio.
function connectJarvis(){
 const tab=crypto.randomUUID(), recent=[], changes=[];
 let ack=null, busy=false, timer, sent=false, pairTimer;
 const info=v=>v&&({key:v.key,name:v.name,model:v.model,duration:v.duration,pauses:v.pauses??1});
 const focused=()=>document.hasFocus()&&!document.hidden;
 song.addEventListener('play',()=>{
    clearTimeout(pairTimer);
    if(current.key!==recent.at(-1))recent.push(current.key);
    if(recent.length>2)recent.shift()
 });
 async function act(cmd){
    if(cmd.tab!==tab||!focused()||cmd.selected!==selected.key)return 'Выбор изменился';
    const setPause=n=>{const el=$('pauses');el.value=n;el.oninput();return 'Паузы в редакторе · '+Math.round(+el.value*100)+'%'};
    if(cmd.op==='pauses'){
       changes.push({key:selected.key,value:+$('pauses').value});
       if(changes.length>10)changes.shift();
       return setPause(cmd.value);
    }
    if(cmd.op==='undo'){
       if(changes.at(-1)?.key!==selected.key)return 'Для этого голоса нечего отменять';
       return setPause(changes.pop().value)
    }
    if(cmd.op==='favorite'){
       favs.add(favorite(selected));await saveFav();draw();return 'В избранном · '+name(selected)
    }
    clearTimeout(pairTimer);playlist=[];
    if(cmd.op==='pause'){song.pause();return 'Воспроизведение остановлено'}
    let v=selected, status='';
    if(['next','prev'].includes(cmd.op)){
       if(!visible.length)return 'Нет доступных голосов';
       const n=visible.findIndex(x=>x.key===selected.key);
       v=visible[(n+(cmd.op==='next'?1:-1)+visible.length)%visible.length];
    }else if(cmd.op==='compare'){
       const a=get(cmd.first),b=get(cmd.second);
       if(!a||!b||a.key===b.key)return 'Нужны две разные записи';
       v=a;status=name(a)+'  →  '+name(b);
       playlist=[b.key];
    }else if(cmd.op==='play')v=cmd.key?get(cmd.key):selected;
    else return 'Неизвестная команда';
    if(!v)return 'Запись недоступна';
    if(v.key!==selected.key)select(v);
    if(current.key!==v.key)loadTrack(v);
    song.currentTime=0;
    try{await song.play()}catch{playlist=[];return 'Нажмите ▶ в VoiceLab для воспроизведения'}
    return status||name(v)
 }
 const ended=song.onended;
 song.onended=()=>{
    if(playlist.length&&(pairTimer===-1||['#dialogue','#mark-elena'].includes(location.hash))){
       refreshPlay();pairTimer=setTimeout(()=>{if(playlist.length)ended()},1000)
    }else ended()
 };
 async function sync(){
    if(busy)return;
    clearTimeout(timer);
    if(!focused()&&!ack&&!sent)return;
    busy=true;let ms=350;
    try{
       const body={tab,focused:focused(),ack};
       sent=body.focused;
       if(sent)Object.assign(body,{selected:info(selected),recent:recent.map(k=>info(get(k))).filter(Boolean),
         favorites:[...favs].map(k=>info(get(k))).filter(Boolean).slice(0,40),
         pins:pins.map(k=>info(get(k))).filter(Boolean),playing:!song.paused,pauses:+$('pauses').value});
       const res=await fetch('http://127.0.0.1:8786/lab',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify(body),credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(1500)});
       if(!res.ok)throw Error();
       const cmd=await res.json();ack=null;
       if(cmd.id){
          const note=await act(cmd);
          if(cmd.op==='compare'&&playlist.length)pairTimer=-1;
          message(note);ack={id:cmd.id,note};ms=0
       }
    }catch{ms=4000}
    finally{busy=false;timer=setTimeout(sync,ms)}
 }
 for(const e of ['focus','blur','pageshow'])window.addEventListener(e,sync);
 document.addEventListener('visibilitychange',sync);sync()
}
