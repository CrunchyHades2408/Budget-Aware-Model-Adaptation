// Phase 0 feasibility probe (D-01 / D-03) — Yahoo Finance chart endpoint.
// HOW THIS WAS RUN: the five snippets below were executed, in order, in the page
// context of the Claude desktop app's built-in browser (user's laptop network), on a
// tab opened at
//   https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?period1=0&period2=9999999999&interval=1d&events=div%2Csplit
// Retrieval timestamp (from Step 1): 2026-12-18T09:35:14.906Z (= 15:05 IST, BEFORE the
// NSE close at 15:30 IST; the 2026-12-18 row was therefore an incomplete session).
// Reason for the browser: the cloud workspace and the laptop Linux VM both block
// finance hosts (see NETWORK_LOG.md).
// Feasibility probe only — NOT the Phase 1 ingestion pipeline. Raw data were held in
// browser memory only; no raw price data were saved or redistributed.
// Outputs were transcribed into probe_results.json.

// ===== Step 1: retrieve full daily history + corporate events =====
const syms=["^NSEI","ICICIBANK.NS","HDFCBANK.NS","SBIN.NS","INFY.NS","TCS.NS","RELIANCE.NS","ONGC.NS","NTPC.NS","MARUTI.NS","M&M.NS","SUNPHARMA.NS","DRREDDY.NS","HINDUNILVR.NS","ITC.NS","BHARTIARTL.NS","TATASTEEL.NS","HINDALCO.NS","LT.NS","TITAN.NS","ASIANPAINT.NS"];
const iso=s=>new Date((s+19800)*1000).toISOString().slice(0,10);   // epoch -> IST calendar date
window.__p0={retrieved_utc:new Date().toISOString(),res:{}};
for(const s of syms){
 const url=`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(s)}?period1=0&period2=9999999999&interval=1d&events=div%2Csplit`;
 try{
  const j=await (await fetch(url)).json(); const r=j.chart.result[0];
  const ts=r.timestamp, q=r.indicators.quote[0], ac=(r.indicators.adjclose||[{}])[0].adjclose;
  const d=ts.map(iso);
  window.__p0.res[s]={d,o:q.open,h:q.high,l:q.low,c:q.close,v:q.volume,ac,ev:r.events||{},meta:{first:r.meta.firstTradeDate,tz:r.meta.exchangeTimezoneName,cur:r.meta.currency,type:r.meta.instrumentType,dataGranularity:r.meta.dataGranularity}};
 }catch(e){window.__p0.res[s]={err:String(e)}}
 await new Promise(r=>setTimeout(r,400));
}
Object.fromEntries(Object.entries(window.__p0.res).map(([k,v])=>[k,v.err?v.err:[v.d.length,v.d[0],v.d[v.d.length-1],!!v.ac]]))

// ===== Step 2: quality statistics on window 2007-09-17 .. 2026-12-17 =====
{
const R=window.__p0.res, START="2007-09-17", END="2026-12-17";
const nifty=new Set(R["^NSEI"].d.filter(x=>x>=START&&x<=END));
const out={};
for(const [s,v] of Object.entries(R)){
 const idx=v.d.map((x,i)=>i).filter(i=>v.d[i]>=START&&v.d[i]<=END);
 const pre=v.d.map((x,i)=>i).filter(i=>v.d[i]<START);
 const nn=a=>a==null||Number.isNaN(a);
 let nullC=0,nullAC=0,nullV=0,zeroV=0,flat=0,flatZeroV=0; const seen=new Set(); let dup=0;
 for(const i of idx){ if(nn(v.c[i]))nullC++; if(nn(v.ac[i]))nullAC++; if(nn(v.v[i]))nullV++; else if(v.v[i]===0)zeroV++;
   if(!nn(v.c[i])&&v.o[i]===v.h[i]&&v.h[i]===v.l[i]&&v.l[i]===v.c[i]){flat++; if(v.v[i]===0)flatZeroV++;}
   if(seen.has(v.d[i]))dup++; seen.add(v.d[i]);}
 const notInN=[...seen].filter(x=>!nifty.has(x)), notInS=[...nifty].filter(x=>!seen.has(x));
 const rets=[]; let prev=null;
 for(const i of idx){ if(!nn(v.ac[i])&&v.ac[i]>0){ if(prev!=null) rets.push([v.d[i],Math.log(v.ac[i]/prev)]); prev=v.ac[i]; } }
 rets.sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
 const big=rets.filter(r=>Math.abs(r[1])>0.15).length;
 function iso2(t){return new Date((t+19800)*1000).toISOString().slice(0,10)}
 const splits=Object.values(v.ev.splits||{}).map(e=>iso2(e.date)+" "+e.splitRatio);
 const divs=Object.values(v.ev.dividends||{}).filter(e=>iso2(e.date)>=START).length;
 let preNull=0; for(const i of pre){ if(nn(v.c[i]))preNull++; }
 const firstValid=v.d[v.c.findIndex(x=>!nn(x))];
 out[s]={n:idx.length,nullC,nullAC,nullV,zeroV,flat,flatZeroV,dup,extraDates:notInN.length,missingVsNifty:notInS.length,top3:rets.slice(0,3).map(r=>r[0]+":"+r[1].toFixed(3)),gt15:big,splits,divs,firstValid,preRows:pre.length,preNull};
}
window.__p0.q=out; out
}

