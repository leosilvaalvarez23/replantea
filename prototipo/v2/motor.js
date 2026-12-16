/* motor.js — lógica compartida del simulador (extraída de comprador.html). Sin DOM propio salvo toast/$. */
/* ═══════════ MOTOR (igual al del prototipo y a engine/engine.py) ═══════════ */
const Engine=(()=>{
  const parse=s=>{const [y,m,d]=s.split('-').map(Number);return{y,m,d}};
  const isLastFeb=({y,m,d})=>m===2&&d===new Date(Date.UTC(y,2,0)).getUTCDate();
  function days360(a,b){const A=parse(a),B=parse(b);let d1=A.d,d2=B.d;
    if(isLastFeb(A)&&isLastFeb(B))d2=30;if(isLastFeb(A))d1=30;
    if(d2===31&&d1>=30)d2=30;if(d1===31)d1=30;
    return(B.y-A.y)*360+(B.m-A.m)*30+(d2-d1)}
  function timeline(pactado,pagos){const map=new Map();
    for(const p of pactado){const r=map.get(p.fecha)||{fecha:p.fecha,D:0,F:0};r.D+=p.valor;map.set(p.fecha,r)}
    for(const p of pagos){const r=map.get(p.fecha)||{fecha:p.fecha,D:0,F:0};r.F+=p.valor;map.set(p.fecha,r)}
    return[...map.values()].sort((a,b)=>a.fecha.localeCompare(b.fecha))}
  const masDias=(f,n)=>{const d=new Date(f+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)};
  // Igual que engine.py: diasGracia = gap de IngeMAX, en los dos sentidos (atraso y adelanto)
  function liquidacion(pactado,pagos,tasaCia,tasaCliente,diasGracia=0){
    const rows=timeline(pactado,pagos);let I=0,J=0,totalH=0,ultV=null,ultD=0;
    const prox=new Array(rows.length);for(let k=rows.length-1,sig=null;k>=0;k--){if(rows[k].D>0)sig=[rows[k].fecha,rows[k].D];prox[k]=sig}
    rows.forEach((r,k)=>{let H=0;
      if(k===0){I=(0<r.F)?0:-r.F;if(I<0)I=0;J=r.D-r.F}
      else{const prev=rows[k-1],rate=J>=0?tasaCliente:tasaCia;
        H=rate*(12*days360(prev.fecha,r.fecha)/360)*J;
        if(diasGracia>0&&J>0&&ultV){const fin=masDias(ultV,diasGracia);
          if(prev.fecha<fin){const nueva=Math.min(J,ultD);H-=rate*(12*days360(prev.fecha,fin<r.fecha?fin:r.fecha)/360)*nueva}}
        else if(diasGracia>0&&J<0&&prox[k]){const ini=masDias(prox[k][0],-diasGracia);
          if(r.fecha>ini){const nueva=Math.min(-J,prox[k][1]);H+=rate*(12*days360(prev.fecha>ini?prev.fecha:ini,r.fecha)/360)*nueva}}
        const IH=I+H;let nI,nJ;
        if(IH<0){nI=(IH+r.D)>=0?0:IH+r.D;nJ=(IH+r.D)>=0?J+(IH+r.D)-r.F:J-r.F}
        else{nI=IH<r.F?0:IH-r.F;nJ=J+r.D-(IH<r.F?r.F-IH:0)}
        I=nI;J=nJ}
      if(r.D>0){ultV=r.fecha;ultD=r.D}
      totalH+=H});
    return{ajuste:totalH}}
  function evaluar({pactado,recaudo,propuesta,cfg,valorVenta}){
    const pagos=[...recaudo,...propuesta];
    const ajusteRaw=liquidacion(pactado,pagos,cfg.tasaCia,cfg.tasaCliente,cfg.diasGracia||0).ajuste;
    let ajuste=Math.round(ajusteRaw);
    const tope=Math.round(valorVenta*cfg.topePct);
    const topado=ajuste<0&&-ajuste>tope;
    const aplicado=topado?-tope:ajuste;
    return{ajuste:aplicado,topado,tope,requiereAprobacion:aplicado<0&&-aplicado>valorVenta*cfg.umbralPct}}
  return{days360,evaluar}
})();
/* ═══════════ UTILIDADES ═══════════ */
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const num=v=>Math.round(Math.abs(v)).toLocaleString('es-CO');
const fmt=v=>(v<0?'−$ ':'$ ')+num(v);
const fmtM=v=>'$ '+(v/1e6).toLocaleString('es-CO',{maximumFractionDigits:1})+' M';
const iso=d=>d.toISOString().slice(0,10);
const dmy=s=>s.split('-').reverse().join('/');
const fLarga=s=>new Date(s+'T12:00:00').toLocaleDateString('es-CO',{day:'numeric',month:'long',year:'numeric'});
const MESES=['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'];
const mesCorto=s=>{const [y,m]=s.split('-');return`${MESES[Number(m)-1]} ${y}`};
const parseNum=s=>{const n=Number(String(s).replace(/\./g,'').replace(/[^\d,-]/g,'').replace(',','.'));return isFinite(n)?n:0};
const now=new Date();
const CORTE=iso(new Date(Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())));
function addM(k,day){const d=new Date(CORTE+'T00:00:00Z');const t=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+k,1));const last=new Date(Date.UTC(t.getUTCFullYear(),t.getUTCMonth()+1,0)).getUTCDate();t.setUTCDate(Math.min(day,last));return iso(t)}
const fechaValida=f=>f&&f>'1900-01-01'?f:null;
let uid=1;const nid=()=>'r'+(uid++);
function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('on');clearTimeout(toast.h);toast.h=setTimeout(()=>t.classList.remove('on'),2600)}

