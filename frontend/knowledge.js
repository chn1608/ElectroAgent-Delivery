export function bindKnowledge({$,api,guard,node}) {
  const knowledgeStatuses={
    curated:"已整理", bibliographic:"书目索引", indexed:"已索引",
    legacy:"旧版索引", partial:"部分索引", ocr_pending:"等待 OCR",
    failed:"处理失败", stale:"保留旧索引"
  };
  function knowledgeLink(url,label){
    if(!url || !/^(https:\/\/|\/api\/knowledge\/original\?id=DOC-)/.test(url)) return null;
    const a=node("a",label);
    a.href=url;
    a.target="_blank";
    a.rel="noopener";
    return a;
  }
  async function loadKnowledge(){
    const result=await api("/api/knowledge/catalog");
    const previous=$("kb-source").value;
    $("kb-source").replaceChildren(new Option("所有资料来源",""));
    for(const source of result.sources) $("kb-source").add(new Option(source.title,source.id));
    $("kb-source").value=result.sources.some(s=>s.id===previous)?previous:"";
    $("kb-stats").textContent=result.sources.length+" 个资料来源 · "+result.total_cards+" 个片段 · OCR "+(result.ocr_ready?"可用":"组件未齐备");
    $("kb-catalog").replaceChildren();
    for(const [key,label] of Object.entries(result.categories)){
      const sources=result.sources.filter(s=>s.category===key);
      if(!sources.length) continue;
      const group=node("details",undefined,"kb-group");
      group.open=key==="general" && sources.some(s=>s.path);
      group.append(node("summary",label+"（"+sources.length+"）"));
      for(const source of sources){
        const card=node("article",undefined,"card");
        card.append(node("h3",source.title),node("p",[
          source.kind,knowledgeStatuses[source.status],source.version,source.revised,
          source.publisher,source.series?.join(" / "),source.models?.join(" / "),
          source.chunks+" 个片段"
        ].filter(Boolean).join(" · "), "muted"));
        if(source.scope) card.append(node("p",source.scope));
        if(source.path) card.append(node("p",source.path));
        if(source.warnings?.length) card.append(node("p",source.warnings.join("。"),"kb-warning"));
        const controls=node("div",undefined,"inline");
        const target=knowledgeLink(source.url,"官方来源");
        if(target) controls.append(target);
        if(source.path){
          if(source.path.toLowerCase().endsWith(".pdf")){
            controls.append(knowledgeLink("/api/knowledge/original?id="+encodeURIComponent(source.id),"查看原 PDF"));
          }
          for(const [operation,label] of [["rebuild","重建索引"],["remove","移除索引"]]){
            const button=node("button",label);
            button.type="button";
            button.onclick=guard(async ()=>{
              button.disabled=true;
              try{
                const updated=await api("/api/knowledge/"+operation,{id:source.id});
                await loadKnowledge();
                $("kb-feedback").textContent=operation==="remove"?"索引已移除，原始资料仍在工作区。":
                  knowledgeStatuses[updated.status]+" · "+updated.chunks+" 个片段";
              } finally {button.disabled=false;}
            });
            controls.append(button);
          }
        }
        card.append(controls);
        group.append(card);
      }
      $("kb-catalog").append(group);
    }
  }
  $("kb-form").onsubmit=guard(async event=>{
    event.preventDefault();
    const values=new URLSearchParams(new FormData(event.currentTarget));
    $("kb-results").replaceChildren(node("p","正在查询…"));
    try{
      const results=await api("/api/knowledge?"+values);
      $("kb-results").replaceChildren();
      if(!results.length) $("kb-results").append(node("p","没有匹配资料。请核对完整器件型号或调整筛选条件。"));
      for(const card of results){
        const panel=node("article",undefined,"card");
        panel.append(node("h3",card.title),node("p",[card.topic,card.series?.join(" / "),(card.models||[]).join(" / ")].filter(Boolean).join(" · "),"muted"),
          node("p",card.snippet));
        if(card.formula) panel.append(node("p",card.formula,"kb-formula"));
        panel.append(node("p",[card.source_title,card.version,card.locator].filter(Boolean).join(" · "),"muted"));
        const target=knowledgeLink(card.preview||card.url,card.preview?"查看原页":"查阅原始资料");
        if(target) panel.append(target);
        $("kb-results").append(panel);
      }
    } catch(error) {
      $("kb-results").replaceChildren(node("p",error.message,"kb-warning"));
    }
  });
  $("kb-import").onsubmit=guard(async event=>{
    event.preventDefault();
    const form=event.currentTarget;
    const metadata=Object.fromEntries(new FormData(form));
    const path=metadata.path;
    delete metadata.path;
    metadata.ocr=form.elements.ocr.checked;
    const button=form.querySelector("button");
    button.disabled=true;
    $("kb-feedback").textContent="正在解析与索引资料…";
    try{
      const result=await api("/api/knowledge/import",{path,metadata});
      $("kb-feedback").textContent=knowledgeStatuses[result.status]+" · "+result.chunks+" 个片段。"+(result.warnings||[]).join("。");
      await loadKnowledge();
    } catch(error) {
      $("kb-feedback").textContent=error.message;
    } finally {
      button.disabled=false;
    }
  });
  return loadKnowledge;
}
