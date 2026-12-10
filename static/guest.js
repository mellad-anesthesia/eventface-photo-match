(function () {
  "use strict";
  var EVENT_ID = window.EVENT_ID;
  var start = document.getElementById("start");
  var loading = document.getElementById("loading");
  var results = document.getElementById("results");
  var empty = document.getElementById("empty");
  var errorBox = document.getElementById("error");
  var grid = document.getElementById("grid");
  var resultTitle = document.getElementById("result-title");
  var btnAll = document.getElementById("btn-all");
  var emptyMsg = document.getElementById("empty-msg");
  var errorMsg = document.getElementById("error-msg");
  var camInput = document.getElementById("file-camera");
  var galInput = document.getElementById("file-gallery");
  var all = [start, loading, results, empty, errorBox];

  function show(el) {
    all.forEach(function (x) { x.classList.add("hidden"); });
    el.classList.remove("hidden");
    window.scrollTo(0, 0);
  }

  function countLabel(n) {
    if (n === 1) return "صورة واحدة";
    if (n === 2) return "صورتان";
    if (n >= 3 && n <= 10) return n + " صور";
    return n + " صورة";
  }

  // تصغير السيلفي في الهاتف قبل الرفع: أسرع على شبكة الموبايل
  function downscale(file) {
    return new Promise(function (resolve) {
      try {
        var img = new Image();
        var url = URL.createObjectURL(file);
        img.onload = function () {
          var max = 1400;
          var w = img.naturalWidth, h = img.naturalHeight;
          var s = Math.min(1, max / Math.max(w, h));
          var c = document.createElement("canvas");
          c.width = Math.round(w * s);
          c.height = Math.round(h * s);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
          URL.revokeObjectURL(url);
          if (c.toBlob) {
            c.toBlob(function (b) { resolve(b || file); }, "image/jpeg", 0.9);
          } else {
            resolve(file);
          }
        };
        img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
        img.src = url;
      } catch (e) { resolve(file); }
    });
  }

  function render(data) {
    resultTitle.textContent = "وجدنا لك " + countLabel(data.count);
    grid.innerHTML = "";
    data.photos.forEach(function (p) {
      var a = document.createElement("a");
      a.className = "tile";
      a.href = p.download;
      a.setAttribute("download", "");
      a.rel = "noopener";
      var img = document.createElement("img");
      img.src = p.thumb;
      img.loading = "lazy";
      img.alt = "";
      var tag = document.createElement("span");
      tag.className = "dl";
      tag.textContent = "تحميل";
      a.appendChild(img);
      a.appendChild(tag);
      grid.appendChild(a);
    });
    btnAll.href = data.zip || "#";
    show(results);
  }

  function send(file) {
    if (!file) return;
    show(loading);
    downscale(file).then(function (blob) {
      var fd = new FormData();
      fd.append("selfie", blob, "selfie.jpg");
      return fetch("/api/match", {
        method: "POST",
        body: fd,
        headers: { "Accept": "application/json" }
      });
    }).then(function (r) {
      return r.json().then(function (j) { return { status: r.status, body: j }; });
    }).then(function (res) {
      var j = res.body || {};
      if (!j.ok) {
        errorMsg.textContent = j.message || "تعذر إكمال البحث.";
        show(errorBox);
        return;
      }
      if (!j.count) {
        emptyMsg.textContent = j.message ||
          "جرّب صورة أوضح: الوجه كامل، إضاءة جيدة، وبدون أشخاص آخرين في الصورة.";
        show(empty);
        return;
      }
      render(j);
    }).catch(function () {
      errorMsg.textContent = "تعذر الاتصال. تحقق من الشبكة ثم أعد المحاولة.";
      show(errorBox);
    });
  }

  function onPick(input) {
    input.addEventListener("change", function () {
      var f = input.files && input.files[0];
      input.value = "";
      send(f);
    });
  }

  document.getElementById("btn-camera").addEventListener("click", function () { camInput.click(); });
  document.getElementById("btn-gallery").addEventListener("click", function () { galInput.click(); });
  document.getElementById("btn-again").addEventListener("click", function () { show(start); });
  document.getElementById("btn-retry").addEventListener("click", function () { show(start); });
  document.getElementById("btn-error-retry").addEventListener("click", function () { show(start); });
  onPick(camInput);
  onPick(galInput);
})();
