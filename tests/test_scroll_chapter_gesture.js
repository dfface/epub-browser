const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function reader(saved) {
  const source = fs.readFileSync('epub_browser/assets/chapter.js', 'utf8');
  const start = source.indexOf('function installScrollChapterGesture(');
  assert.notEqual(start, -1, 'scroll gesture installer exists');
  const end = source.indexOf('\nfunction ', start + 1);
  const handlers = {}, toggle = {checked:false, addEventListener: (n, f) => handlers.change = f};
  let time = 1000, bottom = false, top = false, active = true, clicks = 0, previous = 0;
  const data = {scrollNextChapter: saved};
  const doc = {addEventListener:(n,f)=>handlers[n]=f};
  const context = {Date:{now:()=>time}, document:doc, localStorage:{getItem:k=>data[k],setItem:(k,v)=>data[k]=v}};
  vm.createContext(context);
  vm.runInContext(source.slice(start, end), context);
  const prevToggle = {checked:false, addEventListener:(n,f)=>handlers.prevChange=f};
  context.installScrollChapterGesture(toggle, ()=>active, ()=>bottom, ()=>clicks++, prevToggle, ()=>top, ()=>previous++);
  const target = {closest:()=>null};
  return {toggle, prevToggle, previous:()=>previous, top:v=>top=v, prevChange:()=>handlers.prevChange(), data, bottom:v=>bottom=v, active:v=>active=v, wait:(ms=300)=>time+=ms,
    wheel:(extra={})=>handlers.wheel({target,deltaY:100,deltaX:0,...extra}), clicks:()=>clicks,
    touch:(from,to)=>{handlers.touchstart({target,touches:[{clientX:0,clientY:from}]}); handlers.touchend({target,changedTouches:[{clientX:0,clientY:to}]});},
    change:()=>handlers.change()};
}
test('a small or isolated wheel input never opens a chapter',()=>{
  const r=reader(); r.bottom(true); r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),1);
});
test('touch must start at bottom; disabled preference persists and modes suppress navigation',()=>{
  const r=reader(); r.touch(100,0); r.bottom(true); assert.equal(r.clicks(),0);
  r.touch(150,0); assert.equal(r.clicks(),1);
  const off=reader('false'); off.bottom(true); off.wheel(); off.touch(100,0); assert.equal(off.clicks(),0);
  off.toggle.checked=true; off.change(); assert.equal(off.data.scrollNextChapter,'true');
  off.active(false); off.wait(); off.wheel(); off.touch(100,0); assert.equal(off.clicks(),0);
});

test('ignores upward, horizontal, zoom and control gestures',()=>{
  for (const event of [{deltaY:-100}, {deltaX:200}, {ctrlKey:true}, {defaultPrevented:true}, {target:{closest:()=>({})}}]) {
    const r=reader(); r.bottom(true); r.wheel(event); assert.equal(r.clicks(),0);
  }
});
test('continued downward wheel input can advance after dwelling at the bottom',()=>{
  const r=reader(); r.wheel(); r.bottom(true);
  r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),0);
  r.wait(200); r.wheel(); assert.equal(r.clicks(),1);
});

test('upward wheel and downward swipe at top open previous chapter independently',()=>{
  const r=reader(); r.top(true); r.toggle.checked=false;
  assert.equal(r.prevToggle.checked,true);
  r.wheel({deltaY:-100}); assert.equal(r.previous(),0);
  r.wait(200); r.wheel({deltaY:-100});
  r.wait(200); r.wheel({deltaY:-100});
  r.wait(200); r.wheel({deltaY:-100}); assert.equal(r.previous(),1); assert.equal(r.clicks(),0);
  r.wait(1400); r.touch(0,150); assert.equal(r.previous(),2);
  r.prevToggle.checked=false; r.prevChange();
  assert.equal(r.data.scrollPreviousChapter,'false');
  r.wait(1400); r.wheel({deltaY:-100}); r.touch(0,100); assert.equal(r.previous(),2);
});

test('short swipes do not trigger chapter navigation',()=>{
  const r=reader(); r.bottom(true); r.top(true);
  r.touch(60,0); r.touch(0,60);
  assert.equal(r.clicks(),0); assert.equal(r.previous(),0);
});
test('gesture navigation shows loading immediately and clears it on success or error',()=>{
  const source=fs.readFileSync('epub_browser/assets/chapter.js','utf8');
  const start=source.indexOf('    function navigateReaderChapter(');
  const end=source.indexOf('    function applyReaderChapterResponse',start);
  for (const success of [true,false]) {
    const nodes={}; for(const id of ['chapterNavigationStatus','chapterNavigationLoading','chapterNavigationError','chapterNavigationRetry']) nodes[id]={hidden:true};
    const attrs={}; let done,fail;
    const context={document:{getElementById:id=>nodes[id]},content:{setAttribute:(k,v)=>attrs[k]=v,removeAttribute:k=>delete attrs[k]},
      chapterTargetFromUrl:()=>({index:2}),chapter_index:1,isContinuousScroll:false,activeReaderChapterRequest:0,readerChapterXhr:null,
      readerChapterLoadingTimer:null,readerChapterBusyLink:null,chapterPrefetch:null,
      closeReaderDrawers:()=>{},clearTimeout:()=>{},setTimeout:()=>{throw Error('gesture feedback must be immediate')},
      requestBookContent:(url,ok,error)=>{done=ok;fail=error;return {abort(){}}},applyReaderChapterResponse:()=>true};
    vm.createContext(context); vm.runInContext(source.slice(start,end),context);
    context.navigateReaderChapter('/chapter_2.html',{gesture:true});
    assert.equal(nodes.chapterNavigationStatus.hidden,false);assert.equal(nodes.chapterNavigationLoading.hidden,false);
    assert.equal(attrs['aria-busy'],'true');
    if(success) done('chapter'); else fail();
    assert.equal(attrs['aria-busy'],undefined);
    assert.equal(nodes.chapterNavigationStatus.hidden,success);
    if(!success) {assert.equal(nodes.chapterNavigationRetry.hidden,false);assert.equal(nodes.chapterNavigationLoading.hidden,true);}
  }
});
