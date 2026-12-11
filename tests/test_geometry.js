'use strict';
const assert=require('node:assert/strict');
const {connectionPorts,edgeGeometry}=require('../src/service_impact/web/app.js');
const rect=(x,y)=>({x,y,width:100,height:50});
const cases=[['right',rect(0,0),rect(200,0),'left'],['left',rect(200,0),rect(0,0),'right'],['bottom',rect(0,0),rect(0,150),'top'],['top',rect(0,150),rect(0,0),'bottom']];
function intersects(a,b,r){return a.x===b.x?a.x>r.x&&a.x<r.x+r.width&&Math.max(a.y,b.y)>r.y&&Math.min(a.y,b.y)<r.y+r.height:a.y>r.y&&a.y<r.y+r.height&&Math.max(a.x,b.x)>r.x&&Math.min(a.x,b.x)<r.x+r.width;}
for(const [side,a,b,targetSide] of cases){
 const layout={pos:new Map([['a',a],['b',b]]),width:400,height:400}, edge={source:'a',target:'b'};
 const g=edgeGeometry(layout,edge);assert(g.ok,g.reason);assert.equal(g.source.side,side);assert.equal(g.target.side,targetSide);
 assert.deepEqual(g.points[0],g.source.point);assert.deepEqual(g.points.at(-1),g.target.point);
 const first=g.points[1],last=g.points.at(-2);assert.equal(first.x-g.source.point.x,8*g.source.normal.x);assert.equal(first.y-g.source.point.y,8*g.source.normal.y);assert.equal(last.x-g.target.point.x,8*g.target.normal.x);assert.equal(last.y-g.target.point.y,8*g.target.normal.y);
 for(let i=1;i<g.points.length;i++)for(const r of [a,b])assert(!intersects(g.points[i-1],g.points[i],r));
 assert.deepEqual(g,edgeGeometry(layout,edge)); // Both ordinary and highlighted rendering use this geometry.
}
assert.equal(connectionPorts(rect(0,0),rect(20,0)).ok,false);
assert.equal(edgeGeometry({pos:new Map([['a',rect(0,0)]]),width:300,height:300},{source:'a',target:'a'}).ok,false);
assert.equal(edgeGeometry({pos:new Map(),width:300,height:300},{source:'a',target:'b'}).ok,false);
console.log('PASS: four directions, same-column ports, endpoint normals, node interiors, deterministic geometry, explicit failures');
