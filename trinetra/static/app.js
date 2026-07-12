const INITIAL = (typeof window!=="undefined" && window.__TRINETRA__) || null;
let DATA = INITIAL || {stats:{},status:{},top:[],sectors:[],indicators:[],momentum:[],coverage:[],judgments:[],events:[]};
let VIEW="commander", SINCE=(DATA.since||"7d"), AUTO=true, TIMER=null;
let RF="all", SF="", Q="", EVDIV=false, lastFetch=Date.now(), online=true, HEALTH={};
let ASKQ="", ASKRES=null, ASKING=false;

const esc=s=>(s==null?"":String(s)).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeUrl=u=>/^https?:\/\//i.test(u||"")?u:"#";
const now=()=>Math.floor(Date.now()/1000);
function ago(ts){if(!ts)return"never";let s=Math.max(0,now()-ts);
  return s<60?s+"s":s<3600?Math.floor(s/60)+"m":s<86400?Math.floor(s/3600)+"h":Math.floor(s/86400)+"d";}
function age(ts){if(!ts)return"-";let s=Math.max(0,now()-ts);
  return s<3600?Math.floor(s/60)+"m":s<86400?Math.floor(s/3600)+"h":Math.floor(s/86400)+"d";}
const WEPCLS={"almost certain":"p5","very likely":"p5","likely":"p4","roughly even chance":"p3","unlikely":"p2","very unlikely":"p1","remote":"p1"};
function cmeter(c){const lv={low:1,moderate:2,high:3}[c]||0;
  return `<span class="cmeter" title="confidence: ${esc(c)}">`+[1,2,3].map(i=>`<i class="${i<=lv?'f'+lv:''}"></i>`).join("")+`</span><span class="clab">${esc(c||'')}</span>`;}
function agBadge(j){const a=j&&j.agreement;if(!a||a==='n/a')return"";
  const M={agree:['ad','2/2 agree'],near:['nr','models near'],split:['sp','models split'],single:['sg','single model']};
  const m=M[a]||['sg',a];return `<span class="ag ${m[0]}" title="cross-model agreement">${esc(m[1])}</span>`;}
function stKey(s){return {"pro-India":"pro","neutral":"neu","anti-India":"adv","adversary-framing":"adv"}[s]||"unk";}

function findArticle(link){return (DATA.top||[]).find(a=>a.link===link);}
function findIndicator(id){return (DATA.indicators||[]).find(i=>i.id===id);}
function findJudgment(id){return (DATA.judgments||[]).find(j=>j.indicator_id===id);}
function findEvent(id){return (DATA.events||[]).find(e=>String(e.id)===String(id));}
function findIoc(ind){return ((DATA.iocs||{}).india||[]).find(r=>r.indicator===ind);}

/* ---- drawer ---- */
function openDrawer(html){document.getElementById("drawerbody").innerHTML=html;
  document.getElementById("drawer").classList.add("show");document.getElementById("overlay").classList.add("show");}
function closeDrawer(){document.getElementById("drawer").classList.remove("show");document.getElementById("overlay").classList.remove("show");}
function evList(ev){return (ev||[]).map(e=>`<div class="evrow"><span class="rel ${esc(e.reliability||'')}">${esc(e.reliability||'?')}</span>
  <span><a href="${esc(safeUrl(e.link))}" target="_blank" rel="noopener noreferrer">${esc(e.title)}</a>
  <div class="dmeta">${esc(e.source||'')}${e.region==='india'?' &middot; India':''}</div></span></div>`).join("")||'<div class="empty">no evidence in window</div>';}
function drawerArticle(a){const ents=(a.entities||[]).map(e=>`<span class="chip">${esc(e)}</span>`).join("");
  return `<h3>${esc(a.title)}</h3><div class="dmeta"><span class="rel ${esc(a.reliability||'')}">${esc(a.reliability||'?')}</span>
   ${esc(a.source||'')} &middot; ${a.region==='india'?'India':'World'} &middot; priority ${(a.priority||0).toFixed(1)} &middot; ${age(a.ts)} ago</div>
   ${(a.sectors||[]).map(s=>`<span class="chip">${esc(s)}</span>`).join("")}
   ${a.llm_translation?`<div class="dmeta">↳ translated from ${esc(a.llm_lang||'?')}</div><p>${esc(a.llm_translation)}</p>`:""}
   ${a.llm_summary?`<p>${esc(a.llm_summary)}</p>`:""}
   ${a.summary?`<p style="color:var(--dim);font-size:13px">${esc(a.summary)}</p>`:""}
   ${a.llm_stance?`<div class="dmeta">stance: ${esc(a.llm_stance)}${a.llm_bias?' &middot; '+esc(a.llm_bias):''}</div>`:""}
   ${ents?`<div style="margin-top:8px">${ents}</div>`:""}
   <div><a class="dbtn" href="${esc(safeUrl(a.link))}" target="_blank" rel="noopener noreferrer">Open source &#8599;</a></div>
   ${noteBlock(a.link)}`;}
function drawerIndicator(i){return `<h3>${esc(i.name)}</h3>
   <div class="dmeta">${i.firing?'<b style="color:var(--red)">FIRING</b> &middot; ':''}${i.hits}/${i.threshold} hits in window &middot; sector ${esc(i.sector||'-')}</div>
   <div class="h"><span class="t">Evidence (${(i.evidence||[]).length})</span></div>${evList(i.evidence)}`;}
function drawerJudgment(j){const drv=(j.drivers||[]).length?`<ul class="drv">${j.drivers.map(d=>`<li>${esc(d)}</li>`).join("")}</ul>`:"";
  const verdict=(m,p,c)=>`<div class="evrow"><span style="flex:1">${esc(m)}</span>
    <span class="wep ${WEPCLS[p]||'p3'}">${esc(p||'-')}</span>${cmeter(c)}</div>`;
  const models=j.model_b?`<div class="h"><span class="t">Per-model verdicts</span></div>
    ${verdict(j.model_a,j.prob_a,j.conf_a)}${verdict(j.model_b,j.prob_b,j.conf_b)}`:"";
  const ev=(j.evidence||[]).map(e=>(typeof e==="string")
    ? `<span class="chip">${esc(e)}</span>`
    : `<span class="chip ${e.basis==='semantic'?'sem':''}" title="${e.basis==='semantic'?('semantic recall ~'+esc(e.sim)):'keyword match'}">${esc(e.source)} (${esc(e.grade||'?')})${e.basis==='semantic'?' &middot; sem ~'+esc(e.sim):''}</span>`).join(" ");
  return `<h3>${esc(j.name)}</h3><div class="top" style="display:flex;gap:9px;align-items:center;flex-wrap:wrap;margin:6px 0 10px">
    <span class="wep ${WEPCLS[j.probability]||'p3'}">${esc(j.probability||'-')}</span>${cmeter(j.confidence)}${agBadge(j)}</div>
   <p>${esc(j.text)}</p>${drv}${models}
   <div class="h" style="margin-top:10px"><span class="t">Evidence</span></div><div>${ev||'<span class="dmeta">-</span>'}</div>
   <div class="dmeta" style="margin-top:8px">model: ${esc(j.model||'')} &middot; grounded, never fabricated &middot; <span class="chip sem">sem</span> = semantic recall</div>`;}
