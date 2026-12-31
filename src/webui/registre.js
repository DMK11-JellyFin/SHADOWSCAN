// SHADOWSCAN : interface, branchée sur src/webapi.py par le pont pywebview.
'use strict';
const $=s=>document.querySelector(s);
const api=()=>window.pywebview&&window.pywebview.api;
const root=document.documentElement;
const calm=matchMedia('(prefers-reduced-motion: reduce)');

// ---------- état ----------
let files=[],errors=[],byId=new Map(),hashes={},rootPath='',folders=[],refused='',
    view='now',sort={key:'name',down:false},cat='',only='',
    picked=new Set(),cursor=-1,anchor=-1,lines=[],
    fresh=false,planSource='rules',model='',models=[],memory=0,libraries={},busy='',lastUndo='',
    settings={folder:'',output:'',hash:true,url:'',recursive:false,places:[]},
    prefs={theme:'auto',system_accent:false},system={theme:null,accent:null,desk:null};

// ---------- texte ----------
const ESC={'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'};
const esc=s=>String(s).replace(/[&<>"']/g,c=>ESC[c]);
const nf=new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1}),n0=n=>nf.format(n);
const pl=(n,one,many)=>`${n0(n)} ${n<2?one:many||one+'s'}`;
const UNITS=['o','Ko','Mo','Go','To'];
function sz(b){let i=0;while(b>=1024&&i<4){b/=1024;i++}return `${i<2?n0(Math.round(b)):n0(b)} ${UNITS[i]}`}
const fold=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const base=p=>p.split(/[\\/]/).filter(Boolean).pop()||p;
const day=d=>d?d.split('-').reverse().join('/'):'';
const collator=new Intl.Collator('fr',{numeric:true,sensitivity:'base'});
// Les marques invisibles et les longues suites d'espaces servent à tromper : on les montre.
const reveal=s=>esc(s)
  .replace(/[\u202a-\u202e\u2066-\u2069\u200e\u200f]/g,c=>`<i class="ctl" title="Caractère invisible">U+${c.charCodeAt(0).toString(16).toUpperCase()}</i>`)
  .replace(/ {4,}/g,m=>`<i class="ctl" title="Espaces ajoutées pour cacher la fin du nom">${m.length} espaces</i>`);
function nameHtml(f){
  const dot=f.name.lastIndexOf('.'),cut=dot>0?dot:f.name.length;
  return `<span class="stem">${reveal(f.name.slice(0,cut))}</span><span class="ext">${reveal(f.name.slice(cut))}</span>`;
}
function say(text){
  const t=$('#toast');t.textContent=text;t.classList.add('on');
  clearTimeout(say.t);say.t=setTimeout(()=>t.classList.remove('on'),3200);
}

// ---------- sélections utiles ----------
const movable=f=>!f.err&&!f.lock&&!refused;
const goes=f=>f.on&&!!f.dest&&movable(f)&&f.dest!==f.dir;
const placeOf=f=>goes(f)?f.dest:f.dir;
const chosen=()=>files.filter(goes);
const sum=a=>a.reduce((t,f)=>t+f.size,0);
// « :Images/Voyages » désigne le dossier Images de l'utilisateur, hors du dossier analysé (voir organizer.py).
const inRoot=d=>!d?'À la racine':d[0]===':'?'Votre dossier '+d.slice(1):d;
// Version courte, là où la place manque : une maison à la place de « Votre dossier ».
const HOME='<svg class="home" viewBox="0 0 16 16" width="13" height="13" role="img" aria-label="Votre dossier"><path d="M1.5 8 8 2l6.5 6M3.5 7v7h9V7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg>';
const place=d=>d&&d[0]===':'?HOME+esc(d.slice(1)):esc(inRoot(d));

// ---------- dialogues ----------
function dialog(title,body,actions,{onOpen,onCancel}={}){
  const d=$('#dialog'),back=document.activeElement;
  d.innerHTML=`<h2 id="dlg-t">${esc(title)}</h2><div class="body">${body}</div><div class="acts"></div>`;
  d.setAttribute('aria-labelledby','dlg-t');
  const close=()=>{d.close()};
  for(const [label,fn,main] of actions){
    const b=document.createElement('button');b.type='button';b.textContent=label;b.className=main?'btn go':'btn';
    b.onclick=async()=>{if(!fn||await fn()!==false)if(d.dataset.k===key)close()};
    d.querySelector('.acts').append(b);
  }
  const key=d.dataset.k=String(Math.random());
  d.oncancel=()=>{onCancel&&onCancel()}; // Échap vaut « Annuler »
  d.onclose=()=>{if(back&&back.isConnected)back.focus()};
  if(!d.open)d.showModal();
  d.querySelector('.body').scrollTop=0;
  const focus=d.querySelector('[autofocus]')||d.querySelector('.acts .go')||d.querySelector('.acts button');
  focus&&focus.focus();onOpen&&onOpen(d,close);
  return close;
}
const alertBox=(title,text)=>dialog(title,`<p>${esc(text)}</p>`,[['Fermer']]);
const failList=(items,one,many)=>`<p>${pl(items.length,'fichier')} ${items.length<2?"n'a pas été "+one:"n'ont pas été "+many}.</p><table class="tableau">`+
  items.slice(0,40).map(s=>`<tr><td>${esc(base(s.path))}</td><td>${esc(s.reason)}</td></tr>`).join('')+'</table>'+
  (items.length>40?`<p class="soft">Et ${pl(items.length-40,'autre')}.</p>`:'');

