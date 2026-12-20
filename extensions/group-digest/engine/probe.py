"""Shared browser instrumentation: one probe per actual text run and line."""


def script():
    return r'''<script>
(function(){
  if(location.search.indexOf('measure=1')>=0){
    var pg=document.querySelector('.page');if(pg)pg.style.minHeight='0';
    var inn=document.querySelector('.inner');if(inn)inn.style.flex='none';
    var ft=document.querySelector('footer');if(ft)ft.style.marginTop='14px';
  }
  function build(){
    var root=document.querySelector('.inner'),out=[],textNodes=[];
    var walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),n;
    while(n=walker.nextNode())if(n.textContent.trim())textNodes.push(n);
    textNodes.forEach(function(n){
      var el=n.parentElement,cs=getComputedStyle(el);
      if(cs.display==='none'||cs.visibility==='hidden')return;
      var range=document.createRange();range.selectNodeContents(n);
      var rects=Array.from(range.getClientRects()).filter(function(r){return r.width>0&&r.height>0});
      var clipped=false,opacity=1;
      for(var a=el;a&&a!==root.parentElement;a=a.parentElement){
        var st=getComputedStyle(a);opacity*=parseFloat(st.opacity||'1');
        if(/hidden|clip/.test(st.overflowX)&&a.scrollWidth>a.clientWidth+1)clipped=true;
        if(/hidden|clip/.test(st.overflowY)&&a.scrollHeight>a.clientHeight+1)clipped=true;
      }
      rects.forEach(function(r){out.push({k:el.getAttribute('data-probe')||el.className||el.tagName,
        x:r.x,y:r.y,w:r.width,h:r.height,c:cs.color,fs:parseFloat(cs.fontSize),fw:cs.fontWeight,
        opacity:opacity,clipped:clipped,t:n.textContent.trim().slice(0,80)});});
    });
    document.getElementById('__probe').textContent=encodeURIComponent(JSON.stringify({
      w:document.documentElement.scrollWidth,
      h:Math.ceil(document.querySelector('.page').getBoundingClientRect().bottom),items:out}));
  }
  if(location.search.indexOf('bg=1')>=0){
    var st=document.createElement('style');
    st.textContent='.inner,.inner *{color:transparent!important;text-shadow:none!important;}';
    document.head.appendChild(st);
  }
  if(document.readyState==='complete')document.fonts.ready.then(build);
  else window.addEventListener('load',function(){document.fonts.ready.then(build)});
})();</script>'''