function drawerEvent(e){
  const rows=(e.source_clusters||[]).map(c=>
    `<div class="evrow"><span class="cl st-${stKey(c.dominant)}">${esc(c.cluster)}</span>
      <span class="rel ${esc(c.reliability||'')}">${esc(c.reliability||'?')}</span>
      <span>${c.dominant?esc(c.dominant):'<i>stance unrated</i>'} (${c.n})</span></div>`).join("");
  const mem=(e.members||[]).map(m=>`<div class="evrow" data-action="article" data-link="${esc(m.link)}">
      <span class="rel ${esc(m.reliability||'')}">${esc(m.reliability||'?')}</span>
      <span><a href="${esc(safeUrl(m.link))}" target="_blank" rel="noopener noreferrer">${esc(m.title)}</a>
      <div class="dmeta">${esc(m.source||'')} &middot; ${esc(m.cluster||'')}${m.stance?' &middot; '+esc(m.stance):''}</div></span></div>`).join("");
  return `<h3>${esc(e.title)}</h3>
    <div class="dmeta">${e.size} sources &middot; ${e.n_clusters} clusters &middot; ${e.span_h||0}h span &middot;
      grade ${esc((e.reliability||{}).best||'?')} best
      ${e.divergence?'&middot; <b style="color:var(--amber)">CONTESTED FRAMING</b>':'&middot; consensus framing'}
      ${e.divergence_basis==='insufficient-stance'?"&middot; <i>stance unrated (run enrich-llm)</i>":''}</div>
    ${fspread(e)}
    ${e.judgment?`<div class="jud" style="margin:8px 0"><div class="top" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <span class="wep ${WEPCLS[e.judgment.probability]||'p3'}">${esc(e.judgment.probability||'-')}</span>${cmeter(e.judgment.confidence)}
      <span class="dmeta">estimative — event trajectory</span></div><p>${esc(e.judgment.text)}</p></div>`:''}
    <div class="h"><span class="t">Framing by source-cluster</span></div>${rows}
    <div class="h"><span class="t">Members (${(e.members||[]).length})</span></div>${mem||'<div class="empty">no members</div>'}
    <div class="dmeta" style="margin-top:10px">computed from local embeddings &middot; framing from stored stance &middot; never fabricated</div>
    ${noteBlock("event:"+e.id)}`;}

/* ---- rows / cards ---- */
function articleRow(a){const sum=a.llm_summary||a.summary||"", stance=a.llm_stance?`<span class="chip s">${esc(a.llm_stance)}</span>`:"";
  const ents=(a.entities||[]).slice(0,3).map(e=>`<span class="chip">${esc(e)}</span>`).join("");
  return `<tr data-action="article" data-link="${esc(a.link)}"><td class="pri mono">${(a.priority||0).toFixed(1)}</td>
    <td class="age mono">${age(a.ts)}</td>
    <td>${(a.sectors||[]).slice(0,2).map(s=>`<span class="chip">${esc(s)}</span>`).join("")}</td>
    <td><span class="rel ${esc(a.reliability||'')}">${esc(a.reliability||'?')}</span> <span class="age">${esc(a.source||'')}</span></td>
    <td><span class="badge ${a.region==='india'?'in':'wo'}">${a.region==='india'?'IN':'WO'}</span>
      <a href="${esc(safeUrl(a.link))}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a>${noteDot(a.link)}
      ${sum?`<div class="sum">${esc(sum.slice(0,150))} ${stance}${ents}</div>`:(ents?`<div class="sum">${ents}</div>`:"")}</td></tr>`;}
function filtered(){return (DATA.top||[]).filter(a=>{
  if(RF!=="all"&&a.region!==RF)return false;
  if(SF&&!(a.sector_keys||[]).includes(SF))return false;
  if(Q&&!((a.title||"")+" "+(a.llm_summary||"")).toLowerCase().includes(Q))return false;return true;});}
function indItem(i){const pct=Math.min(100,Math.round(i.hits/Math.max(1,i.threshold)*100));
  return `<div class="ind ${i.firing?'firing':''}" data-action="indicator" data-id="${esc(i.id)}"><span class="dot"></span>
    <div class="nm">${esc(i.name)}<div class="bar2"><i style="width:${pct}%"></i></div></div>
    <span class="ct mono">${i.hits}/${i.threshold}${i.firing?' &#9650;':''}</span></div>`;}
function momItem(m,max){const cls=m.delta>0?'up':(m.delta<0?'dn':'fl'),w=Math.round(Math.abs(m.delta)/max*50);
  const bar=m.delta>=0?`<i style="left:50%;width:${w}%"></i>`:`<i class="neg" style="left:${50-w}%;width:${w}%"></i>`;
  return `<div class="mom"><span class="l">${esc(m.sector)}</span><span class="mb">${bar}</span><span class="d ${cls} mono">${m.delta>0?'+':''}${m.delta}</span></div>`;}
function kpis(){const s=DATA.stats||{};return `<div class="strip">
  <div class="kpi alert"><div class="v mono">${s.firing||0}</div><div class="k">INDICATORS FIRING</div></div>
  <div class="kpi"><div class="v mono">${s.processed||0}</div><div class="k">ITEMS ANALYZED</div></div>
  <div class="kpi"><div class="v mono">${s.events||0}</div><div class="k">EVENTS</div></div>
  <div class="kpi india"><div class="v mono">${s.india||0}</div><div class="k">INDIA-RELEVANT</div></div>
  <div class="kpi"><div class="v mono">${s.world||0}</div><div class="k">WORLD</div></div>
  <div class="kpi"><div class="v mono">${(DATA.judgments||[]).length}</div><div class="k">LLM JUDGMENTS</div></div></div>`;}
function judgesHtml(){const js=DATA.judgments||[];if(!js.length)return `<div class="empty">No LLM judgments yet &mdash; run <span class="kbd">python trinetra.py judge</span> (local, grounded, never fabricated).</div>`;
  return js.map(j=>`<div class="jud firing" data-action="judgment" data-id="${esc(j.indicator_id)}"><div class="top">
     <span class="nm">${esc(j.name)}</span><span class="wep ${WEPCLS[j.probability]||'p3'}">${esc(j.probability||'-')}</span>${cmeter(j.confidence)}${agBadge(j)}</div>
     <div class="body">${esc(j.text)}</div></div>`).join("");}

/* ---- events view ---- */
function fspread(e){const order=["pro-India","neutral","adversary-framing","anti-India","unknown"];
  const segs=order.map(s=>{const n=(e.stance_breakdown||{})[s]||0;if(!n)return"";
    return `<i class="st-${stKey(s)}" style="flex:${n} 0 0" title="${esc(s)}: ${n}"></i>`;}).join("");
  return `<div class="stancebar">${segs||'<i class="st-unk" style="flex:1"></i>'}</div>`;}
function clusterChips(e){return (e.source_clusters||[]).map(c=>
  `<span class="cl st-${stKey(c.dominant)}">${esc(c.cluster)} <b>${c.n}</b>
    <span class="rel ${esc(c.reliability||'')}">${esc(c.reliability||'?')}</span></span>`).join("");}
function eventCard(e){return `<div class="evcard ${e.divergence?'diverge':''}" data-action="event" data-id="${esc(e.id)}">
    <div class="evtop"><div class="evttl">${esc(e.title)}${noteDot("event:"+e.id)}</div><span class="pri mono">${(e.top_priority||0).toFixed(1)}</span></div>
    <div class="evchips"><span class="chip">&#11041; ${e.size} source${e.size!==1?'s':''}</span>
      <span class="chip">${e.n_clusters} cluster${e.n_clusters!==1?'s':''}</span>
      ${(e.sectors||[]).slice(0,2).map(s=>`<span class="chip s">${esc(s)}</span>`).join("")}
      <span class="rel ${esc((e.reliability||{}).best||'')}">${esc((e.reliability||{}).best||'?')}</span>
      <span class="chip s">${e.span_h||0}h span</span></div>
    ${e.divergence?'<div class="fdiv">&#9888; FRAMING SPLIT &mdash; sources disagree</div>':''}
    ${fspread(e)}<div class="eclusters">${clusterChips(e)}</div></div>`;}
function filteredEvents(){return (DATA.events||[]).filter(e=>{
  if(RF!=="all"&&!(e.regions||{})[RF])return false;
  if(EVDIV&&!e.divergence)return false;
  if(Q&&!((e.title||"")+" "+(e.source_clusters||[]).map(c=>c.cluster).join(" ")).toLowerCase().includes(Q))return false;
  return true;});}
