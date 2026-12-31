(()=>{'use strict';
const P={storyboard:'M3 5h7v6H3zM14 5h7v6h-7zM3 15h7v4H3zM14 15h7v4h-7z',prompt:'M5 4h14v16H5zM9 9h6M9 13h6M9 17h3',video:'M3 6h12v12H3zM15 11l6-3.5v9L15 13z',final:'M5 21V4h13l-3 4 3 4H5',
 ok:'M5 12.5l4.5 4.5L19 7.5',review:'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9.2a2.8 2.8 0 100 5.6 2.8 2.8 0 000-5.6z',work:'M12 3a9 9 0 109 9M12 7v5l3 2',todo:'M12 5a7 7 0 100 14 7 7 0 000-14z',
 plan:'M8 4H5v17h14V4h-3M8 2.5h8v4H8zM8.5 11.5h7M8.5 15.5h5',visual:'M3 4.5h18v15H3zM3 16l5-5 4 4 3-3 6 5.5M15.5 7.6a1.4 1.4 0 100 2.8 1.4 1.4 0 000-2.8z',build:'M7.5 7h9a5 5 0 015 5.6l-.5 3.6a2.4 2.4 0 01-4.3 1.1L15.300 15H8.700l-1.400 2.300A2.4 2.4 0 013 16.200l-.5-3.600A5 5 0 017.500 7zM8 9.500v4M6 11.500h4M15 10.200h.01M17.500 12.500h.01',
 script:'M6 3h9l4 4v14H6zM15 3v4h4M9 11.500h7M9 15.500h7',footage:'M3 7.500h3.500L8.500 5h7l2 2.500H21V19H3zM12 9.600a3.400 3.400 0 100 6.800 3.400 3.400 0 000-6.800z',edit:'M6 4.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM6 14.500a2.500 2.500 0 100 5 2.500 2.500 0 000-5zM8 8.500l12 9.500M8 15.500L20 6',
 note:'M4 20l1-4L16.5 4.5l3 3L8 19zM14 7l3 3',stop:'M6 6l12 12M18 6L6 18',list:'M4 5h16v11H10l-4 4v-4H4zM8 9h8M8 12.5h5',reload:'M20 11a8 8 0 10-2 6M20 5v6h-6',del:'M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13',copy:'M9 9h11v11H9zM5 15H4V4h11v1',link:'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',to:'M9 6l6 6-6 6',any:'M12 4l8 8-8 8-8-8z'};
const ico=(n,c='')=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS('http://www.w3.org/2000/svg','path');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('class','i '+c);s.setAttribute('aria-hidden','true');p.setAttribute('d',P[n]||P.any);s.append(p);return s};
const el=(t,p={},...k)=>{const e=document.createElement(t);for(const[a,v]of Object.entries(p))a in e?e[a]=v:e.setAttribute(a,v);e.append(...k.filter(x=>x!=null));return e};
const $=q=>document.querySelector(q),clean=s=>(s||'').replace(/\s+/g,' ').trim(),mmss=t=>`${Math.floor(t/60)}:${(t%60).toFixed(1).padStart(4,'0')}`;
let B=null,notes=[],lang='en',on=false,ed=null,drag=null,peek=null,rev='',seen='',tab={},lock=0,cur='';
const store={get:k=>{try{return localStorage.getItem(k)}catch{return null}},set:(k,v)=>{try{localStorage.setItem(k,v)}catch{}}};
const L=k=>I18N[lang][k]??k;
const T=x=>x==null?'':typeof x!=='object'?String(x):x[lang]??(lang==='zh-CN'?x['zh-TW']:lang==='zh-TW'?x['zh-CN']:null)??x.en??Object.values(x)[0]??'';
const stepName=k=>B.stepNames?.[k]?T(B.stepNames[k]):L(k);
const name=(e,s)=>{e.title=s;e.setAttribute('aria-label',s);return e};
const media=s=>'/m/'+s.split('/').map(encodeURIComponent).join('/');
const scene=id=>B.scenes.find(s=>s.id===id),label=s=>`${s.code} ${T(s.title)}`.trim();
// one mark for a whole scene: something to review wins, then the tick (the final step may still wait), then a ring of finished steps
const mark=s=>{const v=B.steps.map(k=>s.steps[k]);return v.includes('review')?'review':B.steps.every(k=>s.steps[k]==='ok'||(k==='final'&&s.steps[k]==='todo'))?'ok':v.includes('work')||v.includes('ok')?'part':'todo'};
const badge=s=>{const m=mark(s),n=B.steps.filter(k=>s.steps[k]==='ok').length;if(m!=='part')return name(ico(m,'s-'+m),L(m));
 const e=ico('todo','s-todo'),p=document.createElementNS('http://www.w3.org/2000/svg','path');p.setAttribute('d',P.todo);p.setAttribute('pathLength','100');p.setAttribute('style',`stroke:var(--ok);stroke-dasharray:${100*n/B.steps.length} 100`);p.setAttribute('transform','matrix(-1 0 0 1 24 0)');e.append(p);return name(e,`${L('ok')} ${n}/${B.steps.length}`)};
const rich=t=>t.split(/\*\*(.+?)\*\*/).map((x,i)=>i%2?el('b',{textContent:x}):x);
const has=(s,k)=>(s.blocks||[]).some(b=>b.step===k)||s.steps[k]==='review'||s.by_user.includes(k);
const col=()=>lang==='en'?': ':'：',com=()=>lang==='en'?', ':'，';
const pickTab=s=>{if(tab[s.id]&&has(s,tab[s.id]))return tab[s.id];const h=B.steps.filter(k=>has(s,k));return h.find(k=>s.steps[k]==='review')||h.at(-1)||B.steps.find(k=>s.steps[k]==='review')||null};

// coloured labels on pictures and videos: board.json "labels":[{"text":"Game","color":"#3ddc97","src":["p/a.jpg"]}]
const lab=src=>{const l=(B.labels||[]).find(x=>(x.src||[]).includes(src));return l?el('span',{className:'lab',textContent:T(l.text),style:`background:${l.color||'#f5b62e'}`}):null};
function block(b){
 const d=el('div',{className:'bl'});if(b.title)d.append(el('h3',{textContent:T(b.title)}));
 if(b.type==='text')d.append(...T(b.text).split(/\n+/).filter(Boolean).map(p=>el('p',{},...rich(p))));
 else if(b.type==='video')d.append(el('div',{className:'lv'},el('video',{src:media(b.src),controls:true,preload:'metadata','data-src':b.src}),lab(b.src)));
 else if(b.type==='audio')d.append(el('audio',{src:media(b.src),controls:true,preload:'metadata'}));
 else if(b.type==='images')d.append(el('div',{className:'imgs n'+(b.items||[]).length},...(b.items||[]).map(i=>el('figure',{},el('img',{src:media(i.src),alt:T(i.caption),loading:'lazy','data-src':i.src,tabIndex:0,role:'button',title:L('zoom'),onclick:e=>zoom(e.target),onkeydown:e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();zoom(e.target)}}}),lab(i.src),i.caption?el('figcaption',{textContent:T(i.caption)}):null))));
 else if(b.type==='prompt'){const c=name(el('button',{className:'ib',type:'button'},ico('copy')),L('copy'));
  c.onclick=async e=>{e.preventDefault();try{await navigator.clipboard.writeText(T(b.text));c.replaceChildren(ico('ok','s-ok'));name(c,L('copied'));setTimeout(()=>{c.replaceChildren(ico('copy'));name(c,L('copy'))},1500)}catch{}};
  d.replaceChildren(el('details',{open:!!b.open},el('summary',{},ico('prompt'),T(b.title)||L('prompt'),c),el('pre',{textContent:T(b.text)})))}
 else if(b.type==='table')d.append(el('div',{className:'tw'},el('table',{},...(b.rows||[]).map((r,i)=>el('tr',{},...r.map(c=>el(i?'td':'th',{textContent:T(c)})))))));
 else if(b.type==='link'&&/^https?:\/\//.test(b.href))d.append(el('a',{href:b.href,target:'_blank',rel:'noopener'},ico('link'),T(b.text)||b.href));
 return d}