// ---------- scène : chaque fichier est un objet posé au sol (voir scene.js) ----------
const stage=(()=>{
  const canvas=$('#scene'),tip=$('#tip'),MOST=1200;
  let items=[],of=new Map(),shown='',hover=null,fed=0,done=0;
  const topOf=d=>d?d.split('/')[0]:'';
  if(!scene.ok)root.dataset.flat='1';

  // Au-delà de MOST objets, un objet représente plusieurs fichiers de même trajet. Un nom trompeur reste toujours seul.
  function bundle(){
    const pool=view==='dup'?files.filter(f=>f.dup):files,ratio=Math.max(1,Math.ceil(pool.length/MOST)),open=new Map();
    items=[];of=new Map();
    for(const f of pool){
      const to=placeOf(f),kind=f.bad?'b':f.dup&&!f.keep?'d':'',key=`${topOf(f.dir)}|${to}|${kind}|${view==='dup'?f.dup:f.cat}`;
      let it=ratio>1&&!f.bad?open.get(key):null;
      if(!it||it.n>=ratio){it={id:f.id,first:f,n:0,size:0,cat:f.cat,src:topOf(f.dir),to:topOf(to),moves:goes(f),kind,dup:f.dup,ids:[]};open.set(key,it);items.push(it)}
      it.n++;it.size+=f.size;it.ids.push(f.id);of.set(f.id,it.id);
    }
    for(const it of items)it.size/=it.n;
    items.sort((a,b)=>(b.kind==='b')-(a.kind==='b')||(view==='dup'?!!a.kind-!!b.kind:0));
  }
  const CAPTION={
    now:()=>lastUndo&&!chosen().length?"C'est rangé.":'Votre dossier aujourd\'hui.',
    after:()=>chosen().length?"Proposition : rien n'a encore bougé.":'Rien à déplacer pour le moment.',
    dup:()=>items.length?"Une copie flotte : elle n'a pas d'ombre.":'Aucun doublon.'};
  function mark(){
    const has=set=>i=>i.ids.some(id=>set.has(id));
    scene.mark(litCache?has(litCache):null,picked.size?has(picked):null);
  }
  function update(){
    if(root.dataset.state!=='ready')return;
    bundle();shown=view;$('#caption').textContent=CAPTION[view]();lay();
    scene.show(items,view==='now'?i=>i.src:view==='after'?i=>i.to:i=>i.dup,collator.compare,view==='dup');mark();
    canvas.setAttribute('aria-label',`${pl(files.length,'fichier')}, ${pl(chosen().length,'déplacement prévu','déplacements prévus')}. La liste donne le détail.`);
  }
  // La partie de la fenêtre que l'interface laisse libre.
  function lay(){
    const at=$('#hero').getBoundingClientRect();
    if(root.dataset.state==='ready')scene.inset({left:18,right:$('#sheet').offsetWidth+14,top:at.top+Math.max(at.height,156)+6,bottom:innerHeight-$('#views').getBoundingClientRect().top+34});
    else scene.inset({left:20,right:20,top:58,bottom:innerHeight-Math.min(at.top,innerHeight-90)+16});
  }
  scene.onlabels=(list,calm)=>{$('#labels').classList.toggle('calm',!!calm);$('#labels').innerHTML=list.filter(l=>l.w>=38).map(l=>
    `<button type="button" tabindex="-1" data-group="${esc(l.key)}" style="left:${l.x.toFixed(1)}px;top:${l.y.toFixed(1)}px;max-width:${l.w.toFixed(0)}px" title="${esc(inRoot(l.key))}, ${pl(l.n,'fichier')}"><b>${place(l.key)}</b> ${n0(l.n)}</button>`).join('');if(picking)offer()};
  // Les blocs de l'interface sont éclairés par la même lampe : leur ombre s'éloigne d'elle.
  scene.onlight=(x,y)=>{for(const el of document.querySelectorAll('.cast,.hero,#headline,.top')){
    const b=el.getBoundingClientRect();if(!b.width)continue;
    const dx=b.left+b.width/2-x,dy=b.top+b.height/2-y,d=Math.hypot(dx,dy)||1,k=Math.min(1,.35+d/700);
    el.style.setProperty('--dx',(dx/d*k).toFixed(2));el.style.setProperty('--dy',(dy/d*k).toFixed(2))}};
  if(!scene.ok&&!calm.matches)addEventListener('pointermove',e=>scene.onlight(e.clientX,e.clientY)); // sans scène, la lampe est la souris

  canvas.addEventListener('pointermove',e=>{
    const it=root.dataset.state==='ready'?scene.pick(e.clientX,e.clientY):null;
    if(it!==hover){hover=it;canvas.style.cursor=it?'pointer':'';tip.hidden=!it;
      if(it&&picking)tip.textContent=folderOf(it)?`Ranger dans ${inRoot(folderOf(it))}`:'Laisser en place';
      else if(it){const to=it.moves?` ira dans ${inRoot(it.first.dest)}`:'';
        tip.innerHTML=it.n>1?`${pl(it.n,'fichier')} dans ${esc(inRoot(view==='after'?it.to:it.src))}`:reveal(it.first.name)+esc(to)}}
    if(it){tip.style.left=Math.max(4,Math.min(e.clientX+16,innerWidth-tip.offsetWidth-8))+'px';tip.style.top=Math.min(e.clientY+20,innerHeight-40)+'px'}
  });
  canvas.addEventListener('pointerleave',()=>{hover=null;tip.hidden=true});
  const folderOf=it=>view==='after'?it.to:it.src;
  canvas.addEventListener('click',()=>{if(!hover)return;if(picking&&view!=='dup'){const d=folderOf(hover);tip.hidden=true;hover=null;choose(d)}else goTo(hover.first)});
  addEventListener('resize',()=>requestAnimationFrame(lay));

  return {
    update,lay,
    // Filtre ou sélection : mêmes objets, autre éclairage. Autre vue : ils se déplacent.
    redraw(){view!==shown?update():mark()},
    look(f){scene.look(f?of.get(f.id):undefined)},
    theme(dark){scene.theme(dark)},
    welcome(){scene.yield(0);shown='';hover=null;tip.hidden=true;lay();scene.word('SHADOW\nSCAN')},
    scan(){shown='';hover=null;tip.hidden=true;$('#labels').innerHTML='';fed=0;lay();scene.spin(4)},
    // Le compte des fichiers s'écrit en volume, deux fois par seconde au plus.
    feed(n){const t=performance.now();if(t-fed<500)return;fed=t;scene.count(n0(n));scene.spin(3)},
    // Chaque fichier déplacé saute sur place.
    progress(f){
      const moving=items.filter(i=>i.moves),upto=f===null?0:Math.ceil(f*moving.length);
      if(upto>done){const now=new Set(moving.slice(done,upto));scene.hop(i=>now.has(i));scene.spin(3)}done=upto},
  };
})();

// ---------- barre de titre ----------
// L'onglet réagit à ce qui se passe ; le reste de ses humeurs suit l'état de la page (registre.css).
const tab=(()=>{
  const el=$('#tab');let timer;
  function joy(ms=1500){clearTimeout(timer);el.dataset.mood='joy';timer=setTimeout(()=>{delete el.dataset.mood},ms)}
  // Un clignement de temps en temps, sans animation permanente : au repos, rien n'est redessiné.
  (function blink(){setTimeout(()=>{
    if(!document.hidden&&!calm.matches){root.classList.add('blink');setTimeout(()=>root.classList.remove('blink'),130)}blink()},2200+Math.random()*4200)})();
  $('#face').onclick=()=>joy(900);
  return {joy};
})();
// Fenêtre inactive : il dort. Sous Windows, src/titlebar.py le signale ; ailleurs, la page le voit seule.
window.__active=on=>root.toggleAttribute('data-asleep',!on);
addEventListener('focus',()=>__active(true));addEventListener('blur',()=>{if(!settings.titlebar)__active(false)});
function fullSize(){
  const on=Math.abs(innerWidth-screen.availWidth)<4&&Math.abs(innerHeight-screen.availHeight)<4,b=$('[data-win=maximize]');
  root.toggleAttribute('data-full',on);b.title=on?'Rétablir':'Agrandir';b.setAttribute('aria-label',b.title);
}
const windowCommand=name=>api()&&api().window_command(name==='maximize'&&'full'in root.dataset?'restore':name);
document.querySelectorAll('[data-win]').forEach(b=>b.onclick=()=>windowCommand(b.dataset.win));
// Un dialogue ouvert rend la page inerte ; les boutons de la fenêtre, eux, doivent toujours répondre.
$('#dialog').addEventListener('pointerup',e=>{if(e.target!==$('#dialog'))return;
  for(const b of document.querySelectorAll('[data-win]')){const r=b.getBoundingClientRect();if(e.clientX>=r.left&&e.clientX<r.right&&e.clientY>=r.top&&e.clientY<r.bottom)windowCommand(b.dataset.win)}});
addEventListener('resize',fullSize);fullSize();

// ---------- filtre ----------
let litCache=null;
function passes(){
  const words=fold($('#q').value).split(/\s+/).filter(Boolean);
  if(!words.length&&!cat&&!only&&view!=='dup')return null;
  return f=>{
    if(only==='err')return !!f.err;
    if(only==='bad'&&!f.bad)return false;
    if(view==='dup'&&!f.dup)return false;
    if(cat&&f.cat!==cat)return false;
    if(words.length){f.key=f.key||fold(f.name+' '+f.dir);return words.every(w=>f.key.includes(w))}
    return !f.err||!cat;
  };
}

