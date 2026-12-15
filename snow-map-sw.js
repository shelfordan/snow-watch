// Only the explicitly saved map assets can be used offline. Never cache weather or lift status.
const root=self.registration.scope;
const allowed=new Set(['index.html','fonts/jersey10.woff2','skimap.json?v=3',
  'skimap-yllas.png?v=3','skimap-nendaz.png?v=3','skimap-verbier.png?v=3'].map(path=>new URL(path,root).href));
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));
self.addEventListener('fetch',event=>{
  const req=event.request;
  if(req.method!=='GET') return;
  const url=new URL(req.url);
  if(req.mode==='navigate'){
    url.search='';
    if(url.href===root) url.pathname+='index.html';
  }
  if(!allowed.has(url.href)) return;
  event.respondWith(fetch(req).catch(async()=>{
    const response=await caches.match(url.href,{cacheName:'snowwatch-maps-v1'});
    return response||Response.error();
  }));
});
