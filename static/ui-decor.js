/* 只计算显示范围。坐标始终是编辑缓冲中的 UTF-16 下标，不从 DOM 取回正文。 */
import { R, h } from './ui-base.js';

function localPath(url) {
  try { url = decodeURIComponent(url); } catch { return; }
  if (/^images\/[^\\?#\x00-\x1f]+$/i.test(url) && !url.split('/').includes('..')) return url;
}

function picture(img, f, path, view) {
  if (!f) {img.alt='导览中不加载文件图片';return;}
  img.onload = () => { if (img.isConnected) view.requestMeasure(); };
  img.onerror = () => { img.alt = '图片暂时无法显示，点此查看源码'; };
  img.src = '/img?f='+encodeURIComponent(f)+'&p='+encodeURIComponent(path)+'&draft=1';
}

function renderTable(el, text, ctx, view) {
  // 复用阅读器的表格和公式。不让表内节点参与外层选区换算或跳转。
  const tpl = h('template');
  tpl.innerHTML = R.part(text,ctx).body;
  const table = tpl.content.querySelector('table');
  if (!table) { el.textContent = text; return; }
  for (const n of table.querySelectorAll('img')) {
    const path = localPath(n.dataset.p || '');
    if (path) picture(n,ctx.f,path,view);
    else n.replaceWith(n.alt);
  }
  for (const a of table.querySelectorAll('a')) a.replaceWith(...a.childNodes);
  for (const n of table.querySelectorAll('[data-s],[data-e],[data-l]')) {
    delete n.dataset.s; delete n.dataset.e; delete n.dataset.l;
  }
  el.append(table);
}

function formula(el, text, displayMode) {
  katex.render(text, el, {displayMode, throwOnError:false, trust:false, strict:'ignore',
    errorColor:'#c45c36', maxExpand:500, maxSize:40});
  if (el.querySelector('.katex-error,[mathcolor="#c45c36"]')) {
    el.classList.add('live-bad');
    el.title = '公式还没写完整，点此继续修改';
  }
}

// 块替换会改变行高，必须由 StateField 直接提供，不能等视口计算完再改。
export function livePreview(cm, ctx) {
  const {Decoration, WidgetType, EditorView, StateField, StateEffect} = cm;
  const toggle = StateEffect.define();
  class Preview extends WidgetType {
    constructor(kind,text,at) { super(); Object.assign(this,{kind,text,at}); }
    eq(other) { return this.kind===other.kind && this.text===other.text && this.at===other.at; }
    toDOM(view) {
      const {kind,text,at} = this;
      const el = h((['table','code'].includes(kind)?'div':'span')+'.live-'+kind,{title:'点此修改源码'});
      try {
        if (kind==='image') {
          const img=h('img',{alt:'插图'});
          picture(img,ctx.f,text,view); el.append(img);
        } else if (kind==='table') renderTable(el,text,ctx,view);
        else if (kind==='code') el.append(h('pre',{},text));
        else if (kind==='bullet') el.textContent='•';
        else formula(el,text,kind==='display');
      } catch {
        el.classList.add('live-bad'); el.textContent=text;
      }
      el.onmousedown = e => {
        if (e.button!==0) return;
        e.preventDefault(); e.stopPropagation();
        view.dispatch({selection:{anchor:at},scrollIntoView:true});
        view.focus();
      };
      return el;
    }
  }

  function plan(doc) {
    const text=doc.toString(), out=[], inline=[], quotes=[], reserved=new Uint8Array(text.length);
    const protect=(a,b)=>reserved.fill(1,a,b);
    const replace=(a,b,kind,value,block=false,at=a)=>{
      if (a>=b) return;
      protect(a,b);
      out.push(Decoration.replace({block,widget:kind?new Preview(kind,value,at):undefined}).range(a,b));
    };
    const mark=(a,b,tagName,cls)=>{
      if (a<b) out.push(Decoration.mark({tagName,class:cls}).range(a,b));
    };
    const line=(n,cls)=>out.push(Decoration.line({class:cls}).range(n.from));
    // 引用里的块从第一个 | 或 $$ 开始，后续行却仍带 >。仅给组件去掉这层前缀。
    function blockStart(a) {
      const start=doc.lineAt(a).from;
      return /^[ \t]*>[ \t]*$/.test(text.slice(start,a))?start:a;
    }
    const unquote=s=>s.replace(/\n[ \t]*>[ \t]?/g,'\n');
    const tree=cm.markdownLanguage.parser.parse(text);
    tree.iterate({enter(ref) {
      const {from:a,to:b,name}=ref, n=ref.node;
      if (name==='Table') {
        const from=blockStart(a), src=text.slice(a,b);
        replace(from,b,'table',from<a?unquote(src):src,true,a);
        return false;
      }
      if (name==='FencedCode'||name==='CodeBlock') {
        const content=n.getChild('CodeText');
        if (name==='FencedCode' && content && n.lastChild.name==='CodeMark' &&
            a===doc.lineAt(a).from && b===doc.lineAt(b).to) {
          replace(a,b,'code',text.slice(content.from,content.to),true,content.from);
          return false;
        }
        protect(a,b);
        for (let i=doc.lineAt(a).number,last=doc.lineAt(b).number;i<=last;i++)
          line(doc.line(i),'live-code');
        return false;
      }
      if (name==='Image') {
        const url=n.getChild('URL');
        const path=url&&localPath(text.slice(url.from,url.to));
        if (path) replace(a,b,'image',path);
        else protect(a,b);
        return false;
      }
      if (name==='InlineCode') {
        protect(a,b);
        const first=n.firstChild,last=n.lastChild;
        if (first && last && first.to<last.from) {
          replace(a,first.to); replace(last.from,b); mark(first.to,last.from,'code');
        }
        return false;
      }
      if (name==='Link' && n.getChild('URL')) {
        const end=n.getChildren('LinkMark')[1];
        if (end) { replace(a,a+1); replace(end.from,b); mark(a+1,end.from,'span','live-link'); }
      }
      if (name==='Emphasis'||name==='StrongEmphasis'||name==='Strikethrough') inline.push(n);
      if (name==='QuoteMark') quotes.push(n);
      if (name==='ListMark') {
        if (/\d/.test(text[a])) mark(a,b,'span','live-bullet');
        else replace(a,b,'bullet','');
      }
      if (/^ATXHeading/.test(name)) {
        line(doc.lineAt(a),'live-heading live-h'+name.slice(-1));
        for (const t of n.getChildren('HeaderMark')) replace(t.from,t.to+(text[t.to]===' '?1:0));
      }
    }});

    // 闭合的独立公式优先，保留代码、转义美元符号及未写完的公式。
    const free=(a,b)=>!reserved.subarray(a,b).includes(1);
    const dollars=/\\[^\n]|(\$\$?)/g;
    let start=null;
    for (const m of text.matchAll(dollars)) {
      if (!m[1]) continue;
      const size=m[1].length, end=m.index+m[0].length, at=end-size;
      if (size!==2 || !free(at,end)) continue;
      if (start!==null && free(start,end)) {
        const from=blockStart(start), src=text.slice(start+2,at);
        const block=doc.lineAt(from).from===from && doc.lineAt(end).to===end;
        replace(from,end,'display',from<start?unquote(src):src,block,start+2);
        start=null;
      } else start=at;
    }
    for (let i=1;i<=doc.lines;i++) {
      const ln=doc.line(i);
      let left=null;
      for (const m of ln.text.matchAll(dollars)) {
        const at=ln.from+m.index+m[0].length-1;
        if (m[1]!=='$' || reserved[at]) continue;
        if (left!==null && at>left+1 && free(left,at+1)) {
          replace(left,at+1,'math',text.slice(left+1,at),false,left+1);left=null;
        } else left=at;
      }
    }
    for (const {from:a,to:b} of quotes) if (!reserved[a]) {
      line(doc.lineAt(a),'live-quote');
      replace(a,b+(text[b]===' '?1:0));
    }
    for (const n of inline) {
      const a=n.firstChild,b=n.lastChild;
      if (!a||!b||a.to>=b.from||!free(a.from,a.to)||!free(b.from,b.to)) continue;
      replace(a.from,a.to); replace(b.from,b.to);
      mark(a.to,b.from,({Emphasis:'em',StrongEmphasis:'strong',Strikethrough:'del'})[n.name]);
    }
    return out;
  }

  function compute(doc,selection,source,prior) {
    if (source) return {source,decorations:Decoration.none};
    const a=doc.lineAt(selection.main.from).from,b=doc.lineAt(selection.main.to).to;
    if (a===prior?.a && b===prior.b) return prior;
    try {
      const all=prior?.all||plan(doc);
      const visible=all.filter(r=>r.to<a||r.from>b);
      return {source,all,a,b,decorations:Decoration.set(visible,true)};
    } catch { return {source,decorations:Decoration.none}; }
  }
  const field=StateField.define({
    create:state=>compute(state.doc,state.selection,false),
    update(value,tr) {
      const mode=tr.effects.find(e=>e.is(toggle));
      if (!mode&&!tr.docChanged&&!tr.selection) return value;
      return compute(tr.newDoc,tr.newSelection,mode?.value??value.source,tr.docChanged?null:value);
    },
    provide:f=>EditorView.decorations.from(f,v=>v.decorations)
  });
  return {field, toggle};
}
