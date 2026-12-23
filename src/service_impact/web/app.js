'use strict';
/* Layout is based exclusively on the returned dependency graph. */
function layoutGraph(graph, showOwnership=false) {
  const nodes=graph.nodes.filter(n=>n.kind==='Service'||n.kind==='Resource'||(showOwnership&&n.kind==='Team'));
  const ids=new Set(nodes.map(n=>n.id));
  const dependencies=graph.edges.filter(e=>e.type==='DEPENDS_ON'&&ids.has(e.source)&&ids.has(e.target));
  const vertices=nodes.filter(n=>n.kind!=='Team').map(n=>n.id).sort();
  const links=new Map(vertices.map(id=>[id,[]]));
  for(const e of dependencies) if(links.has(e.source)&&links.has(e.target)) links.get(e.source).push(e.target);
  let index=0;const stack=[],onStack=new Set(),idx=new Map(),low=new Map(),components=[];
  function visit(id){idx.set(id,index);low.set(id,index++);stack.push(id);onStack.add(id);
    for(const target of links.get(id)){if(!idx.has(target)){visit(target);low.set(id,Math.min(low.get(id),low.get(target)));}else if(onStack.has(target))low.set(id,Math.min(low.get(id),idx.get(target)));}
    if(low.get(id)===idx.get(id)){const c=[];let v;do{v=stack.pop();onStack.delete(v);c.push(v);}while(v!==id);components.push(c.sort());}}
  for(const id of vertices)if(!idx.has(id))visit(id);
  const component=new Map();components.forEach((list,i)=>list.forEach(id=>component.set(id,i)));
  const next=components.map(()=>new Set());for(const e of dependencies){const a=component.get(e.source),b=component.get(e.target);if(a!==undefined&&b!==undefined&&a!==b)next[a].add(b);}
  const ranks=new Map();function rank(i){if(ranks.has(i))return ranks.get(i);const value=next[i].size?1+Math.max(...Array.from(next[i],rank)):0;ranks.set(i,value);return value;}
  components.forEach((_,i)=>rank(i));const maxRank=Math.max(0,...ranks.values());
  const layers=new Map();for(const id of vertices){const col=maxRank-ranks.get(component.get(id));if(!layers.has(col))layers.set(col,[]);layers.get(col).push(id);}
  if(showOwnership){const teams=nodes.filter(n=>n.kind==='Team').map(n=>n.id).sort();if(teams.length)layers.set(maxRank+1,teams);}
  const pos=new Map(),width=170,height=52,columnGap=245,rowGap=84,margin=46;
  const rows=Math.max(1,...Array.from(layers.values(),x=>x.length));
  for(const [col,idsAtLevel] of layers){idsAtLevel.sort();const shift=(rows-idsAtLevel.length)*rowGap/2;idsAtLevel.forEach((id,i)=>pos.set(id,{x:margin+col*columnGap,y:margin+shift+i*rowGap,width,height}));}
  const columns=Math.max(1,...Array.from(layers.keys(),x=>x+1));
  return {nodes,dependencies,pos,width:margin*2+(columns-1)*columnGap+width,height:margin*2+(rows-1)*rowGap+height};
}
/* ViewBox geometry: rectangles and ports have no DOM or database dependencies. */
function connectionPorts(a,b){
 if(!a||!b||![a.x,a.y,a.width,a.height,b.x,b.y,b.width,b.height].every(Number.isFinite)||a.width<=0||a.height<=0||b.width<=0||b.height<=0)return {ok:false,reason:'Invalid node rectangle'};
 if(a.x<b.x+b.width&&a.x+a.width>b.x&&a.y<b.y+b.height&&a.y+a.height>b.y)return {ok:false,reason:'Node rectangles overlap or self-loop'};
 const ac={x:a.x+a.width/2,y:a.y+a.height/2},bc={x:b.x+b.width/2,y:b.y+b.height/2};
 const horizontalGap=Math.max(b.x-(a.x+a.width),a.x-(b.x+b.width),0),verticalGap=Math.max(b.y-(a.y+a.height),a.y-(b.y+b.height),0);
 let sourceSide,targetSide;
 if(horizontalGap>0&&(verticalGap===0||horizontalGap>=verticalGap)){sourceSide=bc.x>ac.x?'right':'left';targetSide=bc.x>ac.x?'left':'right';}
 else if(verticalGap>0){sourceSide=bc.y>ac.y?'bottom':'top';targetSide=bc.y>ac.y?'top':'bottom';}
 else return {ok:false,reason:'No clear separation between rectangles'};
 function port(r,side){const normal={left:{x:-1,y:0},right:{x:1,y:0},top:{x:0,y:-1},bottom:{x:0,y:1}}[side];return {side,normal,point:{x:side==='left'?r.x:side==='right'?r.x+r.width:r.x+r.width/2,y:side==='top'?r.y:side==='bottom'?r.y+r.height:r.y+r.height/2}};}
 return {ok:true,source:port(a,sourceSide),target:port(b,targetSide)};
}
/* Preserve the existing visibility grid while keeping endpoint rectangles as obstacles. */
function edgeGeometry(layout,edge){
 const a=layout.pos.get(edge.source),b=layout.pos.get(edge.target),ports=connectionPorts(a,b);if(!ports.ok)return ports;
 const stub=8, offset=p=>({x:p.point.x+p.normal.x*stub,y:p.point.y+p.normal.y*stub});
 const start=offset(ports.source),end=offset(ports.target),obstacles=[...layout.pos.values()];
 const xs=new Set([start.x,end.x,16,layout.width-16]),ys=new Set([start.y,end.y,16,layout.height-16]);
 for(const p of obstacles){xs.add(p.x-14);xs.add(p.x+p.width+14);ys.add(p.y-14);ys.add(p.y+p.height+14);}
 const X=[...xs].sort((x,y)=>x-y),Y=[...ys].sort((x,y)=>x-y);
 const key=(x,y)=>x+','+y,startKey=key(start.x,start.y),endKey=key(end.x,end.y);
 const blocked=(p,q)=>obstacles.some(o=>p.x===q.x ? p.x>o.x&&p.x<o.x+o.width&&Math.max(p.y,q.y)>o.y&&Math.min(p.y,q.y)<o.y+o.height : p.y>o.y&&p.y<o.y+o.height&&Math.max(p.x,q.x)>o.x&&Math.min(p.x,q.x)<o.x+o.width);
 if(blocked(ports.source.point,start)||blocked(end,ports.target.point))return {ok:false,reason:'Port stub blocked by a node'};
 const queue=[start],seen=new Set([startKey]),prev=new Map();let cursor=0;
 while(cursor<queue.length&&!seen.has(endKey)){const p=queue[cursor++],xi=X.indexOf(p.x),yi=Y.indexOf(p.y);for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){const nx=xi+dx,ny=yi+dy;if(nx<0||ny<0||nx>=X.length||ny>=Y.length)continue;const q={x:X[nx],y:Y[ny]},k=key(q.x,q.y);if(seen.has(k)||blocked(p,q))continue;seen.add(k);prev.set(k,key(p.x,p.y));queue.push(q);}}
 if(!seen.has(endKey))return {ok:false,reason:'No unobstructed route between ports'};
 const middle=[];for(let k=endKey;k;k=prev.get(k)){const [x,y]=k.split(',').map(Number);middle.push({x,y});if(k===startKey)break;}middle.reverse();
 return {ok:true,source:ports.source,target:ports.target,points:[ports.source.point,...middle,ports.target.point]};
}
/* Route all relationships in stable order, reserving port slots and occupied lanes. */
function routeGraph(layout,edges,options={}) {
 const spacing=options.spacing||8, stub=8, used=new Map(), segments=[], results=new Array(edges.length);
 const order=edges.map((edge,index)=>({edge,index})).sort((a,b)=>
  (a.edge.source+'\0'+a.edge.target+'\0'+a.edge.type).localeCompare(b.edge.source+'\0'+b.edge.target+'\0'+b.edge.type)||a.index-b.index);
 const normals={left:{x:-1,y:0},right:{x:1,y:0},top:{x:0,y:-1},bottom:{x:0,y:1}};
 const obstacles=[...layout.pos.values()];
 const blocked=(p,q)=>obstacles.some(o=>p.x===q.x?p.x>o.x&&p.x<o.x+o.width&&Math.max(p.y,q.y)>o.y&&Math.min(p.y,q.y)<o.y+o.height:p.y>o.y&&p.y<o.y+o.height&&Math.max(p.x,q.x)>o.x&&Math.min(p.x,q.x)<o.x+o.width);
 const blockedChannel=(p,q)=>obstacles.some(o=>p.x===q.x?p.x>=o.x&&p.x<=o.x+o.width&&Math.max(p.y,q.y)>=o.y&&Math.min(p.y,q.y)<=o.y+o.height:p.y>=o.y&&p.y<=o.y+o.height&&Math.max(p.x,q.x)>=o.x&&Math.min(p.x,q.x)<=o.x+o.width);
 const conflict=(p,q)=>segments.some(([a,b])=>p.x===q.x&&a.x===b.x?Math.abs(p.x-a.x)<spacing&&Math.min(Math.max(p.y,q.y),Math.max(a.y,b.y))>Math.max(Math.min(p.y,q.y),Math.min(a.y,b.y)):p.y===q.y&&a.y===b.y?Math.abs(p.y-a.y)<spacing&&Math.min(Math.max(p.x,q.x),Math.max(a.x,b.x))>Math.max(Math.min(p.x,q.x),Math.min(a.x,b.x)):false);
 function port(id,r,side,slot){const normal=normals[side],vertical=side==='left'||side==='right',length=vertical?r.height:r.width,offset=length/2+slot*spacing; if(offset<8||offset>length-8)return null;return {side,normal,point:{x:vertical?(side==='left'?r.x:r.x+r.width):r.x+offset,y:vertical?r.y+offset:(side==='top'?r.y:r.y+r.height)}};}
 function allocate(id,r,side){const key=id+'\0'+side,slots=used.get(key)||new Set();for(let i=0;i<100;i++){const n=i===0?0:(i%2?Math.ceil(i/2):-i/2),p=port(id,r,side,n);if(p&&!slots.has(n))return {key,n,p};}return null;}
 for(const {edge,index} of order){const a=layout.pos.get(edge.source),b=layout.pos.get(edge.target);if(!a||!b){results[index]={ok:false,code:'NO_ROUTE_FOUND',reason:'Missing node rectangle'};continue;}
  const base=edge.source===edge.target?{ok:true,source:{side:'right'},target:{side:'top'}}:connectionPorts(a,b);if(!base.ok){results[index]={...base,code:'OBSTACLE_BLOCKED'};continue;}
  const sides=['left','right','top','bottom'];
  const sourceSides=[base.source.side,...sides.filter(s=>s!==base.source.side)];
  const targetSides=[base.target.side,...sides.filter(s=>s!==base.target.side)];
  let found=false,hasPorts=false,hasSpace=false,hasClearStub=false;
  for(const sourceSide of sourceSides){if(found)break;for(const targetSide of targetSides){
  if(edge.source===edge.target&&sourceSide===targetSide)continue;
  const source=allocate(edge.source,a,sourceSide);if(!source)continue;
  (used.get(source.key)||used.set(source.key,new Set()).get(source.key)).add(source.n);
  const target=allocate(edge.target,b,targetSide);if(!target){used.get(source.key).delete(source.n);continue;}hasPorts=true;
  const offset=p=>({x:p.point.x+p.normal.x*stub,y:p.point.y+p.normal.y*stub}),start=offset(source.p),end=offset(target.p);
  const inBounds=p=>p.x>=0&&p.x<=layout.width&&p.y>=0&&p.y<=layout.height;
  if(!inBounds(start)||!inBounds(end)){used.get(source.key).delete(source.n);continue;}hasSpace=true;
  if(blocked(source.p.point,start)||blocked(end,target.p.point)){used.get(source.key).delete(source.n);continue;}hasClearStub=true;
  const xs=new Set([start.x,end.x,8,layout.width-8]),ys=new Set([start.y,end.y,8,layout.height-8]);
  for(const o of obstacles)for(const d of [8,16,24]){xs.add(o.x-d);xs.add(o.x+o.width+d);ys.add(o.y-d);ys.add(o.y+o.height+d);}
  for(const [p,q] of segments){if(p.x===q.x){xs.add(p.x-spacing);xs.add(p.x+spacing);}else{ys.add(p.y-spacing);ys.add(p.y+spacing);}}
  const X=[...xs].filter(x=>x>=0&&x<=layout.width).sort((x,y)=>x-y),Y=[...ys].filter(y=>y>=0&&y<=layout.height).sort((x,y)=>x-y);
  // Dijkstra over grid position and direction: favor short routes and fewer turns.
  const state=(x,y,d)=>x+','+y+','+d,heap=[],best=new Map(),prev=new Map();
  function push(item){heap.push(item);let i=heap.length-1;while(i){const p=(i-1)>>1;if(heap[p].cost<=item.cost)break;heap[i]=heap[p];i=p;}heap[i]=item;}
  function pop(){const first=heap[0],last=heap.pop();if(heap.length){let i=0;while(true){let c=i*2+1;if(c>=heap.length)break;if(c+1<heap.length&&heap[c+1].cost<heap[c].cost)c++;if(heap[c].cost>=last.cost)break;heap[i]=heap[c];i=c;}heap[i]=last;}return first;}
  const initial=source.p.normal.x?'H':'V',sk=state(start.x,start.y,initial);best.set(sk,0);push({x:start.x,y:start.y,d:initial,cost:0});let finish=null;
  if(!conflict(source.p.point,start)&&!conflict(end,target.p.point))while(heap.length){const p=pop(),pk=state(p.x,p.y,p.d);if(p.cost!==best.get(pk))continue;if(p.x===end.x&&p.y===end.y){finish=pk;break;}const xi=X.indexOf(p.x),yi=Y.indexOf(p.y);
   for(const [dx,dy,d] of [[1,0,'H'],[-1,0,'H'],[0,1,'V'],[0,-1,'V']]){const x=X[xi+dx],y=Y[yi+dy];if(x===undefined||y===undefined)continue;const q={x,y},k=state(x,y,d);if(blockedChannel(p,q)||conflict(p,q))continue;const cost=p.cost+Math.abs(x-p.x)+Math.abs(y-p.y)+(p.d===d?0:16);if(cost>=(best.get(k)??Infinity))continue;best.set(k,cost);prev.set(k,pk);push({x,y,d,cost});}
  }
  if(!finish){used.get(source.key).delete(source.n);continue;}
  (used.get(target.key)||used.set(target.key,new Set()).get(target.key)).add(target.n);const middle=[];for(let k=finish;k;k=prev.get(k)){const [x,y]=k.split(',').map(Number);middle.push({x,y});if(k===sk)break;}middle.reverse();const points=[source.p.point,...middle,target.p.point];for(let i=1;i<points.length;i++)segments.push([points[i-1],points[i]]);results[index]={ok:true,source:source.p,target:target.p,points};found=true;break;
  }}
  if(!found){const code=!hasPorts?'PORT_CAPACITY_EXCEEDED':!hasSpace?'LAYOUT_SPACE_INSUFFICIENT':!hasClearStub?'OBSTACLE_BLOCKED':'NO_ROUTE_FOUND';const reasons={PORT_CAPACITY_EXCEEDED:'No free port space',LAYOUT_SPACE_INSUFFICIENT:'Not enough space within the graph',OBSTACLE_BLOCKED:'Node obstacles block the available ports',NO_ROUTE_FOUND:'No unobstructed channel found'};results[index]={ok:false,code,reason:reasons[code]};}
 }
 return results;
}
/* Resolve overlapping hit strokes by distance to the actual route. */
function pickRoute(routes,point,tolerance=0.75,maxDistance=7){
 const distance=(p,a,b)=>{const dx=b.x-a.x,dy=b.y-a.y,den=dx*dx+dy*dy,t=den?Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/den)):0;return Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy);};
 const candidates=[];routes.forEach((route,index)=>{if(!route.ok)return;let best=Infinity;for(let i=1;i<route.points.length;i++)best=Math.min(best,distance(point,route.points[i-1],route.points[i]));if(best<=maxDistance)candidates.push({index,distance:best});});
 candidates.sort((a,b)=>a.distance-b.distance||a.index-b.index);
 if(!candidates.length)return {status:'none'};
 if(candidates.length>1&&candidates[1].distance-candidates[0].distance<=tolerance)return {status:'ambiguous'};
 return {status:'selected',index:candidates[0].index};
}
function routeEdge(layout,edge){const geometry=edgeGeometry(layout,edge);return geometry.ok?geometry.points:[];}
if(typeof module!=='undefined'&&module.exports)module.exports={layoutGraph,routeEdge,connectionPorts,edgeGeometry,routeGraph,pickRoute};
if(typeof document!=='undefined'){
const $=id=>document.getElementById(id),short=id=>(id||'').split('/').pop();
const add=(parent,tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;parent.append(e);return e;};
let current=null,selectedPath=null,requestId=0,lastIncidentPayload=null;const resourceLabels=new Map();
function showResourceLabel(){const label=resourceLabels.get($('resource').value)||'';$('resource-full').textContent=label;$('resource').title=label;}
async function get(url){const r=await fetch(url),value=await r.json();if(!r.ok)throw new Error(value.error||'Request failed');return value;}
async function post(url,value){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)}),result=await r.json();if(!r.ok)throw new Error(result.error||'Request failed');return result;}
function resetSelection(){selectedPath=null;$('details').textContent='Select a node or connection to inspect its details.';}
function ownerLabel(data,source,owner){const edge=data.graph.edges.find(e=>e.type==='OWNED_BY'&&e.source===source&&e.target===owner);return owner+(edge&&edge.evidence&&edge.evidence.synthetic?' (simulated)':'');}
function evidenceField(parent,label,value){if(!value)return;add(parent,'div','evidence-field',label);add(parent,'div','evidence-value',value);}
function showEdgeEvidence(parent,edge){const card=add(parent,'section','evidence-card');add(card,'div','evidence-heading',`${short(edge.source)} → ${short(edge.target)}`);evidenceField(card,'RELATIONSHIP TYPE',edge.type);evidenceField(card,'SOURCE SERVICE',edge.source);evidenceField(card,'TARGET ENTITY',edge.target);const evidence=edge.evidence;if(!evidence){add(card,'div','evidence-warning','No matched source evidence is available for this relationship.');return;}
 if(evidence.synthetic){add(card,'div','evidence-warning','Simulated ServiceImpact metadata; not an upstream claim.');return;}
 evidenceField(card,'UPSTREAM REPOSITORY',evidence.upstream_repository);evidenceField(card,'PINNED COMMIT',evidence.upstream_commit);
 if(evidence.evidence_file){add(card,'div','evidence-field','SOURCE FILE');const files=add(card,'div','evidence-value');const valid=evidence.upstream_repository==='https://github.com/open-telemetry/opentelemetry-demo'&&/^[a-f0-9]{40}$/.test(evidence.upstream_commit||'');for(const file of evidence.evidence_file.split(';').map(x=>x.trim()).filter(Boolean)){if(valid&&['compose.yaml','.env'].includes(file)){const link=add(files,'a','',file);link.href=`${evidence.upstream_repository}/blob/${evidence.upstream_commit}/${file}`;link.target='_blank';link.rel='noopener noreferrer';add(files,'span','','  ');}else add(files,'span','',file+'  ');}}
 evidenceField(card,'EVIDENCE TYPE',evidence.evidence_type);evidenceField(card,'SOURCE LOCATION',evidence.evidence_location);evidenceField(card,'EVIDENCE DESCRIPTION',evidence.mapping_explanation);evidenceField(card,'GRAPH INTERPRETATION','Configured endpoint mapped as a potential dependency. No runtime call or failure propagation has been established.');}
