'use strict';
const assert=require('node:assert/strict');
const {routeGraph,pickRoute}=require('../src/service_impact/web/app.js');
const rect=(x,y)=>({x,y,width:100,height:50});
const layout={width:650,height:450,pos:new Map([['a',rect(60,80)],['b',rect(330,80)],['c',rect(60,250)],['d',rect(330,250)]])};
const edge=(source,target,type='DEPENDS_ON')=>({source,target,type});
for(const edges of [[edge('a','b'),edge('c','b')],[edge('a','b'),edge('a','d')],[edge('a','c'),edge('c','a')],[edge('a','b'),edge('b','a')],[edge('d','a')],[edge('a','a'),edge('a','a')],[edge('a','b'),edge('a','b','OWNED_BY')]]){
 const routes=routeGraph(layout,edges);assert.deepEqual(routes,routeGraph(layout,edges));assert(routes.every(r=>r.ok),JSON.stringify(routes));
 for(const r of routes){assert.deepEqual(r.points[0],r.source.point);assert.deepEqual(r.points.at(-1),r.target.point);}
}
const obstacle={width:650,height:400,pos:new Map([['a',rect(30,150)],['b',rect(500,150)],['x',rect(260,150)]])};
const r=routeGraph(obstacle,[edge('a','b')])[0];assert(r.ok);for(let i=1;i<r.points.length;i++){const a=r.points[i-1],b=r.points[i],o=obstacle.pos.get('x');assert(!(a.x===b.x?a.x>o.x&&a.x<o.x+o.width&&Math.max(a.y,b.y)>o.y&&Math.min(a.y,b.y)<o.y+o.height:a.y>o.y&&a.y<o.y+o.height&&Math.max(a.x,b.x)>o.x&&Math.min(a.x,b.x)<o.x+o.width));}
const crowded=routeGraph(layout,Array.from({length:50},()=>edge('a','b')));assert(crowded.some(r=>!r.ok&&r.reason));
// Every segment must be orthogonal, stay outside all node interiors, and keep
// parallel lanes at least eight units apart whenever their projections overlap.
function checkGeometry(edges,rs,l=layout){
 for(let n=0;n<rs.length;n++) {const r=rs[n];if(!r.ok)continue;const dest=l.pos.get(edges[n].target),p=r.points.at(-1);
  assert((p.x===dest.x||p.x===dest.x+dest.width)&&p.y>=dest.y&&p.y<=dest.y+dest.height||(p.y===dest.y||p.y===dest.y+dest.height)&&p.x>=dest.x&&p.x<=dest.x+dest.width);
  for(let i=1;i<r.points.length;i++){const a=r.points[i-1],b=r.points[i];assert(a.x===b.x||a.y===b.y);
   for(const o of l.pos.values())assert(!(a.x===b.x?a.x>o.x&&a.x<o.x+o.width&&Math.max(a.y,b.y)>o.y&&Math.min(a.y,b.y)<o.y+o.height:a.y>o.y&&a.y<o.y+o.height&&Math.max(a.x,b.x)>o.x&&Math.min(a.x,b.x)<o.x+o.width));
   for(let m=0;m<n;m++)if(rs[m].ok)for(let j=1;j<rs[m].points.length;j++){const c=rs[m].points[j-1],d=rs[m].points[j];
    if(a.x===b.x&&c.x===d.x&&Math.min(Math.max(a.y,b.y),Math.max(c.y,d.y))>Math.max(Math.min(a.y,b.y),Math.min(c.y,d.y)))assert(Math.abs(a.x-c.x)>=8,'vertical lanes overlap');
    if(a.y===b.y&&c.y===d.y&&Math.min(Math.max(a.x,b.x),Math.max(c.x,d.x))>Math.max(Math.min(a.x,b.x),Math.min(c.x,d.x)))assert(Math.abs(a.y-c.y)>=8,'horizontal lanes overlap');
   }
  }
 }
}
for(const edges of [[edge('a','b'),edge('c','b'),edge('a','d'),edge('a','c')],[edge('a','b'),edge('a','b','OWNED_BY')],[edge('a','a'),edge('a','a')],[edge('a','c'),edge('c','a')]]){
 const routes=routeGraph(layout,edges);assert(routes.every(x=>x.ok));checkGeometry(edges,routes);
 const reversed=routeGraph(layout,[...edges].reverse()).reverse();assert.deepEqual(routes.map(JSON.stringify).sort(),reversed.map(JSON.stringify).sort());
}
assert(crowded.filter(r=>!r.ok).every(r=>['PORT_CAPACITY_EXCEEDED','NO_ROUTE_FOUND','OBSTACLE_BLOCKED','LAYOUT_SPACE_INSUFFICIENT'].includes(r.code)));
const retryEdges=Array.from({length:12},(_,i)=>edge('a','b',String(i)));assert(routeGraph(layout,retryEdges).every(r=>r.ok),'alternate sides should accommodate more than one side');checkGeometry(retryEdges,routeGraph(layout,retryEdges));
const tiny={width:500,height:300,pos:new Map([['a',{x:100,y:100,width:16,height:16}],['b',{x:300,y:100,width:16,height:16}]])};
assert(routeGraph(tiny,Array(12).fill(edge('a','b'))).some(r=>r.code==='PORT_CAPACITY_EXCEEDED'));
const small={width:100,height:100,pos:new Map([['a',{x:0,y:0,width:100,height:100}],['b',{x:200,y:0,width:100,height:100}]])};
assert.equal(routeGraph(small,[edge('a','b')])[0].code,'LAYOUT_SPACE_INSUFFICIENT');
const blocked={width:300,height:200,pos:new Map([['a',{x:50,y:50,width:50,height:50}],['b',{x:200,y:50,width:50,height:50}],['x',{x:45,y:45,width:60,height:60}]])};
assert.equal(routeGraph(blocked,[edge('a','b')])[0].code,'OBSTACLE_BLOCKED');
assert(crowded.some(r=>r.code==='NO_ROUTE_FOUND'));
const nearby=[{ok:true,points:[{x:0,y:0},{x:100,y:0}]},{ok:true,points:[{x:0,y:8},{x:100,y:8}]}];
assert.deepEqual(pickRoute(nearby,{x:50,y:1}),{status:'selected',index:0});
assert.deepEqual(pickRoute(nearby,{x:50,y:7}),{status:'selected',index:1});
assert.equal(pickRoute(nearby,{x:50,y:4}).status,'ambiguous');
assert.equal(pickRoute(nearby,{x:50,y:30}).status,'none');
const straight=routeGraph(layout,[edge('a','b')])[0];assert(straight.ok);assert.equal(straight.points.reduce((sum,p,i,a)=>i?sum+Math.abs(p.x-a[i-1].x)+Math.abs(p.y-a[i-1].y):0,0),170);
console.log('PASS: batch routing, fan-in/out, vertical, reverse, SCC, loops, parallel types, obstacle, determinism, capacity failures');
