let selected="", tickets=[], current=null, dirty=false, pending=false, revision=0, toastTimer;
function toast(message){const t=$("#toast");t.textContent=message;t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,3800);}
const endpoint=id=>"/api/admin/tickets/"+encodeURIComponent(id);
const filters = {
  "全部工单": () => true,
  "待处理": ticket => ticket.state === "待处理",
  "处理中": ticket => ticket.state === "处理中",
  "高优先级": ticket => ticket.priority === "高",
};
let activeFilter = "全部工单", searchText = "";
const metrics = $("#metrics");
for (const name of Object.keys(filters)) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "metric";
  button.dataset.filter = name;
  button.setAttribute("aria-controls", "list");
  button.append(name, document.createElement("b"));
  metrics.append(button);
}
function matchingRows(name = activeFilter, text = searchText) {
  const query = text.trim().toLowerCase();
  return tickets.filter(ticket => filters[name](ticket) &&
    [ticket.problem, ticket.name, ticket.id].join(" ").toLowerCase().includes(query));
}
function drawList(rows = matchingRows()){
  for (const button of metrics.children) {
    const name = button.dataset.filter;
    button.setAttribute("aria-pressed", String(name === activeFilter));
    button.querySelector("b").textContent = tickets.filter(filters[name]).length;
  }
  $("#list").innerHTML=rows.map(x=>'<button class="entry '+(x.id===selected?'selected':'')+'" data-id="'+esc(x.id)+'"><strong>'+esc(x.problem)+'</strong><div class="row"><span>'+esc(x.name)+' · '+esc(x.state)+'</span>'+chip(x.priority||x.analysis_status)+'</div></button>').join("")||'<p class="muted mini">暂无匹配工单</p>';
}
function selectTicket(id) {
  selected = id;
  current = null;
  $("#detail").innerHTML = id ? '<p class="muted">正在读取所选工单…</p>' :
    '<p class="muted">当前没有匹配的工单。</p>';
}
function applyFilter(name, text) {
  const rows = matchingRows(name, text);
  const next = rows.some(ticket => ticket.id === selected) ? selected : (rows[0]?.id || "");
  if (next !== selected && dirty && !confirm("切换会放弃尚未保存的修改，继续吗？")) {
    $("#search").value = searchText;
    return;
  }
  activeFilter = name;
  searchText = text;
  if (next !== selected) {
    dirty = false;
    selectTicket(next);
    refresh(true).catch(err => toast(err.message));
  }
  drawList(rows);
}
function history(a){
  const calls=a.calls.map(c=>'<div class="log"><b>'+esc(c.name)+'</b><code>参数 '+esc(JSON.stringify(c.args))+'</code><code>结果 '+esc(JSON.stringify(c.result))+'</code></div>').join("");
  return '<details><summary>'+esc(date(a.started))+' · '+esc(a.status)+' · '+a.calls.length+' 次工具调用</summary>'+calls+
    (a.error?'<p class="err">'+esc(a.error)+'</p>':'')+(a.result?'<p class="mini">'+esc(a.result.summary)+' · '+esc(a.result.priority)+'优先级</p>':'')+'</details>';
}
function render(t){
  const latest=t.analyses[0],busy=latest.status==="分析中"||t.notice==="发送中";
  const calls=latest.calls.map(c=>'<div class="log"><b>'+esc(c.name)+'</b><code>参数 '+esc(JSON.stringify(c.args))+'</code><code>结果 '+esc(JSON.stringify(c.result))+'</code></div>').join("");
  const retry=t.priority==="高"&&["结果未知","失败"].includes(t.notice);
  $("#detail").innerHTML='<div class="row"><div><div class="mono">'+esc(t.id)+'</div><h2>工单详情</h2></div>'+chip(t.state)+'</div>'+
    '<p class="problem">'+esc(t.problem)+'</p><p class="muted mini">'+esc(t.name)+' · '+esc(t.email)+(t.order_id?' · 订单 '+esc(t.order_id):'')+' · '+esc(date(t.created))+'</p>'+
    '<section class="section"><div class="row"><h3>AI 分析</h3><button id="again" '+(busy?'disabled':'')+'>重新分析</button></div>'+
    '<div class="analysis"><div class="line">'+chip(latest.status)+(t.priority?chip(t.priority+'')+'<b>'+esc(t.category)+'</b>':'')+'</div>'+
    (latest.error?'<p class="err">'+esc(latest.error)+'</p>':'')+
    (t.summary?'<p><b>'+(latest.status==='分析完成'?'摘要':'上次成功分析')+'</b>　'+esc(t.summary)+'</p><p><b>建议</b>　'+esc(t.suggestion)+'</p><p><b>分配</b>　'+esc(t.department)+' · '+esc(t.owner)+'</p>':'<p>等待可用的分析结果。</p>')+'</div></section>'+
    '<section class="section"><h3>工具调用</h3>'+(calls||'<p class="muted mini">本次分析尚无工具调用。</p>')+
    '<details><summary>分析历史（'+t.analyses.length+'）</summary>'+t.analyses.map(history).join("")+'</details></section>'+
    '<section class="section"><div class="row"><h3>飞书通知　'+chip(t.notice)+'</h3>'+(retry?'<button id="retry" '+(busy?'disabled':'')+'>重试通知</button>':'')+'</div>'+
    t.notices.map(n=>'<div class="log">'+esc(date(n.created))+'　'+chip(n.status)+'　'+esc(n.detail)+'<details><summary>消息内容</summary><p>'+esc(JSON.parse(n.body).content.text)+'</p></details></div>').join("")+'</section>'+
    '<section class="section"><h3>处理与回复</h3><form id="edit"><div class="pair"><label>负责人<input name="owner" maxlength="80" value="'+esc(t.owner)+'"></label><label>处理状态<select name="state">'+["待处理","处理中","已解决"].map(s=>'<option '+(s===t.state?'selected':'')+'>'+s+'</option>').join("")+'</select></label></div>'+
    '<label>公开回复<textarea name="reply" maxlength="4000" rows="3" placeholder="客户可在查询页面看到这条回复">'+esc(t.reply)+'</textarea></label><button class="primary">保存处理结果</button></form></section>';
  $("#again").onclick=()=>action("analyze",{});
  if($("#retry"))$("#retry").onclick=()=>{
    const unknown=t.notice==="结果未知";
    if(unknown&&!confirm("这条消息可能已送达。请先核对接收记录；确认仍要再次发送吗？"))return;
    action("notify",{confirmed:unknown});
  };
  $("#edit").oninput=()=>dirty=true;
  $("#edit").onsubmit=async e=>{
    e.preventDefault();const btn=$("button",e.currentTarget);btn.disabled=true;
    try{await api(endpoint(t.id),"PATCH",values(e.currentTarget));dirty=false;toast("处理结果已保存");await refresh(true);}
    catch(err){toast(err.message);}finally{btn.disabled=false;}
  };
}
async function action(path,data){
  if(pending)return;
  if(dirty){toast("请先保存正在编辑的处理结果");return;}
  pending=true;
  try{await api(endpoint(selected)+"/"+path,"POST",data);toast(path==="analyze"?"已开始重新分析":"已提交重试");await refresh(true);}
  catch(err){toast(err.message);}finally{pending=false;}
}
async function refresh(force=false){
  const seq=++revision;
  const rows=await api("/api/admin/tickets");if(seq!==revision)return;
  tickets=rows;
  const matches=matchingRows();
  if(!dirty && !matches.some(ticket=>ticket.id===selected))selectTicket(matches[0]?.id || "");
  drawList(matches);
  if(!selected)return;
  const t=await api(endpoint(selected));if(seq!==revision)return;
  if(!dirty&&(force||JSON.stringify(current)!==JSON.stringify(t))){current=t;render(t);}
}
$("#list").onclick=e=>{const b=e.target.closest("[data-id]");if(!b)return;
  if(dirty&&!confirm("离开会放弃尚未保存的修改，继续吗？"))return;
  dirty=false;selectTicket(b.dataset.id);
  drawList();refresh(true).catch(e=>toast(e.message));};
metrics.onclick=e=>{const b=e.target.closest("[data-filter]");if(b)applyFilter(b.dataset.filter,searchText);};
$("#search").oninput=e=>applyFilter(activeFilter,e.target.value);
$("#refresh").onclick=()=>refresh().catch(e=>toast(e.message));
refresh(true).catch(e=>toast(e.message));setInterval(()=>{if(!document.hidden)refresh().catch(()=>{});},2500);

