const submitForm=$("#submitForm"), findForm=$("#findForm"),feedback=$("#feedback"),result=$("#lookupResult");
let token=crypto.randomUUID(),lastPayload="";
function switchTab(find) {
  submitForm.hidden=find; findForm.hidden=!find;
  $("#newTab").classList.toggle("active",!find); $("#findTab").classList.toggle("active",find);
  $("#newTab").setAttribute("aria-pressed",String(!find));
  $("#findTab").setAttribute("aria-pressed",String(find));
  feedback.textContent="";result.replaceChildren();
}
$("#newTab").onclick=()=>switchTab(false);$("#findTab").onclick=()=>switchTab(true);
submitForm.onsubmit=async e=>{
  e.preventDefault();const btn=$("button",submitForm);if(btn.disabled)return;
  const data=values(submitForm), snapshot=JSON.stringify(data);
  if(snapshot!==lastPayload){token=crypto.randomUUID();lastPayload=snapshot;}
  btn.disabled=true;feedback.textContent="正在提交…";result.replaceChildren();
  try {
    const t=await api("/api/tickets","POST",{...data,token});
    token=crypto.randomUUID();lastPayload="";submitForm.reset();switchTab(true);
    findForm.elements.id.value=t.id;findForm.elements.email.value=data.email;
    feedback.innerHTML='<div class="receipt"><b>工单已提交</b><p>请保存编号 <strong class="mono">'+esc(t.id)+'</strong></p><button type="button" id="copy">复制编号</button></div>';
    $("#copy").onclick=async()=>{try{await navigator.clipboard.writeText(t.id);$("#copy").textContent="已复制";}catch{$("#copy").textContent="请选中上方编号复制";}};
  } catch(err){feedback.textContent=err.message;} finally{btn.disabled=false;}
};
findForm.onsubmit=async e=>{
  e.preventDefault();const btn=$("button",findForm);btn.disabled=true;feedback.textContent="";result.replaceChildren();
  try{
    const t=await api("/api/lookup","POST",values(findForm));
    result.innerHTML='<article class="receipt"><div class="row"><h2>处理进度</h2>'+chip(t.state)+'</div><p class="mono">'+esc(t.id)+'</p><dl><dt>提交时间</dt><dd>'+esc(date(t.created))+'</dd><dt>我的问题</dt><dd>'+esc(t.problem)+'</dd><dt>公开回复</dt><dd>'+esc(t.reply||"暂时还没有回复。")+'</dd></dl></article>';
  }catch(err){feedback.textContent=err.message;}finally{btn.disabled=false;}
};