function showPath(path){selectedPath=path;renderGraph();for(const b of document.querySelectorAll('.path.selected'))b.classList.remove('selected');const box=$('details');box.replaceChildren();add(box,'strong','','Dependency path evidence');add(box,'div','evidence-status',current.graph.evidence_status||'Evidence is not available.');for(let i=0;i<path.length-1;i++){const edge=current.graph.edges.find(e=>e.source===path[i]&&e.target===path[i+1]&&e.type==='DEPENDS_ON');if(edge)showEdgeEvidence(box,edge);else add(box,'div','evidence-warning','A path relationship was not returned in the graph.');}}
function showNode(node){const box=$('details');box.replaceChildren();add(box,'strong','',node.id);add(box,'div','',node.description||'No description recorded.');
 const edges=current.graph.edges.filter(e=>e.source===node.id||e.target===node.id);add(box,'div','detail-label','RELATIONSHIPS');const ul=add(box,'ul');if(!edges.length)add(ul,'li','','None recorded');for(const e of edges)add(ul,'li','',`${short(e.source)}  ${e.type} → ${short(e.target)}`);
 const owners=current.graph.edges.filter(e=>e.type==='OWNED_BY'&&e.source===node.id).map(e=>ownerLabel(current,node.id,e.target));add(box,'div','detail-label','OWNER');add(box,'div','',owners.join(', ')||'None recorded');add(box,'div','detail-label','RUNBOOK');if(node.runbooks&&node.runbooks.length){for(const r of node.runbooks)add(box,'div','',`${r.name||r.id} — ${r.description||r.id}`);}else add(box,'div','','No runbook recorded.');
 const impact=current.affected_services.find(item=>item.service_id===node.id);if(impact){add(box,'div','detail-label','DEPENDENCY PATHS');for(const path of impact.paths){const button=add(box,'button','path',path.map(short).join(' → '));button.type='button';button.addEventListener('click',()=>showPath(path));}}}
