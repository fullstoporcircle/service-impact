// Controls the demo for live OBS window capture.
// This script controls Chromium through loopback CDP and adds the original
// caption and pointer overlays. It does not capture screenshots or encode video.
// In WSL, run with the existing proxy variables mapped to uppercase:
// HTTP_PROXY="$http_proxy" HTTPS_PROXY="$https_proxy" node --use-env-proxy scripts/phase4-obs-demo.cjs
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

(async () => {
  const cdpPort = Number(process.env.DEMO_CDP_PORT || 19223);
  const pageUrl = process.env.DEMO_URL || 'http://127.0.0.1:18502/';
  const windowTitle = 'ServiceImpact-Demo-Recording';
  const runStartedAt = new Date().toISOString();
  const runStartedMs = Date.now();
  const pages = await fetch(`http://127.0.0.1:${cdpPort}/json`).then(r => {
    if (!r.ok) throw new Error(`CDP discovery failed: HTTP ${r.status}`);
    return r.json();
  });
  const page = pages.find(item => item.type === 'page');
  if (!page) throw new Error('No Chromium page target found on loopback CDP');

  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });
  let sequence = 0;
  const pending = new Map();
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    if (!message.id) return;
    const request = pending.get(message.id);
    pending.delete(message.id);
    message.error ? request.reject(message.error) : request.resolve(message.result);
  };
  const command = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async expression => {
    const response = await command('Runtime.evaluate', {
      expression, returnByValue: true, awaitPromise: true,
    });
    if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
    return response.result.value;
  };
  const clickAt = async point => {
    await evaluate(`(()=>{const d=document.getElementById('recording-pointer');d.style.left=${JSON.stringify(point.x + 'px')};d.style.top=${JSON.stringify(point.y + 'px')}})()`);
    for (const [type, button] of [['mouseMoved', 'none'], ['mousePressed', 'left'], ['mouseReleased', 'left']]) {
      await command('Input.dispatchMouseEvent', { type, x: point.x, y: point.y, button, clickCount: 1 });
    }
  };
  const click = async selector => {
    const point = await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});if(!e)throw Error('missing element: '+${JSON.stringify(selector)});e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    await clickAt(point);
  };

  await command('Page.enable');
  await command('Runtime.enable');
  await command('Page.navigate', { url: pageUrl });
  await evaluate(`new Promise((resolve,reject)=>{const deadline=Date.now()+15000;function check(){if(document.readyState==='complete'&&document.querySelector('#preset-postgres'))return resolve(true);if(Date.now()>deadline)return reject(new Error('Demo page did not become ready'));setTimeout(check,100)}check()})`);
  await command('Emulation.setDeviceMetricsOverride', {
    width: 1440, height: 900, deviceScaleFactor: 1, mobile: false,
  });
  const viewport = await evaluate(`JSON.stringify({width:innerWidth,height:innerHeight})`);
  const viewportState = JSON.parse(viewport);
  if (viewportState.width !== 1440 || viewportState.height !== 900) {
    throw new Error(`Unexpected CSS viewport: ${viewportState.width}x${viewportState.height}`);
  }
  await evaluate(`document.title=${JSON.stringify(windowTitle)}`);
  await evaluate(`(()=>{const box=document.createElement('div');box.id='recording-caption';Object.assign(box.style,{position:'fixed',bottom:'12px',left:'50%',transform:'translateX(-50%)',zIndex:'999999',background:'rgba(5,16,26,.96)',color:'#fff',padding:'10px 18px',border:'1px solid #83b4cf',borderRadius:'6px',font:'600 17px system-ui',textAlign:'center',pointerEvents:'none',maxWidth:'90%'});document.body.append(box);const p=document.createElement('div');p.id='recording-pointer';Object.assign(p.style,{position:'fixed',left:'0',top:'0',width:'12px',height:'12px',borderRadius:'50%',background:'#ffcc66',border:'2px solid #101820',zIndex:'1000000',pointerEvents:'none',transform:'translate(-50%,-50%)'});document.body.append(p)})()`);

  async function scene(caption, seconds) {
    const rendered = await evaluate(`(()=>{const e=document.getElementById('recording-caption');if(!e)throw Error('caption overlay missing');e.textContent=${JSON.stringify(caption)};return new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);resolve({text:e.textContent,visible:r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&s.opacity!=='0'})})))})()`);
    if (!rendered || rendered.text !== caption || !rendered.visible) throw new Error(`Caption did not render: ${caption}`);
    const sceneStartedAt = new Date().toISOString();
    console.log(JSON.stringify({ event: 'scene-start', caption, seconds, at: sceneStartedAt }));
    await delay(seconds * 1000);
    console.log(JSON.stringify({ event: 'scene-end', caption, at: new Date().toISOString() }));
  }

  if (process.argv.includes('--smoke-only')) {
    await scene('ServiceImpact: investigate potential impact from declared dependencies.', 2);
    await click('#preset-postgres');
    await delay(800);
    if (!await evaluate(`document.querySelector('#summary-count').textContent==='04'`)) throw new Error('PostgreSQL result not ready');
    await scene('PostgreSQL: 4 potentially affected services — 1 direct, 3 indirect.', 10);
    ws.close();
    console.log(JSON.stringify({ completed: true, mode: 'smoke-only', pageUrl, windowTitle, cdpPort, capture: 'OBS only; no screenshots or video encoding' }));
    return;
  }

  await scene('ServiceImpact: investigate potential impact from declared dependencies.', 12);
  await click('#preset-postgres');
  await delay(800);
  if (!await evaluate(`document.querySelector('#summary-count').textContent==='04'`)) throw new Error('PostgreSQL result not ready');
  await scene('PostgreSQL: 4 potentially affected services — 1 direct, 3 indirect.', 14);
  await click('#results .path');
  await scene('product-catalog depends on astronomy-db. Inspector: source configuration evidence.', 13);
  const multiPath = await evaluate(`(()=>{const e=[...document.querySelectorAll('#results .path')].find(e=>e.textContent.includes('frontend')&&e.textContent.includes('checkout'));if(!e)throw Error('multi-hop path missing');e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  await clickAt(multiPath);
  if (!await evaluate(`document.querySelector('#details').innerText.includes('frontend → checkout')`)) throw new Error('path evidence missing');
  await scene('Three hops: frontend → checkout → product-catalog → astronomy-db.', 5);
  await evaluate(`document.querySelector('#details').scrollTop=document.querySelector('#details').scrollHeight/3`);
  await scene('Each dependency has its own source evidence.', 5);
  await evaluate(`document.querySelector('#details').scrollTop=document.querySelector('#details').scrollHeight`);
  await scene('Evidence links to pinned configuration, not observed traffic.', 6);
  const productCatalog = await evaluate(`(()=>{const e=[...document.querySelectorAll('#graph svg g[role=button]')].find(e=>(e.getAttribute('aria-label')||'').startsWith('Service: component:default/product-catalog'));if(!e)throw Error('product-catalog graph node missing');e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  await clickAt(productCatalog);
  if (!await evaluate(`document.querySelector('#details').innerText.includes('PostgreSQL triage')`)) throw new Error('runbook missing');
  await evaluate(`document.querySelector('#details').scrollTop=document.querySelector('#details').scrollHeight`);
  await scene('Owner and PostgreSQL triage runbook are simulated demo metadata.', 15);
  await click('#preset-valkey');
  await delay(800);
  if (!await evaluate(`document.querySelector('#summary-count').textContent==='03'`)) throw new Error('Valkey result not ready');
  await evaluate(`window.scrollTo(0,0);document.querySelector('#results').scrollTop=0`);
  await scene('Valkey: cart is direct; checkout and frontend are indirect.', 14);
  await scene('Relate stores and traverses the graph. App code reconstructs paths and matches evidence.', 14);
  await scene('Configured dependencies do not prove an outage, propagation, or causation.', 6);
  ws.close();
  console.log(JSON.stringify({ completed: true, runStartedAt, runCompletedAt: new Date().toISOString(), elapsedSeconds: Number(((Date.now() - runStartedMs) / 1000).toFixed(1)), viewport: viewportState, pageUrl, windowTitle, cdpPort, capture: 'OBS only; no screenshots or video encoding', assertions: ['PostgreSQL count 04', 'multi-hop path evidence', 'PostgreSQL triage runbook', 'Valkey count 03'] }));
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