/* ═══════════ ANÁLISIS (misma lógica del prototipo) ═══════════ */
function analizar(n){
  const pactado=n.plan_pagos.map(p=>({fecha:p.fecha_pp,valor:p.valor,concepto:p.concepto}));
  const recaudo=n.recaudo.map(r=>({fecha:r.fecha,valor:r.valor,concepto:r.concepto}));
  let disp=recaudo.reduce((s,r)=>s+r.valor,0);const pend=[];
  for(const p of[...pactado].sort((a,b)=>a.fecha.localeCompare(b.fecha))){
    const usado=Math.min(disp,p.valor);disp-=usado;const resto=p.valor-usado;
    if(resto>0.5)pend.push({...p,valor:resto,vencida:p.fecha<CORTE})}
  const totPact=pactado.reduce((s,p)=>s+p.valor,0),totRec=recaudo.reduce((s,r)=>s+r.valor,0);
  const vencido=pend.filter(p=>p.vencida).reduce((s,p)=>s+p.valor,0);
  const fechaLimite=fechaValida(n.fecha_escrituracion_programada)||pactado.map(p=>p.fecha).sort().pop();
  const credito=n.valor_credito||0,fechaCredito=fechaValida(n.fecha_credito)||fechaLimite;
  const base=[...pend.map(p=>({fecha:p.vencida?CORTE:p.fecha,valor:p.valor})),...(credito>0?[{fecha:fechaCredito,valor:credito}]:[])];
  const mora=n.plan_pagos.reduce((s,p)=>{const m=p.int_mora||0,a=p.int_aplicado||0;if(a===1)return s;return s+Math.max(0,m-a)},0);
  return{pend,base,credito,fechaCredito,totRec,saldo:totPact-totRec,vencido,mora:Math.round(mora),fechaLimite,recaudo}
}
function initPropuesta(a){
  const vencidas=a.pend.filter(p=>p.vencida),futuras=a.pend.filter(p=>!p.vencida);
  const totalVencido=vencidas.reduce((s,p)=>s+p.valor,0);
  if(totalVencido===0)return futuras.map(p=>({id:nid(),fecha:p.fecha,concepto:p.concepto,valor:p.valor,orig:p.valor,origFecha:p.fecha,fijo:false}));
  if(futuras.length===0)return[{id:nid(),fecha:CORTE,concepto:vencidas[0].concepto,valor:totalVencido,orig:totalVencido,origFecha:CORTE,fijo:true}];
  return futuras.map((p,i)=>({id:nid(),fecha:p.fecha,concepto:p.concepto,valor:i===0?p.valor+totalVencido:p.valor,orig:p.valor,origFecha:p.fecha,fijo:i===0}));
}
function rebalancear(s,a){
  const libres=s.propuesta.filter(p=>!p.fijo).sort((x,y)=>x.fecha.localeCompare(y.fecha));
  if(!libres.length)return;
  const totFijos=s.propuesta.filter(p=>p.fijo).reduce((t,p)=>t+p.valor,0);
  const saldo=Math.max(0,a.saldo-totFijos),base=Math.floor(saldo/libres.length);
  for(let i=0;i<libres.length-1;i++)libres[i].valor=base;
  libres[libres.length-1].valor=Math.round(saldo-base*(libres.length-1));
}
function calc(s,a,N,CFG){
  const propuesta=s.propuesta.map(p=>({fecha:p.fecha,valor:p.valor}));
  const totProp=propuesta.reduce((t,p)=>t+p.valor,0);
  const dif=Math.round(a.saldo-totProp),excedente=Math.max(0,-dif);
  const nuevoCred=Math.max(0,N.valor_credito-excedente);
  const propMotor=[...propuesta,...(a.credito>0?[{fecha:a.fechaCredito,valor:nuevoCred}]:[])];
  const pactadoMotor=[...N.plan_pagos.map(p=>({fecha:p.fecha_pp,valor:p.valor})),...(a.credito>0?[{fecha:a.fechaCredito,valor:a.credito}]:[])];
  const recaudoMotor=N.recaudo.map(r=>({fecha:r.fecha,valor:r.valor}));
  const ev=Engine.evaluar({pactado:pactadoMotor,recaudo:recaudoMotor,propuesta:propMotor,cfg:CFG,valorVenta:N.valor_venta});
  const nuevoCred2=a.credito>0?Math.max(0,N.valor_credito-excedente+ev.ajuste):nuevoCred;
  const errores=[];
  if(dif>1)errores.push(`Faltan ${fmt(dif)} por asignar a las cuotas.`);
  if(s.propuesta.some(p=>p.fecha<CORTE))errores.push('Hay cuotas con fecha anterior a hoy.');
  if(s.propuesta.some(p=>p.fecha>a.fechaLimite))errores.push(`Todas las cuotas deben quedar antes del ${fLarga(a.fechaLimite)}.`);
  if(s.propuesta.some(p=>!p.abono&&p.valor>0&&p.valor<CFG.cuotaMin))errores.push(`Cada cuota debe ser de al menos ${fmt(CFG.cuotaMin)}, salvo los abonos.`);
  if(s.propuesta.some(p=>!(p.valor>0)))errores.push('Hay cuotas en cero. Elimínalas o asígnales un valor.');
  return{totProp,dif,excedente,nuevoCred:nuevoCred2,ev,errores}
}