function widenEmpty(msg,cmd){   // honest, actionable empty state: offers to widen the window + shows the command
  const opts=[["30d","30 days"],["","all time"]].filter(([w])=>w!==(DATA.since||"7d"));
  const btns=opts.map(([w,lbl])=>`<button class="btn" data-action="widen" data-since="${w}">Widen to ${lbl}</button>`).join(" ");
  return `<div class="empty">${msg}<div class="emptyacts">${btns}${cmd?`<span class="kbd">${esc(cmd)}</span>`:''}</div></div>`;}
function emptyEvents(){
  const tot=(DATA.totals||{}).events||0, win=(DATA.stats||{}).events||0;
  if(tot>win) return widenEmpty(`No events in the last <b>${esc(DATA.since||'7d')}</b> &mdash; <b>${tot}</b> exist in the full history (clustering hasn't run on recent items).`,"python trinetra.py cluster");
  return `<div class="empty">No multi-source events yet &mdash; run <span class="kbd">python trinetra.py cluster</span> (needs the local embedder; the rest of the dashboard works without it).</div>`;}
function renderEventsList(){const el=document.getElementById("evlist");if(!el)return;const evs=filteredEvents();
  el.innerHTML=evs.map(eventCard).join("")||emptyEvents();
  const c=document.getElementById("evcount");if(c)c.textContent=evs.length+" clustered";}
function renderEvents(){return kpis()+`<div class="section"><div class="h">
    <span class="t">Events &mdash; one story, many outlets</span>
    <span class="pill"><span id="evcount"></span> &middot; ${(DATA.stats||{}).divergent||0} divergent</span></div>
    <div class="controls">
      <button class="tag ${RF==='all'?'on':''}" data-action="region" data-region="all">All</button>
      <button class="tag ${RF==='india'?'on':''}" data-action="region" data-region="india">India</button>
      <button class="tag ${RF==='world'?'on':''}" data-action="region" data-region="world">World</button>
      <button class="tag ${EVDIV?'on':''}" data-action="evdiv">Divergent only</button>
      <input data-action="search" id="q" placeholder="filter events (/)" value="${esc(Q)}"></div>
    <div class="evlist" id="evlist"></div></div>`;}

/* ---- views ---- */
function alertsPanel(a){
  if(!a)return"";
  const rec=(a.recent||[]).filter(r=>!r.resolved).slice(0,6);
  if(!rec.length&&!a.unseen)return"";
  const rows=rec.map(r=>`<span class="dchip ${r.kind==='firing'?'fire':'contested'}">${r.kind==='firing'?'&#9650; ':''}${esc((r.title||'').slice(0,54))} <span class="age">${ago(r.created_ts)}</span></span>`).join(" ");
  return `<div class="section alerts"><div class="h"><span class="t">&#9888; Active alerts</span>
    <span class="pill">${rec.length} active${a.unseen?(' · '+a.unseen+' new'):''}</span>
    ${a.unseen?'<button class="btn" data-action="alertseen">mark read</button>':''}</div>
    <div class="dstat">${rows||'<span class="dmeta">none active</span>'}</div></div>`;}
