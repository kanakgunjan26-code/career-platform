/* Resume checker: same rules as core/resume.py. Runs only in the visitor's browser. Nothing is sent or stored. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) { module.exports = factory(); } else { root.ResumeCheck = factory(); }
})(this, function () {
  var BULLET = /^[\s\-•·–●\*▪>]+/;
  var WORD = /[A-Za-z0-9+#][A-Za-z0-9+#.'\-]*/g;
  var EMAIL = /[\w.+-]+@[\w-]+\.[\w.-]+/;
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function strip(l) { return l.replace(BULLET, "").trim(); }
  function words(t) { return (t.match(WORD) || []).map(function (w) { return w.replace(/[.'\-]+$/, ""); }); }
  function has(low, p) { return new RegExp("(^|[^a-z])" + esc(p) + "(?![a-z])").test(low); }
  function headings(R, text) {
    var found = {};
    text.split(/\r?\n/).forEach(function (raw) {
      var line = strip(raw).toLowerCase().replace(/^[ :|\-]+|[ :|\-]+$/g, "");
      if (!line || line.split(/\s+/).length > 4) { return; }
      Object.keys(R.sections).forEach(function (sec) { if (R.sections[sec].indexOf(line) >= 0) { found[sec] = true; } });
    });
    return found;
  }
  function lines(text) {
    return text.split(/\r?\n/).map(strip).filter(function (l) { return words(l).length >= 5 && l.indexOf("@") < 0; });
  }
  function keywords(R, jd) {
    var stop = {}, cnt = {};
    R.stopwords.forEach(function (w) { stop[w] = 1; });
    words(jd).forEach(function (w) {
      var k = w.toLowerCase();
      if (k.length >= 3 && !stop[k] && !/^\d+$/.test(k)) { cnt[k] = (cnt[k] || 0) + 1; }
    });
    return Object.keys(cnt).sort(function (a, b) { return cnt[b] - cnt[a] || (a < b ? -1 : 1); }).slice(0, 25);
  }
  function analyse(R, text, jd) {
    text = text || ""; jd = jd || "";
    var L = R.limits, low = text.toLowerCase(), ws = words(text), ls = lines(text), secs = headings(R, text), checks = [];
    function add(id, label, ok, tip, weight) { checks.push({ id: id, label: label, ok: ok, tip: tip, weight: weight }); }
    var n = ws.length;
    add("length", "Length (" + n + " words)", n >= L.min_words && n <= L.max_words,
      n < L.min_words ? "Too short: add specific work, projects and results." : "Too long: aim for one page as a fresher, two at most with experience.", 10);
    add("sec_exp", "Experience or projects section", !!(secs.experience || secs.projects), "Add an Experience, Internship or Projects heading. Freshers can use projects and training.", 10);
    add("sec_edu", "Education section", !!secs.education, "Add an Education heading with course, institute and year.", 8);
    add("sec_skills", "Skills section", !!secs.skills, "Add a Skills heading listing tools and skills you really have.", 10);
    add("email", "Email address present", EMAIL.test(text), "Add a professional email. (If you removed it for privacy before pasting, ignore this.)", 4);
    if (ls.length) {
      var strong = {}; R.strong_verbs.forEach(function (v) { strong[v] = 1; });
      var starts = ls.filter(function (l) { return strong[(words(l)[0] || "").toLowerCase()]; }).length;
      var nums = ls.filter(function (l) { return /\d/.test(l); }).length;
      add("verbs", "Lines starting with a strong action verb (" + starts + "/" + ls.length + ")", starts / ls.length >= L.strong_start_share, "Start lines with verbs like Built, Led, Reduced, Improved, Organised.", 12);
      add("numbers", "Lines with numbers or results (" + nums + "/" + ls.length + ")", nums / ls.length >= L.number_share, "Add real numbers where true: how many, how much, how often, how fast, what percent.", 14);
      var longl = ls.filter(function (l) { return words(l).length > L.long_line_words; });
      add("long", "No very long lines", longl.length === 0, longl.length + " line(s) are over " + L.long_line_words + " words. Split them.", 4);
    } else {
      add("verbs", "Achievement lines found", false, "Write bullet lines of 5 or more words, one achievement per line.", 12);
    }
    var weak = R.weak_phrases.filter(function (p) { return has(low, p); });
    add("weak", "No weak phrases", weak.length === 0, weak.length ? "Replace: " + weak.join(", ") : "", 8);
    var cl = R.cliches.filter(function (p) { return has(low, p); });
    add("cliche", "No empty buzzwords", cl.length === 0, cl.length ? "Show it with evidence instead of saying: " + cl.join(", ") : "", 6);
    add("pronoun", "No 'I' or 'my' in lines", !/(^|\n)\s*[\-•*]?\s*(i|my)\s/.test(low), "Drop 'I' and 'my'. Write 'Built a tool', not 'I built my tool'.", 4);
    var pers = R.unneeded_personal.filter(function (p) { return has(low, p); });
    add("personal", "No unneeded personal details", pers.length === 0, pers.length ? "Not needed and can invite bias or misuse: " + pers.join(", ") : "", 4);
    var kw = [], missing = [], cover = null;
    if (jd.trim()) {
      kw = keywords(R, jd);
      var rt = {}; ws.forEach(function (w) { rt[w.toLowerCase()] = 1; });
      missing = kw.filter(function (k) { return !rt[k]; });
      cover = kw.length ? 1 - missing.length / kw.length : null;
      if (cover !== null) { add("jd", "Keywords from the job description found (" + (kw.length - missing.length) + "/" + kw.length + ")", cover >= L.jd_coverage, "Add the missing words only where they are true for you.", 10); }
    }
    var total = 0, got = 0;
    checks.forEach(function (c) { total += c.weight; if (c.ok) { got += c.weight; } });
    return { score: total ? Math.round(100 * got / total) : 0, checks: checks, words: n, keywords: kw, missing: missing, coverage: cover };
  }
  function improve(R, text, limit) {
    var out = [];
    lines(text).some(function (line) {
      var low = line.toLowerCase(), notes = [], rewrite = null;
      for (var i = 0; i < R.weak_starts.length; i++) {
        var ws = R.weak_starts[i];
        if (low.indexOf(ws + " ") === 0) {
          var rest = line.slice(ws.length).trim(), sp = rest.indexOf(" ");
          var first = (sp < 0 ? rest : rest.slice(0, sp)).toLowerCase(), g = R.gerunds[first];
          if (g) { rewrite = g + (sp < 0 ? "" : " " + rest.slice(sp + 1)); }
          else { notes.push("Start with what you actually did, using a strong verb (Led, Built, Handled, Reduced...)."); }
          break;
        }
      }
      var base = rewrite || line;
      if (!/\d/.test(base)) { notes.push("Add a real result in numbers if you have one: how many, how much, how often, what percent. Do not guess or invent a number."); }
      if (words(base).length > R.limits.long_line_words) { notes.push("Split into two shorter lines."); }
      if (rewrite || notes.length) { out.push({ original: line, rewrite: rewrite, notes: notes }); }
      return out.length >= (limit || 6);
    });
    return out;
  }
  function clean(s, n) { return (s || "").replace(/\s+/g, " ").trim().slice(0, n); }
  function coverLetter(d) {
    var name = clean(d.name, 60), role = clean(d.role, 80), company = clean(d.company, 80);
    var skills = (d.skills || []).map(function (x) { return clean(x, 40); }).filter(Boolean).slice(0, 4);
    var ach = clean(d.achievement, 300), why = clean(d.why, 300), fresher = (d.level || "fresher") === "fresher";
    var sk = skills.length ? skills.slice(0, -1).join(", ") + (skills.length > 1 ? " and " : "") + skills[skills.length - 1] : "the skills listed in my resume";
    var p = ["Dear Hiring Manager,",
      "I am writing to apply for the " + (role || "[role]") + " position at " + (company || "[company]") + "." + (why ? " " + why : " [One sentence: why this company or this role interests you.]")];
    if (fresher) {
      p.push("I am early in my career and I have built my skills in " + sk + " through my studies and projects. " + (ach || "[One sentence: a project, internship or result that shows these skills, with a number if you have one.]"));
      p.push("I learn quickly, I am willing to be trained on your tools and processes, and I would value the chance to contribute to your team.");
    } else {
      p.push("My experience includes " + sk + ". " + (ach || "[One sentence: your strongest result in this area, with a number if you have one.]"));
      p.push("I would bring the same focus to " + (company || "your team") + " and I would welcome a conversation about how I can help.");
    }
    p.push("Thank you for your time and consideration. My resume is attached.");
    p.push("Sincerely,\n" + (name || "[Your name]"));
    return p.join("\n\n");
  }
  return { analyse: analyse, improve: improve, coverLetter: coverLetter, keywords: keywords };
});
