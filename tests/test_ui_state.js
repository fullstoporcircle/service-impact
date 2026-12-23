'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const sample=JSON.parse(fs.readFileSync(0,'utf8'));
class Element{
 constructor(tag='div'){this.tag=tag;this.children=[];this.listeners={};this.attrs={};this.className='';this.textContent='';this.value='';this.hidden=false;this.checked=false;this.classList={add:(x)=>{this.className+=' '+x;},remove:(x)=>{this.className=this.className.split(' ').filter(y=>y!==x).join(' ');},toggle:(x)=>{const had=this.className.split(' ').includes(x);if(had)this.classList.remove(x);else this.classList.add(x);return !had;}};this.style={};}
 get value(){return this._value||(this.tag==='select'&&this.children[0]?this.children[0].value:'');}
 set value(value){this._value=value;}
 append(child){this.children.push(child);}
 replaceChildren(){this.children=[];}
 setAttribute(k,v){this.attrs[k]=v;}
 addEventListener(k,fn){(this.listeners[k]??=[]).push(fn);}
 dispatch(k){for(const fn of this.listeners[k]||[])fn({preventDefault(){},key:'Enter'});}
 requestSubmit(){this.dispatch('submit');}
 scrollTo(){}
 querySelectorAll(selector){return all(this).filter(x=>selector==='.path'?x.className.split(' ').includes('path'):x.className.split(' ').includes('path')&&x.className.split(' ').includes('selected'));}
}
function all(e){return e.children.flatMap(x=>[x,...all(x)]);}
const names=['form','resource','resource-full','depth','submit','error','content','summary-resource','summary-count','summary-split','summary-depth','result-badge','results','graph','details','candidate-review','ownership','zoom','fit','story-status','preset-postgres','preset-valkey','mode-resource','mode-incident','impact-controls','incident-controls','event-json','investigate','export-evidence','main-title','summary-count-label','results-title','results-hint'];const elements=Object.fromEntries(names.map(x=>[x,new Element(x==='resource'||x==='depth'?'select':'div')]));elements.depth.value='4';
const document={getElementById:id=>elements[id],createElement:t=>new Element(t),createElementNS:(_ns,t)=>new Element(t),querySelectorAll:s=>elements.results.querySelectorAll(s)};
let failAnalyze=false,holdAnalyze=null;
const fetch=async url=>{if(url.startsWith('/api/analyze')&&holdAnalyze)return new Promise(resolve=>{holdAnalyze.resolve=()=>resolve({ok:true,json:async()=>sample[holdAnalyze.key]});});if(url.startsWith('/api/analyze')&&failAnalyze)return {ok:false,json:async()=>({error:'Test query failure'})};return ({ok:true,json:async()=>url==='/api/resources'?{resources:[{id:'resource:default/astronomy-db',name:'astronomy-db'},{id:'resource:default/valkey-cart',name:'valkey-cart'}]}:sample[`${new URLSearchParams(url.split('?')[1]).get('resource')}|${new URLSearchParams(url.split('?')[1]).get('depth')}`]});};
const context={document,fetch,URLSearchParams,console};vm.runInNewContext(fs.readFileSync('src/service_impact/web/app.js','utf8'),context);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{await tick();await tick();assert.equal(elements['summary-count'].textContent,'04');assert.match(elements['resource-full'].textContent,/resource:default\/astronomy-db/);
 const headings=all(elements.results).filter(x=>x.className.includes('impact-group')).map(x=>x.textContent);assert.deepEqual(headings,['DIRECT IMPACT','INDIRECT IMPACT']);
 const serviceButton=all(elements.results).find(x=>x.className==='service-select');assert.equal(serviceButton.textContent,'product-catalog');serviceButton.dispatch('click');assert(all(elements.details).some(x=>x.textContent==='DEPENDENCY PATHS'));
 let interactive=all(elements.graph).filter(x=>x.attrs.role==='button');let node=interactive.find(x=>(x.attrs['aria-label']||'').includes('product-catalog')&&(x.attrs['aria-label']||'').startsWith('Service:'));assert(node);node.dispatch('click');assert.match(elements.details.children[0].textContent,/product-catalog/);
 let path=all(elements.results).find(x=>x.className==='path');assert(path);path.dispatch('click');assert(path.className.includes('selected'));assert(all(elements.details).some(x=>x.textContent==='compose.yaml'));
 let edge=interactive.find(x=>(x.attrs['aria-label']||'').includes('DEPENDS_ON'));assert(edge);edge.dispatch('click');assert(all(elements.details).some(x=>x.textContent==='DEPENDS_ON'));
 elements.resource.value='resource:default/valkey-cart';elements.resource.dispatch('change');assert.match(elements['resource-full'].textContent,/resource:default\/valkey-cart/);assert.match(elements.details.textContent,/Select a node/);assert(!path.className.includes('selected'));elements.form.requestSubmit();await tick();await tick();assert.equal(elements['summary-count'].textContent,'03');
 elements.depth.value='1';elements.resource.value='resource:default/astronomy-db';elements.form.requestSubmit();await tick();await tick();assert.equal(elements['summary-count'].textContent,'01');
 elements['preset-valkey'].dispatch('click');await tick();await tick();assert.equal(elements['summary-count'].textContent,'03');assert.equal(elements.depth.value,'4');assert.match(elements['story-status'].textContent,/valkey-cart/);assert.match(elements.details.textContent,/Select a node/);
 elements.ownership.checked=true;elements.ownership.dispatch('change');interactive=all(elements.graph).filter(x=>x.attrs.role==='button');assert(interactive.some(x=>(x.attrs['aria-label']||'').includes('OWNED_BY')));elements.ownership.checked=false;elements.ownership.dispatch('change');assert(!all(elements.graph).some(x=>(x.attrs['aria-label']||'').includes('OWNED_BY')));
 assert(all(elements.results).some(x=>x.className==='owner'&&x.textContent.includes('(simulated)')));
 assert(all(elements.results).some(x=>x.textContent==='No runbook recorded.'));
 elements.depth.value='2';elements.depth.dispatch('change');assert.equal(elements.content.hidden,true);
 elements.depth.value='4';failAnalyze=true;elements.form.requestSubmit();await tick();await tick();assert.equal(elements.content.hidden,true);assert.equal(elements.error.hidden,false);assert.match(elements.error.textContent,/Test query failure/);failAnalyze=false;
 holdAnalyze={key:'resource:default/astronomy-db|4'};elements.form.requestSubmit();await tick();elements.resource.value='resource:default/valkey-cart';elements.resource.dispatch('change');holdAnalyze.resolve();await tick();await tick();assert.equal(elements.content.hidden,true,'stale response must not restore old results');holdAnalyze=null;
 elements.form.requestSubmit();await tick();await tick();assert.equal(elements.content.hidden,false);assert.equal(elements['summary-count'].textContent,'03');
 elements['mode-incident'].dispatch('click');assert.equal(elements['incident-controls'].hidden,false);elements['mode-resource'].dispatch('click');assert.equal(elements['incident-controls'].hidden,true);assert.equal(elements['export-evidence'].hidden,true);
 console.log('PASS: UI state, provenance, failure recovery and stale response');
})().catch(e=>{console.error(e);process.exitCode=1;});