function changesPanel(c){
  if(!c)return"";
  const dl=c.deltas||{},nf=(c.newly_firing||[]),sf=(c.stopped_firing||[]);
  const chip=(t,cls)=>`<span class="dchip ${cls||''}">${esc(t)}</span>`;
  const ev=(c.new_events||[]).slice(0,4).map(e=>`<div class="drow">${e.divergence?'<span class="dchip contested">CONTESTED</span> ':''}${esc((e.title||'').slice(0,72))} <span class="age">${e.size} src</span></div>`).join("");
  const arts=(c.new_articles||[]).slice(0,5).map(a=>`<div class="drow" data-action="article" data-link="${esc(a.link)}"><span class="pri mono">${(a.priority||0).toFixed(0)}</span> <span class="age">${esc((a.source||'').slice(0,16))}</span> ${esc((a.title||'').slice(0,60))}</div>`).join("");
  return `<div class="section changes"><div class="h"><span class="t">What changed &mdash; last ${esc(c.since||'24h')}</span>
    <span class="pill">${c.baseline?'baseline (first run)':'vs '+esc(c.since||'24h')+' ago'}</span></div>
    <div class="dstat">${nf.length?`<span class="dchip fire">&#9650; NEWLY FIRING: ${nf.map(esc).join(', ')}</span>`:''}
      ${sf.length?chip('stopped: '+sf.join(', '),'muted'):''}
      ${chip('+'+(dl.articles||0)+' articles')}${chip((c.new_events||[]).length+' new events')}${chip('+'+(c.new_india_iocs||0)+' india-nexus IOCs','india')}</div>
    ${ev?`<div class="dsub">New events</div>${ev}`:''}
    ${arts?`<div class="dsub">Top new headlines</div>${arts}`:''}
    ${(!ev&&!arts&&!nf.length)?'<div class="empty">no notable changes in the window</div>':''}</div>`;}
function renderCommander(){const items=filtered().slice(0,9),maxm=Math.max(1,...(DATA.momentum||[]).map(m=>Math.abs(m.delta)));
  return kpis()+alertsPanel(DATA.alerts)+changesPanel(DATA.changes)+`<div class="grid2"><div class="section"><div class="h"><span class="t">BLUF &mdash; priority items</span><span class="pill">${items.length}</span></div>
      <table><thead><tr><th>Pri</th><th>Age</th><th>Sector</th><th>Source</th><th>Headline</th></tr></thead>
      <tbody>${items.map(articleRow).join("")||'<tr><td colspan=5 class=empty>no items</td></tr>'}</tbody></table></div>
    <div><div class="section"><div class="h"><span class="t">Indicators &amp; warning</span><span class="pill">${(DATA.stats||{}).firing||0} firing</span></div>
        ${(DATA.indicators||[]).map(indItem).join("")}</div>
      <div class="section"><div class="h"><span class="t">Top judgments</span></div>
        ${(DATA.judgments||[]).slice(0,3).map(j=>`<div class="mom" data-action="judgment" data-id="${esc(j.indicator_id)}" style="cursor:pointer"><span class="l">${esc(j.name)}</span>
           <span class="wep ${WEPCLS[j.probability]||'p3'}">${esc(j.probability||'-')}</span>${cmeter(j.confidence)}</div>`).join("")||'<div class="empty">run judge</div>'}</div>
    </div></div>
  <div class="section"><div class="h"><span class="t">Momentum &mdash; 48h vs prior</span></div>${(DATA.momentum||[]).map(m=>momItem(m,maxm)).join("")}</div>`;}
function spark(vals,w,h,color){
  vals=(vals||[]).map(v=>+v||0);if(vals.length<2)return"";
  const max=Math.max(1,...vals),n=vals.length,W=w||140,H=h||24;
  const pts=vals.map((v,i)=>`${(i/(n-1)*(W-2)+1).toFixed(1)},${(H-1-(v/max)*(H-3)).toFixed(1)}`).join(" ");
  return `<svg class="spark" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><polyline points="${pts}" fill="none" stroke="${color||'#38bdf8'}" stroke-width="1.5" stroke-linejoin="round"/></svg>`;}
function sparkRow(label,vals,color){const last=(vals&&vals.length)?vals[vals.length-1]:0;
  return `<div class="rw"><span class="l" style="width:140px">${esc(label)}</span><span style="flex:1">${spark(vals,170,24,color)}</span><span class="v mono">${last}</span></div>`;}
function trendsSection(){const t=DATA.trends||{};const vol=(t.volume||[]).map(x=>x.n),volIn=(t.volume||[]).map(x=>x.india);
  const snaps=t.snapshots||[],fir=snaps.map(s=>s.firing),inx=snaps.map(s=>s.n_india_iocs);
  if(vol.length<2)return"";
  return `<div class="section"><div class="h"><span class="t">Trends</span><span class="pill">14 days</span></div>
    ${sparkRow('article volume',vol,'#38bdf8')}${sparkRow('India-relevant',volIn,'#ff9356')}
    ${snaps.length>1?sparkRow('firing indicators',fir,'#fb7185'):''}${snaps.length>1?sparkRow('india-nexus IOCs',inx,'#c678dd'):''}
    <div class="dmeta">volume from published dates · firing/IOC trends accrue from snapshots (each refresh)</div></div>`;}
function sourceHealthSection(){const h=DATA.source_health;if(!h||!h.total)return"";
  const pct=Math.round(h.producing/h.total*100);
  const quiet=(h.quiet||[]).map(s=>`<span class="dchip muted">${esc(s.name)} <span class="age">${esc(s.cluster||'')}</span></span>`).join(" ");
  return `<div class="section"><div class="h"><span class="t">Source health</span>
    <span class="pill">${h.producing}/${h.total} producing (${h.days}d)</span></div>
    <div class="rw"><span class="l" style="width:110px">feeds live</span><span class="b"><i style="width:${pct}%"></i></span><span class="v mono">${pct}%</span></div>
    ${h.quiet_count?`<div class="dsub">Quiet (${h.quiet_count}) — no items in ${h.days}d · run <span class="kbd">sources --check</span> to ping</div><div class="dstat">${quiet}</div>`:'<div class="dmeta">all feeds producing</div>'}</div>`;}
function renderDetailed(){const maxm=Math.max(1,...(DATA.momentum||[]).map(m=>Math.abs(m.delta)));
  const maxc=Math.max(1,...(DATA.coverage||[]).map(c=>c.n)),maxs=Math.max(1,...(DATA.sectors||[]).map(s=>s.count));
  const secOpts='<option value="">all sectors</option>'+(DATA.sectors||[]).map(s=>`<option value="${esc(s.key)}" ${s.key===SF?'selected':''}>${esc(s.label)} (${s.count})</option>`).join("");
  return kpis()+`<div class="section"><div class="h"><span class="t">Estimative judgments</span><span class="pill">LLM &middot; local &middot; grounded</span></div>${judgesHtml()}</div>
    <div class="section"><div class="h"><span class="t">Indicators &amp; warning</span><span class="pill">${(DATA.stats||{}).firing||0} firing</span></div>${(DATA.indicators||[]).map(indItem).join("")}</div>
    <div class="grid2"><div class="section"><div class="h"><span class="t">BLUF &mdash; all items</span><span class="pill" id="bcount"></span></div>
      <div class="controls"><button class="tag ${RF==='all'?'on':''}" data-action="region" data-region="all">All</button>
        <button class="tag ${RF==='india'?'on':''}" data-action="region" data-region="india">India</button>
        <button class="tag ${RF==='world'?'on':''}" data-action="region" data-region="world">World</button>
        <select data-action="sector">${secOpts}</select>
        <input data-action="search" id="q" placeholder="filter headlines (/)" value="${esc(Q)}"></div>
      <table><thead><tr><th>Pri</th><th>Age</th><th>Sector</th><th>Source</th><th>Headline</th></tr></thead><tbody id="rows"></tbody></table></div>
      <div><div class="section"><div class="h"><span class="t">Momentum</span><span class="pill">48h</span></div>${(DATA.momentum||[]).map(m=>momItem(m,maxm)).join("")}</div>
        ${trendsSection()}${sourceHealthSection()}
        <div class="section"><div class="h"><span class="t">Coverage spread</span><span class="pill">bias</span></div>
          ${(DATA.coverage||[]).map(c=>`<div class="rw"><span class="l">${esc(c.cluster)}</span><span class="b"><i style="width:${Math.round(c.n/maxc*100)}%"></i></span><span class="v mono">${c.n}</span></div>`).join("")}</div>
        <div class="section"><div class="h"><span class="t">Sectors</span></div>
          ${(DATA.sectors||[]).map(s=>`<div class="rw"><span class="l" style="width:160px">${esc(s.label)}</span><span class="b"><i style="width:${Math.round(s.count/maxs*100)}%"></i></span><span class="v mono">${s.count}</span></div>`).join("")}</div>
      </div></div>`;}
function renderRows(){const el=document.getElementById("rows");if(!el)return;const items=filtered();
  el.innerHTML=items.slice(0,80).map(articleRow).join("")||'<tr><td colspan=5 class=empty>no items match</td></tr>';
  const bc=document.getElementById("bcount");if(bc)bc.textContent=items.length+" shown";}
function applyFilters(){if(VIEW==="events")renderEventsList();else renderRows();}
function healthStrip(){const st=DATA.status||{};
  document.getElementById("hstrip").innerHTML=
    `<span class="s"><span class="sdot ${online?'ok':'bad'}"></span>server ${online?'live':'offline'}</span>
     <span class="s"><span class="sdot ${HEALTH.ollama?'ok':'bad'}"></span>brain ${HEALTH.ollama?esc(HEALTH.model||'up'):'down'}</span>
     <span class="s">last ingest ${ago(st.last_ingest)} ago</span>
     <span class="s">last judged ${ago(st.last_judge)} ago</span>
     ${(DATA.alerts&&DATA.alerts.unseen)?`<span class="s abadge">&#9888; ${DATA.alerts.unseen} new alert${DATA.alerts.unseen!=1?'s':''}</span>`:''}
     <span class="s" style="margin-left:auto">${esc(DATA.generated||'')}</span>`;}
/* ---- graph view: entity correlation (vanilla force layout, offline) ---- */
const GTYPE={country:'#38bdf8',actor:'#fb7185',org:'#fbbf24',vuln:'#34d399',malware:'#a78bfa',asn:'#94a3b8'};
let _glay={sig:null,nodes:null};
function _gh(s){let h=0;for(let i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))>>>0;return h;}
function layoutGraph(g){
  const sig=g.nodes.map(n=>n.id).sort().join("|");
  if(_glay.sig===sig)return _glay.nodes;
  const W=680,H=440,N=g.nodes.length||1,pos={};
  g.nodes.forEach((n,i)=>{const a=i/N*6.283,h=_gh(n.id);
    pos[n.id]={x:W/2+Math.cos(a)*150+((h%50)-25),y:H/2+Math.sin(a)*120+(((h>>5)%50)-25),vx:0,vy:0};});
  for(let it=0;it<320;it++){
    for(let i=0;i<g.nodes.length;i++)for(let j=i+1;j<g.nodes.length;j++){
      const A=pos[g.nodes[i].id],B=pos[g.nodes[j].id];
      let dx=A.x-B.x,dy=A.y-B.y,d2=dx*dx+dy*dy+0.1,d=Math.sqrt(d2),f=1500/d2;
      A.vx+=dx/d*f;A.vy+=dy/d*f;B.vx-=dx/d*f;B.vy-=dy/d*f;}
    (g.edges||[]).forEach(e=>{const A=pos[e.source],B=pos[e.target];if(!A||!B)return;
      let dx=B.x-A.x,dy=B.y-A.y,d=Math.sqrt(dx*dx+dy*dy)||1,f=(d-90)*0.02*Math.min(3,e.weight);
      A.vx+=dx/d*f;A.vy+=dy/d*f;B.vx-=dx/d*f;B.vy-=dy/d*f;});
    g.nodes.forEach(n=>{const P=pos[n.id];P.vx+=(W/2-P.x)*0.003;P.vy+=(H/2-P.y)*0.003;
      P.x+=Math.max(-14,Math.min(14,P.vx));P.y+=Math.max(-14,Math.min(14,P.vy));P.vx*=0.86;P.vy*=0.86;
      P.x=Math.max(24,Math.min(W-24,P.x));P.y=Math.max(30,Math.min(H-18,P.y));});}
  const out=g.nodes.map(n=>({...n,x:pos[n.id].x,y:pos[n.id].y}));
  _glay={sig,nodes:out};return out;}
function renderGraph(){const g=DATA.graph||{nodes:[],edges:[]},s=DATA.stats||{};
  if(!g.nodes||!g.nodes.length)return kpis()+`<div class="section"><div class="h"><span class="t">Entity correlation graph</span></div>
    <div class="empty">No entities in window &mdash; they come from enrich (gazetteer in sectors.yaml).</div></div>`;
  return kpis()+`<div class="section"><div class="h"><span class="t">Entity correlation graph</span>
    <span class="pill">${s.entities||0} entities &middot; ${s.links||0} links</span></div>
    <div class="glegend">${Object.entries(GTYPE).map(([t,c])=>`<span><i style="background:${c}"></i>${t}</span>`).join("")}
      <span style="color:var(--faint)">click a node for its articles &amp; links</span></div>
    <svg id="graph" viewBox="0 0 680 440" preserveAspectRatio="xMidYMid meet"></svg></div>`;}
function drawGraph(){const svg=document.getElementById("graph");if(!svg)return;
  const g=DATA.graph||{nodes:[],edges:[]};if(!g.nodes||!g.nodes.length)return;
  const nodes=layoutGraph(g),P={};nodes.forEach(n=>P[n.id]=n);
  const maxC=Math.max(1,...nodes.map(n=>n.count));let h='';
  (g.edges||[]).forEach(e=>{const A=P[e.source],B=P[e.target];if(!A||!B)return;
    const xl=(A.type==='malware'||B.type==='malware'||A.type==='asn'||B.type==='asn');
    h+=`<line x1="${A.x.toFixed(1)}" y1="${A.y.toFixed(1)}" x2="${B.x.toFixed(1)}" y2="${B.y.toFixed(1)}" stroke="${xl?'#7c6cf0':'#3a506b'}" stroke-opacity="${xl?0.85:0.55}" stroke-width="${Math.min(4,e.weight)}"/>`;});
  nodes.forEach(n=>{const r=5+Math.round(n.count/maxC*10),c=GTYPE[n.type]||'#8194ab';
    h+=`<g class="gnode" data-action="entity" data-id="${esc(n.id)}">
      <circle cx="${n.x.toFixed(1)}" cy="${n.y.toFixed(1)}" r="${r}" fill="${c}" fill-opacity="0.92" stroke="#0a111c" stroke-width="1.5"/>
      <text x="${n.x.toFixed(1)}" y="${(n.y-r-3).toFixed(1)}" text-anchor="middle">${esc(n.label)}</text></g>`;});
  svg.innerHTML=h;}
function drawerEntity(name){const g=DATA.graph||{nodes:[],edges:[]};
  const links=(g.edges||[]).filter(e=>e.source===name||e.target===name)
    .map(e=>({o:e.source===name?e.target:e.source,w:e.weight})).sort((x,y)=>y.w-x.w);
  const arts=(DATA.top||[]).filter(a=>(a.entities||[]).includes(name)).slice(0,12);
  const node=(g.nodes||[]).find(n=>n.id===name)||{};
  return `<h3>${esc(name)}</h3><div class="dmeta">${esc(node.type||'entity')} &middot; ${node.count||arts.length} articles &middot; ${links.length} connections</div>
    <div style="margin:7px 0"><button class="btn" data-action="askentity" data-id="${esc(name)}">&#129504; Ask AI about ${esc(name)}</button></div><div id="entityai"></div>
    ${links.length?`<div class="h"><span class="t">Connected entities</span></div><div>${links.map(l=>`<span class="chip" data-action="entity" data-id="${esc(l.o)}" style="cursor:pointer">${esc(l.o)} &middot; ${l.w}</span>`).join(" ")}</div>`:""}
    <div class="h" style="margin-top:12px"><span class="t">Articles (${arts.length})</span></div>
    ${arts.map(a=>`<div class="evrow" data-action="article" data-link="${esc(a.link)}">
      <span class="rel ${esc(a.reliability||'')}">${esc(a.reliability||'?')}</span>
      <span><a href="${esc(safeUrl(a.link))}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></span></div>`).join("")||'<div class="empty">no articles in window</div>'}
    ${noteBlock("entity:"+name)}`;}

/* ---- ask the corpus (RAG) ---- */
function askHtml(r){
  if(!r)return"";
  if(r.error)return `<div class="empty">${esc(r.error)}</div>`;
  if(!r.answer)return `<div class="empty">no answer</div>`;
  const maxN=(r.retrieved||r.sources||[]).length;
  const ans=esc(r.answer).replace(/\[(\d+)\]/g,(m,n)=>(+n>=1&&+n<=maxN)?`<sup class="cite">[${n}]</sup>`:m);
  const warn=r.uncited?`<div class="fdiv">&#9888; answer not cited &mdash; treat with caution</div>`:"";
  const src=(r.sources||[]).map(s=>`<div class="evrow"><span class="rel ${esc(s.grade)}">${esc(s.grade)}</span>
    <span>[${esc(s.n)}] <a href="${esc(safeUrl(s.link))}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a>
    <div class="dmeta">${esc(s.source)} &middot; ${s.region==='india'?'India':'World'} &middot; ~${esc(s.sim)}</div></span></div>`).join("");
  return `<div class="jud"><div class="body" style="font-size:14px;line-height:1.6">${ans}</div>${warn}</div>
    <div class="h"><span class="t">Sources (${(r.sources||[]).length})</span></div>${src||'<div class="empty">no cited sources</div>'}
    <div class="dmeta" style="margin-top:8px">cited passages only &middot; ${esc(r.model||'')} &middot; never fabricated</div>`;}
