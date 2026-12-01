/* Layout only: existing pages keep their original authenticated API calls. */
(function(){
 'use strict';
 if(document.querySelector('.elleson-side')||document.querySelector('.sidebar'))return;
 const body=document.body;const main=document.createElement('div');main.className='elleson-page';
 const side=document.createElement('aside');side.className='elleson-side';side.setAttribute('aria-label','Application navigation');
 const links=[['/','▣','Dashboard'],['/fleet/','▦','Screen Wall'],['/groups/','▤','Computer Groups'],['/broadcast/','◉','Universal Broadcast'],['/chat/','✉','Elleson Chat']];
 const brand=document.createElement('a');brand.className='brand';brand.href='/';
 const logo=document.createElement('span');logo.className='mark';logo.textContent='E';const text=document.createElement('span');const title=document.createElement('strong');title.textContent='ELLESON';const sub=document.createElement('small');sub.textContent='ADMIN CONSOLE';text.append(title,sub);brand.append(logo,text);side.append(brand);
 const label=document.createElement('div');label.className='side-label';label.textContent='WORKSPACE';side.append(label);
 const active=location.pathname.startsWith('/view/')?'/fleet/':links.find(l=>l[0]!=='/'&&location.pathname.startsWith(l[0]))?.[0]||'/';
 for(const [url,icon,name] of links){const a=document.createElement('a');a.className='side-link'+(active===url?' selected':'');if(active===url)a.setAttribute('aria-current','page');a.href=url;const s=document.createElement('span');s.setAttribute('aria-hidden','true');s.textContent=icon;a.append(s,document.createTextNode(name));side.append(a);}
 const note=document.createElement('div');note.className='side-footer';note.textContent='Signed in as Elleson';side.append(note);
 for(const child of [...body.children])if(child!==side&&child.tagName!=='SCRIPT')main.append(child);
 body.prepend(main);body.prepend(side);body.classList.add('elleson-layout');
})();