// ===== Step 3: inspect null rows, flat zero-volume rows and corporate-action dates =====
{
const R=window.__p0.res, START="2007-09-17", END="2026-12-17";
const nn=a=>a==null||Number.isNaN(a);
const nullD=s=>R[s].d.filter((d,i)=>d>=START&&d<=END&&nn(R[s].c[i]));
const flatD=s=>R[s].d.filter((d,i)=>d>=START&&d<=END&&!nn(R[s].c[i])&&R[s].v[i]===0);
function around(s,date,k=2){const v=R[s];const i=v.d.indexOf(date);if(i<0)return "nodate";const o=[];for(let j=i-k;j<=i+k;j++)o.push([v.d[j],v.c[j]&&+v.c[j].toFixed(2),v.ac[j]&&+v.ac[j].toFixed(2),v.v[j]]);return o;}
({niftyNull:nullD("^NSEI"), relNull:nullD("RELIANCE.NS"), relFlat:flatD("RELIANCE.NS"), marFlat:flatD("MARUTI.NS"),
 rel_JFS:around("RELIANCE.NS","2023-07-20"), hdfc_merger:around("HDFCBANK.NS","2023-07-13"), itc_hotels:around("ITC.NS","2025-01-06"),
 tata_split:around("TATASTEEL.NS","2022-07-28",1)})
}

// ===== Step 4: union of flat zero-volume dates; NIFTY change on those dates; 2025-03-18 =====
{
const R=window.__p0.res; const nn=a=>a==null||Number.isNaN(a);
const chk=date=>Object.fromEntries(Object.entries(R).map(([s,v])=>{const i=v.d.indexOf(date);return [s,i<0?"none":[v.c[i]&&+v.c[i].toFixed(2),v.v[i], v.c[i-1]&&+v.c[i-1].toFixed(2), v.c[i+1]&&+v.c[i+1].toFixed(2)]]}));
const START="2007-09-17",END="2026-12-17"; const cnt={};
for(const [s,v] of Object.entries(R)){ if(s==="^NSEI")continue; v.d.forEach((d,i)=>{if(d>=START&&d<=END&&!nn(v.c[i])&&v.v[i]===0){cnt[d]=(cnt[d]||0)+1}})}
const nf=R["^NSEI"]; const nInfo=Object.fromEntries(Object.keys(cnt).map(d=>{const i=nf.d.indexOf(d);return [d,[cnt[d], nn(nf.c[i])?null:+(nf.c[i]-nf.c[i-1]).toFixed(2)]]}));
({flatUnion:nInfo, d20250318:chk("2025-03-18")})
}

// ===== Step 5: return moments on cleaned rows (adjclose valid; stocks: volume>0) =====
{
const R=window.__p0.res, START="2007-09-17", END="2026-12-17"; const nn=a=>a==null||Number.isNaN(a);
const out={};
for(const [s,v] of Object.entries(R)){
 const r=[]; let prev=null; let lv=[];
 v.d.forEach((d,i)=>{ if(d<START||d>END)return; if(nn(v.ac[i])||v.v[i]===0&&s!=="^NSEI")return; if(prev!=null)r.push(Math.log(v.ac[i]/prev)); prev=v.ac[i]; if(v.v[i]>0)lv.push(Math.log(v.v[i])); });
 const n=r.length, m=r.reduce((a,b)=>a+b,0)/n, sd=Math.sqrt(r.reduce((a,b)=>a+(b-m)**2,0)/(n-1));
 const ku=r.reduce((a,b)=>a+((b-m)/sd)**4,0)/n-3;
 let ac1=0; for(let i=1;i<n;i++)ac1+=(r[i]-m)*(r[i-1]-m); ac1/= (n-1)*sd*sd;
 const ab=r.map(Math.abs); const ma=ab.reduce((a,b)=>a+b,0)/n; let acA=0,sda=Math.sqrt(ab.reduce((a,b)=>a+(b-ma)**2,0)/(n-1)); for(let i=1;i<n;i++)acA+=(ab[i]-ma)*(ab[i-1]-ma); acA/=(n-1)*sda*sda;
 const mlv=lv.length?lv.reduce((a,b)=>a+b,0)/lv.length:null;
 out[s]=[n,+m.toExponential(3),+sd.toFixed(5),+ku.toFixed(2),+ac1.toFixed(3),+acA.toFixed(3),mlv&&+mlv.toFixed(2)];
}
({cols:"n_ret,mean,sd,excess_kurt,acf1_ret,acf1_absret,mean_logvol", retrieved_utc:window.__p0.retrieved_utc, out})
}
// NOTE (limitation of Step 5): rows are skipped when invalid, so a return that follows a
// skipped row spans two sessions. This is acceptable for descriptive moments only.

// ===== Step 6 (run later on 2026-12-18 during the consistency check): weekend rows and special sessions =====
{
const R=window.__p0&&window.__p0.res; if(!R){"no data in memory"} else {
const dates=["2010-02-06","2012-11-11","2019-10-27","2020-11-14","2021-11-04","2022-10-24","2023-11-12","2024-11-01","2025-10-21","2015-02-28","2026-02-01"];
const dow=d=>["Sun","Mon","Tue","Wed","Thu","Fri","Sat"][new Date(d+"T00:00:00Z").getUTCDay()];
const out={};
for(const d of dates){ const r={dow:dow(d)}; for(const s of ["^NSEI","RELIANCE.NS","INFY.NS","TITAN.NS"]){const v=R[s];const i=v.d.indexOf(d); r[s]= i<0?"absent":[v.c[i]==null?null:+v.c[i].toFixed(2), v.v[i]]} out[d]=r;}
const v=R["RELIANCE.NS"]; const wk=v.d.filter((d,i)=>d>="2007-09-17"&&d<="2026-12-17"&&["Sat","Sun"].includes(dow(d))&&v.c[i]!=null&&v.v[i]>0);
out.weekendRowsWithData_RELIANCE=wk;
out.weekendRowsAll_RELIANCE=v.d.filter(d=>d>="2007-09-17"&&d<="2026-12-17"&&["Sat","Sun"].includes(dow(d)));
out}
}
