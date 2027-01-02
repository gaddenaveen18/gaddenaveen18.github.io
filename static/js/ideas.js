// Writing and frameworks lists: a few cards at first, "Show more", and topic buttons.
// Without JavaScript every card simply shows.
(function () {
  var root = document.querySelector("[data-ideas]");
  if (!root) return;
  var topics = root.querySelector(".topic-chips"), more = root.querySelector(".cards-more");
  var cards = [].slice.call(root.querySelectorAll(".card"));
  var size = parseInt(root.getAttribute("data-page-size"), 10) || 6, limit = size, topic = "";
  function render() {
    var n = 0;
    cards.forEach(function (c) {
      var hit = !topic || c.getAttribute("data-topic") === topic;
      c.hidden = !hit || n >= limit;
      if (hit) n++;
    });
    more.hidden = n <= limit;
  }
  function pick(b) {
    topic = b.getAttribute("data-topic"); limit = size;
    [].forEach.call(topics.querySelectorAll("button"), function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    render();
  }
  function fromHash() {  // links such as /ideas/frameworks/#ai-data
    var h = location.hash.slice(1).toLowerCase().replace(/[^a-z0-9-]/g, "");
    var b = h && topics && topics.querySelector('[data-slug="' + h + '"]');
    if (b) pick(b);
  }
  if (topics) {
    topics.hidden = false;
    topics.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      pick(b);
      if (history.replaceState) history.replaceState(null, "", b.getAttribute("data-slug") ? "#" + b.getAttribute("data-slug") : location.pathname);
    });
  }
  more.querySelector("button").addEventListener("click", function () {
    var first = cards.filter(function (c) { return !c.hidden; }).length;
    limit += size; render();
    var shown = cards.filter(function (c) { return !c.hidden; });
    if (shown[first]) shown[first].querySelector("a").focus();
  });
  window.addEventListener("hashchange", fromHash);
  render(); fromHash();
})();