// ---------- liste virtuelle : seules les lignes visibles existent ----------
const ROW=48;
const COMPARE={name:null,size:(a,b)=>a.size-b.size||a.rank-b.rank,date:(a,b)=>a.date<b.date?-1:a.date>b.date?1:a.rank-b.rank};
function buildLines(){
  const was=lines[cursor],same=was&&(l=>was.f?l.f===was.f:l.group&&l.key===was.key);
  const test=passes(),pool=only==='err'?errors:only||cat||view==='dup'?files:files.concat(errors);
  const list=test?pool.filter(test):pool;
  litCache=test?new Set(list.map(f=>f.id)):null;
  lines=[];
  if(view==='dup'&&only!=='err'){
    const groups=new Map(Object.keys(hashes).map(k=>[k,[]]));
    for(const f of list)groups.get(f.dup)?.push(f);
    for(const [k,g] of groups){if(!g.length)continue;
      const all=g.length,size=g[0].size;
      lines.push({group:g,key:k,html:`<b>${pl(all,'exemplaire')}</b> <span class="soft">de ${sz(size)}${all>1?', au contenu identique':''}</span>`});
      g.sort((a,b)=>b.keep-a.keep||a.rank-b.rank).forEach(f=>lines.push({f,flat:true}))}
  }else if(sort.key!=='name'){
    const c=COMPARE[sort.key];list.slice().sort((a,b)=>sort.down?c(b,a):c(a,b)).forEach(f=>lines.push({f,flat:true}));
  }else{
    const groups=new Map(),keyOf=view==='after'?placeOf:f=>f.dir;
    for(const f of list){const k=keyOf(f);let g=groups.get(k);if(!g)groups.set(k,g=[]);g.push(f)}
    const keys=[...groups.keys()].sort((a,b)=>!a?-1:!b?1:collator.compare(a,b));
    for(const k of keys){const g=groups.get(k);if(sort.down)g.reverse();
      const fresh=view==='after'&&k&&!folders.includes(k)&&g.some(goes)?' <span class="plan">nouveau dossier</span>':'';
      lines.push({group:g,key:k,html:`<b>${esc(inRoot(k))}</b> <span class="soft">${pl(g.length,'fichier')}, ${sz(sum(g))}</span>${fresh}`});
      for(const f of g)lines.push({f})}
  }
  // Le repère du clavier suit son fichier ; un fichier qui n'est plus affiché n'est plus sélectionné.
  const at=same?lines.findIndex(same):-1;cursor=at>=0?at:Math.min(cursor,lines.length-1);
  if(picked.size){const here=new Set();for(const l of lines)if(l.f&&picked.has(l.f.id))here.add(l.f.id);picked=here}
}
const tri=g=>{const can=g.filter(f=>movable(f)&&f.dest&&f.dest!==f.dir);if(!can.length)return null;const on=can.filter(f=>f.on).length;return on===0?'false':on===can.length?'true':'mixed'};
const box=(state,label,data)=>state===null?'<span class="gap"></span>':`<button type="button" class="box" tabindex="-1" role="checkbox" aria-checked="${state}" aria-label="${esc(label)}" ${data}></button>`;
function mark(f){
  if(f.err)return '<span>illisible</span>';
  if(f.bad)return '<span class="bad">nom trompeur</span>';
  if(f.dup)return f.keep?'<span>original</span>':'<span class="twin">copie</span>';
  return f.cloud?'<span title="Présent en ligne seulement : non lu, pour ne pas le télécharger">en ligne</span>':'';
}
function destHtml(f){
  if(f.err)return `<span class="stay" title="${esc(f.err)}">${esc(f.err)}</span>`;
  if(f.lock)return `<span class="stay" title="Laissé en place : ${esc(f.lock)}">reste ici (${esc(f.lock)})</span>`;
  if(refused)return '<span class="stay">reste ici</span>';
  if(f.moved&&(!f.dest||f.dest===f.dir))return '<span class="done">déplacé</span>';
  if(!f.dest||f.dest===f.dir)return `<button type="button" tabindex="-1" data-edit="${f.id}">choisir</button>`;
  const by=f.src==='modèle'?'<span class="by">IA</span>':f.src==='manuel'?'<span class="by">vous</span>':'';
  return `<button type="button" tabindex="-1" class="${f.on?'to':'off'}" data-edit="${f.id}" title="${esc(inRoot(f.dest))} : changer la destination">${place(f.dest)}</button>${by}`;
}
function rowHtml(i){
  const l=lines[i],style=`style="top:${i*ROW}px" id="r${i}" aria-rowindex="${i+1}"`;
  if(l.group)return `<div class="row group${i===cursor?' cur':''}" role="row" ${style} data-i="${i}">${box(tri(l.group),'Tout cocher dans ce groupe',`data-group-box="${i}"`)}<span class="title" role="gridcell">${l.html}</span></div>`;
  const f=l.f,can=movable(f)&&f.dest&&f.dest!==f.dir;
  return `<div class="row${f.bad?' deceit':''}${picked.has(f.id)?' sel':''}${i===cursor?' cur':''}" role="row" aria-selected="${picked.has(f.id)}" ${style} data-i="${i}">`+
    box(can?String(f.on):null,`Déplacer ${f.name}`,`data-check="${f.id}"`)+
    `<div class="what" role="gridcell" title="${esc(f.path)}"><div class="name">${nameHtml(f)}</div>`+
    `<div class="meta">${mark(f)}${f.err?'':`<span>${sz(f.size)}</span><span>${day(f.date)}</span>`}${(l.flat||view==='after')&&f.dir?`<span class="in">dans ${esc(f.dir)}</span>`:''}</div></div>`+
    `<div class="dest" role="gridcell">${destHtml(f)}</div></div>`;
}
// Remplace un contenu sans perdre le clavier : le même bouton reprend la main, sinon la liste.
function swap(el,html){
  const a=document.activeElement,had=a&&a!==el&&el.contains(a),
    same=had&&[...a.attributes].filter(x=>x.name.startsWith('data-')).map(x=>`[${x.name}="${CSS.escape(x.value)}"]`).join('');
  el.innerHTML=html;
  if(had)(el.id!=='rows'&&same&&el.querySelector(same)||$('#list')).focus({preventScroll:true});
}
function paint(){
  const el=$('#list'),rows=$('#rows');
  rows.style.height=lines.length*ROW+'px';
  el.setAttribute('aria-rowcount',lines.length);
  $('#head').style.setProperty('--bar',el.offsetWidth-el.clientWidth+'px');
  if(!lines.length){
    swap(rows,`<div class="row empty">${view==='dup'&&!$('#q').value&&!cat?(settings.hash?'Aucun doublon : chaque fichier est unique.':'La recherche de doublons est désactivée dans les réglages.'):'Aucun fichier ne correspond. <button type="button" class="btn link" data-clear>Effacer les filtres</button>'}</div>`);
    return;
  }
  const from=Math.max(0,Math.floor(el.scrollTop/ROW)-8),to=Math.min(lines.length,Math.ceil((el.scrollTop+el.clientHeight)/ROW)+8);
  let html='';for(let i=from;i<to;i++)html+=rowHtml(i);
  swap(rows,html);
  if(cursor>=from&&cursor<to)el.setAttribute('aria-activedescendant','r'+cursor);else el.removeAttribute('aria-activedescendant');
}
let painting=0;
$('#list').addEventListener('scroll',()=>{if(!painting)painting=requestAnimationFrame(()=>{painting=0;paint()})});
new ResizeObserver(()=>paint()).observe($('#list'));

