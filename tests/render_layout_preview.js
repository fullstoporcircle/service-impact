// Static SVG preview of the same geometry; not a browser screenshot.
const fs=require('node:fs');const {layoutGraph,routeEdge}=require('../src/service_impact/web/app.js');
const data=JSON.parse(fs.readFileSync(0,'utf8')), graph=data.graph, layout=layoutGraph(graph,false);
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
const states=new Map(data.affected_services.map(s=>[s.service_id,s.depth]));
const colors={fault:['#4d2925','#ef765a','#ffbfad'],direct:['#493524','#ec9b55','#ffd2a5'],indirect:['#19354d','#6ca7e1','#c4e4ff'],outside:['#172734','#566d7c','#92a5b3']};
let out=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${layout.width} ${layout.height}" width="${layout.width}" height="${layout.height}"><rect width="100%" height="100%" fill="#0a151f"/><defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="#748d9e"/></marker></defs>`;
for(const e of graph.edges.filter(x=>x.type==='DEPENDS_ON')){const p=routeEdge(layout,e);out+=`<path d="${p.map((v,i)=>(i?'L':'M')+v.x+' '+v.y).join(' ')}" fill="none" stroke="#71899a" stroke-width="1.4" marker-end="url(#arrow)"/>`;}
for(const n of layout.nodes){const p=layout.pos.get(n.id),state=n.id===data.incident_resource.id?'fault':states.get(n.id)===1?'direct':states.has(n.id)?'indirect':'outside',[fill,stroke,ink]=colors[state];out+=`<g transform="translate(${p.x} ${p.y})"><rect width="${p.width}" height="${p.height}" rx="7" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/><text x="12" y="22" font-family="sans-serif" font-size="13" font-weight="700" fill="${ink}">${esc(n.id.split('/').pop())}</text><text x="12" y="40" font-family="sans-serif" font-size="10" fill="${ink}">${esc(n.kind.toUpperCase()+(state==='direct'?' · DIRECT':state==='indirect'?' · INDIRECT':''))}</text></g>`;}
process.stdout.write(out+'</svg>');