function renderResults(data){const list=$('results');list.replaceChildren();if(!data.affected_services.length){add(list,'p','empty','No services were reached within the selected depth.');return;}
 for(const [title,items,cls] of [['DIRECT IMPACT',data.affected_services.filter(s=>s.depth===1),''],['INDIRECT IMPACT',data.affected_services.filter(s=>s.depth>1),'indirect-group']]){if(!items.length)continue;add(list,'div','impact-group '+cls,title);for(const service of items){const card=add(list,'article','service'),head=add(card,'div','service-title');const serviceButton=add(head,'button','service-select',short(service.service_id));serviceButton.type='button';serviceButton.addEventListener('click',()=>{const node=current.graph.nodes.find(n=>n.id===service.service_id);if(node)showNode(node);});add(head,'span','hop',`${service.depth===1?'DIRECT':'INDIRECT'} · ${service.depth} ${service.depth===1?'HOP':'HOPS'}`);add(card,'div','service-label','DEPENDENCY EVIDENCE');for(const path of service.paths){const button=add(card,'button','path',path.map(short).join(' → '));button.type='button';button.addEventListener('click',()=>{showPath(path);button.classList.add('selected');});}add(card,'div','service-label','OWNER');add(card,'div','owner',service.owners.map(owner=>ownerLabel(data,service.service_id,owner)).join(', ')||'No owner recorded');if(service.runbook_details.length){add(card,'div','service-label','RUNBOOK');for(const r of service.runbook_details){const e=add(card,'div','runbook');add(e,'strong','',r.name||r.id);add(e,'div','',r.description||'No description');}}else{add(card,'div','service-label','RUNBOOK');add(card,'div','runbook','No runbook recorded.');}}}}
