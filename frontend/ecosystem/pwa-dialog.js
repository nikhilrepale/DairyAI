/* One accessible centred dialog. Only one install/update overlay at a time. */
(()=>{
 'use strict';
 const names={owner:'DairyAI मालक',collector:'दूध संकलक',farmer:'माझी डेअरी'};
 let active=null;
 function roleFor(path=location.pathname){
   if(path==='/'||path==='/index.html'||path.startsWith('/owner/')||path==='/ecosystem/owner.html')return 'owner';
   if(path.startsWith('/collector/')||path==='/ecosystem/collector.html')return 'collector';
   if(path.startsWith('/farmer/')||path==='/ecosystem/farmer.html'||path==='/onboarding/join.html')return 'farmer';
   return null;
 }
 function open(options){
   if(active||!document.body)return null;
   const dialog=document.createElement('dialog');dialog.className='dai-pwa-dialog';dialog.id='dairyai-'+options.kind+'-dialog';
   dialog.setAttribute('aria-labelledby',dialog.id+'-title');dialog.setAttribute('aria-modal','true');
   const logo=document.createElement('img');logo.className='dai-pwa-logo';logo.src='/icons/'+options.role+'-192.png';logo.alt='';
   const title=document.createElement('h2');title.id=dialog.id+'-title';title.textContent=options.title||names[options.role];
   const detail=document.createElement('p');detail.textContent=options.detail;
   const help=document.createElement('div');help.className='dai-pwa-help';help.hidden=true;help.setAttribute('role','status');
   const button=document.createElement('button');button.type='button';button.className='dai-pwa-action';button.textContent=options.action;button.dataset.pwaInstall=options.kind==='install'?'1':'0';
   const secondary=document.createElement('button');secondary.type='button';secondary.className='dai-pwa-secondary';secondary.hidden=!options.secondary;secondary.textContent=options.secondary||'';
   const later=document.createElement('button');later.type='button';later.className='dai-pwa-later';later.textContent=options.later||'नंतर';
   let shade=null;
   const close=()=>{
     if(active!==handle)return;
     if(dialog.open&&typeof dialog.close==='function')dialog.close();
     dialog.remove();shade?.remove();active=null;
   };
   const handle={dialog,button,secondary,later,help,title,detail,close,showHelp(text,warning=false){help.textContent=text;help.hidden=false;help.className='dai-pwa-help'+(warning?' warning':'');}};
   const dismiss=()=>{if((options.kind!=='install'&&button.disabled)||later.hidden)return;options.onDismiss?.();close();};
   button.addEventListener('click',()=>options.onAction?.(handle));secondary.addEventListener('click',()=>options.onSecondary?.(handle));later.addEventListener('click',dismiss);
   dialog.addEventListener('cancel',event=>{event.preventDefault();dismiss();});
   dialog.append(logo,title,detail,button,secondary,help,later);document.body.append(dialog);active=handle;
   try{if(typeof dialog.showModal==='function')dialog.showModal();else throw Error('dialog fallback');}
   catch{shade=document.createElement('div');shade.className='dai-pwa-fallback';document.body.append(shade);dialog.setAttribute('open','');dialog.setAttribute('role','dialog');}
   return handle;
 }
 function reserveShare(){
   let tab=null;
   try{tab=window.open('about:blank','_blank');if(!tab)return null;
     tab.opener=null;tab.document.title='WhatsApp';tab.document.body.textContent='WhatsApp लिंक तयार होत आहे…';return tab;
   }catch{cancelShare(tab);return null;}
 }
 function launchShare(tab,url){
   if(!tab||!/^https:\/\/wa\.me\/91[6-9]\d{9}\?text=/.test(url))return false;
   try{if(tab.closed)return false;tab.location.replace(url);return true;}catch{return false;}
 }
 function cancelShare(tab){try{tab?.close();}catch{}}
 window.DairyAIWhatsApp=Object.freeze({reserveShare,launchShare,cancelShare});
 window.DairyAIPrompt=Object.freeze({names,roleFor,open,busy:()=>!!active});
})();