function renderAsk(){return kpis()+`<div class="section"><div class="h"><span class="t">Ask the corpus &mdash; RAG</span>
    <span class="pill">grounded &middot; cited &middot; local</span></div>
    <div class="controls"><input id="askq" data-action="askinput" placeholder="ask a question about the intel&hellip; (Enter)" style="flex:1;min-width:260px" value="${esc(ASKQ)}">
      <button class="btn ${ASKING?'':'on'}" data-action="ask">${ASKING?'thinking&hellip;':'Ask'}</button></div>
    <div id="askresult">${ASKRES?askHtml(ASKRES):'<div class="empty">Type a question &mdash; the local model answers ONLY from retrieved articles, with citations. Nothing is fabricated; if the corpus lacks the answer it says so.</div>'}</div></div>`;}
async function askSubmit(){const inp=document.getElementById("askq");if(!inp||ASKING)return;
  ASKQ=inp.value.trim();if(!ASKQ)return;
  ASKING=true;const box=document.getElementById("askresult");
  if(box)box.innerHTML='<div class="empty">retrieving + reasoning locally&hellip; (a few seconds)</div>';
  try{const r=await fetch("/api/ask?q="+encodeURIComponent(ASKQ),{cache:"no-store"});ASKRES=await r.json();}
  catch(e){ASKRES={error:"request failed — is the server running?"};}
  ASKING=false;const b2=document.getElementById("askresult");if(b2)b2.innerHTML=askHtml(ASKRES);}
async function askEntity(name){const box=document.getElementById("entityai");if(box)box.innerHTML='<div class="empty">profiling locally&hellip; (a few seconds)</div>';
  try{const r=await fetch("/api/ask?entity="+encodeURIComponent(name),{cache:"no-store"});const j=await r.json();if(box)box.innerHTML=askHtml(j);}
  catch(e){if(box)box.innerHTML='<div class="empty">request failed — is the server running?</div>';}}
async function doSearch(q){q=(q||"").trim();if(q.length<2)return;openDrawer('<div class="empty">searching&hellip;</div>');
  try{const r=await fetch("/api/search?q="+encodeURIComponent(q),{cache:"no-store"});openDrawer(searchDrawer(await r.json()));}
  catch(e){openDrawer('<div class="empty">search failed — is the server running?</div>');}}