function drawScene(s){
 const k=pickTab(s),sec=el('section',{id:s.id}),h=el('div',{className:'sh'},el('h2',{textContent:label(s)}));
 if(s.sec)h.append(el('small',{textContent:`${s.sec} ${L('sec')}`}));
 h.append(el('div',{className:'tabs'},...B.steps.map(x=>{const v=s.steps[x],b=name(el('button',{type:'button',disabled:!has(s,x),'aria-pressed':String(x===k),onclick:()=>{tab[s.id]=x;redraw(s.id)}},ico(x),ico(v,'s-'+v)),stepName(x)+col()+L(v));return b})));
 if(k&&(s.steps[k]==='review'||s.by_user.includes(k))){const y=s.steps[k]==='ok',b=el('button',{type:'button',className:'pass'+(y?' on':''),onclick:()=>approve(s,k,!y)},ico('ok'),L('approve').replace('#',stepName(k)));if(y)name(b,L('undo'));h.append(b)}
 const list=(s.blocks||[]).filter(b=>!b.step||b.step===k);
 sec.append(h,...(list.length?list.map(block):[el('p',{className:'empty',textContent:L('empty')})]));return sec}
function redraw(id){const s=scene(id);$('#'+CSS.escape(id)).replaceWith(drawScene(s));pins();watch()}

