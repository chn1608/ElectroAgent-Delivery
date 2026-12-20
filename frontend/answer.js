const INLINE = /\[([^\]\n]+)\]\((https:\/\/[^\s()]+)\)|`([^`\n]+)`|\*\*([^*\n]+)\*\*|(https:\/\/[^\s<>()，。；]+)/g;

function inline(target,text){
  let index=0;
  for(const m of text.matchAll(INLINE)){
    target.append(document.createTextNode(text.slice(index,m.index)));
    const tag=document.createElement(m[2]||m[5]?"a":m[3]?"code":"strong");
    if(tag.tagName==="A"){
      const href=m[2]||m[5];
      try{
        const url=new URL(href);
        if(url.protocol!=="https:"||url.username||url.password) throw new Error();
        tag.href=url.href; tag.target="_blank"; tag.rel="noopener noreferrer";
      }catch{
        target.append(document.createTextNode(m[0]));
        index=m.index+m[0].length;
        continue;
      }
    }
    tag.textContent=m[1]||m[3]||m[4]||m[5];
    target.append(tag);
    index=m.index+m[0].length;
  }
  target.append(document.createTextNode(text.slice(index)));
}

function appendText(parent,tag,text){
  const el=document.createElement(tag);
  inline(el,text);
  parent.append(el);
  return el;
}

function table(parent,first,rows){
  const wrap=document.createElement("div");
  wrap.className="answer-table";
  const table=document.createElement("table");
  const split=line=>line.replace(/^\||\|$/g,"").split("|").map(v=>v.trim());
  const head=table.createTHead().insertRow();
  for(const field of split(first)){
    const th=appendText(head,"th",field);
    th.scope="col";
  }
  const body=table.createTBody();
  for(const row of rows){
    const tr=body.insertRow();
    for(const field of split(row)) appendText(tr,"td",field);
  }
  wrap.append(table);
  parent.append(wrap);
}

export function renderAnswer(answer){
  const body=document.createElement("div");
  body.className="answer";
  const lines=String(answer).replace(/\r/g,"").slice(0,18000).split("\n");
  for(let i=0;i<lines.length;){
    const line=lines[i].trim();
    if(!line){ i++; continue; }
    if(line.startsWith("```")){
      const code=[];
      while(++i<lines.length&&!lines[i].trim().startsWith("```")) code.push(lines[i]);
      const pre=document.createElement("pre");
      pre.textContent=code.join("\n");
      body.append(pre); i++; continue;
    }
    if(line.includes("|")&&/^\s*\|?[\s:|-]+\|[\s:|-]+$/.test(lines[i+1]||"")){
      const rows=[];
      let j=i+2;
      while(j<lines.length&&lines[j].includes("|")) rows.push(lines[j++].trim());
      table(body,line,rows); i=j; continue;
    }
    const title=line.match(/^#{1,6}\s+(.+)/);
    if(title){appendText(body,"h3",title[1]);i++;continue;}
    const bullet=/^([-*+]\s+|\d+\.\s+)/;
    if(bullet.test(line)){
      const list=document.createElement(/^\d/.test(line)?"ol":"ul");
      while(i<lines.length&&bullet.test(lines[i].trim())){
        appendText(list,"li",lines[i++].trim().replace(bullet,""));
      }
      body.append(list);continue;
    }
    appendText(body,"p",line);
    i++;
  }
  return body;
}
