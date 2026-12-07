const $ = (s, root=document) => root.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const date = v => new Date(v).toLocaleString("zh-CN",{hour12:false});
const chip = v => '<span class="chip '+({"高":"red","失败":"red","分析失败":"red","结果未知":"amber","中":"amber","已解决":"green","成功":"green","低":"green","分析完成":"green"}[v] || "")+'">'+esc(v)+'</span>';
async function api(path, method="GET", data) {
  const options = {method,cache:"no-store"};
  if(data !== undefined) { options.headers={"Content-Type":"application/json"};options.body=JSON.stringify(data); }
  const res=await fetch(path,options);
  const body=await res.json();
  if(!res.ok) throw new Error(typeof body.detail==="string"?body.detail:"输入有误，请检查必填项和格式。");
  return body;
}
const values = form => Object.fromEntries(new FormData(form));