/* ═══════════ LÍNEA DE PAGOS ═══════════ */
function lineaSVG(a,s){
  const W=360,H=160,padX=6,base=120,top=14,alto=base-top;
  const pags=new Map(),vencs=new Map(),origs=new Map(),pros=new Map();
  (a.recaudo||[]).forEach(r=>{const k=r.fecha.slice(0,7);pags.set(k,(pags.get(k)||0)+r.valor)});
  (a.pend||[]).forEach(p=>{const k=p.fecha.slice(0,7);
    if(p.vencida)vencs.set(k,(vencs.get(k)||0)+p.valor);
    else origs.set(k,(origs.get(k)||0)+p.valor)});
  (s.propuesta||[]).forEach(p=>{const k=p.fecha.slice(0,7);pros.set(k,(pros.get(k)||0)+p.valor)});
  const allKeys=[...new Set([...pags.keys(),...vencs.keys(),...pros.keys(),...origs.keys(),CORTE.slice(0,7)])].sort();
  if(!allKeys.length)return'';
  const full=[];let[y,m]=allKeys[0].split('-').map(Number);const[yE,mE]=allKeys[allKeys.length-1].split('-').map(Number);
  while(y<yE||(y===yE&&m<=mE)){full.push(`${y}-${String(m).padStart(2,'0')}`);m++;if(m>12){m=1;y++}}
  const slots=full.length,step=(W-2*padX)/slots;
  const cx=i=>padX+step*i+step/2;
  const allVals=[...pags.values(),...vencs.values(),...origs.values(),...pros.values()];
  const maxV=Math.max(...allVals,1);
  const stemH=v=>Math.max(6,v/maxV*alto);
  const R=5;
  let g='';
  full.forEach((k,i)=>{
    const x=cx(i);
    if(origs.has(k)&&!pros.has(k)){
      const h=stemH(origs.get(k)),y0=base-h;
      g+=`<line x1="${x}" y1="${base}" x2="${x}" y2="${y0}" stroke="#C9D1D5" stroke-width="1.5" stroke-dasharray="3 2"/>
          <circle cx="${x}" cy="${y0}" r="${R}" fill="none" stroke="#C9D1D5" stroke-width="1.5"/>`}
    if(vencs.has(k)){
      const h=stemH(vencs.get(k)),y0=base-h;
      g+=`<line x1="${x}" y1="${base}" x2="${x}" y2="${y0}" stroke="#C4697C" stroke-width="2"/>
          <circle cx="${x}" cy="${y0}" r="${R}" fill="#FAD6DF"/>
          <circle cx="${x}" cy="${y0}" r="${R}" fill="none" stroke="var(--sobre)" stroke-width="1.5"/>`}
    if(pags.has(k)){
      const h=stemH(pags.get(k)),y0=base-h;
      g+=`<line x1="${x}" y1="${base}" x2="${x}" y2="${y0}" stroke="var(--pagado)" stroke-width="2"/>
          <circle cx="${x}" cy="${y0}" r="${R}" fill="var(--pagado)"/>`}
    if(pros.has(k)){
      const h=stemH(pros.get(k)),y0=base-h;
      g+=`<line x1="${x}" y1="${base}" x2="${x}" y2="${y0}" stroke="var(--propuesta)" stroke-width="2"/>
          <circle cx="${x}" cy="${y0}" r="${R}" fill="var(--propuesta)"/>`}
  });
  const iHoy=full.indexOf(CORTE.slice(0,7)),dia=Number(CORTE.slice(8,10));
  const xHoy=padX+step*(iHoy+Math.min(dia,30)/30);
  const anclaHoy=xHoy>W-34?'end':xHoy<34?'start':'middle';
  const eje=`<text x="${padX}" y="${base+20}" font-size="12" fill="#52646C">${mesCorto(full[0])}</text>
    <text x="${W-padX}" y="${base+20}" font-size="12" fill="#52646C" text-anchor="end">${mesCorto(full[full.length-1])}</text>`;
  return`<svg viewBox="0 0 ${W} ${H}" role="img">
    <line x1="${padX}" x2="${W-padX}" y1="${base}" y2="${base}" stroke="var(--linea)" stroke-width="1.5"/>
    ${g}
    <line x1="${xHoy}" x2="${xHoy}" y1="${top-4}" y2="${base+4}" stroke="var(--tinta)" stroke-width="1.5"/>
    <text x="${xHoy}" y="${top-6}" font-size="12" font-weight="600" fill="var(--tinta)" text-anchor="${anclaHoy}">Hoy</text>
    ${eje}</svg>`
}

