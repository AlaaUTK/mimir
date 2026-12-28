/* graph.js — İlişki haritası penceresi.
   Ortak durum ve yardımcılar core.js'tedir; yükleme sırası index.html'dedir. */
'use strict';

/* =====================================================================
   BAĞ TÜRLERİ VE MADDE BAĞLANTILARI (harita penceresi ve kütüphane sayfası ortak kullanır)
   ===================================================================== */
const EDGE_GROUPS = [
  ['atif', 'Atıf', 'Metinde açıkça yazan madde atfı'],
  ['iliski', 'İlişkili madde', 'Atıf yok; aynı konuda kural koyuyor'],
  ['paralel', 'Benzer düzenleme', 'Aynı işlemin başka bir grup ya da belge için karşılığı'],
  ['belge', 'Belgeye atıf', 'Madde numarası yazılmadan belgenin bütününe'],
  ['dis', 'Kütüphanede yok', 'Kütüphanede bulunmayan mevzuata atıf']
];
const graphHidden = new Set();  // kapatılan bağ türleri

function edgeFilterHTML(data) {
  const n = {};
  for (const e of data.edges) n[e.grup] = (n[e.grup] || 0) + 1;
  return `<div class="edge-filters">${EDGE_GROUPS.filter(([g]) => n[g]).map(([g, ad, aciklama]) =>
    `<button class="edge-filter ${graphHidden.has(g) ? 'off' : ''}" data-act="edgeGroup" data-arg="${g}" title="${esc(aciklama)}" aria-pressed="${!graphHidden.has(g)}"><i class="eg-${g}"></i>${ad} <b>${n[g]}</b></button>`).join('')}</div>`;
}
/** Kapatılan bağları ve yalnızca onlarla görünen düğümleri çıkarır; `keep` her zaman kalır. */
function filterGraph(data, keep = () => false) {
  const edges = data.edges.filter((e) => !graphHidden.has(e.grup));
  const linked = new Set(edges.flatMap((e) => [e.from, e.to]));
  const had = new Set(data.edges.flatMap((e) => [e.from, e.to]));
  return { edges, nodes: data.nodes.filter((n) => linked.has(n.id) || !had.has(n.id) || keep(n)) };
}

function articleLinksHTML(data) {
  const b = data.baglar;
  const yer = (x) => (x.yerler || []).filter((y) => y.kaynak || y.hedef).map((y) =>
    `<span class="link-place">${esc(y.kaynak || 'madde')} → ${esc(y.hedef || 'madde')}${y.bulunamadi ? ' <em>hedefte yok</em>' : ''}</span>`).join('');
  const ad = (x) => `<button class="text-link" data-act="graphArticle" data-arg="${esc(x.madde_id)}">${esc(x.ad)}</button>${x.baslik ? ` <span>${esc(x.baslik)}</span>` : ''}${x.degistirilemez ? ' 🔒' : ''}`;
  const satir = (ust, alt) => `<li><div>${ust}</div>${alt ? `<small>${alt}</small>` : ''}</li>`;
  const alinti = (t) => (t ? `“${esc(t)}”` : '');
  const bolum = (baslik, dizi, f) => (dizi.length ? `<section><h4>${baslik} <span class="count">${dizi.length}</span></h4><ul>${dizi.map(f).join('')}</ul></section>` : '');
  const atif = (x) => satir(`${ad(x)} ${pill(REL[x.tip] || x.tip)} ${yer(x)}`, alinti(x.metin));
  const iliski = (x) => satir(`${ad(x)}${x.dogrulanmadi ? ` ${pill('Doğrulanmadı', 'amber')}` : ''}`, esc(x.konu));
  const html = bolum('Bu maddenin atıf yaptıkları', b.cikan, atif)
    + bolum('Bu maddeye atıf yapanlar', b.gelen, atif)
    + bolum('Atıf olmadan ilişkili maddeler', b.iliskili.filter((x) => !x.paralel), iliski)
    + bolum('Benzer düzenlemeler', b.iliskili.filter((x) => x.paralel), iliski)
    + bolum('Belgenin bütününe atıflar', b.belge, (x) => satir(esc(x.ad), alinti(x.metin)))
    + bolum('Kütüphanede olmayan mevzuat', b.dis, (x) => satir(`${esc(x.ad)}${x.maddeler.length ? ` · madde ${esc(x.maddeler.join(', '))}` : ''}`, alinti(x.metin)))
    + bolum('Kütüphanede bulunamayan maddeler', b.eksik, (x) => satir(esc(x.ad) + (x.neden ? ` <small>(${esc(x.neden)})</small>` : ''), alinti(x.metin)));
  return `<div class="article-links">${html || '<div class="empty">Bu maddenin başka maddeyle bağı bulunamadı.</div>'}</div>`;
}