function searchDrawer(j){
  const a=(j.articles||[]).map(x=>`<div class="evrow"><span class="pri mono">${(x.priority||0).toFixed(0)}</span>
    <span><a href="${esc(safeUrl(x.link))}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>
    <div class="dmeta">${esc(x.source||'')}${x.region==='india'?' &middot; India':''}</div></span></div>`).join("");
  const io=(j.iocs||[]).map(x=>`<div class="evrow"><span class="rel B">${esc(x.ioc_type)}</span>
    <span class="mono" style="word-break:break-all">${esc(x.indicator)} <span class="age">${esc(x.threat||'')}${x.india_nexus?' &middot; india-nexus':''}</span></span></div>`).join("");
  const ev=(j.events||[]).map(x=>`<div class="evrow" data-action="event" data-id="${esc(x.id)}"><span>&#11041; ${esc(x.title)} <span class="age">(${x.size} src)</span></span></div>`).join("");
  return `<h3>Search &middot; "${esc(j.q||'')}"</h3>
    <div class="h"><span class="t">Articles</span><span class="pill">${(j.articles||[]).length}</span></div>${a||'<div class="empty">none</div>'}
    <div class="h"><span class="t">IOCs</span><span class="pill">${(j.iocs||[]).length}</span></div>${io||'<div class="empty">none</div>'}
    <div class="h"><span class="t">Events</span><span class="pill">${(j.events||[]).length}</span></div>${ev||'<div class="empty">none</div>'}`;}

/* ---- analyst annotations (local notes / pins) ---- */
function notesFor(target){return (DATA.annotations||{})[target]||[];}
function noteDot(target){return notesFor(target).length?' <span class="ndot" title="has analyst notes">&#128221;</span>':'';}
function noteItems(list){return (list||[]).map(n=>`<div class="drow">${n.pinned?'<span class="dchip">PIN</span> ':''}${esc(n.note)}</div>`).join("")||'<div class="empty">no notes yet</div>';}
function noteBlock(target){const list=notesFor(target);
  return `<div class="notes"><div class="h"><span class="t">Analyst notes</span>${list.length?`<span class="pill">${list.length}</span>`:''}</div>
    <div id="notelist">${noteItems(list)}</div>
    <div class="noterow"><input id="noteinput" data-action="noteinput" placeholder="add a note&hellip; (Enter)" maxlength="1000">
      <button class="btn" data-action="notesave" data-target="${esc(target)}">Add</button></div></div>`;}
async function saveNote(target){const inp=document.getElementById("noteinput");if(!inp)return;
  const v=inp.value.trim();if(!v||inp.disabled)return;inp.disabled=true;
  try{const r=await fetch("/api/annotate",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({target:target,note:v})});
    const j=await r.json();
    if(j&&j.ok){if(!DATA.annotations)DATA.annotations={};
      const list=DATA.annotations[target]=DATA.annotations[target]||[];list.unshift({note:v,pinned:false});
      const box=document.getElementById("notelist");if(box)box.innerHTML=noteItems(list);inp.value="";}}
  catch(e){}
  inp.disabled=false;inp.focus();}

/* ---- threats view: IOC / malicious-infrastructure (abuse.ch, honest counts) ---- */
function iocBar(rows,labelFn,max,flag){return (rows||[]).map(r=>
  `<div class="rw"><span class="l" style="width:220px">${labelFn(r)}</span>
    <span class="b"><i class="${flag&&flag(r)?'inx':''}" style="width:${Math.round(r.c/max*100)}%"></i></span>
    <span class="v mono">${r.c}</span></div>`).join("");}
function drawerIoc(r){return `<h3 style="word-break:break-all">${esc(r.indicator)}</h3>
   <div class="dmeta"><span class="rel ${esc(r.reliability||'')}">${esc(r.reliability||'?')}</span> ${esc(r.ioc_type)} &middot; ${esc(r.source)}
     &middot; ${r.country?esc(r.country):'geo ?'}${r.asn?' &middot; AS'+r.asn+' '+esc(r.as_name||''):''}</div>
   ${r.threat?`<p>malware / threat: <b>${esc(r.threat)}</b></p>`:''}
   ${r.confidence!=null?`<div class="dmeta">feed confidence: ${esc(r.confidence)}</div>`:''}
   <div class="dmeta">last seen ${age(r.last_seen_ts)} ago &middot; flagged india-nexus (hosting geo IN or gazetteer ASN)</div>
   ${(r.tags||[]).length?`<div style="margin-top:8px">${r.tags.map(t=>`<span class="chip">${esc(t)}</span>`).join("")}</div>`:''}
   <div class="dmeta" style="margin-top:10px">abuse.ch ${esc(r.source)} &middot; hosting infrastructure, not a named victim &middot; observed counts, never fabricated</div>
   ${noteBlock("ioc:"+r.indicator)}`;}
/* offline world map: Natural Earth borders (static asset) projected equirectangular */
let _WORLD=null,_WORLDREQ=false;
function _loadWorld(){if(_WORLD||_WORLDREQ)return;_WORLDREQ=true;
  fetch("/static/world.geo.json",{cache:"force-cache"}).then(r=>r.json()).then(j=>{_WORLD=j;if(VIEW==="threats")render();}).catch(()=>{_WORLDREQ=false;});}
function _geoPath(geom){const px=lon=>((lon+180)/360*720),py=lat=>((84-lat)/140*380);
  const ring=r=>{let d="M";for(let i=0;i<r.length;i++){d+=(i?"L":"")+px(r[i][0]).toFixed(1)+","+py(r[i][1]).toFixed(1);}return d+"Z";};
  const polys=geom.type==="Polygon"?[geom.coordinates]:(geom.type==="MultiPolygon"?geom.coordinates:[]);
  let d="";polys.forEach(poly=>poly.forEach(ring2=>{d+=ring(ring2);}));return d;}
const _CC={IN:[22,79],US:[39,-98],CN:[35,103],RU:[61,90],DE:[51,10],BR:[-10,-52],GB:[54,-2],CA:[58,-106],NL:[52,5],FR:[46,2],SG:[1.3,103.8],KR:[37,128],HK:[22.3,114.1],ID:[-2,118],JP:[36,138],TR:[39,35],UA:[49,32],IR:[32,53],VN:[16,108],TH:[15,101],PK:[30,69],BD:[24,90],TW:[24,121],ZA:[-29,24],AU:[-25,134],IT:[42,12],ES:[40,-4],PL:[52,19],RO:[46,25],SE:[62,15],FI:[64,26],MY:[4,102],PH:[12,122],AE:[24,54],SA:[24,45],MX:[23,-102],AR:[-35,-65],NG:[9,8],EG:[26,30],IL:[31,35],CH:[47,8],CZ:[49,15],AT:[47,14],HU:[47,19],BG:[43,25],KZ:[48,67],LT:[55,24],LV:[57,25],MD:[47,28],BY:[53,28],NP:[28,84],LK:[7,81],MM:[21,96],KH:[12,105],KP:[40,127]};
function _arc(ax,ay,bx,by,curve){const mx=(ax+bx)/2,my=(ay+by)/2,dx=bx-ax,dy=by-ay,L=Math.hypot(dx,dy)||1,nx=-dy/L,ny=dx/L,off=L*curve;
  return `M${ax.toFixed(1)},${ay.toFixed(1)} Q${(mx+nx*off).toFixed(1)},${(my+ny*off).toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}`;}
