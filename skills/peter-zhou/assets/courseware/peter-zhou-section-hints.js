(function () {
  "use strict";
  if (window.__PeterZhouSectionHints) return;
  window.__PeterZhouSectionHints = true;

  var state = { bubble: null, lastKey: "", externalHints: {} };
  var script = document.querySelector('script[src*="peter-zhou-section-hints"]');
  var hintsUrl = (script && script.dataset.hintsUrl) || "./section-hints.json";

  function loadHints() {
    return fetch(hintsUrl)
      .then(function (response) {
        if (!response.ok) throw new Error("no hints");
        return response.json();
      })
      .then(function (json) {
        state.externalHints = json || {};
      })
      .catch(function () {});
  }

  function buildBubble() {
    var bubble = document.createElement("div");
    bubble.className = "pzh-section-hint";
    bubble.setAttribute("role", "status");
    bubble.setAttribute("aria-live", "polite");
    var text = document.createElement("span");
    var close = document.createElement("button");
    close.type = "button";
    close.textContent = "x";
    close.setAttribute("aria-label", "关闭提示");
    close.addEventListener("click", function () {
      bubble.classList.remove("visible");
      state.lastKey = "";
    });
    bubble.appendChild(text);
    bubble.appendChild(close);
    document.body.appendChild(bubble);
    state.bubble = bubble;
  }

  function show(text, key) {
    if (!text) return;
    if (!state.bubble) buildBubble();
    if (state.lastKey === key) return;
    state.lastKey = key;
    state.bubble.querySelector("span").textContent = text;
    state.bubble.classList.add("visible");
  }

  function targets() {
    var result = Array.prototype.slice.call(document.querySelectorAll("[data-tsh]"));
    Object.keys(state.externalHints).forEach(function (id) {
      var el = document.getElementById(id);
      if (el && result.indexOf(el) === -1) result.push(el);
    });
    return result;
  }

  function init() {
    if (!("IntersectionObserver" in window)) return;
    loadHints().then(function () {
      var observer = new IntersectionObserver(
        function (entries) {
          var best = null;
          entries.forEach(function (entry) {
            if (!entry.isIntersecting) return;
            if (!best || entry.intersectionRatio > best.intersectionRatio) best = entry;
          });
          if (!best) return;
          var el = best.target;
          var key = el.id || el.dataset.tshKey || "";
          show(el.dataset.tsh || state.externalHints[key], key || "hint");
        },
        { threshold: [0.35, 0.6] }
      );
      targets().forEach(function (el) {
        observer.observe(el);
      });
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
