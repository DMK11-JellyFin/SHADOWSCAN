// SHADOWSCAN : la scène. Chaque fichier est un objet posé au sol, la souris tient trois lampes de couleur.
// Ensemble elles donnent du blanc ; là où un objet en cache une, son ombre prend la couleur des deux autres.
// Un nom trompeur est trahi par son ombre, noire et vivante. Une copie n'a pas d'ombre.
'use strict';
const scene=(()=>{
  const canvas=document.querySelector('#scene');
  const gl=canvas.getContext('webgl2',{antialias:true,alpha:false,powerPreference:'low-power'});
  const still=matchMedia('(prefers-reduced-motion: reduce)');
  const MAX=1500,FLOATS=12,JITTER=4,LAMP_Z=5.2,FOV=.42,TILTS={word:1.36,count:1.36,beast:1.36,files:.95};
  const none=()=>{};
  const off={ok:false,word:none,count:none,show:none,mark:none,look:none,theme:none,inset:none,stretch:none,pick:()=>null,hop:none,spin:none,yield:none,poke:none,tame:none,onlabels:none,onplace:none,onlight:none,onplay:none};
  if(!gl)return off;

  // ---------- nuanceurs ----------
  const HEAD=`#version 300 es
precision highp float;
uniform vec3 uEye;uniform vec2 uTilt;uniform vec4 uProj,uNear;uniform float uTime;`;
  const PROJ=`
vec4 proj(vec3 p){vec3 q=p-uEye;float Z=q.y*uTilt.x-q.z*uTilt.y,Y=q.y*uTilt.y+q.z*uTilt.x;
  return vec4(q.x*uProj.x+uProj.z*Z,Y*uProj.y+uProj.w*Z,(Z*301.-600.)/299.,Z);}`;
  const TILE=HEAD+`
layout(location=0) in vec3 aPos;layout(location=1) in vec3 aNor;
layout(location=2) in vec4 iA;layout(location=3) in vec4 iB;layout(location=4) in vec4 iC;`+PROJ+`
vec3 world(out vec3 n){float c=cos(iA.w),s=sin(iA.w),d=distance(iA.xy,uNear.xy);mat2 r=mat2(c,s,-s,c);
  vec3 v=aPos*vec3(iB.xy,iB.z*(1.+uNear.z*exp(-d*d/uNear.w)));n=vec3(r*aNor.xy,aNor.z);return vec3(r*v.xy,v.z)+iA.xyz;}`;
  const LIGHT=`
uniform vec3 uL[3],uC[3],uAmb,uFar,uFall;uniform float uNight;
vec3 fall(vec3 l,vec3 p){vec3 d=l-p,f=1./(1.+dot(d.xy,d.xy)/(uFall*uFall));return mix(f,f*f*1.3,uNight);}
vec3 far(vec3 p){vec2 d=(uL[0].xy+uL[1].xy+uL[2].xy)/3.-p.xy;return uAmb+uFar*(1.-1./(1.+dot(d,d)/140.));}
vec3 tone(vec3 c){c=c/(1.+max(max(c.r,max(c.g,c.b))-.86,0.));return pow(clamp(c,0.,1.),vec3(1./2.2));}
float grain(vec2 p){return fract(sin(dot(floor(p),vec2(12.9898,78.233)))*43758.5453);}`;
  function program(vs,fs){
    const p=gl.createProgram();
    for(const [type,src] of [[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]]){
      const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);
      if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));gl.attachShader(p,s)}
    gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));
    const u={};for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++){const n=gl.getActiveUniform(p,i).name;u[n.replace('[0]','')]=gl.getUniformLocation(p,n)}
    return {p,u};
  }
  const OUT=`#version 300 es
precision highp float;out vec4 o;`;
  const tileP=()=>program(TILE+`
out vec3 vP,vN;out vec4 vC;out float vGhost,vLow;
void main(){vec3 n;vP=world(n);vN=n;vC=iC;vGhost=iB.w;vLow=aPos.z*iB.z;gl_Position=proj(vP);}`,OUT+LIGHT+`
in vec3 vP,vN;in vec4 vC;in float vGhost,vLow;
void main(){vec3 n=normalize(vN),c=far(vP)*(.8+.45*n.z)+vec3(.05,.045,.06)*(1.-n.z);
  for(int i=0;i<3;i++){float w=dot(n,normalize(uL[i]-vP));c+=uC[i]*fall(uL[i],vP)*mix(pow(max(w*.5+.56,0.),3.2)*1.25,1.2*smoothstep(-.1,.35,w),n.z);}
  c*=vC.rgb*mix(.5,1.,smoothstep(0.,.6,vLow));c+=vC.rgb*vC.a;
  o=vec4(tone(c),mix(1.,.42,step(.5,vGhost)));}`);
  const shadeP=()=>program(TILE+`
uniform vec3 uLamp;
void main(){vec3 n,p=world(n);float z=min(max(p.z,0.),uLamp.z*.86)*max(0.,1.-iB.w*4.);
  gl_Position=iB.w>.5||iB.z<.02?vec4(2.,2.,2.,1.):proj(vec3(uLamp.xy+(p.xy-uLamp.xy)*uLamp.z/(uLamp.z-z),0.));}`,OUT+`void main(){o=vec4(1.);}`);
  const beastP=()=>program(HEAD+`
layout(location=0) in vec3 aPos;layout(location=2) in vec4 iA;layout(location=3) in vec4 iB;uniform vec3 uLamp;uniform float uBlink;`+PROJ+`
void main(){vec2 away=iA.xy-uLamp.xy;float d=max(length(away),.001),v=aPos.y,t=uTime+iA.x*3.;away/=d;
  float u=aPos.x+sin(t*1.7+v*1.9)*.07*v+aPos.z*sin(t*2.6)*.16;v+=aPos.z*sin(t*2.6+1.)*.22;
  if(uBlink>=0.)v=2.1+(v-2.1)*uBlink;
  float len=v*clamp(d/3.4,.55,1.5)*iB.x,wide=u*iB.x*(1.+v*.13);
  gl_Position=proj(vec3(iA.xy+away*len+vec2(-away.y,away.x)*wide,0.));}`,OUT+`uniform float uBlink;uniform vec4 uGlow;void main(){o=uBlink>=0.?uGlow:vec4(1.);}`);
  const floorP=()=>program(`#version 300 es
void main(){vec2 p=vec2(gl_VertexID%2,gl_VertexID/2)*4.-1.;gl_Position=vec4(p,1.,1.);}`,HEAD.replace('#version 300 es\n','#version 300 es\n')+`out vec4 o;`+LIGHT+`
uniform sampler2D uS[3];uniform vec4 uView;uniform vec2 uPart;uniform vec3 uFloor;
float shade(sampler2D s,vec2 uv,vec2 px){vec4 t=texture(s,uv)*2.+texture(s,uv+px)+texture(s,uv-px)+texture(s,uv+px*vec2(-1.,1.))+texture(s,uv+px*vec2(1.,-1.));return dot(t,vec4(1./24.));}
void main(){vec2 uv=(gl_FragCoord.xy-uView.xy)/uView.zw,n=uv*2.-1.,px=2.2/uView.zw*uPart;uv*=uPart;
  vec3 d=vec3((n.x-uProj.z)/uProj.x,0.,0.);float y=(n.y-uProj.w)/uProj.y;d.y=y*uTilt.y+uTilt.x;d.z=y*uTilt.x-uTilt.y;
  vec3 p=uEye+d*(-uEye.z/d.z);
  float k=grain(gl_FragCoord.xy)-.5;px*=1.+k;
  vec3 c=far(p)+uC[0]*fall(uL[0],p)*(1.-shade(uS[0],uv,px))+uC[1]*fall(uL[1],p)*(1.-shade(uS[1],uv,px))+uC[2]*fall(uL[2],p)*(1.-shade(uS[2],uv,px));
  o=vec4(tone(c*uFloor)+k*.014,1.);}`);

  // ---------- formes ----------
  function buffer(data,usage=gl.STATIC_DRAW){const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,data,usage);return b}
  const box=[];
  for(const [n,a,b] of [[[0,0,1],[1,0,0],[0,1,0]],[[1,0,0],[0,1,0],[0,0,1]],[[-1,0,0],[0,-1,0],[0,0,1]],[[0,1,0],[-1,0,0],[0,0,1]],[[0,-1,0],[1,0,0],[0,0,1]]])
    for(const [s,t] of [[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]]){const p=[0,1,2].map(i=>(n[i]+a[i]*s+b[i]*t)*.5);box.push(p[0],p[1],p[2]+.5,...n)}
  // La créature : un corps, des cornes, deux bras griffus. Troisième valeur : mobilité (les mains bougent plus).
  const beast=[],eyes=[],poly=(out,pts)=>{for(let i=1;i<pts.length-1;i++)for(const p of [pts[0],pts[i],pts[i+1]])out.push(p[0],p[1],p[2]||0)};
  poly(beast,[[-.34,0],[.34,0],[.5,.9],[.62,1.5],[.3,1.86],[-.3,1.86],[-.62,1.5],[-.5,.9]]);
  poly(beast,Array.from({length:14},(_,i)=>[Math.cos(i/14*6.283)*.43,2.06+Math.sin(i/14*6.283)*.4]));
  for(const m of [-1,1]){
    poly(beast,[[m*.4,2.1],[m*.1,2.42],[m*.34,2.72],[m*.62,3.05]]);
    poly(beast,[[m*.5,1.66],[m*.6,1.28],[m*1.12,1.22,.4],[m*1.1,1.5,.4]]);
    poly(beast,[[m*.94,1.3,.4],[m*1.2,1.24,.4],[m*1.42,2.02,1],[m*1.14,2.06,1]]);
    for(const [a,l] of [[-.5,.5],[-.12,.68],[.26,.66],[.66,.48]]){const x=m*(1.28+a*.24),y=2.02;poly(beast,[[x-.075,y,1],[x+.075,y,1],[x+m*Math.sin(a)*l,y+Math.cos(a)*l,1.25]])}
    poly(eyes,[[m*.07,2.03],[m*.2,1.98],[m*.32,2.2],[m*.2,2.14]]);
  }
  // Un chat assis : son ombre à lui, pour qui saura le trouver.
  const cat=[],catEyes=[],oval=(x,y,a,b,n=18)=>Array.from({length:n},(_,i)=>[x+Math.cos(i/n*6.283)*a,y+Math.sin(i/n*6.283)*b]);
  poly(cat,[[-.62,0],[.62,0],[.7,.42],[.6,.95],[.4,1.45],[-.4,1.45],[-.6,.95],[-.7,.42]]);poly(cat,oval(0,1.92,.64,.52));
  for(let i=0;i<9;i++){const at=k=>{const a=-1.5+k*.36,r=.62,w=.13-.007*k;return [[.78+Math.cos(a)*(r-w),.66+Math.sin(a)*(r-w),k*.11],[.78+Math.cos(a)*(r+w),.66+Math.sin(a)*(r+w),k*.11]]},[p,q]=at(i),[r,s]=at(i+1);poly(cat,[p,q,s,r])}
  for(const m of [-1,1]){
    poly(cat,[[m*.62,1.98],[m*.6,2.78],[m*.1,2.36]]);
    for(const y of [1.62,1.76,1.9])poly(cat,[[m*.5,y-.03],[m*.5,y+.03],[m*1.12,y+(y-1.76)*1.1]]);
    for(const e of [-1,1])poly(catEyes,[[m*.27+e*.035,1.8],[m*.27+e*.17,1.98],[m*.27+e*.035,2.14]]);
  }
  const vao=(mesh,withNormals)=>{
    const v=gl.createVertexArray();gl.bindVertexArray(v);gl.bindBuffer(gl.ARRAY_BUFFER,mesh);const s=withNormals?24:12;
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,s,0);
    if(withNormals){gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,3,gl.FLOAT,false,s,12)}
    return v;
  };
  const data=new Float32Array(MAX*FLOATS),liars=new Float32Array(64*FLOATS);
  const instanced=(v,b)=>{gl.bindVertexArray(v);gl.bindBuffer(gl.ARRAY_BUFFER,b);for(let i=0;i<3;i++){gl.enableVertexAttribArray(2+i);gl.vertexAttribPointer(2+i,4,gl.FLOAT,false,FLOATS*4,i*16);gl.vertexAttribDivisor(2+i,1)}return v};
  // Tout ce qui vit dans la carte graphique. Refait si Windows la reprend (sortie de veille, pilote relancé).
  let g=null;
  function build(){
    g={tile:tileP(),shade:shadeP(),beast:beastP(),floor:floorP(),tiles:buffer(data,gl.DYNAMIC_DRAW),liars:buffer(liars,gl.DYNAMIC_DRAW),empty:gl.createVertexArray(),
      shades:[0,1,2].map(()=>({t:gl.createTexture(),f:gl.createFramebuffer()}))};
    g.tileV=instanced(vao(buffer(new Float32Array(box)),true),g.tiles);
    g.beastV=instanced(vao(buffer(new Float32Array(beast))),g.liars);g.eyesV=instanced(vao(buffer(new Float32Array(eyes))),g.liars);
    g.catV=instanced(vao(buffer(new Float32Array(cat))),g.liars);g.catEyesV=instanced(vao(buffer(new Float32Array(catEyes))),g.liars);
  }

  // ---------- caméra ----------
  let W=1,H=1,scale=1,cam=null,goal=null,inset={top:0,right:0,bottom:0,left:0},field=null;
  const K=1/Math.tan(FOV/2),lens=(D,tilt,ox,oy)=>{const ct=Math.cos(tilt),st=Math.sin(tilt);return {D,tilt,ox,oy,ct,st,eye:[0,-D*ct,D*st],kx:K*H/W,ky:K}};
  // Vue visée pour le mode en cours : la partie libre de la fenêtre (hors panneau) montre toujours la même hauteur de sol.
  function aim(){
    const free=(W-inset.left-inset.right)/H;
    goal=lens(Math.max(33,40/Math.max(.9,free)),TILTS[mode]||TILTS.files,(inset.left-inset.right)/W,(inset.bottom-inset.top)/H);
    if(!cam||still.matches)cam=goal;
    const at=(x,y)=>ground(x,y,0,goal),l=inset.left,r=W-inset.right,low=at(l,H-inset.bottom),lowR=at(r,H-inset.bottom),top=at(l,inset.top);
    field={x:(low[0]+lowR[0])/2,w:lowR[0]-low[0],y0:low[1],y1:top[1]};
  }
  // Tant qu'on étire la fenêtre (`fluid`), refaire les images de la carte graphique à chaque taille coûterait trop cher :
  // la toile prend une fois la taille de l'écran, un peu moins fine, et seule la part visible (`part`) est dessinée.
  let fluid=false,part=[1,1],fresh=false;
  function resize(){
    if(!g||!innerWidth||!innerHeight)return;
    W=innerWidth;H=innerHeight;const d=Math.min(devicePixelRatio||1,1.5)*scale*(fluid?.5:1);
    let w=Math.round(W*d),h=Math.round(H*d);part=[w,h];
    if(fluid){const s=window.screen;w=Math.max(w,Math.round(s.width*d));h=Math.max(h,Math.round(s.height*d))}
    if(canvas.width!==w||canvas.height!==h||!g.sized){g.sized=fresh=true;
      canvas.width=w;canvas.height=h;canvas.style.width=fluid?w/d+'px':'';canvas.style.height=fluid?h/d+'px':'';
      for(const s of g.shades){gl.bindTexture(gl.TEXTURE_2D,s.t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,w>>1,h>>1,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
        for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);
        gl.bindFramebuffer(gl.FRAMEBUFFER,s.f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,s.t,0)}
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
    }
    if(cam)cam=lens(cam.D,cam.tilt,cam.ox,cam.oy);aim();if(fluid)cam=goal;
  }
  function ground(px,py,z=0,c=cam){
    const X=(px/W*2-1-c.ox)/c.kx,Y=(1-py/H*2-c.oy)/c.ky,dy=Y*c.st+c.ct,dz=Y*c.ct-c.st,s=(z-c.eye[2])/dz;
    return [c.eye[0]+X*s,c.eye[1]+dy*s];
  }
  function screen(x,y,z=0,c=cam){
    const qx=x-c.eye[0],qy=y-c.eye[1],qz=z-c.eye[2],Z=qy*c.ct-qz*c.st,Y=qy*c.st+qz*c.ct;
    return [((qx*c.kx/Z+c.ox)+1)/2*W,(1-(Y*c.ky/Z+c.oy))/2*H];
  }

  // ---------- objets et mouvements ----------
  let tiles=new Map(),order=[],labels=[],mode='',hot=null,api={ok:true,onlabels:none,onplace:none,onlight:none,onplay:none};
  const rnd=seed=>{let s=(seed*2654435761+1)>>>0;return ()=>((s=Math.imul(s^s>>>15,2246822519)+0x9e3779b9>>>0)/4294967296)};
  // Le type donne la silhouette, la taille donne la hauteur : un gros fichier fait de l'ombre aux autres.
  const SHAPE={Documents:[.66,.2],Tableurs:[.66,.3],Images:[.82,.14],'Vidéos':[1,.34],Audio:[.24,.24],Archives:[.62,.62],Programmes:[.5,.5],Code:[.5,.16]};
  const tall=size=>Math.min(3.3,.34+.2*Math.log2(1+size/98304));
  const ease=k=>k<.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2;
  function send(t,to,delay,dur,hop){
    const quiet=still.matches;hop=quiet?0:hop;delay=quiet?0:delay;dur=quiet?.001:dur;
    t.a=t.now?{...t.now}:{...to,sc:0};t.b=to;t.t0=time+delay;t.dur=dur;t.hop=hop;t.live=true;
    let turn=(to.r-t.a.r)%6.2832;if(turn>3.1416)turn-=6.2832;if(turn<-3.1416)turn+=6.2832;t.b.r=t.a.r+turn;
  }
  // Donne à chaque objet de `list` sa place ; les absents s'enfoncent dans le sol.
  function settle(list,{hop=1.6,dur=.9,stagger=.5,calm}={}){
    const keep=new Set(),c=light.at;if(calm){hop=0;dur=.3;stagger=0}
    list.forEach((p,i)=>{
      let t=tiles.get(p.id);
      if(!t){t={id:p.id,now:null,bob:p.id*1.7};tiles.set(p.id,t)}
      keep.add(p.id);Object.assign(t,{ghost:p.ghost||0,liar:p.liar||0,item:p.item,l:p.l,u:p.u,v:p.v,eye:p.eye,wild:p.wild});
      const o=t.now||p,wait=Math.min(1,Math.hypot(o.x-c[0],o.y-c[1])/16)*stagger+((i*37)%17)/17*.12;
      send(t,{x:p.x,y:p.y,r:p.r||0,w:p.w,d:p.d,h:p.h,sc:1,glow:0},wait,dur*(.85+((i*53)%19)/19*.3),hop*(.7+((i*29)%13)/13*.6));
    });
    for(const [id,t] of tiles)if(!keep.has(id)){t.gone=true;send(t,{...(t.now||t.b),sc:0},((id*31)%23)/23*.2,.35,0)}else t.gone=false;
    order=[...tiles.values()];wake();
  }
  function step(dt){
    let live=false,n=0,m=lurk(dt);
    for(const t of order){
      if(t.live){
        const k=Math.min(1,Math.max(0,(time-t.t0)/t.dur)),e=ease(k),a=t.a,b=t.b,q=t.now||(t.now={});
        for(const p in b)q[p]=a[p]+(b[p]-a[p])*e;
        q.z=Math.sin(Math.PI*e)*t.hop;if(k<1)live=true;else{t.live=false;q.z=0;if(t.gone){tiles.delete(t.id);live=true}}
      }
      const q=t.now;if(!q||q.sc<.01||n>=MAX)continue;
      const lit=t.lit===undefined?1:t.lit,flat=lit?1:.08,sel=t.sel||t===hot?1:0,ghost=t.ghost&&lit,j=n*FLOATS;
      const lift=(t.up=(t.up||0)+((sel?.55:0)-(t.up||0))*.2);if(Math.abs(lift-(sel?.55:0))>.01)live=true;
      data[j]=q.x;data[j+1]=q.y;data[j+2]=(q.z||0)+(ghost?.3+.1*Math.sin(clock*1.6+t.bob):0)+lift;data[j+3]=q.r+(ghost?Math.sin(clock*.7+t.bob)*.12:0);
      data[j+4]=q.w*q.sc;data[j+5]=q.d*q.sc;data[j+6]=q.h*q.sc*flat;data[j+7]=ghost?1:0;
      const c=sel?tint.pick:tint.tile;data[j+8]=c[0];data[j+9]=c[1];data[j+10]=c[2];data[j+11]=sel?.12:0;n++;if(mode!=='files')play(t,q,j);
      if(t.liar&&lit&&m<64&&q.sc>.5){liars.set([q.x,q.y,0,0,Math.min(1.35,Math.max(.62,q.w*1.5))*q.sc,0,0,0,0,0,0,0],m*FLOATS);m++}
    }
    count=n;liarCount=m;if(hide.waves.length||hide.open>.01||mode==='beast'&&(clock<hide.born+8||clock<hide.joy))live=true;if(live)order=[...tiles.values()];return live;
  }
  let count=0,liarCount=0;
  // Sur l'accueil, une créature sort de l'ombre du titre, du côté le plus sombre. Elle fuit la lumière.
  const den={x:0,y:0,k:0,at:3,half:0};
  function lurk(dt){
    if(!field||mode!=='word'&&mode!=='beast')return 0;
    if(mode==='beast'||hide.at>=0||hide.next>=0||hide.open>.01)return seek(dt);
    if(still.matches)return 0;
    const hint=!hide.tame&&clock>hide.tease; // de temps en temps, un indice : une lettre vous regarde un instant
    if(hint&&den.k<.02){disturb(away(...light.at),0,2.4);return 0}
    const calm=!hint&&clock>den.at&&Math.hypot(light.at[0]-den.x,light.at[1]-den.y)>(hide.tame?3:5); // apprivoisée, elle laisse approcher
    den.k+=((calm?1:0)-den.k)*(1-Math.exp(-dt*(calm?1.5:9)));
    if(!calm&&den.k<.02&&clock>den.at){den.at=clock+1+Math.random()*3;den.x=field.x+(light.at[0]>field.x?-1:1)*den.half}
    if(den.k<.02)return 0;
    if(den.k>.3)den.seen=clock;
    liars.set([den.x,den.y,0,0,den.k*1.4],0);return 1;
  }

  // ---------- cache-cache ----------
  // Un clic sur le titre dérange la créature : une lettre ouvre les yeux. Dénichée, elle file derrière une autre ; la
  // troisième fois, le titre entier devient elle. Mais ici l'ombre ne ment jamais, et la sienne est celle d'un chat.
  const hide={at:-1,next:-1,when:0,until:0,open:0,found:0,tame:false,letters:[],waves:[],tease:9,stay:7,born:0,step:0,hold:0,leave:0,eyes:5.5,mood:0,joy:0,glance:0,fold:0,x:0,y:0,s:1,want:0};
  const wave=(x,y,k)=>{if(!still.matches)hide.waves=[...hide.waves.slice(-3),{x,y,k,t:clock}]};
  // Cherche dans chaque lettre où poser deux yeux : la place la mieux remplie, plutôt en haut et ni serrée ni trop large.
  const EYE=[[-2,-1],[-1,-1],[-2,0],[-1,0],[0,0],[-1,1],[0,1],[1,1]];
  function haunt(list){
    const L=hide.letters=[];
    for(const p of list){const l=L[p.l]||(L[p.l]={x0:1e9,x1:-1e9,y0:1e9,y1:-1e9,u0:1e9,u1:-1,v0:1e9,v1:-1,at:new Map()});
      l.x0=Math.min(l.x0,p.x);l.x1=Math.max(l.x1,p.x);l.y0=Math.min(l.y0,p.y);l.y1=Math.max(l.y1,p.y);
      l.u0=Math.min(l.u0,p.u);l.u1=Math.max(l.u1,p.u);l.v0=Math.min(l.v0,p.v);l.v1=Math.max(l.v1,p.v);l.at.set(p.u*99+p.v,p)}
    for(const l of L){
      const mid=(l.u0+l.u1)/2,w=l.u1-l.u0,h=l.v1-l.v0;let best=null;
      for(let v=l.v0+1;v<l.v1;v++)for(let d=3;d<w/2;d++){
        const cells=[-1,1].flatMap(m=>EYE.map(([a,b])=>l.at.get(Math.round(mid+m*(d-a))*99+v+b)).filter(Boolean));
        const good=cells.length*3-Math.abs(d-w*.3)*1.5-Math.abs(v-l.v0-h*.3)*.8;if(!best||good>best.good)best={good,cells}}
      if(best)for(const p of best.cells)p.eye=1;
      l.x=(l.x0+l.x1)/2;l.y=(l.y0+l.y1)/2;
    }
  }
  const away=(x,y)=>{const far=hide.letters.map((l,i)=>[Math.hypot(l.x-x,l.y-y),i]).sort((a,b)=>b[0]-a[0]);return far.length?far[Math.floor(Math.random()*Math.ceil(far.length*.6))][1]:-1};
  // Une lettre va ouvrir les yeux dans `wait` secondes, pour `stay` secondes.
  function disturb(i,wait,stay=7){hide.next=i;hide.when=clock+(still.matches?-1:wait);hide.stay=stay;hide.tease=clock+20+Math.random()*15}
  // L'ombre qui sort de la lettre habitée, puis celle du monstre.
  function seek(dt){
    const soft=k=>still.matches?1:1-Math.exp(-dt*k);
    if(mode==='beast'){
      // Il rugit ; son ombre se retire sous lui, puis revient, et c'est un chat ; il la regarde ; il s'adoucit.
      const age=still.matches?99:clock-hide.born,past=at=>age>at?1:0;
      if(hide.step===0&&age>1.35){hide.step=1;wave(hide.x,hide.y,1.4);light.extra=still.matches?0:3;api.onplay('roar')}
      if(hide.step===1&&age>5){hide.step=2;wave(hide.x,hide.y,.6);api.onplay('caught')}
      if(hide.step===2&&!still.matches&&clock>hide.leave){hide.step=3;api.onplay('home')}
      hide.fold+=(past(2.5)-hide.fold)*soft(6);den.k+=(past(2.9)-den.k)*soft(3.2);
      hide.glance+=((age>3.7&&age<5.2&&!still.matches?1:0)-hide.glance)*soft(9);hide.mood+=(past(5)-hide.mood)*soft(5);
      if(den.k<.02)return 0;
      liars.set([hide.x,hide.y,0,0,den.k*hide.s*11.5],0);return 1;
    }
    if(hide.next>=0&&clock>hide.when){hide.at=hide.next;hide.next=-1;hide.until=clock+hide.stay}
    if(clock>hide.until)hide.at=-1;
    const l=hide.letters[hide.at];hide.open+=((l?1:0)-hide.open)*soft(l?11:16);
    if(l){den.x=l.x;den.y=l.y}else den.at=Math.max(den.at,clock+3);
    den.k=hide.open;if(den.k<.02)return 0;
    liars.set([den.x,den.y,0,0,den.k*1.25],0);return 1;
  }
  // Le monstre, fait des mêmes blocs que le titre. (u, v) : place d'un bloc sur le dessin, depuis son centre, v vers le bas.
  function monster(want){
    let best=null;
    for(let k=.7;k<1.6;k+=.03){
      const w=Math.ceil(50*k),h=Math.ceil(42*k),c=pen,on=[];c.canvas.width=w;c.canvas.height=h;c.setTransform(k,0,0,k,w/2,h/2);c.lineCap='round';c.lineWidth=5;
      const blob=f=>{c.beginPath();f();c.fill()},full=()=>{const d=c.getImageData(0,0,w,h).data;return i=>d[i*4+3]>140};
      blob(()=>c.ellipse(0,2,14,13.5,0,0,7));blob(()=>c.roundRect(-12,3,24,14,5));
      for(const m of [-1,1]){
        blob(()=>c.roundRect(m*6.5-4,13,8,7,2.5));
        blob(()=>{c.moveTo(m*13,-4);c.lineTo(m*12.5,-15.5);c.lineTo(m*3.5,-10.5)});
        c.beginPath();c.moveTo(m*12,6);c.quadraticCurveTo(m*20,7,m*20.5,-3);c.stroke();
      }
      const soft=full(); // cornes et griffes rentreront quand il s'adoucira : il reste des oreilles et des pattes
      for(const m of [-1,1]){
        blob(()=>{c.moveTo(m*12.6,-5.5);c.quadraticCurveTo(m*20.5,-9,m*18.5,-20.5);c.quadraticCurveTo(m*15,-13.5,m*8,-12)});
        for(const x of [-2.8,0,2.8])blob(()=>{c.moveTo(m*20.5+x-1.5,-3);c.lineTo(m*20.5+x*1.5,-10.5);c.lineTo(m*20.5+x+1.5,-3)});
      }
      const all=full();for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(all(y*w+x))on.push([(x+.5-w/2)/k,(y+.5-h/2)/k,!soft(y*w+x)]);
      if(best&&on.length>want||on.length>MAX)break;best={on,k};
    }
    hide.eyes=Math.round(11*best.k)/best.k/2; // un nombre entier de blocs entre les yeux : ils se dessinent pareil
    const s=hide.s=Math.min((field.y1-field.y0)*.97/41,field.w*.62/50),b=s/best.k*.93;hide.x=field.x-field.w*.15;hide.y=(field.y0+field.y1)/2;
    return best.on.map(([u,v,wild],i)=>{const r=1-(u/14.6)**2-((v-2)/14.2)**2,r0=rnd(i+3)();
      return {id:i,u,v,wild,eye:Math.abs(u)>14&&v>-(Math.abs(u)>17?11:4)?Math.sign(u):0,x:hide.x+u*s,y:hide.y-v*s,w:b,d:b,h:.7+.1*r0+1.5*Math.sqrt(Math.max(0,r))}});
  }
  const INK=[.03,.016,.055],AMBER=[1,.6,.07],ROSE=[1,.36,.55],EMBER=[1,.1,.32],IVORY=[.95,.94,.92],SKIN=[.27,.17,.52];
  function paint(j,c,glow,h=1){data[j+8]=c[0];data[j+9]=c[1];data[j+10]=c[2];data[j+11]=look.night?glow:glow*.2;data[j+6]*=h}
  // Yeux et bouche ne sont que des blocs qui changent de couleur : la colère incline les paupières, la douceur les ouvre.
  function face(t,j,shut){
    const {u,v}=t,m=hide.mood,side=Math.sign(u)||1,a=Math.abs(u)-hide.eyes,b=v+2.6,r=Math.hypot(a/3.9,b/4),joy=clock<hide.joy;
    if(r<1){
      if(joy){if(r>.52&&b<.4)paint(j,INK,0);return}
      const lid=-.4-.66*a;if(b<lid-(4.6+lid)*m)return;
      if(shut){if(b>0&&b<1.4)paint(j,INK,0);return}
      const g=[light.at[0]-hide.x,light.at[1]-hide.y],n=Math.hypot(...g)||1,k=Math.min(1.5,n*.4)*(1-2*hide.glance)/n;
      const p=Math.hypot((a*side-g[0]*k)/(1.2+.7*m),(b+g[1]*k-.4*(1-m))/(1.5+1.3*m));
      p<1?paint(j,INK,0):paint(j,AMBER,.8);return;
    }
    const c=v-4.6;
    if(m<.5){
      const age=clock-hide.born,wide=.45+.55*Math.max(0,Math.min(1,(age-1.2)*5))*Math.max(.35,Math.min(1,(3.4-age)*1.5));
      if(c>0&&(u/7.8)**2+(c/(5.6*wide))**2<1){const w=Math.abs(u);
        Math.abs(w-4.3)>1.7-c*.55&&Math.abs(w-1.4)>1.1-c*.7?paint(j,INK,0,.4):paint(j,IVORY,.2)}
    }else if(joy?c>-.4&&c<3.4&&(u/4.2)**2+(c/3.4)**2<1:c>-.2&&Math.abs(Math.hypot(Math.abs(u)-1.9,c)-1.9)<.62)paint(j,INK,0,joy?.6:1);
    else if(Math.abs(u)*.8+Math.abs(c+1.1)<1.25)paint(j,ROSE,.5);
    else if(Math.hypot(Math.abs(u)-9.8,v-3)<1.8)paint(j,ROSE,joy?.5:.15);
  }
  // Ce que le jeu ajoute à un bloc : les vagues d'un clic, la lettre habitée, la vie du monstre.
  function play(t,q,j){
    let up=0;const beat=clock%3.3,shut=beat<.12&&!still.matches;
    for(const w of hide.waves){const age=clock-w.t,d=Math.hypot(q.x-w.x,q.y-w.y)-age*12;if(Math.abs(d)<1.7)up+=w.k*Math.cos(d*.924)**2*Math.exp(-age*2)}
    if(mode==='word'&&t.l===hide.at&&hide.open>.01){
      const o=hide.open;up+=o*.5;if(!still.matches){data[j]+=Math.sin(clock*43)*.03*o;data[j+1]+=Math.sin(clock*37+1)*.02*o}
      if(t.eye&&o>.6&&!(shut&&t.u))look.night?paint(j,EMBER,1.3):paint(j,INK,0,.5);
    }else if(mode==='beast'){
      data[j+7]=.21*hide.fold;
      if(t.wild)paint(j,AMBER,.35);else if(!look.night){const k=still.matches?1:Math.min(1,(clock-hide.born)/1.1);for(let i=0;i<3;i++)data[j+8+i]+=(SKIN[i]-data[j+8+i])*k} // le jour, sur un sol blanc, il lui faut sa couleur
      if(t.wild){const k=Math.max(0,1-hide.mood*1.04);data[j+4]*=k;data[j+5]*=k;data[j+6]*=k}
      if(!t.live&&!still.matches){
        data[j+6]*=1+.05*Math.sin(clock*2.2);
        if(t.eye){const m=hide.mood,a=t.eye*(.1*(1-m)*(1+Math.sin(clock*31)*.35)+m*(clock<hide.joy?.22*Math.sin(clock*15):.09*Math.sin(clock*2.6))),x=q.x-hide.x-t.eye*12*hide.s,y=q.y-hide.y+6*hide.s;data[j]-=y*a;data[j+1]+=x*a}
      }
      if(Math.abs(t.u)<13)face(t,j,shut);
    }
    data[j+2]+=up;
  }

  // ---------- dispositions ----------
  // Range des blocs (w × d) en lignes dans la partie libre du sol, à la plus grande échelle possible.
  // Avec beaucoup de dossiers, les marges et la place des noms se réduisent d'abord.
  function shelve(blocks){
    const depth=field.y1-field.y0,room=field.w*.94;
    const attempt=(s,q)=>{
      const gap=.9*Math.max(.25,q),aisle=1.15*Math.max(.3,q),rows=[];let row=null;
      for(const b of blocks){const w=Math.max(b.w*s,2.1*q),d=b.d*s;
        if(!row||row.items.length&&row.w+gap+w>room){row={items:[],w:-gap,d:0};rows.push(row)}
        row.items.push([b,w,d]);row.w+=gap+w;row.d=Math.max(row.d,d)}
      const total=rows.reduce((t,r)=>t+r.d+aisle,0);
      return {ok:total<=depth*.98&&rows.every(r=>r.w<=room),rows,total,s,gap,aisle};
    };
    let best=null;
    for(const q of [1,.6,.3,0]){let lo=.02,hi=1.7;for(let i=0;i<20;i++){const mid=(lo+hi)/2,a=attempt(mid,q);if(a.ok){lo=mid;if(!best||a.s>best.s*1.25)best=a}else hi=mid}if(best&&best.s>.16)break}
    best=best||attempt(.02,0);
    // La racine, dernière venue, prend le milieu du premier plan : l'ombre d'un nom trompeur a de la place des deux côtés.
    const front=best.rows[best.rows.length-1].items;if(!front[front.length-1][0].key)front.splice(front.length>>1,0,front.pop());
    let y=(field.y0+field.y1)/2+best.total/2;
    for(const r of best.rows){let x=field.x-r.w/2;y-=r.d;for(const [b,w,d] of r.items){b.x=x;b.y=y;b.W=w;b.D=d;b.room=w+best.gap*.8;x+=w+best.gap}y-=best.aisle}
    return best.s;
  }
  const dims=(it,s)=>{const [w,d]=SHAPE[it.cat]||[.5,.4];return {w:w*s,d:d*s,h:tall(it.size)*Math.min(1,.45+s*.6)}};
  function groups(items,key){const m=new Map();for(const it of items){const k=key(it);let g=m.get(k);if(!g)m.set(k,g={key:k,items:[],n:0});g.items.push(it);g.n+=it.n}return [...m.values()]}
  // Ce qui traîne à la racine est en tas, au premier plan ; ce qui est dans un dossier est en rangs, derrière.
  function arrange(items,key,collate){
    const CW=1.02,CD=.76,gs=groups(items,key).sort((a,b)=>a.key===b.key?0:!a.key?1:!b.key?-1:collate(a.key,b.key)),out=[];
    for(const g of gs){const n=g.items.length;
      if(!g.key){g.r=.6*Math.sqrt(n)+.4;g.w=2*g.r;g.d=1.72*g.r;continue}
      g.cols=n<5?n:Math.round(Math.sqrt(n*1.25));g.w=g.cols*CW;g.d=Math.ceil(n/g.cols)*CD;g.items.sort((a,b)=>b.size-a.size)}
    const s=shelve(gs);
    for(const g of gs)g.items.forEach((it,i)=>{
      const o={id:it.id,item:it,ghost:it.kind==='d',liar:it.kind==='b',...dims(it,s)};
      if(!g.key){const r=rnd(it.id+7),a=i*2.39996+r()*.7,R=.6*Math.sqrt(i+.35)*s*(.92+r()*.2);o.x=g.x+g.W/2+Math.cos(a)*R;o.y=g.y+g.D/2+Math.sin(a)*R*.86;o.r=(r()-.5)*2.6}
      else{o.x=g.x+(g.W-g.w*s)/2+(i%g.cols+.5)*CW*s;o.y=g.y+g.D-(Math.floor(i/g.cols)+.5)*CD*s;o.r=0}
      out.push(o)});
    return [out,gs];
  }
  const place=l=>{[l.x,l.y]=screen(l.gx+l.W/2,l.gy-.18,0,goal);l.w=screen(l.gx+l.room,l.gy,0,goal)[0]-screen(l.gx,l.gy,0,goal)[0];return l};
  function tell(gs,calm){labels=gs.map(g=>place({key:g.key,n:g.n,gx:g.x,gy:g.y,W:g.W,room:g.room}));api.onlabels(labels,calm)}
  // Écrit un mot avec des blocs : on le dessine en petit, puis on pose un bloc sur chaque pixel plein.
  const known=new Map(),pen=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
  function spell(text,want){
    const font=px=>`900 ${px}px Titre, "Segoe UI Black", sans-serif`,parts=text.split('\n');let best=null;
    const like=parts.map(p=>p.length)+'|'+want;
    for(let px=known.get(like)||8;px<=72;px++){
      pen.font=font(px);pen.letterSpacing=px*.05+'px';const w=Math.ceil(Math.max(...parts.map(p=>pen.measureText(p).width)))+2,line=Math.round(px*.98),h=line*parts.length+4;
      pen.canvas.width=w;pen.canvas.height=h;pen.font=font(px);pen.letterSpacing=px*.05+'px';pen.textBaseline='middle';pen.textAlign='center';parts.forEach((p,i)=>pen.fillText(p,w/2,(i+.5)*line+2));
      const d=pen.getImageData(0,0,w,h).data,on=[];for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(d[(y*w+x)*4+3]>150)on.push([x,y]);
      if(best&&on.length>want||on.length>MAX)break;best={on,w,h,px};
    }
    if(!best&&known.delete(like))return spell(text,want); // la taille retenue ne vaut plus
    if(!best||!best.on.length)return [];known.set(like,Math.max(8,best.px-2));
    const ys=best.on.map(p=>p[1]),y0=Math.min(...ys),y1=Math.max(...ys)+1,s=Math.min(field.w*.94/best.w,(field.y1-field.y0)*.8/(y1-y0));
    pen.font=font(best.px);pen.letterSpacing=best.px*.05+'px';const line=Math.round(best.px*.98),wide=p=>pen.measureText(p).width;let letter=0;
    const cuts=parts.map(p=>{const from=letter;letter+=p.length;return [...p].map((c,i)=>[best.w/2-wide(p)/2+wide(p.slice(0,i)),from+i])});
    const of=(x,y)=>{let l=0;for(const [at,i] of cuts[Math.min(parts.length-1,Math.max(0,Math.floor((y-2)/line)))])if(x+.5>=at)l=i;return l};
    const cy=(field.y0+field.y1)/2;den.y=cy-(y1-y0)*s*.3;den.half=(Math.max(...best.on.filter(p=>p[1]>(y0+y1)/2).map(p=>p[0]))-best.w/2)*s*.88;den.x=field.x+(light.at[0]>field.x?-1:1)*den.half;den.k=0;den.at=clock+2.5;
    return best.on.map(([x,y],i)=>{const r=rnd(i+3);return {id:i,l:of(x,y),u:x,v:y,x:field.x+(x+.5-best.w/2)*s,y:cy-(y+.5-(y0+y1)/2)*s,w:s*.93,d:s*.93,h:.8+r()*.1}});
  }

  // ---------- lumière ----------
  const tint={tile:[.95,.94,.92],pick:[1,.62,.1],liar:[.95,.94,.92]};
  let look;
  const light={at:[0,2],to:[0,2],spin:0,extra:0,free:true};
  function lamps(){
    const a=light.spin,R=2.1;
    return [0,1,2].map(i=>[light.at[0]+Math.cos(a+i*2.0944)*R,light.at[1]+Math.sin(a+i*2.0944)*R*.9,LAMP_Z+Math.sin(a*1.3+i*2)*.25]);
  }

  // ---------- image ----------
  let busy=0,told=[-99,0],time=0,clock=0,touched=-9,last=0,busyUntil=0,raf=0,slow=0;
  function camera(u){gl.uniform3fv(u.uEye,cam.eye);gl.uniform2f(u.uTilt,cam.ct,cam.st);gl.uniform4f(u.uProj,cam.kx,cam.ky,cam.ox,cam.oy);
    gl.uniform1f(u.uTime,clock);gl.uniform4f(u.uNear,light.at[0],light.at[1],mode==='files'?.18:.5,mode==='files'?3:4)}
  function lit(u,L){const wide=look.night&&(mode==='files'||mode==='beast'); // la nuit, devant les fichiers, la lampe porte plus loin
    gl.uniform3fv(u.uL,L.flat());gl.uniform3fv(u.uC,look.C.flat().map(c=>wide?c*1.35:c));gl.uniform3fv(u.uAmb,look.amb);gl.uniform3fv(u.uFar,look.far);gl.uniform3fv(u.uFall,wide?look.fall.map(f=>f*1.45):look.fall);gl.uniform1f(u.uNight,look.night)}
  function draw(){
    const L=lamps(),[w,h]=part,low=canvas.height-h; // la toile est calée en haut à gauche, WebGL compte depuis le bas
    gl.bindBuffer(gl.ARRAY_BUFFER,g.tiles);gl.bufferSubData(gl.ARRAY_BUFFER,0,data,0,count*FLOATS);
    if(liarCount){gl.bindBuffer(gl.ARRAY_BUFFER,g.liars);gl.bufferSubData(gl.ARRAY_BUFFER,0,liars,0,liarCount*FLOATS)}
    gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);gl.viewport(0,0,w>>1,h>>1);gl.clearColor(0,0,0,0);
    const mid=[light.at[0],light.at[1],LAMP_Z];
    const pet=mode==='beast'||mode==='word'&&hide.tame&&hide.at<0&&hide.open<.01,[body,bodyN,gaze,gazeN]=pet?[g.catV,cat.length/3,g.catEyesV,catEyes.length/3]:[g.beastV,beast.length/3,g.eyesV,eyes.length/3];
    const watch=()=>{const b=clock%4.3;gl.uniform3fv(g.beast.u.uLamp,mid);gl.uniform1f(g.beast.u.uBlink,b<.16?Math.abs(b-.08)/.08:1);gl.bindVertexArray(gaze)};
    for(let i=0;i<3;i++){
      gl.bindFramebuffer(gl.FRAMEBUFFER,g.shades[i].f);gl.colorMask(true,true,true,true);gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(g.shade.p);camera(g.shade.u);gl.bindVertexArray(g.tileV);
      for(let j=0;j<JITTER;j++){const a=j*1.5708+.6,r=.2;gl.colorMask(j===0,j===1,j===2,j===3);
        gl.uniform3f(g.shade.u.uLamp,L[i][0]+Math.cos(a)*r,L[i][1]+Math.sin(a)*r,L[i][2]);gl.drawArraysInstanced(gl.TRIANGLES,0,30,count)}
      gl.colorMask(true,true,true,true);
      if(liarCount){gl.useProgram(g.beast.p);camera(g.beast.u);gl.uniform3fv(g.beast.u.uLamp,mid);
        gl.uniform1f(g.beast.u.uBlink,-1);gl.bindVertexArray(body);gl.drawArraysInstanced(gl.TRIANGLES,0,bodyN,liarCount);
        watch();gl.uniform4f(g.beast.u.uGlow,0,0,0,0);gl.drawArraysInstanced(gl.TRIANGLES,0,gazeN,liarCount)}
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,low,w,h);gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.useProgram(g.floor.p);camera(g.floor.u);lit(g.floor.u,L);gl.uniform4f(g.floor.u.uView,0,low,w,h);gl.uniform2f(g.floor.u.uPart,(w>>1)/(canvas.width>>1),(h>>1)/(canvas.height>>1));gl.uniform3fv(g.floor.u.uFloor,look.floor);
    for(let i=0;i<3;i++){gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,g.shades[i].t)}gl.uniform1iv(g.floor.u.uS,[0,1,2]);
    gl.bindVertexArray(g.empty);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    if(look.night&&liarCount){gl.useProgram(g.beast.p);camera(g.beast.u);watch();pet?gl.uniform4f(g.beast.u.uGlow,1,.72,.25,1):gl.uniform4f(g.beast.u.uGlow,1,.38,.6,1);gl.drawArraysInstanced(gl.TRIANGLES,0,gazeN,liarCount)} // ses yeux luisent dans le noir
    gl.enable(gl.DEPTH_TEST);gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(g.tile.p);camera(g.tile.u);lit(g.tile.u,L);gl.bindVertexArray(g.tileV);gl.drawArraysInstanced(gl.TRIANGLES,0,30,count);
    if(fluid)return;
    const [x,y]=screen(light.at[0],light.at[1],2);if(Math.abs(x-told[0])+Math.abs(y-told[1])>4){told=[x,y];api.onlight(x,y)}
  }
  // Pleine cadence quand quelque chose bouge ; au repos 30 images par seconde, 8 si une autre fenêtre est active ;
  // rien si la fenêtre est cachée ou si personne n'a bougé depuis une minute.
  function frame(t){
    raf=0;const dt=Math.min(.05,(t-last)/1000||.016),resting=time>busyUntil;
    if(!g||!cam)return;
    const pause=busy===2?200:!resting?0:busy||!document.hasFocus()?120:31; // laisse le processeur à un gros dossier qui se charge
    if(t-last<pause&&!fresh&&!still.matches){raf=requestAnimationFrame(frame);return}
    last=t;time+=dt;if(!still.matches)clock+=dt;
    const k=1-Math.exp(-dt*(light.free?9:5));light.at[0]+=(light.to[0]-light.at[0])*k;light.at[1]+=(light.to[1]-light.at[1])*k;
    light.extra*=Math.exp(-dt*1.6);if(!still.matches)light.spin+=dt*(.16+light.extra);
    let glide=false;
    if(cam!==goal){const e=1-Math.exp(-dt*4.2),v=['D','tilt','ox','oy'].map(p=>cam[p]+(goal[p]-cam[p])*e);glide=Math.abs(goal.D-v[0])+Math.abs(goal.tilt-v[1])*20+Math.abs(goal.ox-v[2])*20+Math.abs(goal.oy-v[3])*20>.02;cam=glide?lens(...v):goal}
    if(!still.matches&&clock-touched>3.5&&field&&mode!=='files'&&clock>hide.hold){const a=clock*.42;light.to=[field.x+Math.sin(a)*field.w*.36,(field.y0+field.y1)/2+Math.sin(a*1.7+1)*(field.y1-field.y0)*.3+.6]}
    const moving=step(dt)||glide||Math.hypot(light.to[0]-light.at[0],light.to[1]-light.at[1])>.01||light.extra>.05;
    if(moving)busyUntil=time+.2;
    hide.waves=hide.waves.filter(w=>clock-w.t<1.6);
    fresh=false;draw();if(fluid&&labels.length)api.onplace(labels.map(place));
    if(!fluid&&!resting&&dt>.034){if(++slow>40&&scale>.7){scale*=.85;slow=0;resize()}}else if(slow>0)slow-=.5; // machine à la peine : moins de pixels
    if(document.hidden||!moving&&(still.matches||clock-touched>60))return;
    raf=requestAnimationFrame(frame);
  }
  function wake(){busyUntil=time+.4;if(!raf){last=performance.now()-16;raf=requestAnimationFrame(frame)}}
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){touched=clock;wake()}});
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();g=null});
  canvas.addEventListener('webglcontextrestored',()=>{build();resize();wake()});
  addEventListener('pointermove',e=>{
    if(!cam||mode==='files'&&e.target!==canvas)return; // au-dessus du panneau, c'est la ligne survolée qui guide la lampe
    touched=clock;if(clock>=hide.hold){light.to=ground(e.clientX,e.clientY);light.free=true}wake()});

  let again=()=>{};
  const turn=m=>{mode=m;if(field)aim();else resize()};
  // La police du titre arrive juste après la page : le mot est réécrit avec elle.
  document.fonts.load('20px Titre').then(()=>{known.clear();if(mode!=='files')again()},none);
  try{build()}catch(e){console.error('Scène indisponible : '+e.message);return off} // l'outil marche sans elle
  Object.assign(api,{
    // Un mot, écrit avec `want` blocs.
    word(text,want=1350,calm=false){again=c=>api.word(text,want,c);turn('word');labels=[];api.onlabels(labels);hide.hold=0;
      const list=spell(text,want);haunt(list);if(!calm){hide.at=hide.next=-1;hide.found=0}settle(list,{hop:2.4,dur:1.1,stagger:.7,calm})},
    // Le monstre : le titre, réarrangé.
    beast(calm=false){
      if(!calm)Object.assign(hide,{want:Math.max(600,count),at:-1,next:-1,open:0,born:clock,hold:clock+7.6,leave:clock+28,step:0,mood:0,joy:0,glance:0,fold:0});
      again=c=>api.beast(c);turn('beast');settle(monster(hide.want),{hop:3.6,dur:1.15,stagger:.35,calm});
      if(!calm){den.k=0;light.to=[hide.x-Math.max(5.2,hide.s*27),hide.y-hide.s*8];light.free=false;light.extra=still.matches?0:9;touched=clock}
    },
    // Un clic sur la scène d'accueil. Rend ce qu'il a provoqué : 'seen', 'found', 'out', 'tickle', 'home' ou rien.
    poke(px,py){
      if(!cam||mode!=='word'&&mode!=='beast')return '';
      const [x,y]=ground(px,py,.6);touched=clock;wake();
      if(mode==='beast'){
        if(hide.step<2)return ''; // il n'a pas fini son entrée : un clic de trop ne doit pas la gâcher
        if(Math.hypot((x-hide.x)/25,(y-hide.y)/22)>hide.s)return 'home';
        hide.joy=clock+1.4;hide.leave=clock+20;wave(x,y,.8);return 'tickle';
      }
      wave(x,y,.9);
      const i=hide.letters.findIndex(l=>x>l.x0-.35&&x<l.x1+.35&&y>l.y0-.35&&y<l.y1+.35);
      const d=[den.x-light.at[0],den.y-light.at[1]],n=Math.hypot(...d)||1,shadow=[0,1.5,3].some(k=>Math.hypot(den.x+d[0]/n*k-x,den.y+d[1]/n*k-y)<1.6);
      if(hide.at>=0?i===hide.at:hide.next<0&&clock-den.seen<1.2&&shadow){
        hide.at=-1;if(++hide.found>=(hide.tame?1:3)){api.beast();return 'out'}
        disturb(away(x,y),.4);return 'found';
      }
      if(i<0)return '';
      if(hide.at>=0)hide.until=clock+7;else if(hide.next<0)disturb(away(x,y),.4);
      return 'seen';
    },
    tame(on){hide.tame=on},
    count(n,want=640){again=()=>api.count(n,want);turn('count');settle(spell(String(n),want),{hop:.7,dur:.4,stagger:.12})},
    // key(item) : dossier où le montrer ('' : racine). bare : sans noms au sol.
    show(items,key,collate,bare,calm=false){
      again=c=>api.show(items,key,collate,bare,c);const first=mode!=='files';turn('files');
      const [out,gs]=arrange(items,key,collate);
      settle(out,{hop:first?2.6:1.7,dur:first?1.1:.95,stagger:first?.6:.7,calm});tell(bare?[]:gs,calm);
    },
    // lit : objets à garder debout (null : tous). picked : objets choisis.
    mark(litTest,pickTest){for(const t of tiles.values()){t.lit=!litTest||!t.item||litTest(t.item)?1:0;t.sel=!!(t.item&&pickTest&&pickTest(t.item))}wake()},
    // Montre un objet : il se lève et la lampe vient à lui.
    look(id){const t=id===undefined?null:tiles.get(id);hot=t||null;if(t&&t.b){light.to=[t.b.x-1.1,t.b.y+1.5];light.free=false;touched=clock}wake()},
    pick(px,py){
      let best=null,near=22;
      for(const t of tiles.values()){if(!t.now||!t.item||t.gone||t.lit===0)continue;const q=t.now,[x,y]=screen(q.x,q.y,q.h*.5),[,top]=screen(q.x,q.y,q.h),[,low]=screen(q.x,q.y);
        const dx=Math.abs(px-x),dy=py<top?top-py:py>low?py-low:0,d=Math.hypot(Math.max(0,dx-q.w*16),dy);if(d<near){near=d;best=t}}
      return best&&best.item;
    },
    // Fait sauter sur place les objets désignés : un déplacement vient d'être fait.
    hop(test){let i=0;for(const t of tiles.values())if(t.item&&t.now&&!t.gone&&!t.live&&test(t.item)){t.a={...t.now};t.b={...t.now};t.t0=time+(i++%9)*.03;t.dur=.55;t.hop=still.matches?0:1;t.live=true}wake()},
    spin(k=5){light.extra=still.matches?0:k;wake()},
    theme(dark){
      const C=[[.95,.13,.27],[.02,.36,.68],[.08,.5,.05]];
      // Le jour, une salle blanche où les couleurs restent pures. La nuit, la lampe est la seule lumière et s'éteint vite.
      look=dark?{night:1,amb:[.032,.02,.066],far:[0,0,0],floor:[.36,.27,.48],fall:[4.3,4.7,5.8],C}
        :{night:0,amb:[.045,.02,.1],far:[.17,.165,.18],floor:[.94,.94,.945],fall:[22,21,21],C};wake()},
    inset(v){if(Object.keys(v).every(k=>Math.abs(inset[k]-v[k])<(fluid?.1:2)))return;inset={...inset,...v};resize();if(!fluid)again(true)},
    // La fenêtre change de taille : la vue suit, les objets gardent leur place. À la fin, ils se rangent dans la nouvelle.
    stretch(on){fluid=on;resize();if(!on){told=[-99,0];again(true)}wake()},
    // 0 : rien d'autre à faire. 1 : ralentit au repos. 2 : presque à l'arrêt.
    yield(level){busy=level},
  });
  api.theme(false);return api;
})();
