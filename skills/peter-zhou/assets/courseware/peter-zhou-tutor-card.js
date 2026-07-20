(function () {
  "use strict";
  if (window.__PeterZhouTutorCard) return;
  window.__PeterZhouTutorCard = true;

  function copy(text, state) {
    var done = function () {
      state.textContent = "已复制。把这个问题发给运行 Peter Zhou skill 的 agent。";
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () {
        state.textContent = text;
      });
    } else {
      state.textContent = text;
    }
  }

  function build(root) {
    var title = root.dataset.topic || document.title || "这个知识点";
    var prompts = [
      "用更生活化的例子解释：" + title,
      "我卡在本页的哪一步？请只给最小提示。",
      "给我一道同结构但不一样的迁移题。"
    ];
    root.className = "pzh-tutor-card";
    root.innerHTML =
      "<h3>问 Peter Zhou</h3>" +
      "<p>这不是浏览器里的模型服务，只是把高质量问题准备好，交给运行 skill 的 agent 继续讲。</p>" +
      "<ul>" +
      prompts.map(function (prompt) {
        return '<li><button type="button" data-prompt="' + prompt.replace(/"/g, "&quot;") + '">' + prompt + "</button></li>";
      }).join("") +
      "</ul>" +
      '<p class="pzh-copy-state" aria-live="polite"></p>';
    var state = root.querySelector(".pzh-copy-state");
    root.querySelectorAll("button[data-prompt]").forEach(function (button) {
      button.addEventListener("click", function () {
        copy(button.dataset.prompt, state);
      });
    });
  }

  function init() {
    document.querySelectorAll("[data-peter-zhou-tutor-card]").forEach(build);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