function iocMap(io){   // India attack map: hosting choropleth + animated inbound/outbound streams
  const rows=(io.geo_all||io.by_country||[]),counts={},india={};
  rows.forEach(r=>{counts[r.country]=r.c;if(r.india)india[r.country]=r.india;});
  if(!_WORLD){_loadWorld();return `<div class="section"><div class="h"><span class="t">Threat infrastructure — hosting relative to India</span></div><div class="empty">loading world map&hellip;</div></div>`;}
  const px=lon=>((lon+180)/360*720),py=lat=>((84-lat)/140*380),IX=px(79),IY=py(22.5);
  const max=Math.max(1,...Object.values(counts),1);
  const land=_WORLD.features.map(f=>{const cc=f.p,n=counts[cc]||0,isIN=cc==="IN";
    let fill="#0f1f2e",op=0.6;
    if(n>0){const t=Math.log(1+n)/Math.log(1+max);op=0.85;
      fill=isIN?"#3a2a1e":(t>0.66?"#3a1622":t>0.4?"#33270f":"#143042");}
    return `<path d="${_geoPath(f.geometry)}" fill="${fill}" fill-opacity="${op}" stroke="${isIN?'var(--india)':'#22384e'}" stroke-width="${isIN?1.2:0.35}"><title>${esc(cc)}${n?(' — '+n+' indicator'+(n!==1?'s':'')+(india[cc]?(' · '+india[cc]+' india-nexus'):'')):''}</title></path>`;}).join("");
  const inb=rows.filter(r=>r.country!=="IN"&&_CC[r.country]).slice(0,8);   // calmer: top 8 hosting countries
  const imax=Math.max(1,...inb.map(r=>r.c));
  const inStreams=inb.map((r,i)=>{const c=_CC[r.country],sx=px(c[1]),sy=py(c[0]),d=_arc(sx,sy,IX,IY,0.16),dur=(3.0+(1-r.c/imax)*2.4).toFixed(2);
    return `<path d="${d}" fill="none" stroke="#fb7185" stroke-opacity="0.09" stroke-width="0.6"/>`+
      `<circle r="${(1.3+1.9*r.c/imax).toFixed(1)}" fill="#fb7185" fill-opacity="0.85"><animateMotion dur="${dur}s" begin="${(i*0.21).toFixed(2)}s" repeatCount="indefinite" path="${d}"/></circle>`;}).join("");
  const outStreams=inb.slice(0,5).map((r,i)=>{const c=_CC[r.country],dx=px(c[1]),dy=py(c[0]),d=_arc(IX,IY,dx,dy,-0.16);
    return `<path d="${d}" fill="none" stroke="#38bdf8" stroke-opacity="0.09" stroke-width="0.6"/>`+
      `<circle r="1.7" fill="#38bdf8" fill-opacity="0.8"><animateMotion dur="3.4s" begin="${(i*0.27).toFixed(2)}s" repeatCount="indefinite" path="${d}"/></circle>`;}).join("");
  const hub=`<circle cx="${IX.toFixed(1)}" cy="${IY.toFixed(1)}" r="4.5" fill="var(--india)" stroke="#0a111c" stroke-width="1"/>`+
    `<circle cx="${IX.toFixed(1)}" cy="${IY.toFixed(1)}" r="5" fill="none" stroke="var(--india)" stroke-width="1.2"><animate attributeName="r" values="5;17;5" dur="2.6s" repeatCount="indefinite"/><animate attributeName="stroke-opacity" values="0.85;0;0.85" dur="2.6s" repeatCount="indefinite"/></circle>`+
    `<text x="${IX.toFixed(1)}" y="${(IY-9).toFixed(1)}" text-anchor="middle" fill="#ffd9b0" font-size="11" font-weight="700">INDIA</text>`;
  return `<div class="section"><div class="h"><span class="t">Threat infrastructure — hosting relative to India</span>
    <span class="pill">${io.india_nexus} on Indian networks · ${inb.length} hosting countries</span></div>
    <svg viewBox="0 0 720 380" class="iocmap" preserveAspectRatio="xMidYMid meet"><rect width="720" height="380" fill="#070f1a"/>${land}${inStreams}${outStreams}${hub}</svg>
    <div class="maplegend"><span><i style="background:#fb7185"></i>hosted abroad (global feeds)</span><span><i style="background:#38bdf8"></i>on Indian networks (India-nexus)</span></div>
    <div class="dmeta">Where malicious infrastructure from open feeds is hosted, centred on India — <b>hosting geography, not live attack telemetry</b>. Observed counts, never fabricated.</div></div>`;}
function renderThreats(){const io=DATA.iocs;
  if(!DATA.has_iocs||!io)return `<div class="section"><div class="h"><span class="t">Threat infrastructure &mdash; abuse.ch</span></div>
    <div class="empty">No IOCs yet &mdash; run <span class="kbd">python trinetra.py ioc</span> (live) or <span class="kbd">python trinetra.py seed-ioc</span> (offline). Feeds: Feodo Tracker, ThreatFox, URLhaus.</div></div>`;
  const kpi=`<div class="strip">
    <div class="kpi india"><div class="v mono">${io.india_nexus||0}</div><div class="k">ON INDIAN NETWORKS</div></div>
    <div class="kpi"><div class="v mono">${io.total||0}</div><div class="k">FEED INDICATORS</div></div>
    <div class="kpi"><div class="v mono">${(io.by_country||[]).length}</div><div class="k">HOSTING GEOS</div></div>
    <div class="kpi"><div class="v mono">${(io.by_asn||[]).length}</div><div class="k">HOSTING ASNS</div></div>
    <div class="kpi"><div class="v mono">${(io.by_malware||[]).length}</div><div class="k">MALWARE FAMILIES</div></div>
    <div class="kpi"><div class="v mono">${(io.sources||[]).length}</div><div class="k">FEEDS</div></div></div>`;
  const maxc=Math.max(1,...(io.by_country||[]).map(r=>r.c));
  const maxa=Math.max(1,...(io.by_asn||[]).map(r=>r.c));
  const maxm=Math.max(1,...(io.by_malware||[]).map(r=>r.c));
  const geo=iocBar(io.by_country,r=>`<span class="badge ${r.country==='IN'?'in':'wo'}">${esc(r.country)}</span>${r.india?` <span class="age">${r.india} india</span>`:''}`,maxc,r=>r.india>0);
  const asn=iocBar(io.by_asn,r=>`<span class="mono">AS${esc(r.asn)}</span> <span class="age">${esc(r.as_name||r.country||'')}</span>`,maxa,r=>r.india>0);
  const mal=iocBar(io.by_malware,r=>esc(r.threat),maxm);
  const types=(io.by_type||[]).map(t=>`<span class="chip">${esc(t.ioc_type)} <b>${t.c}</b></span>`).join("");
  const prov=(io.sources||[]).map(s=>`<span class="chip"><span class="rel ${esc(s.reliability||'')}">${esc(s.reliability||'?')}</span> ${esc(s.source)} <b>${s.c}</b> &middot; ${ago(s.fetched)} ago</span>`).join("");
  const irows=(io.india||[]).map(r=>`<tr data-action="ioc" data-ind="${esc(r.indicator)}">
     <td><span class="rel ${esc(r.reliability||'')}">${esc(r.reliability||'?')}</span></td>
     <td class="mono">${esc(r.ioc_type)}</td>
     <td class="mono" style="word-break:break-all;max-width:240px">${esc(r.indicator)}</td>
     <td>${esc(r.threat||'-')}</td>
     <td class="mono">${r.asn?'AS'+esc(r.asn):''} <span class="age">${esc(r.as_name||r.country||'')}</span></td>
     <td class="age mono">${age(r.last_seen_ts)}</td></tr>`).join("");
  const lead=`Of <b>${io.total}</b> indicators in open threat feeds this window, <b>${io.india_nexus}</b> `
    +`are hosted on Indian networks or India-linked ASNs`
    +`${io.india_nexus<=5?' — India-hosted malicious infrastructure is low; most sits abroad':''}.`;
  return kpi+iocMap(io)
    +`<div class="section"><div class="h"><span class="t">On Indian networks — India-hosted or India-linked infrastructure</span>
        <span class="pill">${(io.india||[]).length} shown &middot; geo IN or gazetteer ASN</span></div>
        <div class="dmeta" style="margin:2px 0 9px">${lead}</div>
        <table><thead><tr><th>Rel</th><th>Type</th><th>Indicator</th><th>Malware</th><th>Hosting</th><th>Seen</th></tr></thead>
        <tbody>${irows||'<tr><td colspan=6 class=empty>none on Indian networks in this window</td></tr>'}</tbody></table>
        <div class="dmeta" style="margin-top:8px">hosting location, not victim &middot; click a row for detail &middot; counts observed, never fabricated</div></div>`
    +`<div class="grid2">
      <div>
        <div class="section"><div class="h"><span class="t">Hosting geography</span><span class="pill">top ${(io.by_country||[]).length}</span></div>${geo||'<div class="empty">no geo data</div>'}</div>
        <div class="section"><div class="h"><span class="t">Hosting ASNs</span></div>${asn||'<div class="empty">no asn data</div>'}</div>
      </div>
      <div>
        <div class="section"><div class="h"><span class="t">Malware families</span></div>${mal||'<div class="empty">none</div>'}</div>
        <div class="section"><div class="h"><span class="t">Indicator types</span></div><div style="display:flex;flex-wrap:wrap;gap:6px">${types||'<span class="dmeta">-</span>'}</div></div>
        <div class="section"><div class="h"><span class="t">Feeds &amp; freshness</span></div><div style="display:flex;flex-wrap:wrap;gap:6px">${prov||'<span class="dmeta">no feeds</span>'}</div></div>
      </div></div>`;}

