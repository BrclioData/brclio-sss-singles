'use strict';
const el = id => document.getElementById(id);
const pageSize = 30;
let catalog, tracks = [], page = 0, active;
const dialog = el('player');
function node(tag, value, className) {
  const n = document.createElement(tag);
  if (value != null) n.textContent = value;
  if (className) n.className = className;
  return n;
}
function button(text, action) {
  const btn = node('button', text, 'pill');
  btn.type = 'button'; btn.addEventListener('click', action);
  return btn;
}
function release() {
  if (!active) return;
  active.pause(); active.removeAttribute('src'); active.load(); active.remove(); active = null;
}
function trackUrl(file) {
  return catalog.domains.includes(location.hostname) ? 'https://' + file.host + file.path : file.path;
}
function play(song, kind, autoplay) {
  release();
  const file = song[kind], media = document.createElement(kind);
  active = media; media.controls = true; media.preload = 'metadata'; media.playsInline = true;
  el('pt').textContent = song.title; el('kind').textContent = kind === 'audio' ? '原音频' : '原视频';
  el('player-status').textContent = '';
  el('screen').replaceChildren(media);
  media.addEventListener('error', () => { if (media === active) el('player-status').textContent = '此浏览器未能播放原文件。可打开原件，或换用支持该编码的浏览器。'; });
  media.src = trackUrl(file);
  const other = kind === 'audio' ? 'video' : 'audio';
  const source = node('a', '打开原件', 'pill'); source.href = media.src;
  const url = new URL(location.href); url.searchParams.set('song',song.work_id); url.searchParams.set('play',kind);
  history.replaceState(null,'',url);
  el('player-links').replaceChildren(button(other === 'video' ? '看原视频' : '听原音频', () => play(song,other,true)),source);
  if (!dialog.open) dialog.showModal();
  if (autoplay) media.play().catch(() => { if (active === media && !media.error) el('player-status').textContent='点击播放器中的播放按钮即可开始。'; });
}
function render(reset) {
  if (reset) page = 0;
  const text = el('search').value.trim().toLowerCase(), filter = el('filter').value;
  const items = tracks.filter(s => (!filter || s.status === filter) && (s.title + ' ' + s.work_id).toLowerCase().includes(text));
  const pages = Math.max(1,Math.ceil(items.length/pageSize)); page = Math.min(page,pages-1);
  el('count').textContent = items.length+' 首'; el('page').textContent = (page+1)+' / '+pages;
  el('prev').disabled = page === 0; el('next').disabled = page+1 >= pages;
  const list = document.createDocumentFragment();
  for (const song of items.slice(page*pageSize,(page+1)*pageSize)) {
    const row = node('li'), title = node('div'), actions = node('div',null,'controls');
    title.append(node('div',song.title,'songTitle'),node('div',song.category,'songMeta'));
    if (song.status === 'ready') actions.append(button('听音频',()=>play(song,'audio',true)),button('看视频',()=>play(song,'video',true)));
    else actions.append(node('span','待其他平台部署','unpublished'));
    row.append(title,actions); list.append(row);
  }
  if (!items.length) list.append(node('li','没有找到匹配的曲目。'));
  el('songs').replaceChildren(list);
}
dialog.addEventListener('close',()=>{release();const url=new URL(location.href);url.searchParams.delete('song');url.searchParams.delete('play');history.replaceState(null,'',url);});
el('close-player').onclick=()=>dialog.close();
el('search').oninput = el('filter').onchange = () => render(true);
el('prev').onclick=()=>{page--;render(false);}; el('next').onclick=()=>{page++;render(false);};
async function init() {
  const response=await fetch('/singles/tracks.json'); if (!response.ok) throw Error(response.status);
  catalog=await response.json(); tracks=catalog.works;
  const available=tracks.filter(s=>s.status==='ready').length;
  el('summary').textContent=tracks.length+' 首单曲 · '+available+' 首可播放原件 · '+(tracks.length-available)+' 首待其他平台部署';
  const archive=catalog.archives[location.hostname]; if (archive) {el('archive').href=archive;el('archive').textContent='原分仓目录 ↗';}
  render(true);
  const params=new URLSearchParams(location.search),song=tracks.find(s=>s.work_id===params.get('song'));
  if (song && song.status==='ready') play(song,params.get('play')==='video'?'video':'audio',false);
}
init().catch(()=>{el('summary').textContent='未能读取曲目，请刷新重试。';});