function renderGraph(){if(!current)return;const data=current,box=$('graph');box.replaceChildren();const layout=layoutGraph(data.graph,$('ownership').checked),NS='http://www.w3.org/2000/svg';const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox',`0 0 ${layout.width} ${layout.height}`);svg.setAttribute('preserveAspectRatio','xMidYMid meet');
 const el=(tag,attrs,parent=svg)=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);parent.append(e);return e;};const defs=el('defs',{});for(const [id,color] of [['arrow','#748d9e'],['arrow-active','#ffd27a']]){const m=el('marker',{id,viewBox:'0 0 10 10',refX:10,refY:5,markerWidth:8,markerHeight:8,markerUnits:'userSpaceOnUse',orient:'auto'},defs);el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:color},m);}
 const selected=new Set((selectedPath||[]).slice(0,-1).map((id,i)=>id+'\0'+selectedPath[i+1]));const edges=data.graph.edges.filter(e=>e.type==='DEPENDS_ON'||($('ownership').checked&&e.type==='OWNED_BY'));
 const routes=routeGraph(layout,edges),failures=routes.map((r,i)=>({r,edge:edges[i]})).filter(x=>!x.r.ok);if(failures.length){const warning=add(box,'div','routing-warning',`Unable to draw ${failures.length} relationship(s): `+failures.map(({r,edge})=>`${short(edge.source)} → ${short(edge.target)} (${r.reason})`).join('; '));warning.setAttribute('role','alert');}box.append(svg);
 for(const [index,edge] of edges.entries()){const geometry=routes[index];if(!geometry.ok)continue;const points=geometry.points;const active=selected.has(edge.source+'\0'+edge.target),d=points.map((p,i)=>(i?'L':'M')+p.x+' '+p.y).join(' ');const group=el('g',{tabindex:'0',role:'button','aria-label':`${edge.source} ${edge.type} ${edge.target}`});el('path',{d,fill:'none',stroke:active?'#ffd27a':'#71899a','stroke-width':active?3:1.4,'stroke-dasharray':edge.type==='OWNED_BY'?'6 5':'','marker-end':`url(#${active?'arrow-active':'arrow'})`,'pointer-events':'none'},group);const hit=el('path',{d,fill:'none',stroke:'transparent','stroke-width':14},group);hit.style.cursor='pointer';const select=()=>{const box=$('details');box.replaceChildren();add(box,'strong','','Relationship evidence');add(box,'div','evidence-status',data.graph.evidence_status||'Evidence is not available.');showEdgeEvidence(box,edge);};group.addEventListener('click',event=>{if(!Number.isFinite(event.clientX)||!Number.isFinite(event.clientY)||typeof svg.createSVGPoint!=='function'){select();return;}const matrix=svg.getScreenCTM();if(!matrix)return;const point=svg.createSVGPoint();point.x=event.clientX;point.y=event.clientY;const local=point.matrixTransform(matrix.inverse()),scale=Math.hypot(matrix.a,matrix.b);const choice=pickRoute(routes,local,0.75/scale);if(choice.status==='ambiguous'){const details=$('details');details.replaceChildren();add(details,'strong','','Connections overlap');add(details,'div','','Choose a clearer point on the connection or use keyboard navigation.');}else if(choice.status==='selected'){const details=$('details');details.replaceChildren();add(details,'strong','','Relationship evidence');add(details,'div','evidence-status',data.graph.evidence_status||'Evidence is not available.');showEdgeEvidence(details,edges[choice.index]);}});group.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select();}});}
 const status=new Map(data.affected_services.map(s=>[s.service_id,s.depth]));for(const node of layout.nodes){const p=layout.pos.get(node.id);if(!p)continue;const state=node.id===data.incident_resource.id?'fault':status.get(node.id)===1?'direct':status.has(node.id)?'indirect':node.kind==='Team'?'team':'outside';const colors={fault:['#4d2925','#ef765a','#ffbfad'],direct:['#493524','#ec9b55','#ffd2a5'],indirect:['#19354d','#6ca7e1','#c4e4ff'],team:['#302d42','#9d92bf','#d0c8e9'],outside:['#172734','#566d7c','#92a5b3']};const [fill,stroke,ink]=colors[state];const g=el('g',{transform:`translate(${p.x} ${p.y})`,tabindex:'0',role:'button','aria-label':`${node.kind}: ${node.id}`});g.style.cursor='pointer';el('rect',{width:p.width,height:p.height,rx:7,fill,stroke,'stroke-width':1.5},g);const name=el('text',{x:12,y:23,'font-size':17,'font-weight':700,fill:ink},g);name.textContent=short(node.id);if(typeof name.getComputedTextLength==='function' && name.getComputedTextLength()>p.width-24){name.setAttribute('textLength',p.width-24);name.setAttribute('lengthAdjust','spacingAndGlyphs');}const label=el('text',{x:12,y:41,'font-size':10,fill:ink},g);label.textContent=node.kind.toUpperCase()+(state==='direct'?' · DIRECT':state==='indirect'?' · INDIRECT':'');const title=el('title',{},g);title.textContent=node.id;const choose=()=>showNode(node);g.addEventListener('click',choose);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});}}