function draw(){
 document.documentElement.lang=lang;document.title=T(B.title);
 const flow=el('div',{id:'flow'}),N=B.scenes.length;
 B.steps.forEach((k,i)=>{const w=B.scenes.filter(s=>s.steps[k]==='review'),o=B.scenes.filter(s=>s.steps[k]==='ok').length;if(i)flow.append(ico('to','to'));
  flow.append(name(el('button',{type:'button',disabled:!w.length,onclick:()=>{const at=B.scenes.findIndex(s=>s.id===cur),n=w.find(s=>B.scenes.indexOf(s)>at)||w[0];tab[n.id]=k;redraw(n.id);go(n.id)}},
   ico(k,o===N?'s-ok':''),el('span',{className:'w',textContent:stepName(k)}),w.length?el('b',{textContent:w.length}):null,o===N?ico('ok','s-ok'):el('small',{textContent:`${o}/${N}`})),`${stepName(k)}${col()}${L('ok')} ${o}/${N}`+(w.length?`${com()}${L('review')} ${w.length}`:'')))});
 const sel=el('select',{id:'lang',onchange:e=>{lang=e.target.value;store.set('board.lang',lang);close();draw()}},...Object.keys(I18N).map(k=>el('option',{value:k,textContent:I18N[k].lang,selected:k===lang})));sel.setAttribute('aria-label',L('language'));
 $('#top').replaceChildren(el('h1',{textContent:T(B.title)}),flow,name(el('button',{id:'fresh',type:'button',className:'ib new',hidden:B.rev===rev,onclick:reload},ico('reload')),L('reload')),
  el('button',{id:'listB',type:'button',className:'ib',onclick:()=>{const l=$('#list');l.hidden=!l.hidden}}),el('button',{id:'noteB',type:'button',className:'ib',onclick:()=>on?finish():mode(true)}),sel);bell();
 const side=$('#side'),g=B.groups||[{scenes:B.scenes.map(s=>s.id)}];side.setAttribute('aria-label',L('menu'));
 side.replaceChildren(...g.flatMap(x=>[x.title?el('p',{textContent:T(x.title)}):null,...x.scenes.map(scene).filter(Boolean).map(s=>el('a',{href:'#'+s.id,onclick:e=>{e.preventDefault();go(s.id)}},
  s.thumb?el('img',{src:media(s.thumb),alt:''}):el('span',{className:'no',textContent:s.code}),el('span',{textContent:T(s.title)}),badge(s),el('b',{className:'code',textContent:s.code})))]).filter(Boolean));
 // an icon that carries meaning must be readable by a screen reader
 side.querySelectorAll('svg').forEach(s=>{s.removeAttribute('aria-hidden');s.setAttribute('role','img')});
 $('#main').replaceChildren(...B.scenes.map(drawScene));
 mode(on);pins();watch();spy()}
