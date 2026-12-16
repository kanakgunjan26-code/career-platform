/* Client-side features. No cookies, no tracking, nothing is sent anywhere. */
(function () {
  "use strict";
  var ROOT = (document.documentElement.getAttribute("data-root") || "");
  function el(tag, attrs, text) {
    var n = document.createElement(tag);
    for (var k in (attrs || {})) { n.setAttribute(k, attrs[k]); }
    if (text !== undefined) { n.textContent = text; }
    return n;
  }
  function getJSON(path) { return fetch(ROOT + path).then(function (r) { return r.json(); }); }

  /* ---------- search page ---------- */
  var out = document.getElementById("search-results");
  if (out) {
    var q = new URLSearchParams(location.search).get("q") || "";
    var box = document.getElementById("q"); if (box) { box.value = q; }
    var toks = q.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
    getJSON("assets/data/search-index.json").then(function (idx) {
      var res = [];
      idx.forEach(function (it) {
        var s = 0, name = it.t.toLowerCase(), hay = (it.k + " " + it.d).toLowerCase();
        toks.forEach(function (t) { if (name.indexOf(t) >= 0) { s += 6; } else if (hay.indexOf(t) >= 0) { s += 1; } });
        if (s) { res.push([s, it]); }
      });
      res.sort(function (a, b) { return b[0] - a[0]; });
      out.textContent = "";
      if (!toks.length) { out.appendChild(el("p", {}, "Type a topic such as CUET, Python or Germany.")); return; }
      if (!res.length) { out.appendChild(el("p", {}, "No results for “" + q + "”. Try a different word.")); return; }
      res.slice(0, 20).forEach(function (r) {
        var c = el("div", { "class": "card" });
        var h = el("h3"); var a = el("a", { href: ROOT + r[1].u }, r[1].t); h.appendChild(a);
        c.appendChild(h); c.appendChild(el("span", { "class": "tag" }, r[1].type)); c.appendChild(el("p", {}, r[1].d));
        out.appendChild(c);
      });
    });
  }

  /* ---------- exploratory quiz ---------- */
  var qz = document.getElementById("quiz");
  if (qz) {
    Promise.all([getJSON("assets/data/quiz.json"), getJSON("assets/data/careers.json")]).then(function (d) {
      var quiz = d[0], careers = d[1], byId = {};
      careers.forEach(function (c) { byId[c.id] = c; });
      function parse(spec) { var o = {}; spec.split(",").forEach(function (p) { var kv = p.trim().split(":"); o[kv[0]] = (o[kv[0]] || 0) + parseInt(kv[1], 10); }); return o; }
      function start() {
        qz.textContent = "";
        qz.appendChild(el("p", {}, quiz.disclaimer));
        qz.appendChild(el("h2", {}, "Which stage are you at?"));
        var list = el("div", { "class": "opts" });
        Object.keys(quiz.stages).forEach(function (k) {
          var b = el("button", { "class": "opt", type: "button" }, quiz.stages[k]);
          b.onclick = function () { run(k); };
          list.appendChild(b);
        });
        qz.appendChild(list);
      }
      function run(stage) {
        var qs = quiz.sets[quiz.stage_map[stage]], i = 0, totals = {};
        function show() {
          qz.textContent = "";
          var bar = el("div", { "class": "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(qs.length), "aria-valuenow": String(i) });
          var fill = el("i"); fill.style.width = (100 * i / qs.length) + "%"; bar.appendChild(fill); qz.appendChild(bar);
          qz.appendChild(el("h2", {}, "Question " + (i + 1) + " of " + qs.length));
          qz.appendChild(el("p", {}, qs[i].q));
          var list = el("div", { "class": "opts" });
          qs[i].o.forEach(function (o) {
            var b = el("button", { "class": "opt", type: "button" }, o[0]);
            b.onclick = function () {
              var w = parse(o[1]); for (var k in w) { totals[k] = (totals[k] || 0) + w[k]; }
              i++; if (i < qs.length) { show(); } else { done(); }
            };
            list.appendChild(b);
          });
          qz.appendChild(list);
        }
        function done() {
          qz.textContent = "";
          var ranked = Object.keys(totals).filter(function (k) { return totals[k] > 0; })
            .sort(function (a, b) { return totals[b] - totals[a] || (a < b ? -1 : 1); }).slice(0, 3);
          qz.appendChild(el("h2", {}, "Fields worth exploring"));
          qz.appendChild(el("div", { "class": "notice" }, quiz.disclaimer));
          var grid = el("div", { "class": "grid" });
          ranked.forEach(function (id) {
            var c = byId[id]; if (!c) { return; }
            var card = el("div", { "class": "card" });
            var h = el("h3"); h.appendChild(el("a", { href: ROOT + "careers/" + id + ".html" }, c.name)); card.appendChild(h);
            card.appendChild(el("p", {}, c.blurb));
            card.appendChild(el("p", {}, "Example roles: " + c.roles.slice(0, 4).join(", ")));
            card.appendChild(el("p", {}, "Try this: " + c.try[0]));
            grid.appendChild(card);
          });
          qz.appendChild(grid);
          qz.appendChild(el("p", {}, "Nothing you answered was saved or sent anywhere. For big decisions, speak to a qualified counsellor."));
          var again = el("button", { "class": "btn alt", type: "button" }, "Start again"); again.onclick = start; qz.appendChild(again);
        }
        show();
      }
      start();
    });
  }

  /* ---------- study-abroad budget planner ---------- */
  var bp = document.getElementById("budget");
  if (bp) {
    var inputs = bp.querySelectorAll("input[data-cost]");
    function num(v) { var n = parseFloat(v); return isFinite(n) && n > 0 ? n : 0; }
    function fmt(n) { return Math.round(n).toLocaleString("en-IN"); }
    function calc() {
      var yearly = 0; inputs.forEach(function (i) { if (i.getAttribute("data-cost") === "yearly") { yearly += num(i.value); } });
      var once = 0; inputs.forEach(function (i) { if (i.getAttribute("data-cost") === "once") { once += num(i.value); } });
      var years = Math.max(1, num(document.getElementById("years").value));
      var buf = num(document.getElementById("buffer").value);
      var rate = num(document.getElementById("rate").value);
      var cur = (document.getElementById("currency").value || "").trim() || "units";
      var base = yearly * years + once, total = base * (1 + buf / 100);
      document.getElementById("out-base").textContent = fmt(base) + " " + cur;
      document.getElementById("out-total").textContent = fmt(total) + " " + cur;
      document.getElementById("out-inr").textContent = rate ? "≈ INR " + fmt(total * rate) : "Enter an exchange rate to see INR";
      document.getElementById("out-year").textContent = fmt(yearly) + " " + cur + " per year";
    }
    bp.addEventListener("input", calc); calc();
  }
  /* ---------- resume tools (browser only; nothing is sent) ---------- */
  var rgo = document.getElementById("r_go");
  if (rgo && window.ResumeCheck) {
    getJSON("assets/data/resume_rules.json").then(function (rules) {
      function el(tag, text, cls) { var e = document.createElement(tag); e.textContent = text; if (cls) { e.className = cls; } return e; }
      rgo.addEventListener("click", function () {
        var text = document.getElementById("r_text").value, jd = document.getElementById("r_jd").value;
        var out = document.getElementById("r_out"); out.textContent = "";
        if (text.trim().split(/\s+/).length < 20) { out.appendChild(el("p", "Please paste more of your resume text (at least a few lines).")); return; }
        var a = ResumeCheck.analyse(rules, text, jd);
        out.appendChild(el("h3", "Score: " + a.score + " / 100"));
        out.appendChild(el("p", "A checklist score from simple rules. It is not what any employer's software computes."));
        var ul = document.createElement("ul");
        a.checks.forEach(function (c) {
          var li = document.createElement("li");
          li.appendChild(el("strong", (c.ok ? "OK: " : "Fix: ")));
          li.appendChild(document.createTextNode(c.label + (!c.ok && c.tip ? " - " + c.tip : "")));
          ul.appendChild(li);
        });
        out.appendChild(ul);
        if (a.missing.length) { out.appendChild(el("p", "Job description words not found in your resume (add only if true): " + a.missing.join(", "))); }
        var imp = ResumeCheck.improve(rules, text, 6);
        if (imp.length) {
          out.appendChild(el("h3", "Lines to improve"));
          var ol = document.createElement("ol");
          imp.forEach(function (it) {
            var li = document.createElement("li");
            li.appendChild(el("div", it.original));
            if (it.rewrite) { li.appendChild(el("div", "Try: " + it.rewrite)); }
            it.notes.forEach(function (n) { li.appendChild(el("div", "- " + n)); });
            ol.appendChild(li);
          });
          out.appendChild(ol);
        }
      });
      document.getElementById("c_go").addEventListener("click", function () {
        var v = function (i) { return document.getElementById(i).value; };
        document.getElementById("c_out").textContent = ResumeCheck.coverLetter({
          level: v("c_level"), role: v("c_role"), company: v("c_company"), name: v("c_name"),
          skills: v("c_skills").split(","), achievement: v("c_ach"), why: v("c_why") });
      });
    });
  }
  /* ---------- job board filters ---------- */
  var jl = document.getElementById("joblist");
  if (jl) {
    getJSON("assets/data/jobs.json").then(function (jobs) {
      var form = document.getElementById("jobfilters"), count = document.getElementById("jobcount");
      var fields = ["q", "category", "role", "emp_type", "work_mode", "exp_level", "location", "intl", "posted_days"];
      var params = new URLSearchParams(location.search);
      fields.forEach(function (f) { if (params.get(f)) { form.elements[f].value = params.get(f); } });
      if (params.get("has_salary")) { form.elements.has_salary.checked = true; }
      function toks(t) { return (t || "").toLowerCase().match(/[a-z0-9+#]+/g) || []; }
      function apply() {
        var v = {}; fields.forEach(function (f) { v[f] = form.elements[f].value.trim(); });
        var sal = form.elements.has_salary.checked, qt = toks(v.q), loc = v.location.toLowerCase();
        var cutoff = v.posted_days ? new Date(Date.now() - parseInt(v.posted_days, 10) * 86400000).toISOString().slice(0, 10) : "";
        var out = jobs.filter(function (j) {
          if (v.category && j.category !== v.category) { return false; }
          if (v.role && j.role !== v.role) { return false; }
          if (v.emp_type && j.emp_type !== v.emp_type) { return false; }
          if (v.work_mode && j.work_mode !== v.work_mode) { return false; }
          if (v.exp_level && j.exp_level !== v.exp_level && j.exp_level !== "any") { return false; }
          if (v.intl && j.intl !== v.intl) { return false; }
          if (sal && !j.salary) { return false; }
          if (loc && j.location.toLowerCase().indexOf(loc) < 0 && j.work_mode !== "remote") { return false; }
          if (cutoff && j.posted && j.posted < cutoff) { return false; }
          if (qt.length) {
            var hay = toks([j.title, j.role, j.company, j.skills.join(" "), j.location].join(" "));
            return qt.every(function (t) { return hay.some(function (h) { return h.indexOf(t) === 0 || h.indexOf(t) > -1; }); });
          }
          return true;
        });
        jl.textContent = "";
        count.textContent = out.length + (out.length === 1 ? " job found" : " jobs found") + (jobs.length ? "" : ". No listings yet. Check the official portals below.");
        out.forEach(function (j) {
          var c = el("div", { "class": "card" }), h = el("h3");
          h.appendChild(el("a", { href: ROOT + j.url }, j.title)); c.appendChild(h);
          c.appendChild(el("p", {}, j.company));
          c.appendChild(el("p", {}, [j.location, j.emp_type.replace(/_/g, " "), j.work_mode].filter(Boolean).join(" · ")));
          if (j.salary) { c.appendChild(el("span", { "class": "tag" }, j.salary.currency + " " + Math.round(j.salary.min).toLocaleString("en-IN") + " - " + Math.round(j.salary.max).toLocaleString("en-IN"))); }
          jl.appendChild(c);
        });
        var qs = new URLSearchParams(); fields.forEach(function (f) { if (v[f]) { qs.set(f, v[f]); } }); if (sal) { qs.set("has_salary", "1"); }
        history.replaceState(null, "", location.pathname + (qs.toString() ? "?" + qs.toString() : ""));
      }
      form.addEventListener("input", apply); form.addEventListener("change", apply);
      document.getElementById("jobreset").addEventListener("click", function () { setTimeout(apply, 0); });
      apply();
    });
  }
})();