const VIEWS={commander:renderCommander,detailed:renderDetailed,events:renderEvents,graph:renderGraph,threats:renderThreats,ask:renderAsk};
function render(){document.getElementById("stage").innerHTML=(VIEWS[VIEW]||renderCommander)();
  if(VIEW==="detailed")renderRows();if(VIEW==="events")renderEventsList();if(VIEW==="graph")drawGraph();healthStrip();
  document.getElementById("foot").innerHTML="TRINETRA &middot; local &amp; offline &middot; no cloud &middot; no telemetry &middot; "
    +(DATA.has_llm?"LLM layer active":"LLM layer idle")+" &middot; window "+esc(SINCE||"all")
    +" &middot; <span class='kbd'>c</span>/<span class='kbd'>d</span>/<span class='kbd'>e</span>/<span class='kbd'>g</span>/<span class='kbd'>t</span>/<span class='kbd'>a</span> views, <span class='kbd'>/</span> search, <span class='kbd'>r</span> refresh";
  writeHash();}

/* ---- live fetch ---- */
async function fetchData(){try{const r=await fetch("/api/data?since="+encodeURIComponent(SINCE),{cache:"no-store"});
    if(!r.ok)throw new Error(r.status);DATA=await r.json();online=true;lastFetch=Date.now();
    document.getElementById("offline").classList.remove("show");render();
  }catch(e){online=false;document.getElementById("offline").classList.add("show");healthStrip();tickAgo();}
  document.getElementById("loading").classList.add("hide");}
async function fetchHealth(){try{const r=await fetch("/health",{cache:"no-store"});HEALTH=await r.json();}catch(e){HEALTH={ollama:false};}healthStrip();}
function tickAgo(){const el=document.getElementById("updated");if(!el)return;
  if(!online){el.textContent="snapshot";return;}el.textContent="updated "+ago(lastFetch/1000);}
function setupAuto(){if(TIMER){clearInterval(TIMER);TIMER=null;}
  if(AUTO)TIMER=setInterval(()=>{const a=document.activeElement;if(a&&(a.id==="q"||a.id==="askq"))return;if(ASKING)return;fetchData();},15000);}

/* ---- url state ---- */
function writeHash(){const p=new URLSearchParams();p.set("v",VIEW);if(SINCE)p.set("w",SINCE);
  if(RF!=="all")p.set("r",RF);if(SF)p.set("s",SF);if(Q)p.set("q",Q);if(EVDIV)p.set("x","1");
  history.replaceState(null,"","#"+p.toString());}
function readHash(){const p=new URLSearchParams(location.hash.slice(1));
  const AW=["24h","3d","7d","30d",""];
  if(p.get("v"))VIEW=p.get("v");if(p.has("w")&&AW.includes(p.get("w")))SINCE=p.get("w");
  RF=p.get("r")||"all";SF=p.get("s")||"";Q=p.get("q")||"";EVDIV=p.get("x")==="1";
  document.querySelectorAll('#viewseg button').forEach(b=>b.classList.toggle("on",b.dataset.view===VIEW));
  const sel=document.getElementById("sincesel");if(sel)sel.value=SINCE;}

/* ---- events (delegation -> survives re-render) ---- */
function setView(v){VIEW=v;document.querySelectorAll('#viewseg button').forEach(b=>b.classList.toggle("on",b.dataset.view===v));render();}
document.addEventListener("click",e=>{const el=e.target.closest("[data-action]");if(!el)return;const a=el.dataset.action;
  if(a==="view"){setView(el.dataset.view);}
  else if(a==="region"){RF=el.dataset.region;el.parentNode.querySelectorAll('[data-action=region]').forEach(b=>b.classList.toggle("on",b===el));applyFilters();writeHash();}
  else if(a==="evdiv"){EVDIV=!EVDIV;el.classList.toggle("on",EVDIV);renderEventsList();writeHash();}
  else if(a==="refresh"){fetchData();fetchHealth();}
  else if(a==="auto"){AUTO=!AUTO;document.getElementById("autobtn").classList.toggle("on",AUTO);setupAuto();}
  else if(a==="article"){if(e.target.closest("a"))return;const x=findArticle(el.dataset.link);if(x)openDrawer(drawerArticle(x));}
  else if(a==="indicator"){const x=findIndicator(el.dataset.id);if(x)openDrawer(drawerIndicator(x));}
  else if(a==="judgment"){const x=findJudgment(el.dataset.id);if(x)openDrawer(drawerJudgment(x));}
  else if(a==="event"){const x=findEvent(el.dataset.id);if(x)openDrawer(drawerEvent(x));}
  else if(a==="entity"){if(el.dataset.id)openDrawer(drawerEntity(el.dataset.id));}
  else if(a==="ioc"){const x=findIoc(el.dataset.ind);if(x)openDrawer(drawerIoc(x));}
  else if(a==="ask"){askSubmit();}
  else if(a==="alertseen"){fetch("/api/alerts/seen",{cache:"no-store"}).finally(()=>fetchData());}
  else if(a==="askentity"){askEntity(el.dataset.id);}
  else if(a==="notesave"){saveNote(el.dataset.target);}
  else if(a==="widen"){SINCE=el.dataset.since;const sel=document.getElementById("sincesel");if(sel)sel.value=SINCE;writeHash();fetchData();}});
document.addEventListener("change",e=>{const el=e.target.closest("[data-action]");if(!el)return;
  if(el.dataset.action==="since"){SINCE=el.value;writeHash();fetchData();}
  else if(el.dataset.action==="sector"){SF=el.value;renderRows();writeHash();}});
document.addEventListener("input",e=>{const el=e.target.closest("[data-action]");if(!el)return;
  if(el.dataset.action==="search"){Q=el.value.toLowerCase();applyFilters();writeHash();}
  else if(el.dataset.action==="askinput"){ASKQ=el.value;}});   // verbatim (no lowercasing)
document.getElementById("overlay").addEventListener("click",closeDrawer);
document.getElementById("drawerx").addEventListener("click",closeDrawer);
document.addEventListener("keydown",e=>{
  if(e.target.id==="askq"&&e.key==="Enter"){askSubmit();return;}
  if(e.target.id==="gsearch"&&e.key==="Enter"){doSearch(e.target.value);return;}
  if(e.target.id==="noteinput"&&e.key==="Enter"){const b=document.querySelector('[data-action=notesave]');if(b)saveNote(b.dataset.target);return;}
  if(e.target.tagName==="INPUT")return;
  if(e.key==="Escape")closeDrawer();
  else if(e.key==="c")setView("commander");
  else if(e.key==="d")setView("detailed");
  else if(e.key==="e")setView("events");
  else if(e.key==="g")setView("graph");
  else if(e.key==="t")setView("threats");
  else if(e.key==="a")setView("ask");
  else if(e.key==="r"){fetchData();fetchHealth();}
  else if(e.key==="/"){e.preventDefault();if(VIEW==="commander")setView("detailed");const q=document.getElementById("q");if(q)q.focus();}});

readHash();render();setupAuto();setInterval(tickAgo,1000);fetchData();fetchHealth();
