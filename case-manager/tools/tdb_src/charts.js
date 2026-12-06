/* ===== 그림 — 흑백, 막대 끝 둥글게, 마우스 올리면 숫자 ===== */
const TIP=(()=>{const e=document.createElement('div');e.className='tip';document.body.appendChild(e);return e})();
function tipShow(ev,html){TIP.innerHTML=html;TIP.style.display='block';const x=Math.min(ev.clientX+14,innerWidth-300);TIP.style.left=x+'px';TIP.style.top=(ev.clientY+14)+'px'}
function tipHide(){TIP.style.display='none'}
/* 쌓은 막대: rows=[{label, a, b, tip}] a=진한 것, b=회색 */
function stackBars(id,rows,names){
  const W=860,H=230,L=58,B=26,T=10,mx=Math.max(1,...rows.map(r=>r.a+r.b));
  const step=(W-L-6)/rows.length,bw=Math.max(6,step-6);
  const nice=v=>{const p=Math.pow(10,Math.floor(Math.log10(v)));return Math.ceil(v/p)*p};const top=nice(mx);
  let s=`<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block">`;
  for(let i=0;i<=4;i++){const y=T+(H-T-B)*(1-i/4);s+=`<line x1="${L}" x2="${W}" y1="${y}" y2="${y}" stroke="var(--line)"/><text x="${L-8}" y="${y+4}" text-anchor="end" font-size="11" fill="var(--faint)">${man(top*i/4)}</text>`}
  rows.forEach((r,i)=>{const x=L+i*step+3,h1=(H-T-B)*r.a/top,h2=(H-T-B)*r.b/top,y0=H-B;
    if(r.a>0)s+=`<path d="${rpath(x,y0-h1,bw,h1,h2>0?0:3)}" fill="var(--ink)"/>`;
    if(r.b>0)s+=`<path d="${rpath(x,y0-h1-h2-(r.a>0?2:0),bw,h2,3)}" fill="var(--mid)"/>`;
    if(i%Math.ceil(rows.length/12)===0||i===rows.length-1)s+=`<text x="${x+bw/2}" y="${H-8}" text-anchor="middle" font-size="11" fill="var(--faint)">${r.label}</text>`;
    s+=`<rect x="${L+i*step}" y="${T}" width="${step}" height="${H-T-B}" fill="transparent" data-i="${i}"/>`});
  s+='</svg>';
  const el=document.getElementById(id);el.innerHTML=`<div class="row" style="gap:14px;font-size:12.5px;color:var(--sub);margin-bottom:6px"><span><i style="display:inline-block;width:10px;height:10px;border-radius:3px;background:var(--ink);margin-right:5px"></i>${names[0]}</span><span><i style="display:inline-block;width:10px;height:10px;border-radius:3px;background:var(--mid);margin-right:5px"></i>${names[1]}</span></div>`+s;
  el.querySelectorAll('rect[data-i]').forEach(rc=>{rc.addEventListener('mousemove',e=>tipShow(e,rows[+rc.dataset.i].tip));rc.addEventListener('mouseleave',tipHide)});
}
/* 위쪽만 둥근 막대 */
function rpath(x,y,w,h,r){r=Math.min(r,h,w/2);if(h<=0)return'';return`M${x},${y+h}V${y+r}Q${x},${y} ${x+r},${y}H${x+w-r}Q${x+w},${y} ${x+w},${y+r}V${y+h}Z`}
function hbar(v,max){const w=max?Math.min(100,Math.abs(v)/max*100):0;return `<div class="bar"><i class="${v<0?'neg':''}" style="width:${w}%"></i></div>`}
