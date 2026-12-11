'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {layoutGraph,routeEdge}=require('../src/service_impact/web/app.js');
const graph=JSON.parse(fs.readFileSync(0,'utf8'));
function verify(graph,overlay){
 const layout=layoutGraph(graph,overlay), positions=[...layout.pos.entries()];
 for(let i=0;i<positions.length;i++)for(let j=i+1;j<positions.length;j++){
  const [id,a]=positions[i],[other,b]=positions[j];
  assert(!(a.x<b.x+b.width&&a.x+a.width>b.x&&a.y<b.y+b.height&&a.y+a.height>b.y),`overlap ${id} ${other}`);
 }
 for(const e of graph.edges.filter(e=>e.type==='DEPENDS_ON'||(overlay&&e.type==='OWNED_BY'))){
  const path=routeEdge(layout,e);assert(path.length>=2,`missing route ${e.source} → ${e.target}`);
  for(let i=1;i<path.length;i++)for(const [id,o] of positions){
   if(id===e.source||id===e.target)continue;const a=path[i-1],b=path[i];
   const cross=a.x===b.x?a.x>o.x&&a.x<o.x+o.width&&Math.max(a.y,b.y)>o.y&&Math.min(a.y,b.y)<o.y+o.height:a.y>o.y&&a.y<o.y+o.height&&Math.max(a.x,b.x)>o.x&&Math.min(a.x,b.x)<o.x+o.width;
   assert(!cross,`edge ${e.source} → ${e.target} crosses unrelated ${id}`);
  }
 }
 return layout;
}
const primary=verify(graph,false);verify(graph,true);
assert.equal(primary.nodes.filter(n=>n.kind==='Team').length,0);
const cyclic={nodes:[{id:'a',kind:'Service'},{id:'b',kind:'Service'},{id:'r',kind:'Resource'}],edges:[{source:'a',target:'b',type:'DEPENDS_ON'},{source:'b',target:'a',type:'DEPENDS_ON'},{source:'b',target:'r',type:'DEPENDS_ON'}]};verify(cyclic,false);
console.log('PASS: actual graph and cyclic graph; no node overlaps or unrelated-node edge intersections; overlay off/on');
