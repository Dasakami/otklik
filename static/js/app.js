(function () {
  "use strict";

  // Мобильное меню
  var header = document.querySelector(".site-header");
  var toggle = document.querySelector(".nav-toggle");
  if (header && toggle) {
    toggle.addEventListener("click", function () {
      var open = header.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // Закрытие уведомлений
  document.querySelectorAll(".alert-close").forEach(function (btn) {
    btn.addEventListener("click", function () {
      btn.closest(".alert").remove();
    });
  });

  // Копирование ссылки / номера
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var target = document.querySelector(btn.getAttribute("data-copy"));
      if (!target) return;
      var text = target.value || target.textContent;
      var done = function () {
        var old = btn.textContent;
        btn.textContent = "Скопировано";
        setTimeout(function () { btn.textContent = old; }, 1600);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done);
      } else {
        target.select && target.select();
        document.execCommand("copy");
        done();
      }
    });
  });

  // Ползунок прогресса: показываем значение
  document.querySelectorAll("input[type=range]").forEach(function (input) {
    var out = document.querySelector('[data-range-for="' + input.id + '"]');
    if (!out) return;
    var sync = function () { out.textContent = input.value + "%"; };
    input.addEventListener("input", sync);
    sync();
  });
})();

// Голосование без перезагрузки страницы (с откатом на обычную отправку формы)
document.querySelectorAll("form.vote-form").forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (!window.fetch) return;
    event.preventDefault();
    var btn = form.querySelector(".vote");
    btn.disabled = true;
    fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) { alert(res.d.error || "Не удалось проголосовать"); return; }
        btn.classList.toggle("on", res.d.voted);
        btn.querySelector(".count").textContent = res.d.votes;
        btn.setAttribute("aria-pressed", res.d.voted ? "true" : "false");
      })
      .catch(function () { form.submit(); })
      .finally(function () { btn.disabled = false; });
  });
});

// Подсказка похожих предложений при подаче (по смыслу, а не только по заголовку)
document.querySelectorAll("form[data-similar]").forEach(function (form) {
  var box = form.querySelector(".similar-box"), list = box && box.querySelector("ul"), timer;
  var title = form.querySelector("[name=title]"), body = form.querySelector("[name=body]");
  if (!box || !title || !window.fetch) return;
  var check = function () {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var q = "?title=" + encodeURIComponent(title.value) + "&body=" + encodeURIComponent(body ? body.value : "");
      fetch(form.getAttribute("data-similar") + q).then(function (r) { return r.json(); }).then(function (d) {
        list.innerHTML = "";
        d.results.forEach(function (s) {
          var li = document.createElement("li"), a = document.createElement("a");
          a.href = s.url; a.target = "_blank"; a.textContent = "№" + s.id + " " + s.title;
          li.appendChild(a); li.appendChild(document.createTextNode(" · " + s.status + " · " + s.votes + " гол."));
          list.appendChild(li);
        });
        box.hidden = d.results.length === 0;
      });
    }, 400);
  };
  title.addEventListener("input", check);
  if (body) body.addEventListener("input", check);
});

// Плавное появление блоков при прокрутке
(function () {
  var items = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window)) { items.forEach(function (el) { el.classList.add("in"); }); return; }
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
  }, { rootMargin: "0px 0px -8% 0px" });
  items.forEach(function (el) { io.observe(el); });
})();
