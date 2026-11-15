const API='http://127.0.0.1:8000';
const DEMO_TOKENS={alice:'demo-alice-token',bob:'demo-bob-token'};
async function authorization(account='alice') {
 const configured=(await chrome.storage.local.get('authTokens')).authTokens||{};
 const token=configured[account]||DEMO_TOKENS[account];
 if(!token)throw new Error('unauthorized');
 return 'Bearer '+token;
}
async function json(path, body, account='alice'){
 const response=await fetch(API+path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','Authorization':await authorization(account)},body:body?JSON.stringify(body):undefined});
 const value=await response.json();if(!response.ok)throw new Error(value.error||'api_failed');return value;
}
async function notify(tabId,message){try{await chrome.tabs.sendMessage(tabId,message)}catch{ /* Tab navigated away. */ }}
async function prepare(account,tab,announce=true){
 const key='session-'+tab.id+'-'+account; let sid=(await chrome.storage.session.get(key))[key];
 if(!sid){sid=(await json('/v1/sessions',{},account)).id;await chrome.storage.session.set({[key]:sid})}
 if(announce){const me=await json('/v1/me',null,account);await notify(tab.id,{type:'AABY_SESSION',id:sid,profile:me.profile})}
 return sid;
}
async function run(message,tab){
 const account=message.account||'alice',sid=await prepare(account,tab,false);
 // Screenshot capture is optional; only the active synthetic demo tab can be captured.
 const active=await chrome.tabs.query({active:true,windowId:tab.windowId});
 if(active[0]?.id===tab.id){
  try{const image=await chrome.tabs.captureVisibleTab(tab.windowId,{format:'png'});message.page.screenshot={mime_type:'image/png',base64:image.split(',')[1]}}catch{}
 }
 const root='/v1/sessions/'+sid+'/runs';
 const value=await json(root,{request_id:crypto.randomUUID(),message:message.message,page:message.page,service_request_id:message.service_request_id},account);
 const url=API+root+'/'+value.id+'/events';let cursor=0;
 // Replay durable events on reconnect. Duplicate events are ignored by ID.
 for(let attempt=0;attempt<3;attempt++){
  try{
   const response=await fetch(url,{headers:{'Last-Event-ID':String(cursor),'Authorization':await authorization(account)}});
   if(!response.ok)throw new Error('stream_failed');
   const reader=response.body.getReader(), decoder=new TextDecoder();let buffer='';
   while(true){
    const {done,value}=await reader.read();if(done)break;
    buffer+=decoder.decode(value,{stream:true});let end;
    while((end=buffer.indexOf('\n\n'))>=0){
     const block=buffer.slice(0,end);buffer=buffer.slice(end+2);
     const lines=Object.fromEntries(block.split('\n').filter(l=>l.includes(': ')).map(l=>[l.slice(0,l.indexOf(': ')),l.slice(l.indexOf(': ')+2)]));
     const id=Number(lines.id);if(!id||id<=cursor)continue;cursor=id;
     if(lines.event==='hint')await notify(tab.id,{type:'AABY_HINT',hint:JSON.parse(lines.data)});
     await notify(tab.id,{type:'AABY_PROGRESS',event:lines.event,data:JSON.parse(lines.data)});
     if(lines.event==='run.succeeded'||lines.event==='run.failed'){await reader.cancel();return {ok:lines.event==='run.succeeded',error:JSON.parse(lines.data).error}}
    }
   }
   // Connection can finish after replaying the terminal event on a previous attempt.
   const current=await json(root+'/'+value.id,null,account);if(current.state!=='pending')return {ok:current.state==='succeeded',error:current.error};
  }catch(error){if(attempt===2)throw error}
 }
 throw new Error('stream_disconnected');
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
 if(!sender.tab?.url?.startsWith('http://127.0.0.1:8001/'))return;
 if(message.type==='AABY_PREPARE'){prepare(message.account||'alice',sender.tab).then(()=>reply({ok:true})).catch(error=>reply({error:error.message}));return true}
 if(message.type!=='AABY_RUN')return;
 run(message,sender.tab).then(reply).catch(error=>reply({error:error.message}));return true;
});
chrome.tabs.onRemoved.addListener(tabId=>chrome.storage.session.remove(['session-'+tabId+'-alice','session-'+tabId+'-bob']));