function drawVis(box, data, { focused, onClick }) {
  box.innerHTML = '';
  if (visNetwork) { try { visNetwork.destroy(); } catch (_) {} }
  const nodes = data.nodes.map((n) => ({ ...n, title: String(n.title || '').replace(' — Açmak için tıklayın', '') }));
  /* global vis */
  const net = new vis.Network(box, { nodes: new vis.DataSet(nodes), edges: new vis.DataSet(data.edges) }, {
    nodes: { shape: 'dot', font: { color: '#20242b', size: focused ? 13 : 12, face: 'Inter, Segoe UI' }, scaling: { label: { drawThreshold: 7 } } },
    edges: { font: { color: '#5c6470', size: focused ? 11 : 0, align: 'middle', strokeWidth: 3, strokeColor: '#fbfbfc' }, smooth: { type: 'continuous' } },
    layout: { improvedLayout: nodes.length < 120, randomSeed: 7 },
    physics: { solver: 'forceAtlas2Based', forceAtlas2Based: { gravitationalConstant: focused ? -95 : -70, springLength: focused ? 120 : 110, avoidOverlap: 0.4 }, stabilization: { iterations: 180 } },
    interaction: { hover: true, tooltipDelay: 120 }
  });
  visNetwork = net;
  net.once('stabilizationIterationsDone', () => net.setOptions({ physics: false }));  // yerleşim bitince graf durur
  net.on('click', (p) => onClick(String((p.nodes || [])[0] || '')));
}
/** Fıkra / bent düğümüne tıklanınca maddesi, madde ve belge düğümünde kendisi döner; dış mevzuat boştur. */
function graphNodeTarget(id) { return id.startsWith('dis:') ? '' : id.split('#')[0]; }

/* =====================================================================
   İLİŞKİ HARİTASI (açılır pencere)
   Proje ekranındaki "İlişki haritası" düğmesiyle açılır; açık maddeye odaklanır.
   ===================================================================== */
function openGraphModal() {
  ui.graphFocus = S.active_madde_id || null;
  openModal(`<div class="modal-head"><div id="graphHead" style="flex:1">${graphHeadHTML()}</div><button class="close" data-act="closeModal">×</button></div>
    <div id="graphFilters"></div><div class="graph-box" id="graphBox"><div class="empty"><span class="spinner"></span><p>Harita yükleniyor...</p></div></div>
    <div class="legend">${LEVELS.map(lvl).join('')}</div><div id="graphLinks"></div>`);
  $('#modalRoot .modal')?.classList.add('modal-wide');
  drawGraph();
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    if (window.vis) { resolve(); return; }
    const s = document.createElement('script');
    s.src = src; s.onload = resolve; s.onerror = () => reject(new Error('Graf kütüphanesi yüklenemedi.'));
    document.head.appendChild(s);
  });
}

function docIdForMadde(id) {
  const p = articlePrefix(id);
  return (CORPUS.documents || []).find((d) => d.madde_prefix === p) || null;
}
function graphHeadHTML() {
  const f = ui.graphFocus;
  if (!f) return `<div><h3>İlişki haritası</h3><div class="card-sub">Bir maddeye tıklayınca o madde ve bağlı olduğu maddeler gösterilir.</div></div>`;
  const doc = docIdForMadde(f);
  const m = CORPUS.article_graphs?.[f]?.madde;
  const label = m ? `${m.ad}${m.baslik ? ` - ${m.baslik}` : ''}` : f;
  return `<div><h3>${esc(label)}</h3><div class="card-sub">Fıkra ve bentleri, atıfları ve ilişkili maddeleri. Başka bir maddeye tıklayınca ona geçilir.</div></div>
    <div class="actions"><button class="btn btn-ghost btn-sm" data-act="graphReset">Tüm harita</button>
    ${doc && !doc.degistirilemez ? `<button class="btn btn-primary btn-sm" data-act="graphEdit" data-arg="${esc(f)}">Bu maddede değişiklik yap</button>` : pill('Değiştirilemez', 'amber')}</div>`;
}

async function graphData() {
  const kut = CORPUS, f = ui.graphFocus, yol = `/api/kutuphaneler/${encodeURIComponent(kut.kutuphane.id)}/graf`;
  if (!f) return kut.full_graph_data || (kut.full_graph_data = await api(`${yol}?tam=true`));
  const cache = kut.article_graphs || (kut.article_graphs = {});
  return cache[f] || (cache[f] = await api(`${yol}?madde=${encodeURIComponent(f)}`));
}

async function drawGraph() {
  if (!$('#graphBox')) return;
  const f = ui.graphFocus;
  let full;
  try {
    [full] = await Promise.all([graphData(), loadScript(VIS_URL)]);
  } catch (err) { const b = $('#graphBox'); if (b) b.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }
  const box = $('#graphBox');
  if (!box || f !== ui.graphFocus) return;  // pencere bu arada kapandı ya da başka maddeye geçildi
  $('#graphHead').innerHTML = graphHeadHTML();
  $('#graphFilters').innerHTML = f ? edgeFilterHTML(full) : '';
  $('#graphLinks').innerHTML = f ? articleLinksHTML(full) : '';
  drawVis(box, f ? filterGraph(full, (n) => n.id === f || n.tur === 'parca') : full, {
    focused: !!f,
    onClick: (id) => {
      const hedef = graphNodeTarget(id);
      if (!hedef.startsWith('madde:') || hedef === f) return;
      ui.graphFocus = hedef;
      drawGraph();
    }
  });
}