function render(data){current=data;$('content').hidden=false;$('main-title').textContent='Potential impact analysis';$('summary-resource').textContent=short(data.incident_resource.id);$('summary-count').textContent=String(data.affected_services.length).padStart(2,'0');$('summary-count-label').textContent='Services in range';const direct=data.affected_services.filter(x=>x.depth===1).length;$('summary-split').textContent=`${direct} / ${data.affected_services.length-direct}`;$('summary-depth').textContent=data.max_depth+' hops';$('result-badge').textContent=data.affected_services.length+' services';$('story-status').textContent=`Potential impact · ${short(data.incident_resource.id)} · ${direct} direct, ${data.affected_services.length-direct} indirect. Configured dependencies only.`;$('results-title').textContent='POTENTIAL IMPACT';$('results-hint').textContent='SELECT A PATH TO INSPECT';renderResults(data);renderGraph();}
function renderIncident(data){
 current={graph:data.graph,affected_services:[],incident_resource:{id:data.symptom}};selectedPath=null;$('content').hidden=false;$('candidate-review').hidden=true;$('candidate-review').replaceChildren();$('export-evidence').hidden=false;
 $('main-title').textContent='Evidence-linked investigation';$('summary-resource').textContent=short(data.symptom);
 const grouped=new Map();
 for(const candidate of data.candidates){
  const groupKey=candidate.context_id+'|'+candidate.resource, previous=grouped.get(groupKey);
  if(!previous||['trace_correlated','request_correlated'].includes(candidate.state)&&!['trace_correlated','request_correlated'].includes(previous.state))grouped.set(groupKey,{...candidate,path_count:(previous?.path_count||0)+1});
  else previous.path_count++;
 }
 $('summary-count').textContent=String(grouped.size);$('summary-count-label').textContent='Candidate resources';
 $('summary-split').textContent=data.status==='prioritize_investigation'?'LEAD FOUND':data.status==='multiple_supported_candidates'?'MULTIPLE':data.status==='multiple_incidents'?'SEPARATE INCIDENTS':'NO LEAD';
 $('summary-depth').textContent='4 hops';$('result-badge').textContent=data.events.length+' events';
 $('story-status').textContent=data.status==='prioritize_investigation'?'One candidate has identity-linked records along declared dependencies. Treat it as an investigation lead.':data.status==='multiple_supported_candidates'?'Multiple candidates have identity-linked records. Compare them without inferring root cause.':data.status==='multiple_incidents'?'Alerts are shown in separate investigation contexts. Review each context independently.':'No identity-linked records support prioritizing a resource. Time proximity alone is not a link.';
 $('results-title').textContent='CANDIDATE RESOURCES';$('results-hint').textContent='SELECT A PATH TO HIGHLIGHT';
 $('details').replaceChildren();add($('details'),'strong','','Incident timeline');
 for(const context of data.incident_contexts||[])add($('details'),'strong','',`Incident context · ${context.context_id} · symptom ${context.symptom}`);
 for(const event of data.events){const row=add($('details'),'div','timeline-event');add(row,'span','timeline-time',event.event_time||'Event time unavailable');add(row,'strong','',event.type.replaceAll('_',' '));add(row,'div','timeline-source',event.source+(event.target?' → '+event.target:''));if(event.observed_time)add(row,'div','timeline-source','Observed · '+event.observed_time);if(event.trace_id)add(row,'div','timeline-source','Trace · '+event.trace_id+(event.span_id?' · span '+event.span_id:''));if(event.request_id)add(row,'div','timeline-source','Request · '+event.request_id);if(event.detail)add(row,'div','timeline-detail',event.detail);if(event.source_ref)add(row,'div','timeline-source','Source · '+event.source_ref);}
 const list=$('results');list.replaceChildren();
 for(const candidate of grouped.values()){
  const card=add(list,'article','service candidate '+candidate.state),head=add(card,'div','service-title');
  const button=add(head,'button','service-select',short(candidate.resource));button.type='button';
  const correlated=['trace_correlated','request_correlated'].includes(candidate.state);
  add(head,'span','hop',candidate.state==='trace_correlated'?'TRACE LINKED':candidate.state==='request_correlated'?'REQUEST LINKED':candidate.state==='temporal_coincidence'?'TIME COINCIDENCE':'EVIDENCE GAP');
  button.addEventListener('click',()=>{
   selectedPath=candidate.path;current.incident_resource={id:candidate.resource};renderGraph();
    const review=$('candidate-review');review.hidden=false;review.replaceChildren();add(review,'strong','','Candidate review · '+short(candidate.resource));
    add(review,'div','evidence-status',candidate.state==='trace_correlated'?'Declared hops match a trace parent-span chain. This remains an investigation lead, not root-cause proof.':candidate.state==='request_correlated'?'Declared hops share a request/correlation identity. This link does not establish causality.':candidate.state==='temporal_coincidence'?'Records are close in event time, with no usable correlation identity. They remain unlinked candidates.':'This declared path lacks complete identity-linked runtime evidence.');
    const steps=add(review,'ol','timeline-list');for(const event of candidate.events)add(steps,'li','', (event.event_time||'time unavailable')+' · '+event.type+' · '+event.source+(event.target?' → '+event.target:''));
    for(const missing of candidate.missing)add(review,'div','evidence-warning','Missing or conflicting · '+missing);
   showPath(candidate.path);
  });
  add(card,'div','candidate-path',candidate.path.map(short).join(' → '));
  if(candidate.path_count>1)add(card,'div','owner',candidate.path_count+' declared paths examined');
  if(!correlated)for(const missing of [...(candidate.missing||[]),...(candidate.conflicts||[])])add(card,'div','evidence-warning',missing);
  const owners=candidate.path.slice(0,2).map(id=>data.graph.edges.find(edge=>edge.type==='OWNED_BY'&&edge.source===id)).filter(Boolean);
  for(const edge of owners){add(card,'div','owner','Owner · '+short(edge.target));const node=data.graph.nodes.find(n=>n.id===edge.source);for(const runbook of node?.runbooks||[])add(card,'div','runbook','Runbook · '+runbook.name+' — '+runbook.description);}
 }
 add(list,'div','investigation-limit',data.method_limit+' Confirmed root cause: none.');renderGraph();
}
$('mode-resource').addEventListener('click',()=>{$('mode-resource').classList.add('active');$('mode-incident').classList.remove('active');$('impact-controls').hidden=false;$('incident-controls').hidden=true;$('export-evidence').hidden=true;invalidateResults();});
$('mode-incident').addEventListener('click',()=>{$('mode-incident').classList.add('active');$('mode-resource').classList.remove('active');$('impact-controls').hidden=true;$('incident-controls').hidden=false;invalidateResults();});
$('investigate').addEventListener('click',async()=>{const id=++requestId;$('error').hidden=true;$('investigate').disabled=true;$('content').hidden=true;try{lastIncidentPayload=JSON.parse($('event-json').value);const result=await post('/api/investigate',lastIncidentPayload);if(id===requestId)renderIncident(result);}catch(error){if(id===requestId){lastIncidentPayload=null;$('error').textContent=error instanceof SyntaxError?'Event input is not valid JSON. '+error.message:error.message;$('error').hidden=false;}}finally{if(id===requestId)$('investigate').disabled=false;}});
$('export-evidence').addEventListener('click',async()=>{if(!lastIncidentPayload)return;const button=$('export-evidence');button.disabled=true;try{const pack=await post('/api/evidence',lastIncidentPayload),blob=new Blob([JSON.stringify(pack,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),anchor=document.createElement('a');anchor.href=url;anchor.download=(pack.package.investigation_id||'serviceimpact-investigation')+'.json';anchor.click();URL.revokeObjectURL(url);}catch(error){$('error').textContent=error.message;$('error').hidden=false;}finally{button.disabled=false;}});
$('form').addEventListener('submit',async e=>{e.preventDefault();const id=++requestId;resetSelection();current=null;$('content').hidden=true;$('story-status').textContent='Running graph analysis…';for(const x of document.querySelectorAll('.path.selected'))x.classList.remove('selected');$('error').hidden=true;$('submit').disabled=true;try{const q=new URLSearchParams({resource:$('resource').value,depth:$('depth').value});const data=await get('/api/analyze?'+q);if(id===requestId)render(data);}catch(err){if(id===requestId){$('story-status').textContent='Investigation could not be completed.';$('error').textContent=err.message;$('error').hidden=false;}}finally{if(id===requestId)$('submit').disabled=false;}});
function invalidateResults(){requestId++;current=null;$('content').hidden=true;$('error').hidden=true;$('submit').disabled=false;resetSelection();for(const x of document.querySelectorAll('.path.selected'))x.classList.remove('selected');}
$('resource').addEventListener('change',()=>{showResourceLabel();invalidateResults();});
$('depth').addEventListener('change',invalidateResults);
for(const [id,resource] of [['preset-postgres','resource:default/astronomy-db'],['preset-valkey','resource:default/valkey-cart']])$(id).addEventListener('click',()=>{if(!resourceLabels.has(resource))return;$('resource').value=resource;$('depth').value='4';showResourceLabel();$('form').requestSubmit();});
$('ownership').addEventListener('change',renderGraph);$('zoom').addEventListener('click',()=>{const active=$('graph').classList.toggle('zoomed');$('zoom').setAttribute('aria-pressed',String(active));$('zoom').textContent=active?'Zoom out':'Zoom in';});$('fit').addEventListener('click',()=>{$('graph').classList.remove('zoomed');$('zoom').setAttribute('aria-pressed','false');$('zoom').textContent='Zoom in';$('graph').scrollTo(0,0);});
(async()=>{try{const data=await get('/api/resources'),select=$('resource');select.replaceChildren();for(const r of data.resources){const text=`${r.name} · ${r.id}`,option=add(select,'option','',text);option.value=r.id;option.title=text;resourceLabels.set(r.id,text);}if(!data.resources.length)throw new Error('No resources found. Initialize the demo catalog first.');$('preset-postgres').disabled=!resourceLabels.has('resource:default/astronomy-db');$('preset-valkey').disabled=!resourceLabels.has('resource:default/valkey-cart');showResourceLabel();$('form').requestSubmit();}catch(err){$('error').textContent=err.message;$('error').hidden=false;}})();
}