let hold=null;   // videos above grow while they load: stay on the chosen scene until the user scrolls
for(const k of['wheel','touchstart','pointerdown','keydown'])addEventListener(k,()=>{hold=null},{passive:true,capture:true});
function go(id){hold=id;lock=performance.now()+900;setCur(id);$('#'+CSS.escape(id)).scrollIntoView();history.replaceState(null,'','#'+id)}
function setCur(id){cur=id;for(const a of document.querySelectorAll('#side a')){const y=a.hash==='#'+id;y?a.setAttribute('aria-current','true'):a.removeAttribute('aria-current');
 if(y){const S=$('#side'),r=a.getBoundingClientRect(),b=S.getBoundingClientRect();if(r.top<b.top||r.bottom>b.bottom)S.scrollTop+=r.top-b.top-b.height/2;if(r.left<b.left||r.right>b.right)S.scrollLeft+=r.left-b.left-20}}}
function spy(){if(!B||performance.now()<lock)return;let k=B.scenes[0]?.id;for(const s of document.querySelectorAll('section'))if(s.getBoundingClientRect().top<=innerHeight*.35)k=s.id;if(k&&k!==cur)setCur(k)}

const send=async(u,x)=>{const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});const j=await r.json();if(!r.ok)throw Error(j.error);return j};
const get=async()=>{const r=await fetch('/api/board'),j=await r.json();if(!r.ok)throw Error(j.error);return j};
async function reload(){const y=scrollY,d=await get();B=d.board;rev=B.rev;notes=d.notes;who=d.agent;seen=JSON.stringify(notes);close();draw();scrollTo({top:y,behavior:'instant'})}
// small and honest: is an agent waiting for the notes, or not
let who='';const bell=()=>{const n=$('#noteB');if(!n)return;let b=$('#agent');if(!b){b=el('span',{id:'agent',role:'status'});n.before(b)}b.hidden=!who;b.className=who;b.replaceChildren(...(who?[el('i'),el('span',{textContent:L('agent_'+who)})]:[]))};
// leaving the notes is the signal for the agent; unsaved words are never lost on the way
async function finish(){const t=ed?.querySelector('textarea');if(t&&t.value.trim()&&t.value!==t.defaultValue){t.focus();return toast(L('unsaved'))}
 close();mode(false);try{const r=await send('/api/done',{}),n=r.notes+r.approvals;if(n){who=r.agent;bell();toast(L(r.agent==='listening'?'sent':'kept').replace('#',n))}}catch{toast(L('unsent'))}}
let say;const toast=t=>{clearTimeout(say);const e=$('#tip');e.textContent=t;e.hidden=false;say=setTimeout(()=>mode(on),3500)};
async function approve(s,k,v){try{await send('/api/approve',{scene:s.id,step:k,on:v,stamp:s.stamps[k]});s.steps[k]=v?'ok':'review';s.by_user=v?[...s.by_user,k]:s.by_user.filter(x=>x!==k);tab[s.id]=k;const y=scrollY;draw();scrollTo({top:y,behavior:'instant'})}
 catch(e){if(e.message==='changed'){$('#fresh').hidden=false;toast(L('changed'))}else toast(L('failed'))}}

