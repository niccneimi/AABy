(() => {
 const state=new AABySnapshot(), elements=new Map();
 const panel=document.createElement('div'); panel.id='aaby-panel';
 Object.assign(panel.style,{position:'fixed',top:'96px',bottom:'18px',right:'18px',width:'360px',zIndex:'2147483647'});
 const shadow=panel.attachShadow({mode:'open'});
 shadow.innerHTML=`<style>
 *{box-sizing:border-box}.card{height:100%;display:flex;flex-direction:column;font:13px/1.5 'Segoe UI',system-ui,sans-serif;background:#fff;color:#262b3f;border:1px solid #e3e5ee;border-radius:17px;box-shadow:0 5px 24px #28263c07;overflow:hidden}svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}header{padding:20px 20px 17px;border-bottom:1px solid #efeff5;flex-shrink:0}.heading{display:flex;align-items:center;gap:10px}.buddy-icon{width:35px;height:35px;background:#eee8ff;color:#8564d4;border:1px solid #e4dafb;border-radius:11px;display:grid;place-items:center}.buddy-icon svg{width:22px;height:22px}.heading strong{font-size:16px;letter-spacing:-.35px;font-weight:650}.heading small{display:block;font-size:10px;color:#969bae;margin-top:1px}.ai-tag{margin-left:auto;font-size:9px;font-weight:650;color:#9988b9;background:#f6f3fc;padding:3px 6px;border-radius:4px}#profile{font-size:10px;color:#959baf;margin-top:14px;line-height:1.6}main{flex:1;min-height:0;overflow-y:auto;padding:18px 20px;scrollbar-width:thin;scrollbar-color:#e1dceb transparent}label{display:block;font-size:10px;color:#959aac}select{display:block;margin:5px 0 18px;font:11px 'Segoe UI',system-ui;width:100%;height:33px;border:1px solid #e8e9f0;border-radius:6px;background:#fafafe;color:#72768b;padding:0 8px}.goal-label{font-size:9px;letter-spacing:1.3px;color:#a59ab9;font-weight:650;margin:0 0 7px}#goal{font-size:13px;font-weight:600;line-height:1.55;margin:0 0 13px}#status{display:inline-flex;align-items:center;gap:6px;font-size:10px;color:#8873b5;background:#f6f2fe;padding:4px 7px;border-radius:5px;margin-bottom:12px}#status:before{content:'';height:4px;width:4px;background:#b19acb;border-radius:50%}#stages{counter-reset:step;list-style:none;margin:4px 0 18px;padding:0}#stages li{counter-increment:step;display:flex;align-items:center;gap:9px;padding:7px 0;font-size:11px;color:#a3a8b8}#stages li:before{content:counter(step);display:grid;place-items:center;width:21px;height:21px;border:1px solid #e8eaf0;background:#fafafd;border-radius:50%;font-size:9px;color:#a1a7b8}#stages li.current{font-weight:600;color:#8064bc}#stages li.current:before{background:#eee7fc;color:#8565c1;border-color:#e5daf6;box-shadow:0 0 0 3px #faf7ff}#stages li.done{color:#629079}#stages li.done:before{content:'✓';background:#eff6ec;border-color:#e5efdf;color:#729b5a}.plan-details{font-size:10px;color:#9a91ad;margin:-4px 0 17px}.plan-details summary{cursor:pointer;list-style:revert}#plan{padding-left:17px;margin:9px 0;color:#9198a9;line-height:1.65}.message-label{display:flex;gap:6px;align-items:center;color:#a79bb9;font-size:9px;margin-bottom:7px}.message-label svg{width:12px;height:12px}#hint{font-size:12px;line-height:1.7;background:#f6f5fb;border:1px solid #eeebf5;border-radius:0 10px 10px 10px;padding:13px;margin:0 0 13px;color:#71748d}#next{font-size:10px;line-height:1.7;border-left:2px solid #d6e7af;padding:7px 0 7px 10px;color:#8c9380;margin:0 0 16px}#mentor{font-size:10px;line-height:1.6;color:#a0a6b8;border-top:1px solid #f1f1f5;padding-top:12px;margin:0}.composer{padding:15px 17px 12px;border-top:1px solid #eeeff4;flex-shrink:0;background:#fff}.compose-row{display:flex;gap:8px;align-items:flex-end}textarea{font:12px/1.6 'Segoe UI',system-ui;border:1px solid #e3e5ee;padding:10px 11px;border-radius:9px;width:100%;resize:none;min-height:62px;color:#555b73;background:#fafafd;outline:none}textarea:focus{border-color:#b6a3dc;background:#fff}button{display:grid;place-items:center;width:37px;height:37px;flex-shrink:0;border:0;border-radius:10px;background:#7255ed;color:white;cursor:pointer;margin-bottom:1px;transition:background .2s,transform .2s}button:hover{background:#6144d6;transform:translateY(-1px)}button:disabled{cursor:wait;opacity:.5;transform:none}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #c2b0ed;outline-offset:3px}#progress{display:block;font-size:9px;min-height:14px;color:#a5aabb;margin-top:9px}.agency{font-size:8px;color:#b3b7c4;text-align:center;margin:7px 0 0}@media(max-width:760px){:host{top:auto!important;bottom:10px!important;right:12px!important;width:min(360px,calc(100vw - 92px))!important;height:620px!important;max-height:80vh!important}}@media(prefers-reduced-motion:reduce){*{transition:none!important}}
 #collapse{width:23px;height:23px;margin:0 0 0 1px;border-radius:6px;background:#f5f3fb;color:#a398b7}#collapse svg{width:13px;height:13px}:host([data-collapsed]){top:auto!important;bottom:18px!important;height:77px!important}:host([data-collapsed]) main,:host([data-collapsed]) .composer,:host([data-collapsed]) #profile{display:none}:host([data-collapsed]) header{border:0}#hint{color:#626a80}#next{color:#768365}label,#profile{color:#828aa0}
 </style><section class="card"><header><div class="heading"><span class="buddy-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/></svg></span><div><strong>AI-buddy</strong><small>Твой напарник в первых шагах</small></div><span class="ai-tag">AI</span><button id="collapse" aria-label="Свернуть помощника" aria-expanded="true" title="Свернуть"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 10h10"/></svg></button></div><div id="profile">Учебный помощник стажёра</div></header><main>
 <label>Профиль стажёра<select id="account"><option value="alice">Алиса · backend</option><option value="bob">Борис · аналитика</option></select></label>
 <p class="goal-label">ТЕКУЩАЯ ЦЕЛЬ</p><p id="goal">Помогу разобраться с доступом</p><div id="status" role="status">Готов помочь</div>
 <ol id="stages"><li>Выясняем доступ</li><li>Готовим запрос</li><li>Проверяем результат</li></ol>
 <details class="plan-details"><summary>Подробный план</summary><ol id="plan"></ol></details><div class="message-label"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/></svg>AI-BUDDY</div><p id="hint">Расскажи, где застрял. Вместе найдём следующий шаг.</p>
 <p id="next">Следующий шаг: опиши вопрос</p><p id="mentor"></p></main>
 <footer class="composer"><div class="compose-row"><textarea aria-label="Сообщение AABy" rows="2" placeholder="Например, не получается открыть репозиторий">Нужен доступ</textarea><button id="send" aria-label="Отправить сообщение" title="Спросить AI-buddy"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 4 17 8-17 8 3-8zm3 8h14"/></svg></button></div><small id="progress" aria-live="polite"></small><p class="agency">Действия в сервисе выполняешь ты</p></footer></section>`;
 document.body.append(panel);
 let pending=false;
 function render(task) {
  if(task?.goal)shadow.querySelector('#goal').textContent=task.goal;
  shadow.querySelector('#status').textContent=AAByProgress.status(task);
  shadow.querySelectorAll('#stages li').forEach((li,i)=>{li.className=i<AAByProgress.stage(task)?'done':i===AAByProgress.stage(task)?'current':'';li.setAttribute('aria-current',i===AAByProgress.stage(task)?'step':'false')});
  shadow.querySelector('#plan').replaceChildren(...(task?.plan||[]).map(text=>{const li=document.createElement('li');li.textContent=text;return li}));
  shadow.querySelector('#next').textContent='Следующий шаг: '+(task?.next_step||'опиши вопрос');
 }
 shadow.querySelector('#collapse').onclick=()=>{
  state.invalidate();elements.clear();const collapsed=panel.toggleAttribute('data-collapsed');
  shadow.querySelector('#collapse').setAttribute('aria-expanded',String(!collapsed));
  shadow.querySelector('#collapse').setAttribute('aria-label',collapsed?'Развернуть помощника':'Свернуть помощника');
 };
 shadow.querySelector('#account').onchange=()=>{
  state.invalidate();elements.clear();panel.dataset.aabySessionId='';render(null);
  shadow.querySelector('#profile').textContent='Учебный помощник стажёра';shadow.querySelector('#mentor').textContent='';
  shadow.querySelector('#hint').textContent='Начни диалог выбранного пользователя';shadow.querySelector('#goal').textContent='Помогу с первым рабочим шагом';
  window.dispatchEvent(new CustomEvent('aaby-session',{detail:{id:null,account:shadow.querySelector('#account').value}}));
 };
 const invalidate=()=>{state.invalidate();elements.clear()};
 new MutationObserver(records=>{if(records.some(r=>r.target!==panel&&!panel.contains(r.target)&&r.target.type!=='hidden'&&!(r.type==='attributes'&&['data-aaby-highlight','data-aaby-request-id'].includes(r.attributeName))))invalidate()}).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true});
 const collect=()=>{
  state.invalidate();elements.clear();
  const nodes=[...document.querySelectorAll('button,a,input,select,textarea,[role="button"]')].filter(e=>!panel.contains(e)&&e.getClientRects().length&&e.type!=='password');
  return {snapshot_id:state.id,url:location.href,title:document.title,elements:nodes.slice(0,300).map((e,i)=>{
   const id='e'+i;elements.set(id,e);
   const role=e.tagName==='BUTTON'?'button':e.tagName==='A'?'link':e.tagName==='SELECT'?'combobox':'textbox';
   return {id,role,label:(e.getAttribute('aria-label')||e.innerText||e.labels?.[0]?.innerText||'').trim().slice(0,500),disabled:!!e.disabled};
  })};
 };
 chrome.runtime.onMessage.addListener((message,sender,reply)=>{
  if(message.type==='AABY_HINT'){
   if(message.hint.snapshot_id===state.id){shadow.querySelector('#hint').textContent=message.hint.text;state.apply(message.hint,elements)}
   else{shadow.querySelector('#hint').textContent='Страница изменилась. Отправь вопрос ещё раз, чтобы получить подсказку для текущего экрана.';shadow.querySelector('#status').textContent='Нужен актуальный экран'}
  }
  if(message.type==='AABY_PROGRESS'){
   if(message.event==='task.updated')render(message.data);
   const text=AAByProgress.event(message.event);if(text)shadow.querySelector('#progress').textContent=text;
  }
  if(message.type==='AABY_SESSION'){
   panel.dataset.aabySessionId=message.id;
   if(message.profile){const p=message.profile;shadow.querySelector('#profile').textContent=p.name+' · '+p.role+' · неделя '+p.week;shadow.querySelector('#mentor').textContent='Наставник: '+p.mentor+'. '+p.mentor_contact;shadow.querySelector('#goal').textContent=p.goal}
   window.dispatchEvent(new CustomEvent('aaby-session',{detail:{id:message.id,account:shadow.querySelector('#account').value,profile:message.profile}}));
  }
  reply({ok:true});
 });
 shadow.querySelector('#send').onclick=async()=>{
  if(pending)return;pending=true;shadow.querySelector('#send').disabled=true;shadow.querySelector('#account').disabled=true;
  shadow.querySelector('#progress').textContent='Отправляю вопрос…';
  try{
   const prepared=await chrome.runtime.sendMessage({type:'AABY_PREPARE',account:shadow.querySelector('#account').value});
   if(!prepared?.ok){shadow.querySelector('#hint').textContent=AAByProgress.error(prepared?.error);shadow.querySelector('#status').textContent='Нужна повторная попытка';return}
   await new Promise(resolve=>requestAnimationFrame(resolve));
   const response=await chrome.runtime.sendMessage({type:'AABY_RUN',account:shadow.querySelector('#account').value,message:shadow.querySelector('textarea').value,page:collect(),service_request_id:document.body.dataset.aabyRequestId||null});
   if(response.error){shadow.querySelector('#hint').textContent=AAByProgress.error(response.error);shadow.querySelector('#status').textContent='Нужна повторная попытка'}
  }catch{shadow.querySelector('#hint').textContent='Не удалось связаться с AABy'}
  finally{pending=false;shadow.querySelector('#send').disabled=false;shadow.querySelector('#account').disabled=false}
 };
 shadow.querySelector('textarea').addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();shadow.querySelector('#send').click()}});
 render(null);
})();
