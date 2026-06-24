/* Vedic Astrology — Analysis knowledge graph.
   Vanilla JS only. No external libraries. Reads window.GRAPH_DATA (inlined).
   Positions are precomputed in Python, so first paint is stable. */
(function () {
  "use strict";
  var DATA = window.GRAPH_DATA;
  var svg = document.getElementById("graph");
  if (!DATA || !svg) return;
  var NS = "http://www.w3.org/2000/svg";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var nodesById = {}, adj = {};
  DATA.nodes.forEach(function (n) { nodesById[n.id] = n; adj[n.id] = {}; });
  DATA.edges.forEach(function (e) {
    if (!adj[e.source] || !adj[e.target]) return;
    adj[e.source][e.target] = true; adj[e.target][e.source] = true;
  });

  // layers
  var vp = document.createElementNS(NS, "g"); vp.setAttribute("id", "gviewport"); svg.appendChild(vp);
  var edgeLayer = document.createElementNS(NS, "g"); edgeLayer.setAttribute("class", "edges"); vp.appendChild(edgeLayer);
  var nodeLayer = document.createElementNS(NS, "g"); nodeLayer.setAttribute("class", "nodes"); vp.appendChild(nodeLayer);

  function radius(n) {
    if (n.type === "article") return 7;
    if (n.type === "category") return 13;
    if (n.type === "planet") return 16;
    if (n.type === "deity") return 15;
    return 12;
  }

  // edges
  var edgeEls = [];
  DATA.edges.forEach(function (e) {
    var s = nodesById[e.source], t = nodesById[e.target];
    if (!s || !t) return;
    var ln = document.createElementNS(NS, "line");
    ln.setAttribute("x1", s.x); ln.setAttribute("y1", s.y);
    ln.setAttribute("x2", t.x); ln.setAttribute("y2", t.y);
    ln.setAttribute("class", "edge edge-" + e.type);
    ln.dataset.source = e.source; ln.dataset.target = e.target; ln.dataset.etype = e.type;
    if (e.type === "co_occurs") ln.style.display = "none";
    edgeLayer.appendChild(ln); edgeEls.push(ln);
  });

  // nodes
  var nodeEls = {};
  DATA.nodes.forEach(function (n) {
    var g = document.createElementNS(NS, "g");
    g.setAttribute("class", "gnode type-" + n.type);
    g.setAttribute("tabindex", "0");
    g.setAttribute("role", "button");
    g.setAttribute("aria-label", (n.type) + ": " + (n.type === "article" ? n.title : n.label));
    g.dataset.id = n.id;
    var r = radius(n);
    var c = document.createElementNS(NS, "circle");
    c.setAttribute("r", r); c.setAttribute("cx", n.x); c.setAttribute("cy", n.y);
    g.appendChild(c);
    if (n.type !== "article") {
      var gl = document.createElementNS(NS, "text");
      gl.setAttribute("class", "nglyph");
      gl.setAttribute("x", n.x); gl.setAttribute("y", n.y); gl.textContent = n.glyph || "";
      g.appendChild(gl);
    }
    var lab = document.createElementNS(NS, "text");
    lab.setAttribute("class", "nlabel");
    lab.setAttribute("x", n.x); lab.setAttribute("y", n.y - r - 4);
    lab.textContent = n.type === "article" ? n.short_title : n.label;
    g.appendChild(lab);
    nodeLayer.appendChild(g); nodeEls[n.id] = g;
  });

  // ---------- highlight ----------
  var selectedId = null;
  function highlight(id) {
    svg.classList.add("focusing");
    DATA.nodes.forEach(function (n) {
      var on = n.id === id || (adj[id] && adj[id][n.id]);
      nodeEls[n.id].classList.toggle("hot", !!on);
      nodeEls[n.id].classList.toggle("dim", !on);
    });
    edgeEls.forEach(function (ln) {
      var on = ln.dataset.source === id || ln.dataset.target === id;
      ln.classList.toggle("edge-hot", on);
      ln.classList.toggle("dim", !on);
    });
  }
  function clearHL() {
    if (selectedId) { highlight(selectedId); return; }
    svg.classList.remove("focusing");
    DATA.nodes.forEach(function (n) { nodeEls[n.id].classList.remove("hot", "dim"); });
    edgeEls.forEach(function (ln) { ln.classList.remove("edge-hot", "dim"); });
  }

  // ---------- detail panel ----------
  var panel = document.getElementById("gpanel");
  var pbody = document.getElementById("gpbody");
  function detailHTML(n) {
    if (n.type === "article") {
      var ents = (n.top_entities || []).map(function (e) {
        return '<li><b>' + esc(e.label) + '</b> <span class="muted">(' + e.count + ')</span></li>';
      }).join("") || '<li class="muted">No tracked entities.</li>';
      return '<span class="gp-kind">Article</span>' +
        '<h3>' + esc(n.title) + '</h3>' +
        '<p class="gp-meta">' + esc(n.category) + ' · ' + esc(n.date) + '</p>' +
        '<p class="gp-sub">Top mentions</p><ul class="gp-list">' + ents + '</ul>' +
        '<a class="gp-open" href="' + esc(n.url) + '">Open article →</a>';
    }
    if (n.type === "category") {
      return '<span class="gp-kind">Category</span>' +
        '<h3>' + esc(n.label) + '</h3>' +
        '<p class="gp-meta">' + n.article_count + ' article(s)</p>' +
        '<a class="gp-open" href="' + esc(n.url) + '">Browse category →</a>';
    }
    // entity
    var rows = (n.articles || []).map(function (ad) {
      return '<li><a href="' + esc(ad.url) + '"><span class="gp-at">' + esc(ad.title) + '</span>' +
        '<span class="gp-am">' + esc(ad.category) + ' · ' + esc(ad.date) +
        ' · ' + ad.count + ' mention(s)</span>' +
        '<span class="gp-ev">' + esc(ad.snippet) + '</span></a></li>';
    }).join("");
    return '<span class="gp-kind">' + esc(n.type) + '</span>' +
      '<h3>' + esc(n.glyph) + " " + esc(n.label) + '</h3>' +
      '<p class="gp-meta">' + n.article_count + ' articles · ' + n.mention_count + ' mentions</p>' +
      '<p class="gp-sub">Names found: ' + esc((n.aliases || []).join(", ") || "—") + '</p>' +
      '<p class="gp-sub">Linked articles</p><ul class="gp-list ev">' + rows + '</ul>';
  }
  function select(n) {
    selectedId = n.id;
    highlight(n.id);
    pbody.innerHTML = detailHTML(n);
    panel.classList.add("open");
  }
  function deselect() {
    selectedId = null;
    clearHL();
    panel.classList.remove("open");
    pbody.innerHTML = '<p class="gp-hint">Hover a node to highlight its links. Click a node for details.</p>';
  }
  document.getElementById("gpclose").addEventListener("click", deselect);

  // ---------- transform (pan / zoom) ----------
  var tx = 0, ty = 0, k = 1;
  function applyTransform() {
    vp.setAttribute("transform", "translate(" + tx + " " + ty + ") scale(" + k + ")");
  }
  function clientToView(cx, cy) {
    var pt = svg.createSVGPoint(); pt.x = cx; pt.y = cy;
    return pt.matrixTransform(svg.getScreenCTM().inverse()); // viewBox coords
  }
  svg.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    var su = clientToView(ev.clientX, ev.clientY);
    var k2 = Math.min(4, Math.max(0.3, k * (ev.deltaY < 0 ? 1.12 : 0.89)));
    tx = su.x - (k2 / k) * (su.x - tx);
    ty = su.y - (k2 / k) * (su.y - ty);
    k = k2; applyTransform();
  }, { passive: false });

  // ---------- pointer: pan background + drag nodes ----------
  var drag = null;   // {node, el} or {pan:true}
  var moved = false;
  function localCoords(cx, cy) {
    var pt = svg.createSVGPoint(); pt.x = cx; pt.y = cy;
    return pt.matrixTransform(vp.getScreenCTM().inverse()); // node-space coords
  }
  function updateNodeGeometry(n) {
    var g = nodeEls[n.id], r = radius(n);
    g.querySelector("circle").setAttribute("cx", n.x);
    g.querySelector("circle").setAttribute("cy", n.y);
    var gl = g.querySelector(".nglyph");
    if (gl) { gl.setAttribute("x", n.x); gl.setAttribute("y", n.y); }
    var lab = g.querySelector(".nlabel");
    lab.setAttribute("x", n.x); lab.setAttribute("y", n.y - r - 4);
    edgeEls.forEach(function (ln) {
      if (ln.dataset.source === n.id) { ln.setAttribute("x1", n.x); ln.setAttribute("y1", n.y); }
      if (ln.dataset.target === n.id) { ln.setAttribute("x2", n.x); ln.setAttribute("y2", n.y); }
    });
  }
  svg.addEventListener("pointerdown", function (ev) {
    moved = false;
    var g = ev.target.closest ? ev.target.closest(".gnode") : null;
    if (g) {
      drag = { node: nodesById[g.dataset.id] };
    } else {
      drag = { pan: true, sx: ev.clientX, sy: ev.clientY, tx0: tx, ty0: ty };
    }
    svg.setPointerCapture(ev.pointerId);
  });
  svg.addEventListener("pointermove", function (ev) {
    if (!drag) return;
    moved = true;
    if (drag.pan) {
      var scale = svg.getScreenCTM().a || 1;   // px per viewBox unit
      tx = drag.tx0 + (ev.clientX - drag.sx) / scale;
      ty = drag.ty0 + (ev.clientY - drag.sy) / scale;
      applyTransform();
    } else if (drag.node) {
      var p = localCoords(ev.clientX, ev.clientY);
      drag.node.x = p.x; drag.node.y = p.y;
      updateNodeGeometry(drag.node);
    }
  });
  svg.addEventListener("pointerup", function (ev) {
    if (drag && drag.node && !moved) select(drag.node);
    else if (drag && drag.pan && !moved) deselect();
    drag = null;
    try { svg.releasePointerCapture(ev.pointerId); } catch (e) {}
  });

  // hover + keyboard + dblclick
  Object.keys(nodeEls).forEach(function (id) {
    var g = nodeEls[id], n = nodesById[id];
    g.addEventListener("mouseenter", function () { if (!selectedId && !drag) highlight(id); });
    g.addEventListener("mouseleave", function () { if (!selectedId && !drag) clearHL(); });
    g.addEventListener("focus", function () { if (!selectedId) highlight(id); });
    g.addEventListener("blur", function () { if (!selectedId) clearHL(); });
    g.addEventListener("dblclick", function () { if (n.url) location.href = n.url; });
    g.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(n); }
    });
  });

  // ---------- filters / search / reset ----------
  function applyFilters() {
    var active = {};
    Array.prototype.forEach.call(document.querySelectorAll(".gtype"), function (cb) { active[cb.value] = cb.checked; });
    var cooc = document.getElementById("gcooc").checked;
    DATA.nodes.forEach(function (n) { nodeEls[n.id].style.display = active[n.type] ? "" : "none"; });
    edgeEls.forEach(function (ln) {
      var s = nodesById[ln.dataset.source], t = nodesById[ln.dataset.target];
      var vis = active[s.type] && active[t.type];
      if (ln.dataset.etype === "co_occurs") vis = vis && cooc;
      ln.style.display = vis ? "" : "none";
    });
  }
  Array.prototype.forEach.call(document.querySelectorAll(".gtype"), function (cb) {
    cb.addEventListener("change", applyFilters);
  });
  document.getElementById("gcooc").addEventListener("change", applyFilters);

  var search = document.getElementById("gsearch");
  search.addEventListener("input", function () {
    var q = this.value.trim().toLowerCase();
    if (!q) { selectedId = null; clearHL(); return; }
    DATA.nodes.forEach(function (n) {
      var hay = ((n.short_title || "") + " " + (n.label || "") + " " +
        (n.title || "") + " " + (n.canonical || "")).toLowerCase();
      var hit = hay.indexOf(q) > -1;
      nodeEls[n.id].classList.toggle("hot", hit);
      nodeEls[n.id].classList.toggle("dim", !hit);
    });
    svg.classList.add("focusing");
    edgeEls.forEach(function (ln) { ln.classList.add("dim"); ln.classList.remove("edge-hot"); });
  });

  document.getElementById("greset").addEventListener("click", function () {
    tx = 0; ty = 0; k = 1; applyTransform();
    search.value = ""; deselect();
  });

  applyTransform();
})();