// a picture, as large as the window; click it once more for its real size
const zs={},zd=el('dialog',{id:'zoom'});document.body.append(zd);
function zoom(e){if(on)return;zs.all=[...e.closest('section').querySelectorAll('figure img')];zs.i=zs.all.indexOf(e);zs.back=e;zoomDraw();if(!zd.open)zd.showModal()}
function zoomDraw(){const e=zs.all[zs.i],many=zs.all.length>1,b=(k,n,f,c='')=>name(el('button',{type:'button',className:'ib '+c,onclick:f},ico(k)),L(n)),im=el('img',{src:e.src,alt:e.alt}),v=el('div',{className:'zv'},im,lab(e.dataset.src));zd.setAttribute('aria-label',e.alt||L('zoom'));
 im.onclick=x=>{const r=im.getBoundingClientRect(),fx=(x.clientX-r.left)/r.width,fy=(x.clientY-r.top)/r.height;if(v.classList.toggle('full')){v.scrollLeft=im.offsetWidth*fx-v.clientWidth/2;v.scrollTop=im.offsetHeight*fy-v.clientHeight/2}};
 v.onclick=x=>{if(x.target===v)zd.close()};
 zd.replaceChildren(v,b('stop','close',()=>zd.close(),'zx'),...(many?[b('to','prev',()=>zoomGo(-1),'zp'),b('to','next',()=>zoomGo(1),'zn')]:[]),el('p',{},e.alt,many?el('small',{textContent:`${zs.i+1}/${zs.all.length}`}):null))}
const zoomGo=d=>{const n=zs.all.length;if(n<2)return;const f=document.activeElement?.className||'';zs.i=(zs.i+d+n)%n;zoomDraw();const t=/z[pn]/.exec(f);if(t)zd.querySelector('.'+t[0])?.focus()};
zd.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();zoomGo(e.key==='ArrowLeft'?-1:1)}});
zd.addEventListener('close',()=>{const b=zs.back;zd.replaceChildren();if(b?.isConnected)b.focus({preventScroll:true})});

// notes
const host=$('#nt'),layer=el('div'),hov=el('div',{className:'hov',hidden:true}),list=el('div',{id:'list',hidden:true}),tip=el('div',{id:'tip',role:'status',hidden:true});host.append(layer,hov,list,tip);
function mode(v){on=v;document.body.classList.toggle('noting',v);const b=$('#noteB');b.replaceChildren(ico(v?'stop':'note'),L(v?'stop':'note'));b.setAttribute('aria-pressed',v);clearTimeout(say);tip.textContent=L('hint');tip.hidden=!v;if(v)list.hidden=true;else{hov.hidden=true;drag=null}}
const isM=e=>/^(IMG|VIDEO)$/.test(e.tagName);
// the picture itself, without the black bars around it: a note means the same place at any window size
const boxOf=e=>{const r=e.getBoundingClientRect(),w=e.naturalWidth||e.videoWidth,h=e.naturalHeight||e.videoHeight;if(!isM(e)||!w||!h)return r;const k=Math.min(r.width/w,r.height/h);return{left:r.left+(r.width-w*k)/2,top:r.top+(r.height-h*k)/2,width:w*k,height:h*k}};
const rect=e=>{const r=boxOf(e);return{x:r.left+scrollX,y:r.top+scrollY,w:r.width,h:r.height}};
const put=(e,x,y,w,h)=>{Object.assign(e.style,{left:x+'px',top:y+'px'});if(w!=null)Object.assign(e.style,{width:w+'px',height:h+'px'})};
const find=n=>{const s=n.scene&&document.getElementById(n.scene),d=scene(n.scene);if(!s||!d||(n.step&&pickTab(d)!==n.step))return null;if(n.src)return[...s.querySelectorAll('[data-src]')].find(e=>e.dataset.src===n.src)||null;
 return[...s.querySelectorAll(n.tag||'p')].find(e=>clean(e.textContent).slice(0,200)===n.snip)||null};