// ---------- rendu ----------
function findings(){
  const bad=files.filter(f=>f.bad).length,groups=Object.keys(hashes).length,
    waste=files.reduce((t,f)=>t+(f.dup&&!f.keep?f.size:0),0);
  const b=(k,cls,text)=>`<button type="button" class="${cls}" data-only="${k}" aria-pressed="${k==='dup'?view==='dup':only===k}">${text}</button>`;
  swap($('#findings'),(bad?b('bad','bad','<span class="eyes" aria-hidden="true"><i></i><i></i></span>'+pl(bad,'nom trompeur','noms trompeurs')):'')+
    (groups?b('dup','',`${sz(waste)} de doublons`):'')+
    (errors.length?b('err','',pl(errors.length,'élément illisible','éléments illisibles')):''));
}
const spare=f=>f.dup&&!f.keep&&movable(f)&&f.dir!=='Doublons'; // copie encore mêlée au reste
function note(){
  const el=$('#note');let html='';
  if(refused)html=`<p>${esc(refused)} Vous pouvez le consulter, mais rien n'y sera déplacé.</p>`;
  else if(view==='dup'){
    const extra=files.filter(spare),aside=extra.filter(f=>f.dest==='Doublons'&&f.on);
    if(extra.length)html=aside.length===extra.length
      ?`<p>${pl(extra.length,'copie ira','copies iront')} dans le dossier Doublons. L'original reste à sa place.</p><button type="button" class="btn" data-aside="0">Ne plus les mettre de côté</button>`
      :`<p>${pl(extra.length,'copie occupe','copies occupent')} ${sz(sum(extra))} en trop. Vous pouvez les réunir dans un dossier Doublons, puis décider.</p><button type="button" class="btn" data-aside="1">Mettre les copies de côté</button>`;
  }
  swap(el,html);el.hidden=!html;
}
function toolbar(){
  $('#place-name').textContent=base(rootPath||settings.folder||'');$('#place-path').textContent=rootPath||settings.folder||'';
  if(root.dataset.state!=='ready')return;
  $('#headline').textContent=`${pl(files.length,'fichier')}, ${sz(sum(files))}`;
  findings();note();
  const cats=new Map();for(const f of files)cats.set(f.cat,(cats.get(f.cat)||0)+f.size);
  $('#cat').innerHTML='<option value="">Tous les types</option>'+[...cats].sort((a,b)=>b[1]-a[1]).map(([c,s])=>`<option value="${esc(c)}" ${c===cat?'selected':''}>${esc(c)} (${sz(s)})</option>`).join('');
  document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.view===view));
  document.querySelectorAll('[data-source]').forEach(b=>{b.setAttribute('aria-pressed',b.dataset.source===planSource);b.disabled=!!busy||!!refused});
  document.querySelectorAll('[data-sort]').forEach(b=>{b.dataset.sort===sort.key&&view!=='dup'?b.setAttribute('aria-sort',sort.down?'descending':'ascending'):b.removeAttribute('aria-sort')});
  $('#model').hidden=planSource!=='llm'||!models.length;$('#model').disabled=!!busy;
  $('#scan').disabled=!!busy;stage.lay();
}
function tally(){
  const go=chosen(),dirs=new Set(go.map(f=>f.dest)).size,all=tri(lines.filter(l=>l.f).map(l=>l.f));
  $('#tally').innerHTML=busy==='apply'?'Déplacement en cours…':busy==='undo'?'Remise en place en cours…':go.length?`<b>${pl(go.length,'fichier ira','fichiers iront')} dans ${pl(dirs,'dossier')}</b> <span class="soft">(${sz(sum(go))}). Rien n'est supprimé ni écrasé.</span>`
    :lastUndo?`<b>${esc(lastUndo.text)}</b>`:'<span class="soft">Cochez des fichiers pour préparer un rangement.</span>';
  $('#apply').textContent=go.length?`Déplacer ${pl(go.length,'fichier')}`:'Déplacer';$('#apply').disabled=!go.length||!!busy;
  $('#undo').hidden=!lastUndo||!!busy;
  const where=$('#where');where.hidden=!!refused||!Object.keys(libraries).length||!!lastUndo&&!go.length;where.disabled=!!busy;where.value=settings.useLibraries?'1':'';
  const a=$('#all');a.style.visibility=all===null?'hidden':'';a.setAttribute('aria-checked',all||'false');
}
// ---------- étiquette : décrit le dossier, ou le fichier choisi, ou demande où le ranger ----------
// Elle reste au même endroit, sur la scène : la liste n'est jamais recouverte.
let picking=null,offer=null; // fichiers dont on choisit le dossier ; offer() : tient à jour les dossiers proposés
function face(on){$('#hero').classList.toggle('file',on);$('#about').hidden=on;$('#card').hidden=!on;stage.lay()}
const CLOSE='<button type="button" class="btn quiet" data-close>Fermer</button>';
function card(){
  if(picking)return;
  const el=$('#card'),sel=[...picked].map(id=>byId.get(id)).filter(Boolean);
  if(!sel.length){swap(el,'');face(false);return}
  if(sel.length>1){
    const can=sel.filter(movable);
    swap(el,CLOSE+`<h3>${pl(sel.length,'fichier sélectionné','fichiers sélectionnés')}</h3><p>${sz(sum(sel))}</p>`+
      (can.length?`<div class="acts"><button type="button" class="btn" data-edit-many>Choisir leur destination</button><button type="button" class="btn quiet" data-on-many="1">Cocher</button><button type="button" class="btn quiet" data-on-many="">Décocher</button></div>`:''));
    face(true);return;
  }
  const f=sel[0],twins=f.dup?files.filter(o=>o.dup===f.dup&&o!==f):[];
  const why=f.err?'':f.lock?`Laissé en place : ${f.lock}.`:refused?'':f.moved&&(!f.dest||f.dest===f.dir)?'Déplacé pendant cette session.':
    f.bad&&!f.dest?"Jamais proposé d'office. Vérifiez d'où il vient avant de l'ouvrir.":!f.dest||f.dest===f.dir?'Déjà à sa place.':
    `${f.on?'Ira dans':'Décoché, proposé dans'} <b>${place(f.dest)}</b>, ${f.src==='manuel'?'choisi par vous':f.src==='modèle'?"proposé par l'IA locale d'après son nom":"d'après son type ou un mot de son nom"}.`;
  swap(el,CLOSE+`<h3>${reveal(f.name)}</h3>`+
    `<p>${f.err?esc(f.err):`${sz(f.size)}, modifié le ${day(f.date)}`}</p><p class="path" title="${esc(f.path)}">\u200e${reveal(f.path)}</p>`+
    (f.bad?`<p class="bad">${esc(f.why)}</p>`:'')+(why?`<p>${why}</p>`:'')+
    (twins.length?`<p title="SHA-256 ${esc(hashes[f.dup])}">Même contenu que ${twins.slice(0,3).map(t=>`<button type="button" class="btn link" data-go="${t.id}">${reveal((t.dir?t.dir+'/':'')+t.name)}</button>`).join(', ')}${twins.length>3?` et ${pl(twins.length-3,'autre')}`:''}</p>`:'')+
    (f.cloud?'<p>En ligne seulement : non lu, pour ne pas le télécharger.</p>':'')+
    '<div class="acts">'+(movable(f)?`<button type="button" class="btn" data-edit="${f.id}">${f.dest&&f.dest!==f.dir?'Changer de destination':'Choisir une destination'}</button>`:'')+
    (f.dup&&!f.keep?`<button type="button" class="btn quiet" data-keep="${f.id}">Garder comme original</button>`:'')+
    `<button type="button" class="btn quiet" data-reveal="${f.id}">Afficher dans le dossier</button><button type="button" class="btn quiet" data-copy="${f.id}">Copier le chemin</button></div>`);
  face(true);
}
// refresh() : tout ; refresh(true) : la sélection ou les coches ont changé, pas la composition des lignes.
function refresh(light){
  toolbar();
  if(!light||view==='after')buildLines();
  paint();tally();card();
}
function changed(){refresh(true);stage.update()}
function state(s){root.dataset.state=s;if(s!=='ready'){picking=null;$('#labels').classList.remove('choose');face(false)}}
function task(text,path,stop){
  $('#task').hidden=!text;if(!text)return;
  $('#task-text').textContent=text;$('#task-path').textContent=path?'\u200e'+path:'';
  if(stop!==undefined){$('#task-stop').hidden=!stop;$('#task-stop').disabled=false;$('#task-stop').onclick=()=>{$('#task-stop').disabled=true;stop&&stop()}}
}

