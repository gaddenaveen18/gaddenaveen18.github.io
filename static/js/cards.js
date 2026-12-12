// Topic filter and "Show more" for card grids. Without JavaScript every card simply shows.
(function () {
  var list = document.querySelector(".cards[data-page-size]");
  if (!list) return;
  var cards = Array.prototype.slice.call(list.children);
  var size = parseInt(list.getAttribute("data-page-size"), 10) || 12;
  var shown = size, topic = "";
  var more = document.querySelector(".cards-more");
  var chips = document.querySelector(".chips");

  function render() {
    var matches = cards.filter(function (c) { return !topic || c.getAttribute("data-topic") === topic; });
    cards.forEach(function (c) { c.hidden = true; });
    matches.forEach(function (c, i) { c.hidden = i >= shown; });
    if (more) more.hidden = matches.length <= shown;
  }
  function choose(b) {
    topic = b.getAttribute("data-topic");
    shown = size;
    chips.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    render();
  }
  // A link like /frameworks/#ai-data (the footer's topic links) opens with that topic chosen
  function fromHash(e) {
    var slug;
    try { slug = decodeURIComponent(location.hash.slice(1)).toLowerCase().replace(/[^a-z0-9-]/g, ""); } catch (err) { slug = ""; }
    var b = slug && chips.querySelector('button[data-slug="' + slug + '"]');
    choose(b || chips.querySelector('button[data-topic=""]'));
    if (e && b) chips.scrollIntoView({ block: "start", behavior: "smooth" });  // a footer topic link clicked on this page
  }
  if (chips) {
    chips.hidden = false;
    chips.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-topic]");
      if (!b) return;
      choose(b);
      var slug = b.getAttribute("data-slug");
      if (history.replaceState) history.replaceState(null, "", slug ? "#" + slug : location.pathname + location.search);
    });
    window.addEventListener("hashchange", fromHash);
    if (location.hash) fromHash();
  }
  if (more) more.querySelector("button").addEventListener("click", function () { shown += size; render(); });
  render();
})();