const where=n=>{const s=scene(n.scene);return[s?label(s):n.scene,n.step&&B.steps.includes(n.step)?stepName(n.step):'',n.t!=null?mmss(n.t):n.src?'':clean(n.quote||n.snip).slice(0,40)].filter(Boolean).join(' / ')};
function pins(){layer.replaceChildren();for(const n of notes){let e=find(n);if(!e)continue;const shut=e.closest('details:not([open])');if(shut)e=shut.querySelector('summary');const r=rect(e),d=n.status==='done'?' done':'';if(!r.w||(d&&n.id!==peek))continue;   // finished notes stay out of the way until opened from the list
  if(n.w){const b=el('div',{className:'box'+d});put(b,r.x+n.x*r.w,r.y+n.y*r.h,n.w*r.w,n.h*r.h);layer.append(b)}
  const p=name(el('button',{type:'button',className:'pin'+d,textContent:n.n,onclick:()=>show(n)}),`${L('note')} ${n.n}${col()}${n.text}`);put(p,Math.max(17,Math.min(r.x+n.x*r.w,document.documentElement.clientWidth-17)),r.y+n.y*r.h);layer.append(p)}
 const o=notes.filter(n=>n.status!=='done').length,b=$('#listB');b.replaceChildren(o||!notes.length?ico('list'):ico('ok','s-ok'),...(o?[String(o)]:[]));name(b,`${L('notes')}${o?` ${o}`:notes.length?col()+L('done'):''}`);
 list.replaceChildren(...(notes.length?[...notes].sort((a,b)=>(a.status==='done')-(b.status==='done')||a.n-b.n).map(n=>el('button',{type:'button',onclick:()=>{list.hidden=true;show(n,true)}},n.status==='done'?ico('ok','s-ok'):el('span',{textContent:n.n}),el('span',{},n.text,el('small',{textContent:where(n)})))):[el('p',{textContent:L('none')})]))}
function show(n,scroll){const s=scene(n.scene);if(scroll&&s&&n.step&&has(s,n.step)&&pickTab(s)!==n.step){tab[s.id]=n.step;redraw(s.id)}
 const e=find(n);if(e){e.closest('details')?.setAttribute('open','');if(scroll)e.scrollIntoView({block:'center',behavior:'instant'});if(n.t!=null&&e.tagName==='VIDEO'){e.pause();e.currentTime=n.t}}
 const r=e&&boxOf(e);edit(n,r?r.left+n.x*r.width:innerWidth/2,r?r.top+n.y*r.height:innerHeight/3);if(n.status==='done'){peek=n.id;pins()}}
function close(){ed?.remove();ed=null;if(peek){peek=null;pins()}}
function edit(n,x,y){close();const old=!!n.n,ta=el('textarea',{defaultValue:n.text||'',placeholder:L('what')}),err=el('p',{className:'err',hidden:true,role:'alert'});ta.setAttribute('aria-label',L('what'));let busy=false;
 const push=async z=>{if(busy)return;busy=true;try{await send('/api/note',z);const d=await get();notes=d.notes;seen=JSON.stringify(notes);close();pins()}catch{err.hidden=false;err.textContent=L('failed')}busy=false};
 const save=()=>{const t=ta.value.trim();if(!t)return ta.focus();if(old&&t===n.text)return close();push({...n,text:t})};
 ta.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();save()}};
 const row=el('div',{className:'row'},el('button',{type:'button',className:'ib go',onclick:save},ico('ok'),L('save')),name(el('button',{type:'button',className:'ib',onclick:close},ico('stop')),L('cancel')),el('span',{className:'sp'}));
 if(old)row.append(name(el('button',{type:'button',className:'ib',onclick:()=>push({id:n.id,deleted:true})},ico('del')),L('del')));
 ed=el('div',{className:'ed'},el('p',{className:'at',textContent:where(n)}),ta,n.reply?el('p',{className:'rep'},ico('ok'),n.reply):null,err,row);host.append(ed);
 const b=ed.getBoundingClientRect();put(ed,Math.max(12,Math.min(x+22,innerWidth-b.width-12)),Math.max(12,Math.min(y+12,innerHeight-b.height-12)));ta.focus({preventScroll:true})}