// ---------- actions sur les fichiers ----------
function goTo(f){
  picking=null;$('#labels').classList.remove('choose');
  if(!lines.some(l=>l.f===f)){$('#q').value='';cat='';only='';if(view==='dup'&&!f.dup)view='now';refresh()}
  const i=lines.findIndex(l=>l.f===f);if(i<0)return;
  picked=new Set([f.id]);cursor=i;anchor=f.id;show(i,true);refresh(true);stage.redraw();
}
function show(i,center){
  const el=$('#list'),top=i*ROW,h=el.clientHeight;
  if(center)el.scrollTop=top-h/2;else if(top<el.scrollTop)el.scrollTop=top;else if(top+ROW>el.scrollTop+h)el.scrollTop=top+ROW-h;
}
function setDest(list,dest,src='manuel'){for(const f of list)if(movable(f)){f.dest=dest;f.src=src;f.on=!!dest&&dest!==f.dir}changed()}
function toggle(list,on){for(const f of list)if(movable(f)&&f.dest&&f.dest!==f.dir)f.on=on;changed()}
function checkFolder(v){
  v=v.trim().replace(/\\/g,'/');
  const own=Object.keys(libraries).find(l=>fold(v+'/').startsWith(fold(inRoot(l)+'/'))); // « Votre dossier Images/Voyages »
  if(own){const rest=v.slice(inRoot(own).length+1);if(!rest)return [own,''];const [d,err]=checkFolder(rest);return [err?'':own+'/'+d,err]}
  const clean=v.split('/').map(p=>p.trim()).filter(Boolean);
  if(!clean.length)return ['','Écrivez un nom de dossier.'];
  if(clean.length>2)return ['','Deux niveaux au maximum, par exemple Cours/Réseaux.'];
  if(clean.some(p=>/[<>:"|?*\u0000-\u001f]/.test(p)))return ['','Ces caractères sont interdits : < > : " | ? *'];
  if(clean.some(p=>p.startsWith('.')||p.endsWith('.')))return ['','Un nom de dossier ne commence ni ne finit par un point.'];
  if(clean.some(p=>p.length>40))return ['','40 caractères au maximum par dossier.'];
  return [clean.join('/'),''];
}
// Choisir un dossier : on le désigne au sol, ou on écrit son nom dans l'étiquette.
function editDest(list){
  list=list.filter(movable);if(!list.length)return;
  if(list.length===1&&!picked.has(list[0].id)){picked=new Set([list[0].id]);anchor=list[0].id;refresh(true);stage.redraw()}
  const count=new Map(folders.map(d=>[d,0]));for(const f of files)if(goes(f))count.set(f.dest,(count.get(f.dest)||0)+1);
  const known=[...count.keys()].filter(Boolean).sort((a,b)=>count.get(b)-count.get(a)||collator.compare(a,b)),same=new Set(list.map(f=>f.dest)).size===1?list[0].dest:'';
  picking=list;$('#labels').classList.add('choose');
  const el=$('#card');
  el.innerHTML=`<h3>${list.length>1?`Où ranger ces ${n0(list.length)} fichiers ?`:`Où ranger ${reveal(list[0].name)} ?`}</h3>
    <p id="nd-help">${scene.ok&&view!=='dup'?'Cliquez un dossier au sol, ou écrivez son nom.':'Écrivez le nom du dossier, ou choisissez-le.'}</p>
    <form id="nd-form"><input type="text" id="nd" aria-label="Dossier" aria-describedby="nd-help nd-err" autocomplete="off" spellcheck="false" value="${esc(same?inRoot(same):'')}" placeholder="Cours/Réseaux"><button class="btn">Ranger ici</button></form>
    <p class="bad" id="nd-err" role="alert"></p><div class="chips" id="nd-list"></div>
    <div class="acts"><button type="button" class="btn quiet" data-stay>Laisser en place</button><button type="button" class="btn quiet" data-cancel>Annuler</button></div>`;
  // Un dossier dont le nom se lit en entier au sol n'est pas répété ici, sauf si on cherche.
  const input=$('#nd');let typed=false;
  offer=()=>{const q=fold(input.value.trim()),floor=new Set([...document.querySelectorAll('#labels [data-group]')].filter(b=>b.scrollWidth<=b.clientWidth).map(b=>b.dataset.group));
    $('#nd-list').innerHTML=known.filter(k=>typed&&q?fold(inRoot(k)).includes(q):!floor.has(k)).slice(0,60).map(k=>`<button type="button" data-d="${esc(k)}">${place(k)}</button>`).join('')};
  input.oninput=()=>{typed=true;$('#nd-err').textContent='';offer()};
  $('#nd-form').onsubmit=e=>{e.preventDefault();const [d,err]=checkFolder(input.value);if(err){$('#nd-err').textContent=err;input.focus();return}choose(d)};
  face(true);offer();stage.lay();input.focus();input.select(); // la scène recule selon la hauteur de la liste
}
// Fin du choix. d : dossier ; '' : laisser en place ; undefined : ne rien changer.
function choose(d){
  const list=picking;picking=null;$('#labels').classList.remove('choose');if(!list)return;
  if(d){setDest(list,d);const at=lines.findIndex(l=>l.f===list[0]);if(at>=0)show(at)} // la liste suit le fichier
  else if(d===''){for(const f of list){f.on=false;if(f.src==='manuel')f.dest=''}changed()}
  else card();
  $('#list').focus({preventScroll:true});
}
const putAside=f=>{f.prior=f.prior||[f.dest,f.src,f.on];f.dest='Doublons';f.src='manuel';f.on=true};
const bringBack=f=>{[f.dest,f.src,f.on]=f.prior||['','règle',false];f.prior=null};
function keepThis(f){
  const twins=files.filter(o=>o.dup===f.dup),aside=twins.some(o=>o.dest==='Doublons'&&o.on);
  for(const o of twins){o.keep=o===f;if(o.keep){if(o.dest==='Doublons')bringBack(o)}else if(aside&&spare(o)&&o.dest!=='Doublons')putAside(o)}
  refresh();stage.update();say(`${f.name} est maintenant l'original`);
}
function setAside(on){
  for(const f of files)if(spare(f)){if(on)putAside(f);else if(f.prior)bringBack(f)}
  changed();
}
function copyText(text){
  const done=()=>say('Chemin copié');
  const old=()=>{const t=document.createElement('textarea');t.value=text;t.style.position='fixed';t.style.opacity='0';document.body.append(t);t.select();const ok=document.execCommand('copy');t.remove();ok?done():say("La copie n'a pas fonctionné")};
  navigator.clipboard&&isSecureContext?navigator.clipboard.writeText(text).then(done,old):old();
}
async function revealFile(path){const r=await api()?.reveal(path);if(r&&r.error)alertBox('Dossier introuvable',r.error)}

// ---------- analyse ----------
async function startScan(folder){
  if(!api()){alertBox('Interface hors ligne','Lancez SHADOWSCAN avec : python main.py --web');return}
  if(busy)return;
  // La page change d'état avant de demander : sur un petit dossier, Python a fini avant que sa réponse n'arrive.
  const before={state:root.dataset.state,rootPath,lastUndo,folder:settings.folder},wanted=folder||rootPath||settings.folder;
  busy='scan';rootPath='';lastUndo='';settings.folder=wanted;state('scanning');
  $('#headline').textContent='Lecture du dossier';$('#findings').innerHTML='';toolbar();
  task(base(wanted),'',()=>api().cancel_scan());stage.scan();
  const r=await api().scan(wanted);
  if(!r.error)return;
  busy='';task('');settings.folder=before.folder;rootPath=before.rootPath;lastUndo=before.lastUndo;
  if(before.state==='ready'){state('ready');refresh();stage.update()}else toEmpty();
  alertBox('Analyse impossible',r.error);
}
window.__scanProgress=p=>{
  if(busy!=='scan')return;
  $('#headline').textContent=`${pl(p.count,'fichier lu','fichiers lus')}, ${sz(p.size)}`;
  task(p.hashing===undefined?'Inventaire':`Recherche des doublons, ${n0(Math.round(p.hashing*100))} %`,p.path);
  stage.feed(p.count);
};
window.__scanDone=async p=>{
  if(p.error){busy='';task('');toEmpty();alertBox("L'analyse a échoué",p.error);return}
  const large=p.count>4000;if(large)scene.yield(2);
  let rows=p.files||[];
  for(let i=0;!p.files&&i<p.count;){const part=await api().rows(i);if(!part.length)break;rows=rows.concat(part);i+=part.length}
  rootPath=p.root;settings.folder=p.root;hashes=p.hashes;folders=p.folders||[];libraries=p.libraries||{};refused=p.refused||'';
  files=rows;for(const f of files){f.dest='';f.src='règle';f.on=false;f.moved=false}
  errors=p.errors.map(e=>({...e,size:0,cat:'',dest:'',date:'',dup:''}));
  files.slice().sort((a,b)=>collator.compare(a.name,b.name)).forEach((f,i)=>f.rank=i);files.sort((a,b)=>a.rank-b.rank);
  errors.forEach((e,i)=>e.rank=files.length+i);
  byId=new Map(files.concat(errors).map(f=>[f.id,f]));
  picked=new Set();cursor=anchor=-1;only='';cat='';view='now';fresh=true;$('#q').value='';$('#list').scrollTop=0;
  busy='';task('');state('ready');scene.yield(large?1:0);refresh();stage.update();
  if(p.cancelled)say('Analyse interrompue : résultats partiels');
  if(!files.length&&!errors.length){dialog('Ce dossier est vide',`<p>${esc(rootPath)} ne contient aucun fichier.</p>`,[['Fermer'],['Choisir un autre dossier',()=>{setTimeout(choosePlace)},1]]);return}
  if(!refused)requestPlan();
};

// ---------- plan ----------
async function requestPlan(){
  if(!api()||busy||refused||!files.length)return;
  busy='plan';toolbar();tally();
  if(planSource==='llm')task('Le modèle local lit les noms de fichiers','',()=>api().cancel_plan());
  const r=await api().plan(planSource,model);
  if(!r.error)return;
  busy='';task('');
  if(planSource==='llm'){planSource='rules';alertBox("L'IA locale n'est pas disponible",r.error);requestPlan()}
  else{alertBox('Aucune proposition',r.error);toolbar();tally()}
}
window.__planProgress=p=>{if(busy==='plan'&&planSource==='llm')task(`Le modèle local lit les noms : ${n0(p.done)} sur ${n0(p.total)}`,'')};
window.__planDone=p=>{
  scene.yield(0);busy='';task('');
  if(p.error){toolbar();tally();alertBox('Aucune proposition',p.error);return}
  const got=new Map(p.plan.map(r=>[r[0],r]));
  for(const f of files){
    if(f.src==='manuel'&&f.dest||f.moved)continue;
    const r=got.get(f.id);f.prior=null;
    if(r){f.dest=r[1];f.src=r[2]?'modèle':'règle';f.on=!!r[3]}else{f.dest='';f.on=false}
  }
  // Premier plan d'une analyse : le désordre se range sous vos yeux, sauf si vous êtes déjà en train de regarder autre chose.
  const first=fresh&&chosen().length>0;fresh=false;
  if(first&&calm.matches)view='after';
  refresh();stage.update();
  if(first&&!calm.matches)setTimeout(()=>{
    if(busy||view!=='now'||picked.size||picking||only||cat||$('#q').value||$('#list').scrollTop||$('#dialog').open||root.dataset.state!=='ready')return;
    view='after';refresh();stage.update()},1500);
  if(planSource==='llm'){const n=files.filter(f=>f.src==='modèle').length;say(p.cancelled?'Arrêté : les règles complètent le plan':n?`${pl(n,'document classé','documents classés')} par l'IA, les règles ont suffi pour le reste`:"Les règles ont suffi : aucun nom n'avait besoin de l'IA")}
  if(p.warnings&&p.warnings.length)dialog('À savoir',p.warnings.map(w=>`<p>${esc(w)}</p>`).join(''),[['Fermer']]);
};
function listModels(){
  const roomy=models.filter(m=>!tooBig(m)).sort((a,b)=>b.size-a.size); // à défaut de choix : le plus gros qui tienne en mémoire
  if(!models.some(m=>m.name===model))model=(roomy[0]||models[0]).name;
  $('#model').innerHTML=models.map(m=>`<option value="${esc(m.name)}" ${m.name===model?'selected':''}>${esc(m.name)}${m.size?` (${sz(m.size)})`:''}</option>`).join('');
}
// En mémoire, un modèle prend environ un quart de plus que son fichier.
const tooBig=m=>!!m&&!m.loaded&&memory>0&&m.size*1.25>memory;
function warnMemory(go,back){
  const m=models.find(x=>x.name===model);if(!tooBig(m))return go();
  dialog('Ce modèle risque de ralentir l\'ordinateur',`<p><b>${esc(m.name)}</b> demande environ ${sz(m.size*1.25)} de mémoire, et il en reste ${sz(memory)}.</p><p>Fermez quelques applications, ou choisissez un modèle plus petit.</p>`,
    [['Continuer quand même',()=>{setTimeout(go)}],['Annuler',()=>{setTimeout(back)},1]],{onCancel:back});
}
async function setSource(source){
  if(busy||source===planSource&&source==='rules')return;
  if(source==='llm'){
    task("Recherche d'Ollama",'',null);const r=await api().models();task('');models=r.models;memory=r.memory||0;
    if(!models.length){dialog("L'IA locale n'est pas disponible",r.error
        ?`<p>Ollama ne répond pas (${esc(r.error)}).</p><p>Démarrez Ollama, puis réessayez. En attendant, les règles classent les fichiers par type.</p>`
        :`<p>Ollama fonctionne, mais aucun modèle n'est installé sur cette machine.</p><p>Dans un terminal : <kbd>ollama pull lfm3:1.7b</kbd></p>`,
        [['Garder les règles'],['Réessayer',()=>{setTimeout(()=>setSource('llm'))},1]]);return}
    listModels();
  }
  const go=()=>{planSource=source;api().set_settings(null,null,null,null,model,source);requestPlan()};
  source==='llm'?warnMemory(go,()=>{}):go();
}

$('#where').onchange=async e=>{settings.useLibraries=!!e.target.value;
  await api().set_settings(null,null,null,null,null,null,settings.useLibraries);requestPlan()};

// ---------- application ----------
// Un dossier personnel est montré avec son vrai chemin : il peut être sur un autre disque, ou synchronisé.
function whereIs(d,told){
  const own=Object.keys(libraries).find(l=>d===l||d.startsWith(l+'/'));if(!own||told.has(own))return '';
  told.add(own);
  return `<br><span class="soft">${esc(libraries[own])}${/[\\/]OneDrive/i.test(libraries[own])?', envoyé en ligne par OneDrive':''}</span>`;
}
$('#apply').onclick=()=>{
  if(picking)choose();
  const go=chosen(),dirs=new Map(),told=new Set();for(const f of go){const d=dirs.get(f.dest)||[0,0];d[0]++;d[1]+=f.size;dirs.set(f.dest,d)}
  dialog(`Déplacer ${pl(go.length,'fichier')} ?`,`<table class="tableau counts">${[...dirs].sort((a,b)=>collator.compare(a[0],b[0])).map(([d,[n,s]])=>
    `<tr><td><b>${esc(inRoot(d))}</b>${folders.includes(d)?'':' <span class="plan">nouveau dossier</span>'}${whereIs(d,told)}</td><td>${pl(n,'fichier')}, ${sz(s)}</td></tr>`).join('')}</table>
    <p class="soft">Rien n'est supprimé ni écrasé. Si un nom est déjà pris, le fichier devient «\u00a0nom (1)\u00a0». Vous pourrez tout remettre en place depuis l'historique.</p>`,
    [['Revoir le plan',()=>{view='after';refresh();stage.redraw()}],[`Déplacer ${pl(go.length,'fichier')}`,async()=>{
      busy='apply';stage.progress(0);toolbar();tally();task(`0 sur ${n0(go.length)}`,'',()=>api().cancel_apply());
      const r=await api().apply(go.map(f=>({id:f.id,dest:f.dest})));
      if(r.error)setTimeout(()=>window.__applyDone(r));
    },1]]);
};
window.__applyProgress=p=>{if(busy==='apply'){stage.progress(p.done/p.total);task(`${n0(p.done)} sur ${n0(p.total)}`,'')}};
window.__applyDone=p=>{
  busy='';task('');stage.progress(null);
  if(p.error){toolbar();tally();alertBox('Rangement impossible',p.error);return}
  for(const c of p.changed){const f=byId.get(c.id);Object.assign(f,{path:c.path,name:c.name,dir:c.dir,key:'',on:false,dest:'',moved:true,prior:null});
    if(c.dir&&!folders.includes(c.dir))folders.push(c.dir)}
  const n=p.changed.length;
  if(n)lastUndo={file:p.file,text:`${pl(n,'fichier déplacé','fichiers déplacés')}${p.cancelled?', puis arrêté':''}.`};
  view='now';picked=new Set();cursor=-1;refresh();stage.update();$('#list').focus({preventScroll:true});
  say(pl(n,'fichier déplacé','fichiers déplacés'));if(n)tab.joy();
  if(p.skipped.length)dialog('Certains fichiers sont restés en place',failList(p.skipped,'déplacé','déplacés'),[['Fermer']]);
};
async function undo(file){
  if(busy)return;
  busy='undo';toolbar();tally();task('Remise en place des fichiers','',null);
  const r=await api().undo(file);
  busy='';task('');toolbar();tally();
  if(r.error){setTimeout(()=>alertBox('Annulation impossible',r.error));return}
  lastUndo='';say(`${pl(r.restored,'fichier remis','fichiers remis')} en place`);
  if(r.failed.length)setTimeout(()=>dialog("Certains fichiers n'ont pas pu revenir",failList(r.failed,'remis en place','remis en place'),[['Fermer']]));
  if(root.dataset.state==='ready')startScan();
}
$('#undo').onclick=()=>dialog('Tout remettre en place ?','<p>Chaque fichier de ce rangement retourne à son emplacement d\'origine.</p>',
  [['Garder le rangement'],['Remettre en place',()=>{undo(lastUndo.file)},1]]);
$('#history').onclick=async()=>{
  if(!api())return;const h=(await api().history()).entries;
  const when=s=>{const d=new Date(s);return isNaN(d)?s:d.toLocaleString('fr-FR',{dateStyle:'long',timeStyle:'short'})};
  dialog('Historique des rangements',h.length?`<table class="tableau">${h.map((e,i)=>`<tr><td><b>${esc(when(e.created_at))}</b><br><span class="soft">${pl(e.moved,'fichier')} dans ${esc(e.root)}</span></td><td>${
    e.undone?'annulé':!e.restorable?'fichiers introuvables':`<button type="button" class="btn" data-h="${i}">Remettre ${e.restorable<e.moved?`${n0(e.restorable)} sur ${n0(e.moved)}`:'en place'}</button>`}</td></tr>`).join('')}</table>`
    :'<p>Aucun rangement pour le moment. Chaque rangement apparaîtra ici, avec un bouton pour tout remettre en place, même après avoir fermé SHADOWSCAN.</p>',
    [['Fermer']],{onOpen(d,close){d.onclick=e=>{const b=e.target.closest('[data-h]');if(b&&!busy){d.onclick=null;close();undo(h[+b.dataset.h].file)}}}});
};

// ---------- dossiers, rapports, réglages ----------
function choosePlace(){
  if(busy)return;
  dialog('Quel dossier analyser ?',`<div class="pick">${settings.places.map((p,i)=>`<button type="button" data-p="${i}"><b>${esc(p.label)}</b><span>${esc(p.path)}</span></button>`).join('')}</div>`,
    [['Annuler'],['Choisir un autre dossier',()=>{setTimeout(browse)},1]],
    {onOpen(d,close){d.querySelector('.pick').onclick=e=>{const b=e.target.closest('[data-p]');if(b){close();startScan(settings.places[+b.dataset.p].path)}}}});
}
async function browse(){const p=api()&&await api().choose_folder();if(p)startScan(p)}
function toEmpty(){
  state('empty');$('#headline').textContent='Quel dossier mettre en ordre ?';$('#findings').innerHTML='';
  const places=settings.places.slice(),last=settings.folder;
  if(last&&!places.some(p=>p.path.toLowerCase()===last.toLowerCase()))places.unshift({label:base(last),path:last});
  $('#places').innerHTML=places.map(p=>`<button type="button" class="cast" data-place="${esc(p.path)}"><b>${esc(p.label)}</b><span>${esc(p.path)}</span></button>`).join('')+
    '<button type="button" class="cast" data-place=""><b>Un autre dossier</b><span>Parcourir l\'ordinateur</span></button>';
  requestAnimationFrame(()=>{if(root.dataset.state==='empty')stage.welcome()});
}
$('#places').onclick=e=>{const b=e.target.closest('[data-place]');if(b)b.dataset.place?startScan(b.dataset.place):browse()};
$('#place').onclick=choosePlace;$('#scan').onclick=()=>startScan();
$('#export').onclick=()=>dialog('Exporter les rapports',`<p>Inventaire, doublons, noms trompeurs, erreurs et résumé (CSV et JSON) seront écrits dans :</p><p><b>${esc(settings.output)}</b></p>`,
  [['Annuler'],['Exporter',async()=>{const r=await api().export_reports();
    setTimeout(()=>r.error?alertBox('Export impossible',r.error):dialog('Rapports exportés',`<p>Ils sont dans <b>${esc(r.output)}</b>.</p>`,[['Fermer'],['Ouvrir le dossier',()=>{revealFile(r.output)},1]]))},1]]);
$('#settings').onclick=()=>dialog('Réglages',
  `<label for="s-theme">Thème</label><select id="s-theme">${[['auto',"Comme l'ordinateur"],['light','Clair'],['dark','Sombre']].map(([v,t])=>`<option value="${v}" ${prefs.theme===v?'selected':''}>${t}</option>`).join('')}</select>
   <label class="check"><input type="checkbox" id="s-accent" ${prefs.system_accent?'checked':''}><span>Reprendre la couleur de l'ordinateur<small>Pour le bouton principal et les destinations prévues.</small></span></label>
   <label class="check"><input type="checkbox" id="s-hash" ${settings.hash?'checked':''}><span>Rechercher les doublons<small>Compare le contenu des fichiers de même taille. S'applique à la prochaine analyse.</small></span></label>
   <label class="check"><input type="checkbox" id="s-rec" ${settings.recursive?'checked':''}><span>Ranger aussi les sous-dossiers<small>Sort les fichiers de leurs sous-dossiers pour les classer. Les projets (.git, package.json…) ne sont jamais touchés.</small></span></label>
   <label for="s-out">Dossier des rapports et de l'historique</label><div class="pair"><input type="text" id="s-out" value="${esc(settings.output)}" spellcheck="false"><button type="button" class="btn" id="s-browse">Parcourir</button></div>
   <label for="s-url">Adresse d'Ollama</label><input type="text" id="s-url" value="${esc(settings.url)}" spellcheck="false"><small class="help">Uniquement sur cette machine : les noms de fichiers ne la quittent jamais.</small>
   <p class="err" id="s-err" role="alert"></p>
   <p class="help">Clavier : <kbd>/</kbd> filtrer, <kbd>↑</kbd> <kbd>↓</kbd> parcourir, <kbd>Espace</kbd> cocher, <kbd>Entrée</kbd> changer la destination, <kbd>F5</kbd> relancer l'analyse. SHADOWSCAN ${esc(settings.version||'')}</p>`,
  [['Annuler'],['Enregistrer',async()=>{
    const rec=$('#s-rec').checked,again=rec!==settings.recursive,theme=$('#s-theme').value,accent=$('#s-accent').checked;
    const r=await api().set_settings($('#s-url').value,$('#s-out').value,$('#s-hash').checked,rec);
    if(r.error){$('#s-err').textContent=r.error;$('#s-url').focus();return false}
    const here=settings.folder;settings=r;settings.folder=here||r.folder;prefs=await api().set_prefs(theme,accent);applyTheme();say('Réglages enregistrés');
    if(again&&root.dataset.state==='ready')requestPlan();
  },1]],{onOpen(){$('#s-browse').onclick=async()=>{const p=await api().choose_output();if(p)$('#s-out').value=p}}});

// ---------- thème ----------
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const lum=h=>{const [r,g,b]=rgb(h).map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4});return .2126*r+.7152*g+.0722*b};
const contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const mix=(h,to,k)=>'#'+rgb(h).map((v,i)=>Math.round(v+(rgb(to)[i]-v)*k).toString(16).padStart(2,'0')).join('');
function applyTheme(){
  const dark=prefs.theme==='dark'||prefs.theme==='auto'&&(system.theme?system.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches);
  root.dataset.theme=dark?'dark':'light';
  const label=`Thème : ${({auto:"comme l'ordinateur",light:'clair',dark:'sombre'})[prefs.theme]}`;$('#theme').title=label;$('#theme').setAttribute('aria-label',label);
  for(const v of ['--go','--on-go','--plan'])root.style.removeProperty(v);
  if(prefs.system_accent&&/^#[0-9a-f]{6}$/i.test(system.accent||'')){
    const sheet=getComputedStyle(root).getPropertyValue('--paper').trim();let text=system.accent;
    for(let i=0;i<20&&contrast(text,sheet)<4.6;i++)text=mix(text,dark?'#ffffff':'#000000',.12);
    root.style.setProperty('--go',text);root.style.setProperty('--plan',text);
    root.style.setProperty('--on-go',contrast(text,'#21182f')>contrast(text,'#ffffff')?'#21182f':'#ffffff');
  }
  stage.theme(root.dataset.theme==='dark');
}
$('#theme').onclick=async()=>{prefs.theme={auto:'light',light:'dark',dark:'auto'}[prefs.theme];applyTheme();say($('#theme').title);if(api())prefs=await api().set_prefs(prefs.theme,prefs.system_accent)};
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>applyTheme());

