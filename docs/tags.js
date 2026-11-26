// tags.js: the sections built on the Knox Post Classifier's tags.
// Every tag number comes from D.fig (figures.json, written by analyse.py after its checks).
// Nothing here types in a figure; percentages are worked out from the checked medians.
(function () {
  "use strict";
  var D = window.REPORT_DATA, F = D.fig, K = window.KX, fmt = K.fmt;
  var UP = "#7b5cf0", DOWN = "#e8457c", FLAT = "#898781";
  var MINUS = "−";

  // ---------- Labels (codebook values in plain English) ----------
  var LABEL = {
    theme: {
      economy_jobs: "Economy and jobs", immigration_border: "Immigration and the border", crime_law_order: "Crime and policing",
      elections_campaigning: "Elections and campaigning", endorsement: "Endorsing candidates", legal_investigations: "His legal cases",
      foreign_military: "Foreign affairs and military", media: "The media", culture_faith: "Culture and faith", health: "Health",
      energy_environment: "Energy and environment", personal_brand: "Personal: thanks, family, business",
      governing_appointments: "Appointments and executive actions", other_unclear: "No clear subject"
    },
    register: {
      combative: "Combative", boast: "Boasting", grievance: "Grievance", rallying: "Rallying", warmth: "Warm",
      informational: "Informational", humour: "Humour", unclear: "Unclear"
    },
    call_to_action: {
      none: "No call to action", vote_register: "Vote or register", watch: "Watch or tune in", attend: "Attend an event",
      donate_buy: "Donate or buy", share_follow: "Share or follow", contact_act: "Contact someone or act"
    },
    target_type: {
      democrat: "Democrats", republican: "Republicans", media: "The media", justice_system: "FBI, courts, prosecutors",
      foreign: "Foreign leaders or countries", institution: "Institutions", celebrity_business: "Celebrities and business",
      supporters_people: "His supporters, the people", none: "No one"
    },
    group: {
      workers: "Workers", farmers: "Farmers", seniors: "Seniors", faith: "People of faith", gun_owners: "Gun owners",
      young_people: "Young people", hispanic_latino: "Hispanic and Latino", black_americans: "Black Americans",
      women: "Women", police: "Police and border agents", military_veterans: "Military and veterans"
    }
  };
  var HINT = {
    combative: "attacks, nicknames", boast: "self-praise, records", grievance: "'rigged', 'witch hunt'",
    rallying: "'we', 'our country'", warmth: "thanks, praise of others", informational: "announcements, policy"
  };
  var PERIOD = {
    "second term": "Second term", "truth social 2022-26": "Truth Social 2022 to 2026", "twitter 2015-21": "Twitter 2015 to 2021"
  };
  var PERIOD_LONG = {
    "second term": "In his second term", "truth social 2022-26": "On Truth Social (2022 to 2026)", "twitter 2015-21": "On Twitter (2015 to 2021)"
  };
  var DIM = { register: "Tone", theme: "Topic", call_to_action: "Call to action", target_type: "Who it targets" };
  var SEGMENTS = [["the core", "The core"], ["2024 gains", "The 2024 gains"], ["across the coalition", "Across the coalition"], ["outside the segments", "Outside the segments"]];
  var SEG_OF = {
    workers: "the core", farmers: "the core", seniors: "the core", faith: "the core", gun_owners: "the core",
    young_people: "2024 gains", hispanic_latino: "2024 gains", black_americans: "2024 gains",
    police: "across the coalition", military_veterans: "across the coalition", women: "outside the segments"
  };

  // ---------- Figure helpers ----------
  function rows(prefix) {
    return Object.keys(F).filter(function (k) { return k.indexOf(prefix) === 0; })
      .map(function (k) { var r = Object.assign({}, F[k]); r.key = k.slice(prefix.length); return r; });
  }
  function base(period) { // his typical post with words in this period (same baseline for every table)
    var r = rows("score|" + period + "|theme|")[0];
    return { med: r.all_median, low: r.all_low, high: r.all_high };
  }
  function pct(v, period) { return (v / base(period).med - 1) * 100; }
  function sp(n) { return (n >= 0 ? "+" : MINUS) + Math.abs(Math.round(n)) + "%"; }
  function abs(n) { return Math.abs(Math.round(n)) + "%"; }
  function one(prefix) { return F[prefix]; }
  function esc(t) { return String(t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function day(iso) { var p = iso.split("-"); return +p[2] + " " + MON[+p[1] - 1] + " " + p[0]; }

  function pills(el, options, current, onPick) {
    el.innerHTML = options.map(function (o) {
      return '<button type="button" class="pill" data-v="' + o[0] + '" aria-pressed="' + (o[0] === current) + '">' + o[1] + "</button>";
    }).join("");
    el.querySelectorAll(".pill").forEach(function (b) {
      b.addEventListener("click", function () {
        el.querySelectorAll(".pill").forEach(function (x) { x.setAttribute("aria-pressed", x === b); });
        onPick(b.getAttribute("data-v"));
      });
    });
  }

  // One diverging row: centre line = his typical post; colour by "above / below / no clear difference".
  function drow(rank, name, sub, r, period, scale) {
    var p = pct(r.value, period), col = r.vs_all === "above" ? UP : r.vs_all === "below" ? DOWN : FLAT;
    var w = Math.min(50, Math.abs(p) / scale * 50);
    var fill = p >= 0 ? '<span class="dfill up" style="left:50%;width:' + w + "%;background:" + col + '"></span>'
                      : '<span class="dfill down" style="right:50%;width:' + w + "%;background:" + col + '"></span>';
    var verdict = r.vs_all === "above" ? "More likes than his typical post" : r.vs_all === "below" ? "Fewer likes than his typical post" : "No clear difference from his typical post";
    var tip = "<b>" + esc(name) + "</b><br>" + verdict + "<br>" + sp(p) + " (likely range " + sp(pct(r.low, period)) + " to " + sp(pct(r.high, period)) + ")<br>" +
              fmt(r.posts) + " posts" + (r.small ? ", a small sample" : "");
    return '<div class="drow" tabindex="0" data-tip="' + tip + '"><span class="rk">' + (rank || "") + '</span><span class="nm">' + esc(name) +
      (r.small ? '<span class="chip">small</span>' : "") + (sub ? "<small>" + sub + "</small>" : "") +
      '</span><span class="vl">' + sp(p) + (r.vs_all === "no clear difference" ? "<small>no clear difference</small>" : "") +
      '</span><span class="dtrack">' + fill + "</span></div>";
  }
  function scaleFor(list, period) {
    var m = Math.max.apply(null, list.map(function (r) { return Math.abs(pct(r.value, period)); }));
    return Math.max(20, Math.ceil(m / 10) * 10);
  }

  // ---------- 2. What lifts a post ----------
  var lift = { period: "second term", dim: "register" };
  function dimsFor(period) {
    return ["register", "theme", "call_to_action", "target_type"].filter(function (d) { return rows("score|" + period + "|" + d + "|").length; });
  }
  function drawLift() {
    var dims = dimsFor(lift.period);
    if (dims.indexOf(lift.dim) < 0) lift.dim = "register";
    pills(document.getElementById("p-lift-dim"), dims.map(function (d) { return [d, DIM[d]]; }), lift.dim, function (v) { lift.dim = v; drawLift(); });
    var list = rows("score|" + lift.period + "|" + lift.dim + "|").filter(function (r) { return r.key !== "unclear" && r.key !== "other_unclear"; })
      .sort(function (a, b) { return b.value - a.value; });
    var sc = scaleFor(list, lift.period);
    var el = document.getElementById("bars-lift");
    el.innerHTML = list.map(function (r, i) {
      var sub = fmt(r.posts) + " posts · " + Math.round(r.share_pct) + "% of his posts" + (lift.dim === "register" && HINT[r.key] ? " · " + HINT[r.key] : "");
      return drow(i + 1, LABEL[lift.dim][r.key] || r.key, sub, r, lift.period, sc);
    }).join("");
    K.bind(el);
    var ok = list.filter(function (r) { return !r.small; });
    var top = ok.filter(function (r) { return r.vs_all === "above"; })[0];
    var bot = ok.filter(function (r) { return r.vs_all === "below"; }).slice(-1)[0];
    var lab = function (r) { return (LABEL[lift.dim][r.key] || r.key).toLowerCase(); };
    var noun = { register: " posts", theme: " posts", call_to_action: "", target_type: "" }[lift.dim];
    var f = PERIOD_LONG[lift.period] + ", ";
    if (lift.dim === "call_to_action") {
      f += top ? "asking readers to " + lab(top).replace("contact someone or act", "contact someone or act") + " lifted a post by " + abs(pct(top.value, lift.period)) : "no call to action stood out above his typical post";
      f += bot ? ", while asking them to " + lab(bot) + " cut it by " + abs(pct(bot.value, lift.period)) : "";
    } else if (lift.dim === "target_type") {
      f += top ? "posts aimed at " + lab(top) + " drew " + abs(pct(top.value, lift.period)) + " more likes than his typical post" : "no target stood out";
      f += bot ? ", and posts aimed at " + lab(bot) + " " + abs(pct(bot.value, lift.period)) + " fewer" : "";
    } else {
      f += top ? lab(top) + noun + " drew " + abs(pct(top.value, lift.period)) + " more likes than his typical post" : "nothing stood out above his typical post";
      f += bot ? "; " + lab(bot) + noun + " drew " + abs(pct(bot.value, lift.period)) + " fewer" : "";
    }
    document.getElementById("f-lift").textContent = f;
    // Did the pattern hold in both 2025 and Jan to Apr 2026? (second term only)
    var held = document.getElementById("held-lift");
    held.innerHTML = "";
    if (lift.period === "second term") {
      var a = rows("score|second term 2025|" + lift.dim + "|"), b = {};
      rows("score|second term 2026 (Jan-Apr)|" + lift.dim + "|").forEach(function (r) { b[r.key] = r; });
      var ups = [], downs = [];
      a.forEach(function (r) {
        var s = b[r.key];
        if (!s || r.vs_all === "no clear difference" || r.vs_all !== s.vs_all) return;
        (r.vs_all === "above" ? ups : downs).push((LABEL[lift.dim][r.key] || r.key).toLowerCase());
      });
      if (ups.length || downs.length) {
        held.innerHTML = "<b>Held in both 2025 and January to April 2026:</b> " +
          (ups.length ? "more likes for " + ups.join(", ") : "") + (ups.length && downs.length ? "; " : "") +
          (downs.length ? "fewer for " + downs.join(", ") : "") + ".";
      }
    }
    drawExamples();
  }
  pills(document.getElementById("p-lift-period"), Object.keys(PERIOD).map(function (k) { return [k, PERIOD[k]]; }), lift.period,
        function (v) { lift.period = v; drawLift(); });

  // ---------- 2b. Example posts ----------
  function postCard(p, why, whyCol) {
    var plat = p.period === "twitter 2015-21" ? "Twitter" : "Truth Social";
    return '<div class="post"><span class="why" style="color:' + whyCol + '">' + why + "</span>" +
      '<span class="meta">' + plat + " · " + day(p.date) + "</span>" +
      '<p class="txt clamp" tabindex="0" title="Show the full post">' + esc(p.text) + "</p>" +
      '<div class="stats"><span><b>' + fmt(p.likes) + "</b> likes</span><span><b>" + fmt(p.score, 1) + "×</b> his typical post that month</span>" +
      '<span class="tag">' + (LABEL.theme[p.theme] || p.theme) + '</span><span class="tag">' + (LABEL.register[p.register] || p.register) + "</span></div></div>";
  }
  function drawExamples() {
    var ex = D.examples.filter(function (e) { return e.period === lift.period; });
    var best = ex.filter(function (e) { return e.kind === "typical of best" && e.group.indexOf("register=") === 0; })[0];
    var worst = ex.filter(function (e) { return e.kind === "typical of worst" && e.group.indexOf("theme=") === 0; })[0];
    var bName = (LABEL.register[best.group.split("=")[1].split(" ")[0]] || "").toLowerCase();
    var wName = (LABEL.theme[worst.group.split("=")[1].split(" ")[0]] || "").toLowerCase();
    document.getElementById("examples").innerHTML =
      postCard(best, "A typical " + bName + " post", UP) + postCard(worst, "A typical post " + wName, DOWN);
    document.querySelectorAll("#examples .clamp").forEach(function (el) {
      var t = function () { el.classList.toggle("open"); };
      el.addEventListener("click", t); el.addEventListener("keydown", function (e) { if (e.key === "Enter") t(); });
    });
    document.getElementById("f-examples").textContent =
      "What a typical " + bName + " post and a typical endorsement look like: " + fmt(best.score, 1) + " and " + fmt(worst.score, 1) +
      "× his typical post that month";
  }
  drawLift();

  // ---------- 3. VoteCast: issue tabs instead of a heatmap ----------
  var vc = D.votecast, issue = 1;
  var VC_SEG = { "White, no degree": "The core", "65 and over": "The core", "Rural": "The core", "Men 18 to 44": "The 2024 gains", "Latino": "The 2024 gains", "Suburban": "The suburban middle" };
  function drawIssue() {
    var html = "", last = null;
    vc.rows.forEach(function (r) {
      var seg = VC_SEG[r.group] || "Trump voters";
      if (seg !== last) { html += '<div class="seg-head" style="margin-left:0">' + seg + (seg === "Trump voters" ? "" : " · all voters") + "</div>"; last = seg; }
      var v = r.values[issue], col = seg === "Trump voters" ? "#e0703a" : UP;
      var sub = r.trump === null ? fmt(r.n) + " interviews" : r.trump + "% voted Trump";
      html += '<div class="bar-row" tabindex="0" data-tip="<b>' + r.group + "</b><br>" + v + "% called " + vc.issues[issue].toLowerCase() +
        ' the single most important factor"><span class="bar-name">' + r.group + " <small>" + sub + '</small></span><span class="bar-val">' + v +
        '%</span><span class="bar-track"><span class="bar-fill" style="width:' + (v / 60 * 100) + "%;background:" + col + '"></span></span></div>';
    });
    var el = document.getElementById("bars-issue"); el.innerHTML = html; K.bind(el);
  }
  pills(document.getElementById("p-issue"), vc.issues.map(function (x, i) { return [String(i), x]; }), String(issue), function (v) { issue = +v; drawIssue(); });
  drawIssue();
  var tv = vc.rows[0].values;
  var coreB = vc.rows.filter(function (r) { return VC_SEG[r.group] === "The core"; }).map(function (r) { return r.values[1]; });
  var gainB = vc.rows.filter(function (r) { return VC_SEG[r.group] === "The 2024 gains"; }).map(function (r) { return r.values[1]; });
  document.getElementById("f-votecast").textContent =
    "Inflation (" + tv[0] + "%) and the border (" + tv[1] + "%) led for his voters. The border weighed more with his core (" +
    Math.min.apply(null, coreB) + "% to " + Math.max.apply(null, coreB) + "%) than with his 2024 gains (" +
    Math.min.apply(null, gainB) + "% to " + Math.max.apply(null, gainB) + "%)";

  // ---------- 3b. Groups he speaks to ----------
  var grp = { period: "second term", view: "count" };
  function count(period, g, noEnd) { return one((noEnd ? "group_count_noendorse|" : "group_count|") + period + "|" + g).value; }
  function drawGroups() {
    var body = document.getElementById("groups-body"), html = "";
    var groups = Object.keys(LABEL.group);
    if (grp.view === "count") {
      var max = Math.max.apply(null, groups.map(function (g) { return count(grp.period, g); }));
      SEGMENTS.forEach(function (s) {
        var gs = groups.filter(function (g) { return SEG_OF[g] === s[0]; }).sort(function (a, b) { return count(grp.period, b) - count(grp.period, a); });
        html += '<div class="seg-head" style="margin-left:0">' + s[1] + "</div>";
        gs.forEach(function (g) {
          var n = count(grp.period, g), ne = count(grp.period, g, true);
          var endPct = n ? Math.round((n - ne) / n * 100) : 0;
          var sub = n ? endPct + "% inside endorsement posts" : "never named";
          html += '<div class="bar-row" tabindex="0" data-tip="<b>' + LABEL.group[g] + "</b><br>" + fmt(n) + " posts name this group<br>" + fmt(ne) +
            ' outside endorsement posts"><span class="bar-name">' + LABEL.group[g] + " <small>" + sub + (n < 30 ? " · too few to score" : "") +
            '</small></span><span class="bar-val">' + fmt(n) + '</span><span class="bar-track"><span class="bar-fill" style="width:' +
            Math.max(n ? 0.6 : 0, n / max * 100) + "%;background:" + UP + '"></span></span></div>';
        });
      });
      body.innerHTML = '<div class="bars">' + html + "</div>";
      var c = function (g) { return fmt(count(grp.period, g)); };
      document.getElementById("f-groups").textContent = PERIOD_LONG[grp.period] + ", he named military and veterans in " + c("military_veterans") +
        " posts and gun owners in " + c("gun_owners") + ", but Hispanic and Latino voters in " + c("hispanic_latino") + ", young people in " +
        c("young_people") + " and Black Americans in " + c("black_americans");
    } else {
      var list = rows("group_noendorse|" + grp.period + "|").sort(function (a, b) { return b.value - a.value; });
      var sc = scaleFor(list, grp.period);
      html = list.map(function (r, i) {
        return drow(i + 1, LABEL.group[r.key], r.coalition + " · " + fmt(r.posts) + " posts", r, grp.period, sc);
      }).join("");
      var refused = groups.filter(function (g) { return count(grp.period, g, true) < 30; })
        .map(function (g) { return LABEL.group[g] + " (" + count(grp.period, g, true) + ")"; });
      body.innerHTML = '<div class="dbars">' + html + "</div>" +
        (refused.length ? '<p class="refused">Too few posts to score: ' + refused.join(", ") + ".</p>" : "");
      var ups = list.filter(function (r) { return r.vs_all === "above"; }).map(function (r) { return LABEL.group[r.key].toLowerCase(); });
      document.getElementById("f-groups").textContent = ups.length
        ? "Leaving endorsements out, direct appeals to " + ups.slice(0, -1).join(", ") + (ups.length > 1 ? " and " : "") + ups.slice(-1) + " drew more likes than his typical post"
        : "Leaving endorsements out, no group's posts clearly beat his typical post in this period";
    }
    K.bind(body);
  }
  pills(document.getElementById("p-groups-period"), Object.keys(PERIOD).map(function (k) { return [k, PERIOD[k]]; }), grp.period, function (v) { grp.period = v; drawGroups(); });
  pills(document.getElementById("p-groups-view"), [["count", "How often he names them"], ["score", "How those posts do"]], grp.view, function (v) { grp.view = v; drawGroups(); });
  drawGroups();
  var sub = one("suburb_mentions|all years|share in 2020"), sub2020 = Math.round(sub.value * sub.posts / 100);
  var gains2 = ["hispanic_latino", "young_people", "black_americans"].reduce(function (s, g) { return s + count("second term", g); }, 0);
  var st = rows("score|second term|register|").reduce(function (s, r) { return s + r.posts; }, 0);
  document.getElementById("groups-tiles").innerHTML = [
    { v: fmt(gains2), l: "of his " + fmt(st) + " second-term posts named <b>Hispanic, young or Black Americans</b>, the groups that moved to him in 2024" },
    { v: fmt(sub.posts), l: "of his posts mention <b>suburbs</b> at all; " + sub2020 + " of them in 2020. No group tag stands in for the suburban middle" }
  ].map(function (t) { return '<div class="tile"><div class="value">' + t.v + '</div><div class="label">' + t.l + "</div></div>"; }).join("");

  // ---------- 6. Lessons ----------
  var P = "second term";
  function s2(dim, key) { return one("score|" + P + "|" + dim + "|" + key); }
  var comb = s2("register", "combative"), warm = s2("register", "warmth"), endo = s2("theme", "endorsement");
  var endoTw = one("score|twitter 2015-21|theme|endorsement");
  var act = s2("call_to_action", "contact_act"), vote = s2("call_to_action", "vote_register"), don = s2("call_to_action", "donate_buy");
  var twComb = one("score|twitter 2015-21|register|combative"), twWarm = one("score|twitter 2015-21|register|warmth");
  var direct = rows("group_noendorse|" + P + "|").filter(function (r) { return r.vs_all === "above"; }).sort(function (a, b) { return b.value - a.value; });
  var plat = Object.fromEntries(D.platforms2026), tdu = D.truthDailyUsers, young = Object.fromEntries(D.truthAudience.young_share);
  var lessons = [
    { h: "Contrast beats courtesy", big: sp(pct(comb.value, P)), bl: "likes for combative posts against his typical post",
      p: "Warm posts (thanks, praise of others) drew " + abs(pct(warm.value, P)) + " fewer." +
         (twComb.vs_all === "above" && twWarm.vs_all === "below" ? " The same split held on Twitter from 2015 to 2021." : ""),
      now: "The style is portable: a Democratic governor's press office borrowed it in 2025 and reported large gains (its own figures)." },
    { h: "Endorsements are his weakest posts, and a growing share", big: sp(pct(endo.value, P)), bl: "likes for endorsement posts against his typical post",
      p: "Yet they rose from " + Math.round(endoTw.share_pct) + "% of his posts on Twitter to " + Math.round(endo.share_pct) + "% in his second term.",
      now: "Truth Social reaches " + plat["Truth Social"] + "% of US adults. A list of endorsements will not travel far beyond it; the issue a candidate stands for might." },
    { h: "Ask for an action, not a vote or money", big: sp(pct(act.value, P)), bl: "likes for posts asking readers to contact someone or act",
      p: "Asking them to vote drew " + sp(pct(vote.value, P)) + ", and to donate or buy " + sp(pct(don.value, P)) + ".",
      now: "As his own platform shrinks (" + Math.round((tdu.from - tdu.to) / tdu.from * 100) + "% fewer mobile daily users in a year), a concrete ask gives people a reason to pass a post on." },
    { h: "Speak to a group directly, not in a template", big: direct.length ? sp(pct(direct[0].value, P)) : "", bl: direct.length ? "likes for direct appeals to " + LABEL.group[direct[0].key].toLowerCase() : "",
      p: direct.length ? "Leaving endorsements out, posts to " + direct.map(function (r) { return LABEL.group[r.key].toLowerCase(); }).join(", ") +
         " drew more likes than his typical post" + (direct.some(function (r) { return r.small; }) ? " (small samples, under 100 posts each)" : "") + "." +
         (direct.every(function (r) { var w = one("group|" + P + "|" + r.key); return w && w.vs_all === "below"; })
           ? " Counting endorsement templates, the same groups fall below it." : "") : "",
      now: "Name one group per post and speak to it in its own terms, rather than listing groups in a template." },
    { h: "Whole parts of his coalition go unaddressed", big: fmt(gains2), bl: "of " + fmt(st) + " second-term posts named Hispanic, young or Black Americans",
      p: "Suburbs come up in " + fmt(sub.posts) + " of his posts in all, " + sub2020 + " of them in 2020. The groups that moved to him in 2024, and the suburban middle, are the ones he rarely names.",
      now: "Under-30s are " + young["TikTok"] + "% of TikTok's regular news readers and " + young["Truth Social"] + "% of Truth Social's (Pew, 2025). To reach them, a post has to travel beyond his own platform." }
  ];
  document.getElementById("lessons-grid").innerHTML = lessons.map(function (l, i) {
    return '<article class="lesson"><span class="n"><i></i>Lesson ' + (i + 1) + "</span><h3>" + l.h + "</h3>" +
      (l.big ? '<div class="big">' + l.big + '</div><p class="big-l">' + l.bl + "</p>" : "") + "<p>" + l.p + "</p>" +
      '<p class="now"><b>In 2026</b>' + l.now + "</p></article>";
  }).join("");

  // ---------- Hero: the content finding ----------
  var li = document.createElement("li");
  li.innerHTML = "<span><b>Contrast wins; courtesy and endorsements lag.</b> In his second term, combative posts drew " + abs(pct(comb.value, P)) +
    " more likes than his typical post, warm posts " + abs(pct(warm.value, P)) + " fewer and endorsements " + abs(pct(endo.value, P)) +
    " fewer, though endorsements made up " + Math.round(endo.share_pct) + "% of his posts.</span>";
  K.findings.insertBefore(li, K.findings.children[1]);
  var tiles = document.getElementById("hero-tiles");
  tiles.removeChild(tiles.lastElementChild); // the "4% use Truth Social" tile; finding 5 keeps that point
  var tile = document.createElement("div"); tile.className = "tile";
  tile.innerHTML = '<div class="value">' + sp(pct(comb.value, P)) + '</div><div class="label">likes for <b>combative posts</b> against his typical post in his second term; warm posts ' +
    sp(pct(warm.value, P)) + "</div>";
  tiles.insertBefore(tile, tiles.children[1]);

  // ---------- 8. What is in, what is out ----------
  var cl = D.clean, tg = D.tagged;
  document.getElementById("inout").innerHTML =
    "<div><h3>In</h3><ul>" +
    "<li><b>Both supplied files:</b> " + fmt(cl.twitter_rows) + " tweets and " + fmt(cl.truth_rows) + " Truth Social posts.</li>" +
    "<li><b>" + fmt(cl.own_with_words) + " of his own posts with words</b>; " + fmt(tg.main + tg.second_term) + " tagged, including every post from his second term.</li>" +
    "<li><b>Quote posts</b> (" + fmt(cl.quote_posts) + " on Truth Social): his comment only.</li>" +
    "<li><b>Outside data:</b> Pew Research Center, AP VoteCast, Reuters Institute, Similarweb.</li></ul></div>" +
    "<div><h3>Out, and why</h3><ul>" +
    "<li><b>" + fmt(cl.reposts) + " reposts</b> (" + fmt(cl.retweets) + " retweets, " + fmt(cl.retruths) + " ReTruths): not his words, and almost no likes.</li>" +
    "<li><b>Twitter before 16 June 2015</b> from the scores: a personal account with a small audience, before his campaign.</li>" +
    "<li><b>Posts with no words</b> (" + fmt(cl.no_text) + " assumed images or video, plus link-only posts): nothing to tag.</li>" +
    "<li><b>The supplied Truth Social tags:</b> a third are \"Other\" and the method is not stated, so used only as a cross-check.</li>" +
    "<li><b>May to November 2026:</b> not in the supplied file.</li></ul></div>";

  // ---------- 7. Explorer (posts.js loads after the page) ----------
  window.addEventListener("DOMContentLoaded", function () {
    var POSTS = window.POSTS || [];
    var st8 = { plat: "all", sort: "score", theme: "", reg: "", q: "", page: 0 };
    var PER = 8;
    document.getElementById("ex-total").textContent = fmt(POSTS.length);
    function opt(sel, label, map) {
      sel.innerHTML = '<option value="">' + label + "</option>" + Object.keys(map).map(function (k) { return '<option value="' + k + '">' + map[k] + "</option>"; }).join("");
    }
    opt(document.getElementById("ex-theme"), "All topics", LABEL.theme);
    opt(document.getElementById("ex-register"), "All tones", LABEL.register);
    function draw() {
      var q = st8.q.toLowerCase();
      var list = POSTS.filter(function (p) {
        return (st8.plat === "all" || p[0] === +st8.plat) && (!st8.theme || p[4] === st8.theme) && (!st8.reg || p[5] === st8.reg) &&
               (!q || p[7].toLowerCase().indexOf(q) > -1);
      });
      var key = { score: function (a, b) { return b[3] - a[3]; }, likes: function (a, b) { return b[2] - a[2]; },
                  newest: function (a, b) { return a[1] < b[1] ? 1 : -1; }, low: function (a, b) { return a[3] - b[3]; } }[st8.sort];
      list.sort(key);
      var pages = Math.max(1, Math.ceil(list.length / PER));
      st8.page = Math.min(st8.page, pages - 1);
      document.getElementById("ex-count").textContent = fmt(list.length) + " posts match";
      document.getElementById("ex-feed").innerHTML = list.slice(st8.page * PER, st8.page * PER + PER).map(function (p) {
        return '<div class="post"><span class="meta">' + (p[0] ? "Truth Social" : "Twitter") + " · " + day(p[1]) + "</span>" +
          '<p class="txt">' + esc(p[7]) + "</p>" +
          '<div class="stats"><span><b>' + fmt(p[2]) + "</b> likes</span><span><b>" + fmt(p[3], 1) + "×</b> his typical post</span>" +
          '<span class="tag">' + (LABEL.theme[p[4]] || p[4]) + '</span><span class="tag">' + (LABEL.register[p[5]] || p[5]) + "</span></div></div>";
      }).join("") || '<p class="note">No posts match.</p>';
      document.getElementById("ex-page").textContent = "Page " + (st8.page + 1) + " of " + fmt(pages);
      document.getElementById("ex-prev").disabled = st8.page === 0;
      document.getElementById("ex-next").disabled = st8.page >= pages - 1;
    }
    pills(document.getElementById("ex-platform"), [["all", "All"], ["0", "Twitter"], ["1", "Truth Social"]], "all", function (v) { st8.plat = v; st8.page = 0; draw(); });
    pills(document.getElementById("ex-sort"), [["score", "Most above typical"], ["likes", "Most likes"], ["newest", "Newest"], ["low", "Most below typical"]], "score",
          function (v) { st8.sort = v; st8.page = 0; draw(); });
    document.getElementById("ex-theme").addEventListener("change", function (e) { st8.theme = e.target.value; st8.page = 0; draw(); });
    document.getElementById("ex-register").addEventListener("change", function (e) { st8.reg = e.target.value; st8.page = 0; draw(); });
    var t; document.getElementById("ex-q").addEventListener("input", function (e) { clearTimeout(t); t = setTimeout(function () { st8.q = e.target.value; st8.page = 0; draw(); }, 200); });
    document.getElementById("ex-prev").addEventListener("click", function () { st8.page--; draw(); });
    document.getElementById("ex-next").addEventListener("click", function () { st8.page++; draw(); });
    draw();
  });
})();