const pick=t=>t.closest('video,img')||t.closest('p,td,th,h2,h3,figcaption,pre')||t.closest('section')?.querySelector('h2');
const skip=e=>!on||!e.target.closest?.('main')||e.target.closest('button,summary,audio')||(e.target.tagName==='VIDEO'&&e.target.getBoundingClientRect().bottom-e.clientY<64);   // the player bar still works, to find the right second first
const clamp=v=>Math.max(0,Math.min(1,v)),pos=(e,r)=>[clamp((e.clientX-r.left)/r.width),clamp((e.clientY-r.top)/r.height)];
addEventListener('pointermove',e=>{if(!on)return;if(drag){const a=drag,[X,Y]=pos(e,boxOf(a.e));
  if(isM(a.e)&&Math.hypot(e.clientX-a.cx,e.clientY-a.cy)>8){a.b={x:Math.min(X,a.x),y:Math.min(Y,a.y),w:Math.abs(X-a.x),h:Math.abs(Y-a.y)};const R=rect(a.e);put(hov,R.x+a.b.x*R.w,R.y+a.b.y*R.h,a.b.w*R.w,a.b.h*R.h);hov.hidden=false}return}
 const t=!ed&&!skip(e)&&pick(e.target);hov.hidden=!t;if(t){const r=rect(t);put(hov,r.x,r.y,r.w,r.h)}},true);
addEventListener('pointerdown',e=>{if(e.button||skip(e)||ed)return;const t=pick(e.target);if(!t)return;if(isM(t)){e.preventDefault();if(t.tagName==='VIDEO')t.pause()}const[x,y]=pos(e,boxOf(t));drag={e:t,cx:e.clientX,cy:e.clientY,x,y}},true);
addEventListener('pointercancel',()=>{drag=null;hov.hidden=true});
addEventListener('pointerup',e=>{const a=drag;drag=null;if(!a||!on)return;hov.hidden=true;const t=a.e,s=t.closest('section');if(!s)return;const q=clean(String(getSelection())),d=scene(s.id);
 const n={id:crypto.randomUUID(),scene:s.id,step:pickTab(d),tag:t.tagName.toLowerCase(),x:a.x,y:a.y,status:'open',...(a.b||{})};
 if(isM(t)){n.src=t.dataset.src;if(t.tagName==='VIDEO')n.t=+t.currentTime.toFixed(2)}else{n.snip=clean(t.textContent).slice(0,200);if(q)n.quote=q.slice(0,500)}edit(n,e.clientX,e.clientY)},true);
for(const k of['click','dblclick'])addEventListener(k,e=>{if(!skip(e)){e.preventDefault();e.stopPropagation()}},true);
addEventListener('dragstart',e=>{if(on)e.preventDefault()},true);
addEventListener('keydown',e=>{if(e.key!=='Escape'||zd.open)return;if(ed)close();else if(!list.hidden)list.hidden=true;else if(on)finish()});
let raf;const re=()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(()=>{if(B)pins()})},ro=new ResizeObserver(()=>{re();if(hold){lock=performance.now()+300;document.getElementById(hold)?.scrollIntoView({behavior:'instant'})}});function watch(){ro.disconnect();ro.observe($('#main'))}
addEventListener('resize',re);addEventListener('scroll',spy,{passive:true});document.addEventListener('toggle',re,true);
async function poll(){if(document.hidden||!B)return;try{const d=await get(),k=JSON.stringify(d.notes);if(d.agent!==who){who=d.agent;bell()}if(d.board.rev!==rev)$('#fresh').hidden=false;if(k!==seen&&!ed){seen=k;notes=d.notes;pins()}}catch{}}
(async()=>{try{const d=await get();B=d.board;notes=d.notes;who=d.agent;rev=B.rev;seen=JSON.stringify(notes)}catch(e){lang=/^zh-(CN|SG|Hans)/i.test(navigator.language)?'zh-CN':navigator.language.startsWith('zh')?'zh-TW':'en';$('#main').append(el('p',{className:'err',textContent:e instanceof TypeError?L('offline'):e.message}));return}
 const w=[new URLSearchParams(location.search).get('lang'),store.get('board.lang'),B.lang,/^zh-(CN|SG|Hans)/i.test(navigator.language)?'zh-CN':navigator.language.startsWith('zh')?'zh-TW':'en'];lang=w.find(x=>I18N[x])||'en';
 draw();if(location.hash&&scene(location.hash.slice(1)))go(location.hash.slice(1));setInterval(poll,4000);document.addEventListener('visibilitychange',poll)})();
})();