// ---------- souris ----------
$('#list').addEventListener('click',e=>{
  const row=e.target.closest('.row');if(!row)return;
  const t=e.target.closest('button'),i=+row.dataset.i,l=lines[i];
  if(t&&'clear'in t.dataset){$('#q').value='';cat='';only='';refresh();stage.redraw();return}
  if(!l)return;
  if(t&&t.dataset.check){const f=byId.get(+t.dataset.check);cursor=i;toggle(picked.has(f.id)&&picked.size>1?[...picked].map(id=>byId.get(id)):[f],!f.on);return}
  if(t&&t.dataset.groupBox){cursor=i;toggle(l.group,tri(l.group)!=='true');return}
  if(t&&t.dataset.edit){const f=byId.get(+t.dataset.edit);cursor=i;editDest(picked.has(f.id)?[...picked].map(id=>byId.get(id)):[f]);return}
  if(l.group){cursor=i;paint();return}
  select(i,e.shiftKey,e.ctrlKey||e.metaKey);
});
$('#list').addEventListener('dblclick',e=>{const row=e.target.closest('.row');if(row&&!e.target.closest('button')){const l=lines[+row.dataset.i];l&&l.f&&revealFile(l.f.path)}});
function select(i,range,add){
  const l=lines[i];if(!l)return;
  picking=null;$('#labels').classList.remove('choose');
  const from=range?lines.findIndex(x=>x.f&&x.f.id===anchor):-1; // le point de départ est un fichier, pas une ligne : la liste a pu changer
  if(from>=0){picked=new Set();for(let k=Math.min(i,from);k<=Math.max(i,from);k++)if(lines[k].f)picked.add(lines[k].f.id)}
  else{if(add&&l.f)picked.has(l.f.id)?picked.delete(l.f.id):picked.add(l.f.id);else picked=new Set(l.f?[l.f.id]:[]);anchor=l.f?l.f.id:-1}
  cursor=i;show(i);refresh(true);stage.redraw();if(l.f)stage.look(l.f);
}
// La lampe va vers le fichier survolé dans la liste.
$('#list').addEventListener('pointerover',e=>{const i=e.target.closest('.row')?.dataset.i,l=i===undefined?null:lines[+i];if(l&&l.f)stage.look(l.f)});
$('#list').addEventListener('pointerleave',()=>stage.look(null));
$('#card').addEventListener('click',e=>{
  const t=e.target.closest('button');if(!t)return;const d=t.dataset,sel=[...picked].map(id=>byId.get(id));
  if(picking){if(d.d)choose(d.d);else if('stay'in d)choose('');else if('cancel'in d)choose();return}
  if('close'in d){picked=new Set();refresh(true);stage.redraw();$('#list').focus()}
  else if(d.edit)editDest([byId.get(+d.edit)]);else if('editMany'in d)editDest(sel);else if('onMany'in d)toggle(sel,!!d.onMany);
  else if(d.keep)keepThis(byId.get(+d.keep));else if(d.reveal)revealFile(byId.get(+d.reveal).path);
  else if(d.copy)copyText(byId.get(+d.copy).path);else if(d.go)goTo(byId.get(+d.go));
});
$('#findings').addEventListener('click',e=>{const k=e.target.closest('button')?.dataset.only;if(!k)return;
  if(k==='dup'){view=view==='dup'?'now':'dup';only=''}else{only=only===k?'':k;if(view==='dup')view='now'}
  cat='';cursor=-1;$('#list').scrollTop=0;refresh();stage.redraw()});
