
const CAT={gundem:'Gündem',ekonomi:'Ekonomi',dunya:'Dünya',politika:'Politika',spor:'Spor',teknoloji:'Teknoloji',saglik:'Sağlık',yasam:'Yaşam','kultur-sanat':'Kültür Sanat',magazin:'Magazin',video:'Video'};
const slug=n=>Object.keys(CAT).find(k=>CAT[k]===n)||'gundem';
const e=x=>String(x??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const q=(s,h)=>document.getElementById(s).innerHTML=h;
const g=(i,l=64)=>`--g:linear-gradient(135deg,hsl(${208+(i*23)%34} 14% ${l-(i*5)%12}%),hsl(${214+(i*11)%20} 18% ${l-14-(i*3)%8}%))`;
// Preserve every archive URL but only show the latest identical headline in lists.
const ALL_ROWS=NEWS.rows, online=NEWS.online;
const headlineSeen=new Set();
const P=[...ALL_ROWS].sort((a,b)=>Date.parse(b.date)-Date.parse(a.date)).filter(x=>{const key=x.title.toLocaleLowerCase('tr-TR').trim().replace(/\s+/g,' ');if(headlineSeen.has(key))return false;headlineSeen.add(key);return true;});
const link=x=>online?'/haber/'+encodeURIComponent(x.id)+'/':'#haber-'+encodeURIComponent(x.id);
const catlink=k=>online?'/kategori/'+k+'/':'#kategori-'+k;
const date=x=>{const v=x.date;if(!v.includes('T'))return v.split('-').reverse().join('.');return new Date(v).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul',dateStyle:'medium',timeStyle:'short'})};
const img=(x,i,l=64,cls='')=>`<span class="im ${cls}" style="${g(i,l)}">${x?.image?`<img src="${e(x.image)}" alt="${e(x.image_alt)}" title="${e(x.image_credit||'')}" loading="${i===0?'eager':'lazy'}" decoding="async" referrerpolicy="no-referrer" style="width:100%;height:100%;object-fit:cover;position:absolute;inset:0;z-index:1" onerror="this.hidden=true">${x.image_archive?`<span style="position:absolute;top:7px;left:7px;z-index:2;background:rgba(15,23,42,.85);color:#fff;font-size:11px;padding:3px 7px">Arşiv</span>`:''}`:''}</span>`;
const missing='Henüz içerik yok';
const c=(x,cls='',i=0,pl='')=>x?`<a class="c ${cls}${x.image?'':' no-photo'}" href="${e(link(x))}">${x.image?img(x,i,64,pl):''}<div><span class="k">${e(x.category)}</span><h3 class="t">${e(x.title)}</h3><span class="m">${e(date(x))} · ${e(x.source)}${x.kind==='link'?' · Kısa kayıt':''}</span></div></a>`:`<div class="c ${cls}">${img(null,i)}<div><span class="k">&nbsp;</span><h3 class="t">${missing}</h3><span class="m">İçerik bekleniyor</span></div></div>`;
const slots=(a,n,cls='',pl='')=>a.filter(Boolean).slice(0,n).map((x,i)=>c(x,cls,i,pl)).join('');
const isFresh=x=>{const age=Date.now()-Date.parse(x.date);return Number.isFinite(age)&&age>=-300000&&age<48*3600000};
const complete=x=>x.kind!=='link'&&Array.isArray(x.body)&&x.body.join(' ').trim().split(/\s+/).length>=70;
const fresh=P.filter(isFresh), priority=x=> (x.image?8:0)+(complete(x)?4:0)+(x.featured===true?1:0);
const editorial=a=>[...a].sort((x,y)=>Number(isFresh(y))-Number(isFresh(x))||(isFresh(x)&&isFresh(y)?priority(y)-priority(x):0)||Date.parse(y.date)-Date.parse(x.date));
const by=n=>editorial(P.filter(x=>x.category===n)),recent=editorial(P.filter(x=>x.image)).slice(0,10),empty=(s='Henüz veri yok.')=>`<p class="m" style="margin:8px 0 12px">${e(s)}</p>`;
const ranked=a=>a.map((x,i)=>`<a href="${e(link(x))}"><b>${i+1}</b><span>${e(x.title)}</span></a>`).join('')||empty();
const blk=(t,a)=>`<div class="sh"><h2>${e(t)}</h2><a href="${catlink(slug(t))}">Tümü</a></div>${a.length?c(a[0],'big')+slots(a.slice(1),7,'h'):empty('Fotoğraflı haber hazırlanıyor.')}`;
q('d',new Date().toLocaleDateString('tr-TR',{timeZone:'Europe/Istanbul',weekday:'long',day:'numeric',month:'long',year:'numeric'}));
q('nv',`<a href="${online?'/':'#'}" data-n="">Ana Sayfa</a>`+Object.entries(CAT).filter(([k])=>k!=='video').map(([k,v])=>`<a href="${catlink(k)}" data-n="${k}">${v}</a>`).join('')+'<a href="/yazarlar/" data-n="yazarlar">Yazarlar</a><a href="/burclar/" data-n="burclar">Burçlar</a>');
q('sld',`<div class="vp"><div class="trk" id="trk">${(recent.length?recent:[null]).map((x,i)=>`<${x?'a':'div'} class="sl" ${x?`href="${e(link(x))}"`:''} role="group" aria-label="${i+1} / ${Math.max(1,recent.length)}">${img(x,i,52)}<div class="ov"><span class="tag">${e(x?.category||'KAF Haber')}</span><h2>${e(x?.title||'Haber akışı hazırlanıyor')}</h2><span class="m">${x?e(date(x)+' · '+x.source):'Doğrulanmış içerik bekleniyor'}</span></div></${x?'a':'div'}>`).join('')}</div><button class="ar pv" aria-label="Önceki haber">‹</button><button class="ar nx" aria-label="Sonraki haber">›</button></div><div class="nums">${Array.from({length:10},(_,i)=>`<button aria-label="${i+1}. habere git" ${i>=recent.length?'disabled':''}>${i+1}</button>`).join('')}</div>`);
let n=0,tm;const B=document.querySelectorAll('.nums button'),tr=document.getElementById('trk'),S=document.getElementById('sld');
function go(i){let len=Math.max(1,recent.length);n=(i+len)%len;tr.style.transform=`translateX(-${n*100}%)`;B.forEach((b,k)=>b.setAttribute('aria-current',k===n))}function st(){clearInterval(tm)}function pl(){st();if(recent.length>1&&!matchMedia('(prefers-reduced-motion:reduce)').matches)tm=setInterval(()=>go(n+1),6000)}B.forEach((b,i)=>b.onclick=()=>go(i));document.querySelector('.pv').onclick=()=>go(n-1);document.querySelector('.nx').onclick=()=>go(n+1);S.onmouseenter=st;S.onmouseleave=pl;S.onfocusin=st;S.onfocusout=pl;go(0);pl();
q('fl',fresh.slice(0,14).map(x=>`<a href="${e(link(x))}"><time>${e(x.date.includes('T')?new Date(x.date).toLocaleTimeString('tr-TR',{timeZone:'Europe/Istanbul',hour:'2-digit',minute:'2-digit'}):x.date.slice(5).split('-').reverse().join('.'))}</time><span>${e(x.title)}</span></a>`).join('')||empty());
document.querySelector('.tick b').textContent='Haber akışı';q('tk',fresh.slice(0,5).map(x=>`<i><a href="${e(link(x))}">${e(x.title)}</a></i>`).join('')||'Doğrulanmış haber bekleniyor');
q('tr','<b>Gündemdekiler</b>'+[...new Set(P.map(x=>x.category))].slice(0,6).map(t=>`<a class="tg" href="${catlink(slug(t))}">#${e(t)}</a>`).join(''));
q('ed',slots(editorial(P).slice(0,10),10,'s'));
q('g1',slots(by('Gündem'),9)||empty('Fotoğraflı gündem haberleri hazırlanıyor.'));
const eco=by('Ekonomi');const ecoEl=document.getElementById('g2');ecoEl.classList.toggle('eco-compact',eco.length<5);q('g2',eco.length?(eco.length<5?slots(eco,4):c(eco[0],'big')+`<div>${slots(eco.slice(1),8,'h')}</div>`):empty('Fotoğraflı ekonomi haberleri hazırlanıyor.'));
q('g3',blk('Dünya',by('Dünya')));q('g4',blk('Spor',by('Spor')));
q('g7',slots(by('Politika'),9)||empty('Fotoğraflı politika haberleri hazırlanıyor.'));
q('g8',blk('Sağlık',by('Sağlık')));q('g9',blk('Kültür Sanat',by('Kültür Sanat')));
const videoRows=by('Video').filter(x=>x.video_url);q('g5',slots(videoRows,6,'','pl'));if(!videoRows.length)document.getElementById('g5').closest('.vid').style.display='none';
q('g6',slots(by('Teknoloji'),12)||empty('Fotoğraflı teknoloji haberleri hazırlanıyor.'));q('life-grid',slots(by('Yaşam'),12)||empty('Fotoğraflı yaşam haberleri hazırlanıyor.'));
q('magazin-grid',slots(by('Magazin'),12)||empty('Fotoğraflı magazin haberleri hazırlanıyor.'));
const diverseFlow=rows=>{const ordered=editorial(rows),result=[];for(const tier of [true,false]){const groups=new Map();for(const x of ordered.filter(y=>isFresh(y)===tier)){if(!groups.has(x.category))groups.set(x.category,[]);groups.get(x.category).push(x);}while([...groups.values()].some(g=>g.length)){for(const group of groups.values()){if(group.length)result.push(group.shift());}}}return result;};
const photoFlow=diverseFlow(P.filter(x=>x.image));let shownPhotos=0;

function flowEdition(batch,index){
    const full=batch.length===8;
    const reverse=index%2===1;
    const cards=batch.map((x,i)=>{
        const lead=full&&(reverse?(i===4||i===5):i<2);
        const brief=full&&i>=6;
        return c(x,lead?'flow-lead':brief?'flow-brief':'flow-standard',i+1);
    }).join('');
    const allFresh=batch.every(isFresh),allArchive=batch.every(x=>!isFresh(x));
    const label=allFresh?'Güncel haberler':allArchive?'Haber arşivi':'Güncel ve arşiv';
    return `<div class="flow-edition"><div class="flow-edition-head"><b>${label}</b><span>${batch.length} haber</span></div><div class="flow-layout${full?'':' flow-partial'}">${cards}</div></div>`;
}
let flowEditionIndex=0;
function appendPhotoNews(){
    const count=shownPhotos===0?24:16;
    const batch=photoFlow.slice(shownPhotos,shownPhotos+count);
    if(batch.length){
        let markup='';
        for(let i=0;i<batch.length;i+=8)markup+=flowEdition(batch.slice(i,i+8),flowEditionIndex++);
        document.getElementById('more-news').insertAdjacentHTML('beforeend',markup);
        shownPhotos+=batch.length;
    }
    const btn=document.getElementById('load-more-news');
    btn.disabled=shownPhotos>=photoFlow.length;
    q('flow-count',shownPhotos+' / '+photoFlow.length+' fotoğraflı haber');
}
document.getElementById('load-more-news').onclick=appendPhotoNews;appendPhotoNews();
// One automatic continuation, then reader-controlled loading so the footer remains reachable.
if('IntersectionObserver'in window&&shownPhotos<photoFlow.length){
    const io=new IntersectionObserver(entries=>{if(entries.some(v=>v.isIntersecting)){io.disconnect();if(shownPhotos<photoFlow.length)appendPhotoNews();}},{rootMargin:'250px'});
    io.observe(document.getElementById('load-more-news'));
}

const file=editorial(P.filter(x=>x.special===true||complete(x))).slice(0,5);q('dos',`${img(file[0],3,50)}<div class="tx"><span class="k">Özel dosya</span><h3>${e(file[0]?.title||missing)}</h3>${file.map(x=>`<a href="${e(link(x))}" style="display:block;border-top:1px solid;padding:10px 0">${e(x.title)}</a>`).join('')||empty('Özel dosya yayına hazırlandığında burada yer alacak.')}</div>`);
const tabs=[...document.querySelectorAll('#tabs button')];function pop(t){tabs.forEach((x,i)=>x.toggleAttribute('aria-current',i===t));q('pop',t===2?ranked(P.slice(0,5)):empty('Gerçek ziyaretçi verisi henüz bağlı değil.'))}tabs.forEach((b,i)=>b.onclick=()=>pop(i));pop(2);
const cities=['İstanbul','Ankara','İzmir'];function city2(n){q('ct',cities.map(x=>`<button${x===n?' aria-current':''}>${x}</button>`).join(''));q('cg',slots(P.filter(x=>x.city===n),8)||empty(n+' için fotoğraflı haber hazırlanıyor.'));document.querySelectorAll('#ct button').forEach(b=>b.onclick=()=>city2(b.textContent))}city2('İstanbul');
const columnRows=Array.isArray(NEWS.columns)?NEWS.columns:[];
const writerCard=x=>{const path='/yazi/'+x.id+'/';return `<article class="writer-card"><span class="k">İzinli dış analiz · ${e(x.topic)}</span><a href="${path}"><img class="writer-portrait" src="${e(x.portrait)}" alt="${e(x.photo_alt)}" loading="lazy"></a><small class="portrait-credit"><a href="${e(x.portrait_source)}" rel="noopener noreferrer">${e(x.portrait_credit)}</a> · <a href="${e(x.portrait_license)}">Lisans</a></small><h3><a href="${path}">${e(x.title)}</a></h3><p class="m">${e(x.author)} · ${e(x.date.slice(0,10))} · ${e(x.source)}</p><a class="writer-license" href="${path}">Tam metni oku</a></article>`};
function writers(){return '<div style="padding-top:20px"><h1 class="ch">Yazarlar ve dış analizler</h1><p class="m">Sadece yeniden yayın izni bulunan özgün tam metinler. Dış analizler KAF Haber kadrosuna ait değildir.</p><div class="writer-grid">'+columnRows.map(writerCard).join('')+'</div>'+(columnRows.length?'':'<p>Yayın izni ve görsel kontrolünden geçen yazılar burada yer alacaktır.</p>')+'</div>'}
q('au',columnRows.slice(0,4).map(writerCard).join('')||'<p class="m" style="grid-column:1/-1;padding:14px;border:1px solid var(--line)">Tam metin yazı akışı güncelleniyor. <a href="/yazarlar/">Yazarlar sayfası</a></p>');q('pod',Array.from({length:3},()=>`<div class="pc"><span class="pp">▶</span><div><span class="k">Podcast</span><h3 class="t">${missing}</h3></div></div>`).join(''));q('gal',P.filter(y=>y.image).slice(0,5).map((x,i)=>{return x?`<a href="${e(link(x))}" title="${e(x.title)}">${img(x,i,58)}</a>`:`<a aria-disabled="true">${img(null,i,58)}</a>`}).join(''));
const market=NEWS.market||{},rates=market.rates||{},portal=NEWS.portal||{};
const fx=v=>typeof rates[v]==='number'?rates[v].toLocaleString('tr-TR',{minimumFractionDigits:2,maximumFractionDigits:4}):'—';
let city='İstanbul';const V=['İmsak','Güneş','Öğle','İkindi','Akşam','Yatsı'];
const todayTR=new Date().toLocaleDateString('sv-SE',{timeZone:'Europe/Istanbul'});
const symTR=s=>s?.includes('thunder')?'Gök gürültülü yağış':s?.includes('snow')?'Kar':s?.includes('rain')?'Yağmur':s?.includes('fog')?'Sis':s?.includes('partlycloudy')?'Parçalı bulutlu':s?.includes('cloudy')?'Bulutlu':s?.includes('clearsky')?'Açık':s?.includes('fair')?'Az bulutlu':'Tahmin';
function tools(){const w=portal.weather?.[city],p=portal.prayer?.[city],validW=w&&Math.abs(Date.now()-Date.parse(w.time))<6*3600000,validP=p?.date===todayTR;
q('tools',`<div class="tl"><h4>Hava durumu<select id="cs" aria-label="Şehir">${cities.map(x=>`<option${x===city?' selected':''}>${e(x)}</option>`).join('')}</select></h4><div style="display:flex;align-items:baseline;gap:10px;margin-top:6px"><b style="font-size:34px;font-weight:800">${validW?e(w.temp)+'°':'—'}</b><span class="m">${validW?e(symTR(w.symbol)):'Tahmin alınamadı'}</span></div><span class="portal-note">Tahmin: <a href="https://api.met.no/" target="_blank" rel="noopener">MET Norway</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a> · Türkçeleştirildi</span></div><div class="tl"><h4>Namaz vakitleri<span class="m">${e(city)}</span></h4><div class="nm">${V.map(v=>`<span>${v}<b>${validP?e(p.times?.[v]||'—'):'—'}</b></span>`).join('')}</div><span class="portal-note">AlAdhan · hesaplanan vakitler. <a href="https://namazvakitleri.diyanet.gov.tr/" target="_blank" rel="noopener">Resmî vakitler</a></span></div><div class="tl"><h4>Döviz ve altın<span class="m">${market.date?e('TCMB satış · '+market.date):'Veri bekleniyor'}</span></h4><div class="mk" style="padding:6px 0 0;font-size:14px;grid-template-columns:1fr auto 1fr auto">${[['Dolar','USD'],['Euro','EUR'],['Altın',''],['BIST','']].map(([v,k])=>`<span>${v}</span><span>${k?fx(k):'—'}</span>`).join('')}</div></div>`);document.getElementById('cs').onchange=ev=>{city=ev.target.value;tools()}}tools();
document.querySelectorAll('aside .mk span:nth-child(even)').forEach(x=>{const k=x.previousElementSibling?.textContent.toLocaleLowerCase('tr');x.textContent=k?.includes('dolar')||k?.includes('usd')?fx('USD'):k?.includes('euro')||k?.includes('eur')?fx('EUR'):'—';x.className='';x.title=market.date?'TCMB gösterge satış kuru · '+market.date:'Veri bekleniyor'});

const zodiacNames=['Koç','Boğa','İkizler','Yengeç','Aslan','Başak','Terazi','Akrep','Yay','Oğlak','Kova','Balık'];
const zodiacDates=['21 Mar – 19 Nis','20 Nis – 20 May','21 May – 20 Haz','21 Haz – 22 Tem','23 Tem – 22 Ağu','23 Ağu – 22 Eyl','23 Eyl – 22 Eki','23 Eki – 21 Kas','22 Kas – 21 Ara','22 Ara – 19 Oca','20 Oca – 18 Şub','19 Şub – 20 Mar'];
const zodiacPaths=[
'M12 22V10C12 3 4 2 4 8c0 3 2 4 4 4M12 10c0-7 8-8 8-2 0 3-2 4-4 4',
'M5 2c0 5 3 6 7 6s7-1 7-6M12 8a7 7 0 1 1 0 14 7 7 0 0 1 0-14',
'M4 3c5 3 11 3 16 0M4 21c5-3 11-3 16 0M8 5v14M16 5v14',
'M4 8a4 4 0 1 0 8 0 4 4 0 0 0-8 0M12 8c3-2 6-2 9 0M20 16a4 4 0 1 0-8 0 4 4 0 0 0 8 0M12 16c-3 2-6 2-9 0',
'M5 17a4 4 0 1 1 4-4C5 4 14 1 18 5c4 4-3 10-2 14 1 3 5 2 6-1',
'M3 5c4-1 4 3 4 6v7M7 7c3-4 5-2 5 3v8M12 7c3-4 6-2 6 3v5c0 4-4 7-7 7M18 12c6-3 5 6-1 6',
'M3 20h18M3 15h5a5 5 0 1 1 8 0h5',
'M3 5c4-1 4 3 4 6v7M7 7c3-4 5-2 5 3v8M12 7c3-4 6-2 6 3v7c0 3 2 4 4 2M19 16l3 3-1 3',
'M4 20 20 4M12 4h8v8M5 11l8 8',
'M3 5c5-1 5 7 6 12M7 7c4-4 7-1 7 3v7c0 5 7 6 7 0 0-5-7-4-11 1',
'M2 9l5-4 5 4 5-4 5 4M2 17l5-4 5 4 5-4 5 4',
'M5 3c9 5 9 13 0 18M19 3c-9 5-9 13 0 18M3 12h18'
];
function zodiacIcon(i){return `<svg class="zodiac-emblem" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${zodiacPaths[i]}"/></svg>`}
function zodiacMarkup(){
 const h=portal.horoscope||{},valid=h.date===todayTR&&Array.isArray(h.items)&&h.items.length===12,items=valid?h.items:[];
 return `<div class="zodiac-grid">${zodiacNames.map((name,i)=>{const row=items.find(x=>x.name===name);return `<details class="zodiac-item"><summary>${zodiacIcon(i)}<span>${e(name)}<small class="zodiac-date">${zodiacDates[i]}</small></span></summary><p>${row?e(row.text):'Bugünün yorumu kaynaktan henüz alınamadı.'}</p></details>`}).join('')}</div><p class="zodiac-notice">${valid?'Günlük yorumlar · '+e(h.date):'Güncel yorumlar kaynak bağlantısı doğrulandıktan sonra gösterilecek.'} · <a href="https://sigastra.tr/gunluk-burc" rel="noopener">Günlük yorumları kaynağında oku</a></p><p class="portal-note zodiac-credit">Astroloji bilimsel bir öngörü yöntemi değildir. Kaynak: <a href="https://sigastra.tr/">Sigastra</a>.</p>`
}
q('zodiac-home',zodiacMarkup());
const table=portal.sport?.standings||[];
q('tb',`<h2>Süper Lig</h2><table class="tb"><tr><th>#</th><th>Takım</th><th>O</th><th>P</th></tr>${table.map(row=>`<tr><td>${e(row[0])}</td><td>${e(row[1])}</td><td>${e(row[2])}</td><td>${e(row[3])}</td></tr>`).join('')}</table>${table.length?'':empty('Puan tablosu henüz alınamadı.')}<p class="portal-note"><a href="https://www.tff.org/?pageID=198" target="_blank" rel="noopener">TFF resmî puan cetveli</a>${portal.sport?.checked?' · '+e(portal.sport.checked.slice(0,10)):''}</p>`);
q('ms','<h2>Maç sonuçları</h2><p class="portal-note">Güncel fikstür ve maç sonuçları:</p><a href="https://www.tff.org/?pageID=198" target="_blank" rel="noopener">TFF resmî sonuçları</a>');
q('poll','<h2>Anket</h2><p>Hangi kategoriyi daha çok takip ediyorsunuz?</p><div id="vote-options"></div><p class="portal-note" id="vote-note">Tercihiniz bu tarayıcıda saklanır; toplu anket sonucu değildir.</p>');
q('vote-options',['Gündem','Ekonomi','Spor','Kültür Sanat'].map(v=>`<label style="display:block;margin:8px 0"><input type="radio" name="kaf-pref" value="${e(v)}"> ${e(v)}</label>`).join(''));
document.querySelectorAll('input[name="kaf-pref"]').forEach(el=>{try{el.checked=localStorage.getItem('kaf-category-pref')===el.value}catch{}el.onchange=()=>{try{localStorage.setItem('kaf-category-pref',el.value);document.getElementById('vote-note').textContent='Tercihiniz bu tarayıcıda kaydedildi.'}catch{document.getElementById('vote-note').textContent='Tarayıcı tercih saklamaya izin vermiyor.'}}});
document.getElementById('kr').style.display='none';
document.getElementById('lg').style.display='none';
const spoken=editorial(fresh.filter(complete)).slice(0,3);
q('pod',spoken.map((x,i)=>`<div class="pc"><button type="button" class="pp" data-speech="${i}" aria-label="Haberi sesli oku">▶</button><div><span class="k">Sesli haber · Tarayıcı sesi</span><h3 class="t"><a href="${e(link(x))}">${e(x.title)}</a></h3></div></div>`).join('')||empty('Sesli okunacak haber bulunmuyor.'));
document.querySelectorAll('[data-speech]').forEach(btn=>{btn.onclick=()=>{if(!('speechSynthesis'in window)){alert('Tarayıcı sesli okumayı desteklemiyor.');return;}if(speechSynthesis.speaking){speechSynthesis.cancel();return;}const x=spoken[Number(btn.dataset.speech)];const u=new SpeechSynthesisUtterance([x.title,x.spot,...(x.body||[])].filter(Boolean).join(' ').replace(/## /g,''));u.lang='tr-TR';speechSynthesis.speak(u);}});
document.querySelectorAll('.nl,#nlb').forEach(el=>{el.innerHTML='<h2>Bülten</h2><p>Güncel haberleri RSS okuyucunuzda takip edin.</p><a href="/rss.xml">RSS haber bülteni</a><p class="portal-note">E-posta aboneliği henüz bağlı değil.</p>';});
function article(x){let related=by(x.category).filter(y=>y.id!==x.id).slice(0,3);let u=encodeURIComponent(location.href);return `<div class="main" style="padding-top:20px"><article class="art"><div class="bc"><a href="${online?'/':'#'}">Ana Sayfa</a> › <a href="${catlink(slug(x.category))}">${e(x.category)}</a></div><span class="k" style="margin-top:14px">${e(x.category)}</span><h1>${e(x.title)}</h1><p class="spot">${e(x.spot||x.body?.[0]||(x.kind==='link'?'Kaynak haber özeti':'Kaynak duyurusu'))}</p><div class="meta"><b>${e(x.author||x.source)}</b>${x.content_type?`<span>${e(x.content_type)}</span>`:''}<span>Kaynak tarihi: ${e(date(x))}</span></div><div class="share"><a target="_blank" rel="noopener" href="https://twitter.com/intent/tweet?url=${u}">X</a><a target="_blank" rel="noopener" href="https://www.facebook.com/sharer/sharer.php?u=${u}">Facebook</a><a target="_blank" rel="noopener" href="https://wa.me/?text=${u}">WhatsApp</a><button id="cpy">Bağlantıyı kopyala</button><button id="fm">A−</button><button id="fp">A+</button></div>${x.image?img(x,0,52).replace('style="','style="aspect-ratio:16/9;'):''}<p class="m" style="margin:6px 0 20px">${x.image?`${x.image_archive?'Arşiv fotoğrafı · ':''}${e(x.image_credit||'Haber görseli')}${x.image_source?` · <a href="${e(x.image_source)}" rel="noopener noreferrer" target="_blank">Görsel kaynağı</a>`:''}${x.image_policy?` · <a href="${e(x.image_policy)}" rel="noopener noreferrer" target="_blank">${x.kind==='release'?'Kullanım koşulları':'Lisans'}</a>`:''}`:'Doğrulanmış fotoğraf henüz bulunamadı.'}</p><div class="txt">${x.kind==='link'?`<p><strong>${e(x.source)}</strong> tarafından yayımlanan haber kaydı.</p>${x.excerpt?`<blockquote><p>“${e(x.excerpt)}”</p><footer>${e(x.source)} · RSS alıntısı</footer></blockquote>`:`<p>Bu kayıt için henüz ayrıntılı ve yeniden yayımlanabilir bir haber metni bulunmuyor.</p>`}<p>Kaynak ve yayın tarihi aşağıda belirtilmiştir.</p>`:''}${(x.body||[]).slice(x.spot?0:1).map(p=>p.startsWith('## ')?`<h2 style="font-size:24px;margin:24px 0 12px">${e(p.slice(3))}</h2>`:`<p>${e(p)}</p>`).join('')}<p><a style="color:var(--red);text-decoration:underline" href="${e(x.url)}" rel="noopener noreferrer" target="_blank">Kaynak: ${e(x.source)}${x.content_type?' – '+e(x.content_type):x.kind==='link'?' – Orijinal haber':''}</a></p></div><div class="tags"><a href="${catlink(slug(x.category))}">${e(x.category)}</a></div><section class="sec"><div class="sh"><h2>İlgili haberler</h2></div><div class="g3">${slots(related,3)}</div></section><section class="sec"><div class="sh"><h2>Yorumlar</h2></div>${empty('Yorum sistemi henüz açılmadı.')}</section></article><aside><div class="ad mr">Reklam alanı 300×250</div><div class="box pop"><h2>Son haberler</h2>${ranked(P.slice(0,5))}</div></aside></div>`}
function category(k){const a=by(CAT[k]);const heading=`<div class="bc"><a href="${online?'/':'#'}">Ana Sayfa</a> › ${e(CAT[k])}</div><h1 class="ch">${e(CAT[k])}</h1><p class="m" style="margin:6px 0 18px">${a.length} fotoğraflı haber · Güncel ve arşiv</p>`;const lead=a.length>=5?`<div class="eco">${c(a[0],'big')}<div>${slots(a.slice(1,5),4,'h')}</div></div>`:'';const rest=a.length>=5?a.slice(5):a;return `<div style="padding-top:20px">${heading}${lead}<div class="category-archive" style="margin-top:24px">${rest.map(x=>c(x)).join('')||(!a.length?empty('Bu kategoride henüz fotoğrafı doğrulanmış haber bulunmuyor.'):'')}</div><div class="ad lb">Reklam alanı 970×90</div></div>`}

const ST={hakkimizda:['Hakkımızda',['KAF Haber; doğru, tarafsız ve hızlı habercilik anlayışıyla yayın yapan bir haber platformudur.','Okurlarımıza gündemi sade bir dille, doğrulanmış bilgilerle aktarmayı ilke ediniyoruz.']],kunye:['Künye',['Yayın sahibi: [Şirket unvanı]','Genel yayın yönetmeni: [Ad Soyad]','Sorumlu müdür: [Ad Soyad]','Adres: [Açık adres]','E-posta: [E-posta adresi]']],reklam:['Reklam',['Reklam ve iş birliği talepleriniz için bizimle iletişime geçebilirsiniz.','Web sitemizde banner, haber içi ve sponsorlu içerik alanları bulunmaktadır.']],iletisim:['İletişim',['Haber ihbarı, öneri ve görüşleriniz için aşağıdaki formu kullanabilirsiniz.']],gizlilik:['Gizlilik Politikası',['Kişisel verilerinizin gizliliği bizim için önemlidir. Bu metin, yayına almadan önce hukuk danışmanınızla hazırlanacak gerçek politika ile değiştirilmelidir.']],kvkk:['KVKK Aydınlatma Metni',['6698 sayılı Kişisel Verilerin Korunması Kanunu kapsamındaki aydınlatma metni burada yer alacaktır. Gerçek metin hukuk danışmanınızla hazırlanmalıdır.']],cerez:['Çerez Politikası',['Sitemizde kullanılan çerezlerin türleri ve amaçları bu sayfada açıklanacaktır. Gerçek metin yayına almadan önce hazırlanmalıdır.']]};
function stp(h){const[t,p]=ST[h];return`<div style="padding-top:20px;max-width:820px"><div class="bc"><a href="#">Ana Sayfa</a> › ${t}</div><h1 class="ch">${t}</h1><div class="txt" style="margin-top:18px">${p.map(x=>`<p>${x}</p>`).join('')}</div>`+(h=='iletisim'?`<div class="cmf" style="max-width:560px"><input placeholder="Adınız" aria-label="Adınız"><input type="email" placeholder="E-posta" aria-label="E-posta"><textarea rows="4" placeholder="Mesajınız" aria-label="Mesajınız"></textarea><button id="sb">Gönder</button></div>`:'')+`<p class="m" style="margin:18px 0">Not: Bu sayfadaki metinler örnektir.</p></div>`}
let SQ='';const H=document.getElementById('home'),PG=document.getElementById('pg'),NV=document.querySelector('nav'),bg=document.getElementById('bg');const initialColumnPage=String(NEWS.route||'').startsWith('yazi-')?PG.innerHTML:'';
function route(){let h=location.hash.slice(1)||NEWS.route||'';let a='',body='',x=ALL_ROWS.find(x=>h==='haber-'+x.id);if(x){body=article(x);a=slug(x.category);document.title=x.title+' | KAF Haber'}else if(h.startsWith('kategori-')&&CAT[h.slice(9)]){a=h.slice(9);body=category(a);document.title=CAT[a]+' | KAF Haber'}else if(h.startsWith('yazi-')&&h===NEWS.route&&initialColumnPage){a='yazarlar';body=initialColumnPage;document.title=(columnRows.find(v=>'yazi-'+v.id===h)?.title||'Analiz')+' | KAF Haber'}else if(h==='yazarlar'){a='yazarlar';body=writers();document.title='Yazarlar ve analiz | KAF Haber'}else if(h==='burclar'){body='<h1 class="ch" style="margin-top:24px">Günlük burç yorumları</h1>'+zodiacMarkup();document.title='Günlük burç yorumları | KAF Haber'}else if(h==='ara'){let k=SQ.toLocaleLowerCase('tr'),found=P.filter(x=>k&&(x.title+' '+x.category).toLocaleLowerCase('tr').includes(k));body=`<h1 class="ch" style="margin-top:20px">${e(SQ)} – ${found.length} sonuç</h1>${found.map(x=>c(x,'h')).join('')}`;document.title='Arama | KAF Haber'}else if(ST[h]){body=stp(h);document.title=ST[h][0]+' | KAF Haber'}else{document.title='KAF Haber'}H.hidden=!!body;PG.hidden=!body;if(body){PG.innerHTML=body;if(x){let fs=19,tx=PG.querySelector('.txt');document.getElementById('fm').onclick=()=>{fs=Math.max(15,fs-1);tx.style.fontSize=fs+'px'};document.getElementById('fp').onclick=()=>{fs=Math.min(26,fs+1);tx.style.fontSize=fs+'px'};document.getElementById('cpy').onclick=()=>navigator.clipboard?.writeText(location.href).then(()=>document.getElementById('cpy').textContent='Kopyalandı').catch(()=>{});}if(h==='iletisim'){let b=document.getElementById('sb');if(b){b.disabled=true;b.textContent='İletişim bağlantısı bekleniyor'}}}document.querySelectorAll('#nv a').forEach(x=>x.toggleAttribute('aria-current',x.dataset.n===a));NV.classList.remove('o');bg.setAttribute('aria-expanded','false');document.getElementById('prg').hidden=!x;}
bg.onclick=()=>{let o=NV.classList.toggle('o');bg.setAttribute('aria-expanded',String(o))};addEventListener('hashchange',()=>{route();scrollTo(0,0)});if(online)document.querySelectorAll('a[href^="#kategori-"]').forEach(a=>a.href=catlink(a.getAttribute('href').slice(10)));if(online)document.querySelectorAll('a[href="#"]').forEach(a=>a.href='/');route();
const SI=document.querySelector('.sr input'),SB=document.querySelector('.sr button');function search(){SQ=SI.value.trim();if(!SQ)return;if(location.hash==='#ara')route();else location.hash='ara'}SB.onclick=search;SI.onkeydown=ev=>{if(ev.key==='Enter')search()};const ck=document.getElementById('ck'),up=document.getElementById('up'),prg=document.getElementById('prg');try{ck.hidden=!!localStorage.getItem('ck')}catch{}document.getElementById('ckb').onclick=()=>{ck.hidden=true;try{localStorage.setItem('ck','1')}catch{}};up.onclick=()=>scrollTo({top:0,behavior:'smooth'});addEventListener('scroll',()=>{up.hidden=scrollY<700;if(!prg.hidden)prg.style.width=(scrollY/Math.max(1,document.documentElement.scrollHeight-innerHeight)*100)+'%'},{passive:true});

;(()=>{const el=document.getElementById('publication-status');if(!el)return;
const fmt=d=>new Date(d).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
function show(s){const age=Date.now()-Date.parse(s.checked),latest=Date.parse(s.latest_article);
const stale=!Number.isFinite(age)||age>90*60000||age< -300000;
el.textContent='Son yayın kontrolü: '+fmt(s.checked)+' · Son haber: '+(Number.isFinite(latest)?fmt(s.latest_article):'Henüz yok')+(stale?' · Yayın akışı gecikmiş olabilir':'');
el.style.borderLeftColor=stale?'#b45309':'#1b2548';}
fetch('/publication-status.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('status');return r.json()}).then(show).catch(()=>{el.textContent+=' · Güncel durum doğrulanamadı';});
})();
