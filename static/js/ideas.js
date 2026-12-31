// Ideas page: type, topic and word filters over cards already on the page.
// Without JavaScript every post and framework simply shows.
(function () {
  var root = document.querySelector("[data-ideas]");
  if (!root) return;
  var sections = [].slice.call(root.querySelectorAll("[data-kind]"));
  var types = root.querySelector(".type-chips"), topics = root.querySelector(".topic-chips");
  var q = document.getElementById("q"), status = document.getElementById("filter-status"), start = root.querySelector(".ideas-start");
  var size = parseInt(root.getAttribute("data-page-size"), 10) || 12;
  var kind = "", topic = "", shown = {};

  function press(group, button) {
    [].forEach.call(group.querySelectorAll("button"), function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
  }
  function render() {
    var words = q.value.toLowerCase().split(/\s+/).filter(Boolean), total = 0;
    sections.forEach(function (s) {
      var k = s.getAttribute("data-kind"), limit = shown[k] || size;
      var cards = [].slice.call(s.querySelectorAll(".card"));
      var hits = (kind && kind !== k) ? [] : cards.filter(function (c) {
        var text = c.getAttribute("data-text") || "";
        return (k !== "frameworks" || !topic || c.getAttribute("data-topic") === topic) && words.every(function (w) { return text.indexOf(w) >= 0; });
      });
      cards.forEach(function (c) { c.hidden = true; });
      hits.forEach(function (c, i) { c.hidden = i >= limit; });
      var more = s.querySelector(".cards-more");
      if (more) more.hidden = hits.length <= limit;
      // keep the frameworks heading and its topic buttons in reach even when a topic plus a search finds nothing
      s.hidden = (kind && kind !== k) || (!hits.length && !(k === "frameworks" && topic));
      total += hits.length;
    });
    if (start) start.hidden = !!(kind || topic || words.length);
    status.textContent = words.length ? (total ? total + (total === 1 ? " result" : " results") : "Nothing matches. Try fewer or different words.") : "";
  }
  function setKind(k) { kind = k; press(types, types.querySelector('[data-type="' + k + '"]')); if (k !== "frameworks") setTopic(""); }
  function setTopic(t) { topic = t; if (topics) press(topics, topics.querySelector('[data-topic="' + t + '"]')); }
  function setHash(h) { if (history.replaceState) history.replaceState(null, "", h ? "#" + h : location.pathname + location.search); }

  // /ideas/#writing, /ideas/#frameworks, and the topic links such as /ideas/#ai-data
  function fromHash(e) {
    var h = location.hash.slice(1).toLowerCase().replace(/[^a-z0-9-]/g, "");
    var t = h && topics && topics.querySelector('[data-slug="' + h + '"]');
    if (!t && h !== "writing" && h !== "frameworks" && h) return;
    setKind(t ? "frameworks" : h);
    if (t) setTopic(t.getAttribute("data-topic"));
    render();
    if (h) types.scrollIntoView({ block: "start" });
  }
  types.hidden = false;
  if (topics) topics.hidden = false;
  root.querySelector(".ideas-search").hidden = false;
  types.addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    setKind(b.getAttribute("data-type")); setHash(kind); render();
  });
  if (topics) topics.addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    setKind("frameworks"); setTopic(b.getAttribute("data-topic")); setHash(b.getAttribute("data-slug") || kind); render();
    types.scrollIntoView({ block: "start" });  // the writing list may just have closed above
  });
  q.addEventListener("input", function () {
    var url = new URL(location.href);  // keeps the search when coming back from a result
    if (q.value.trim()) url.searchParams.set("q", q.value); else url.searchParams.delete("q");
    if (history.replaceState) history.replaceState(null, "", url);
    render();
  });
  var saved = new URL(location.href).searchParams.get("q");
  if (saved) q.value = saved;
  sections.forEach(function (s) {
    var more = s.querySelector(".cards-more button"), k = s.getAttribute("data-kind");
    if (more) more.addEventListener("click", function () { shown[k] = (shown[k] || size) + size; render(); });
  });
  window.addEventListener("hashchange", fromHash);
  if (location.hash) fromHash();
  render();
})();