$('#note').addEventListener('click',e=>{const d=e.target.closest('button')?.dataset;if(d&&'aside'in d)setAside(d.aside==='1')});
$('#labels').addEventListener('click',e=>{const b=e.target.closest('[data-group]');if(!b)return;
  if(picking){choose(b.dataset.group);return}
  if(sort.key!=='name'){sort={key:'name',down:false};refresh()}
  const i=lines.findIndex(l=>l.group&&(l.key===b.dataset.group||(b.dataset.group&&(l.key||'').startsWith(b.dataset.group+'/'))));if(i>=0){$('#list').scrollTop=i*ROW;cursor=i;paint()}});
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=b.dataset.view;only='';cursor=-1;$('#list').scrollTop=0;refresh();stage.redraw()});
document.querySelectorAll('[data-source]').forEach(b=>b.onclick=()=>setSource(b.dataset.source));
document.querySelectorAll('[data-sort]').forEach(b=>b.onclick=()=>{const k=b.dataset.sort;if(view==='dup')view='now';
  sort=sort.key===k?(sort.down===(k!=='name')?{key:k,down:!sort.down}:{key:'name',down:false}):{key:k,down:k!=='name'};$('#list').scrollTop=0;refresh();stage.redraw()});
$('#all').onclick=()=>{const l=lines.filter(l=>l.f).map(l=>l.f);toggle(l,tri(l)!=='true')};
$('#cat').onchange=e=>{cat=e.target.value;$('#list').scrollTop=0;refresh();stage.redraw()};
$('#model').onchange=e=>{const before=model;model=e.target.value;
  warnMemory(()=>{api().set_settings(null,null,null,null,model,'llm');requestPlan()},()=>{model=before;listModels()})};
$('#q').oninput=()=>{clearTimeout(refresh.t);refresh.t=setTimeout(()=>{$('#list').scrollTop=0;cursor=-1;refresh();stage.redraw()},files.length>5000?140:0)};

// ---------- clavier ----------
// Une touche agit sur la sélection si le repère en fait partie, sinon sur la ligne du repère.
const target=l=>l.group||(picked.has(l.f.id)?[...picked].map(id=>byId.get(id)):[l.f]);
document.addEventListener('keydown',e=>{
  if($('#dialog').open)return;
  if(e.key==='F5'){e.preventDefault();if(root.dataset.state==='ready')startScan();return}
  if(root.dataset.state!=='ready')return;
  const q=$('#q');
  if(e.target===q){if(e.key==='Escape'){q.value='';refresh();stage.redraw();$('#list').focus()}else if(e.key==='ArrowDown'||e.key==='Enter'){e.preventDefault();$('#list').focus();select(lines.findIndex(l=>l.f))}return}
  if(picking&&e.key==='Escape'){e.preventDefault();choose();return}
  if(e.target.matches('input'))return; // on écrit un nom de dossier : « / » en fait partie
  if(e.key==='/'||(e.ctrlKey&&e.key.toLowerCase()==='f')){e.preventDefault();q.focus();q.select();return}
  if(e.key==='Escape'&&picked.size){picked=new Set();refresh(true);stage.redraw();return}
  if(e.target!==$('#list'))return;
  const page=Math.max(1,Math.floor($('#list').clientHeight/ROW)-1),step={ArrowDown:1,ArrowUp:-1,PageDown:page,PageUp:-page,Home:-1e9,End:1e9}[e.key];
  if(step){e.preventDefault();if(lines.length)select(Math.max(0,Math.min(lines.length-1,cursor+step)),e.shiftKey);return}
  const l=lines[cursor];
  if(e.ctrlKey&&e.key.toLowerCase()==='a'){e.preventDefault();picked=new Set(lines.filter(x=>x.f).map(x=>x.f.id));refresh(true);stage.redraw()}
  else if(e.key===' '){e.preventDefault();if(!l)return;const list=target(l);toggle(list,tri(list)!=='true')}
  else if(e.key==='Enter'){e.preventDefault();if(l)editDest(target(l))}
});

// ---------- démarrage ----------
let started=false;
async function boot(){
  if(started||!api()||!api().initial)return;started=true;
  settings=await api().initial();prefs=settings.prefs;system=settings.system;model=settings.model||'';
  if(!settings.titlebar)delete root.dataset.titlebar;
  applyTheme();toEmpty();
  if(settings.autoscan)startScan();
  if(settings.source==='llm'){const r=await api().models();models=r.models;memory=r.memory||0;
    if(models.length&&busy!=='plan'){listModels();planSource='llm';if(root.dataset.state==='ready'&&!busy)requestPlan();else toolbar()}}
}
window.addEventListener('pywebviewready',boot);
applyTheme();toEmpty();boot();
