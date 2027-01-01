"use strict";
const view = document.getElementById("view"), $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// 문제 글의 ``` 로 감싼 부분은 코드 상자로 보여 준다. 목록에서는 코드를 뺀 글만 쓴다
const CODE = /\s*```\w*\n([\s\S]*?)\n?```\s*/g;
const stem = s => esc(s).replace(CODE, (_, c) => `<pre class="code" tabindex="0">${c}</pre>`);
const brief = s => esc(s).replace(CODE, " ");
const codeOnly = s => [...esc(s).matchAll(CODE)].map(m => `<pre class="code" tabindex="0">${m[1]}</pre>`).join("");
const day = s => s ? `${+s.slice(5, 7)}월 ${+s.slice(8, 10)}일` : "";
const fullDay = s => s ? `${s.slice(0, 4)}년 ${day(s)}` : "";
const span = e => e.start === e.end ? fullDay(e.start) : `${fullDay(e.start)} ~ ${day(e.end)}`;
const near = (e, today) => { const y = s => s.slice(0, 4) === today.slice(0, 4) ? day(s) : fullDay(s); return e.start === e.end ? y(e.start) : `${y(e.start)} ~ ${e.start.slice(0, 7) === e.end.slice(0, 7) ? `${+e.end.slice(8)}일` : day(e.end)}`; };
const diff = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
const dday = n => n > 0 ? `D-${n}` : n === 0 ? "D-Day" : "지난 시험";
let exams = [], current = localStorage.getItem("exam"), timer = null, viewNo = 0, keyHandler = null;

async function api(path, method = "GET", body) {
  let r;
  try { r = await fetch("/api" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body && JSON.stringify(body) }); }
  catch { throw new Error("서버에 연결하지 못했습니다. 프로그램이 켜져 있는지 확인하세요"); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "입력한 값을 확인하세요");
  return d;
}
let toastT;
function toast(m) { const t = $("#toast"); t.textContent = m; t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => t.hidden = true, 3500); }
// 버튼 하나에 동작 하나. 두 번 눌리지 않게 막고 오류는 알려 준다
function on(sel, fn, ev = "click") {
  $$(sel, view).forEach(el => el.addEventListener(ev, async e => {
    if (ev === "submit") e.preventDefault();
    const b = el.tagName === "BUTTON" ? el : null;
    if (b) b.disabled = true;
    try { await fn(el, e); } catch (x) { toast(x.message); } finally { if (b) b.disabled = false; }
  }));
}
const draftKey = s => `draft${s.id}@${s.started_at}`;   // 번호가 다시 쓰여도 옛 답과 섞이지 않는다
const go = h => location.hash === h ? render() : location.hash = h;

async function loadExams() {
  exams = await api("/exams");
  if (!exams.some(e => e.jm_cd === current)) current = exams[0]?.jm_cd || null;
  current ? localStorage.setItem("exam", current) : localStorage.removeItem("exam");
  $(".switch").hidden = !exams.length;
  $("#exam-select").innerHTML = exams.map(e => `<option value="${esc(e.jm_cd)}" ${e.jm_cd === current ? "selected" : ""}>${esc(e.name)}</option>`).join("");
}
const noExam = `<div class="card empty"><p>준비할 시험을 먼저 골라 주세요. Q-net 종목 613개에서 찾을 수 있습니다.</p><a class="button" href="#/find">시험 찾기</a></div>`;
const head = (t, p = "", right = "") => `<div class="head"><div><h1>${esc(t)}</h1>${p ? `<p>${p}</p>` : ""}</div>${right}</div>`;

/* ---------- 오늘 ---------- */
const tens = list => Array.from({ length: Math.ceil(list.length / 10) }, (_, i) => `<span>${list.slice(i * 10, i * 10 + 10).map(c => `<i class="${c}"></i>`).join("")}</span>`).join("");
function sheet(subjects) {
  return `<div class="sheet">${subjects.map(s => `<div><b>${esc(s.name)}</b><span class="marks" aria-hidden="true">${tens(s.marks.map(m => m === null ? "" : m ? "r" : "w"))}</span><span class="n"><b>${s.right}</b> / ${s.total}</span></div>`).join("")}</div>
  <div class="legend marks"><span><i class="r"></i>맞힘</span><span><i class="w"></i>틀림</span><span><i></i>안 풂</span></div>`;
}
async function today() {
  if (!current) return head("오늘") + noExam;
  const o = await api(`/exams/${current}/overview`), e = o.exam, left = e.exam_date ? diff(o.today, e.exam_date) : null;
  const p = o.plan.find(x => x.day === o.today);
  const html = head(o.qual.name, esc(e.stage) + " 준비", left === null ? `<a class="button secondary" href="#/mine">시험일 정하기</a>` : `<div class="dday"><b>${dday(left)}</b><span>${fullDay(e.exam_date)}</span></div>`) +
    (o.open_mock ? `<p class="note">풀던 모의고사가 있습니다. <a href="#/session/${o.open_mock}">이어서 풀기</a></p>` : "") +
    (!p && o.plan[0]?.day > o.today ? `<p class="note">학습 계획은 ${day(o.plan[0].day)}에 시작합니다. 먼저 풀어 봐도 됩니다.</p>` : "") +
    `<div class="todo">
      <div class="card main"><div class="muted">${p ? `오늘 계획 · ${esc(p.phase)}` : "이어서 풀기"}</div><h2>${p ? esc(p.subjects.join(", ") || p.task) : "안 푼 문제부터"}</h2>
        <p class="figure"><b>${o.solved_today}</b><span>/ ${e.daily}문제</span></p><p class="muted">오늘 푼 문제</p>
        <div class="bar between"><button data-start="practice" data-count="${e.daily}" ${p?.subjects.length === 1 && o.subjects.some(s => s.name === p.subjects[0]) ? `data-subject="${esc(p.subjects[0])}"` : ""} ${o.questions ? "" : "disabled"}>${o.practical?.drawing && p?.subjects[0] === o.practical.drawing ? "도면 과제 시작" : o.solved_today >= e.daily ? `${e.daily}문제 더 풀기` : `${e.daily}문제 풀기`}</button>${p ? `<label class="bar"><input type="checkbox" class="fill" id="done" ${p.done ? "checked" : ""}>오늘 계획 끝냄</label>` : ""}</div></div>
      <div class="card side"><div><h2>오답 복습</h2><p>${o.review_due ? `오늘 다시 볼 문제 ${o.review_due}개` : o.review_waiting ? `오늘은 없음, ${o.review_waiting}개 대기` : "틀린 문제가 모이는 곳"}</p></div><button class="secondary" data-start="review" data-count="50" ${o.review_due ? "" : "disabled"}>복습</button></div>
      <div class="card side"><div><h2>모의고사</h2><p>${o.mocks[0] ? `최근 ${o.mocks[0].score}점, ${o.mocks[0].passed ? "합격선 통과" : "합격선 미달"}` : o.practical ? `필답형 ${o.practical.minutes}분, 스스로 채점` : "실제 시험과 같은 시간"}</p></div><button class="secondary" data-start="mock" ${o.questions ? "" : "disabled"}>응시</button></div>
    </div>
    <section><h2>내 답안지</h2>${o.subjects.length ? sheet(o.subjects) : `<div class="card empty"><p>이 시험은 아직 문제가 없습니다. 가지고 있는 문제를 넣으면 풀이와 복습이 시작됩니다.</p><a class="button" href="#/bank">문제 넣기</a></div>`}</section>
    <section><h2>다가오는 일정</h2>${o.schedule_stale ? `<p class="note">Q-net에 연결하지 못했습니다. 저장해 둔 일정이 있으면 그것을 보여 줍니다.</p>` : ""}${o.upcoming.length ? `<div class="rows dates">${o.upcoming.slice(0, 6).map(u => `<div><span class="chip ${evClass(u)}">${esc(u.stage)} ${esc(u.kind)}</span><span>${near(u, o.today)}</span><small>${esc(u.round.replace(/^\d{4}년도?\s*(정기\s*)?/, ""))}</small><span class="left">${u.start <= o.today ? "진행 중" : `D-${diff(o.today, u.start)}`}</span></div>`).join("")}</div><p><a href="#/calendar">전체 시험 일정</a></p>` : `<p class="muted">공개된 다음 일정이 없습니다. 새 회차가 공고되면 여기에 나옵니다.</p>`}</section>`;
  return [html, () => {
    starters();
    on("#done", async el => { try { await api(`/exams/${current}/plan-done`, "POST", { day: o.today, done: el.checked }); } catch (x) { el.checked = !el.checked; throw x; } }, "change");
  }];
}
function starters() {
  on("[data-start]", async b => {
    const s = await api("/sessions", "POST", { jm_cd: current, mode: b.dataset.start, subject: b.dataset.subject || null, count: +b.dataset.count || 20 });
    go("#/session/" + s.id);
  });
}

/* ---------- 시험 찾기 ---------- */
async function find(_, qs) {
  const q = qs.get("q") || "", grade = qs.get("grade") || "", field = qs.get("field") || "", page = +qs.get("page") || 1;
  const d = await api("/quals?" + new URLSearchParams({ q, grade, field, page }));
  const opt = (v, now, label = v) => `<option value="${esc(v)}" ${v === now ? "selected" : ""}>${esc(label)}</option>`;
  const link = p => "#/find?" + new URLSearchParams({ q, grade, field, page: p });
  const pages = Math.ceil(d.total / d.size);
  return [head("시험 찾기", "Q-net에서 시행하는 국가기술자격과 국가전문자격", `<button class="secondary" id="refresh">목록 갱신</button>`) +
    `<form class="bar" id="f"><input type="search" name="q" value="${esc(q)}" placeholder="종목 이름" aria-label="종목 이름">
      <select name="grade" aria-label="등급">${opt("", grade, "전체 등급")}${["기술사", "기능장", "기사", "산업기사", "기능사", "서비스", "전문자격"].map(g => opt(g, grade)).join("")}</select>
      <select name="field" aria-label="분야">${opt("", field, "전체 분야")}${d.fields.map(f => opt(f, field)).join("")}</select><button>찾기</button></form>
    <p class="muted">${d.total}개 종목</p>
    ${d.items.length ? `<div class="rows">${d.items.map(i => `<a class="row find" href="#/qual/${esc(i.jm_cd)}"><span>${esc(i.name)}</span><small>${i.kind === "국가전문자격" ? "전문자격" : esc(i.grade)}</small><small>${esc([...new Set([i.field, i.subfield].filter(Boolean))].join(" · "))}</small><span class="bar">${i.questions ? `<span class="tag">문제 ${i.questions}</span>` : ""}${i.mine ? `<span class="tag ok">준비 중</span>` : ""}</span></a>`).join("")}</div>` : `<div class="card empty">맞는 종목이 없습니다. 이름을 줄이거나 등급을 전체로 바꿔 보세요.</div>`}
    ${pages > 1 ? `<p class="bar">${page > 1 ? `<a class="button secondary" href="${esc(link(page - 1))}">이전</a>` : ""}<span class="muted">${page} / ${pages}</span>${page < pages ? `<a class="button secondary" href="${esc(link(page + 1))}">다음</a>` : ""}</p>` : ""}`, () => {
    on("#f", el => go("#/find?" + new URLSearchParams(new FormData(el))), "submit");
    on("#f select", el => el.form.requestSubmit(), "change");
    on("#refresh", async () => { const r = await api("/quals/refresh", "POST"); toast(`종목 ${r.count}개를 갱신했습니다`); render(); });
  }];
}
const cell = (r, stage, kind) => { const e = r.events.find(x => x.stage === stage && x.kind === kind); return e ? span(e) : "-"; };
async function qual([code]) {
  const d = await api("/quals/" + encodeURIComponent(code)), q = d.qual, w = d.info.written, rounds = d.schedule.data || [];
  const live = rounds.filter(r => r.events.some(e => e.end >= d.today)), old = rounds.filter(r => !live.includes(r));
  const table = rs => `<div class="scroll"><table><tr><th>회차</th><th>구분</th><th>원서접수</th><th>시험</th><th>합격 발표</th></tr>${rs.map(r => [...new Set(r.events.map(e => e.stage))].map((s, n) => `<tr><td>${n ? "" : esc(r.name)}</td><td>${esc(s)}</td><td>${cell(r, s, "접수")}</td><td>${cell(r, s, "시험")}</td><td>${cell(r, s, "발표")}</td></tr>`).join("")).join("")}</table></div>`;
  const facts = [w.subjects.length && ["필기 과목", w.subjects.join(", ")], w.per_subject && ["문항", `과목당 ${w.per_subject}문항`], w.total && ["문항", `${w.total}문항`],
    w.minutes_per_subject ? ["시간", `과목당 ${w.minutes_per_subject}분`] : w.minutes && ["시간", `${w.minutes}분`], w.subject_floor && ["합격", `과목당 ${w.subject_floor}점, 평균 ${w.average}점 이상`], d.practical && ["실기", `필답형 ${d.practical.minutes}분 ${d.practical.points}점${d.practical.drawing ? `, 작업형 도면 ${d.practical.drawing_minutes}분 ${d.practical.drawing_points}점, 합계` : ","} 60점 이상`], d.info.data?.fee && ["수수료(원)", d.info.data.fee.replace(/\d{4,}/g, n => (+n).toLocaleString())]].filter(Boolean);
  return [head(q.name, esc([q.kind, q.kind === "국가전문자격" ? "" : q.grade, q.subfield].filter(Boolean).join(" · ")), `<div class="bar">${q.has_practical ? (q.mine_practical ? `<button class="secondary" data-use="P">실기 공부하기</button>` : `<button class="secondary" data-add="P">실기 넣기</button>`) : ""}${q.mine ? `<button data-use="">${q.has_practical ? "필기 공부하기" : "이 시험 공부하기"}</button>` : `<button data-add="">${q.has_practical ? "필기 넣기" : "내 시험에 넣기"}</button>`}</div>`) +
    (d.schedule.stale || d.info.stale ? `<p class="note">Q-net에 연결하지 못했습니다. 저장해 둔 내용이 있으면 그것을 보여 줍니다.</p>` : "") +
    (facts.length ? `<dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : "") +
    (d.info.criteria ? `<p class="note">${+d.info.criteria.from.slice(0, 4)}년부터 바뀐 출제기준(${esc(d.info.criteria.from)} ~ ${esc(d.info.criteria.to)})의 필기 구성입니다. 아래 종목 안내는 Q-net이 바꾸기 전 글이라 과목이 다를 수 있습니다.</p>` : "") +
    `<section><h2>시험 일정</h2>${live.length ? table(live) : `<p class="muted">공개된 다음 일정이 없습니다. 새 회차가 공고되면 여기에 나옵니다.</p>`}${old.length ? `<details><summary>지난 회차 ${old.length}개</summary>${table(old)}</details>` : ""}</section>
    <section><h2>종목 안내</h2>${(d.info.data?.sections || []).map(s => `<details><summary>${esc(s.title)}</summary><p class="pre">${esc(s.text)}</p></details>`).join("") || `<p class="muted">Q-net이 제공하는 안내가 없습니다.</p>`}</section>`, () => {
    on("[data-add]", async b => { const key = q.jm_cd + b.dataset.add; await api("/exams/" + key, "PUT", b.dataset.add ? { daily: 5 } : {}); current = key; localStorage.setItem("exam", current); toast("내 시험에 넣었습니다. 시험일을 정해 주세요"); go("#/mine"); });
    on("[data-use]", b => { current = q.jm_cd + b.dataset.use; localStorage.setItem("exam", current); go("#/today"); });
  }];
}

/* ---------- 시험 일정 ---------- */
const calPick = { month: "", scope: "", grade: "", q: "", pass: false, always: true };   // 다른 화면에 다녀와도 고른 것이 남는다
const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shift = (s, n) => { const [y, m, d] = s.split("-").map(Number); return isoDay(new Date(y, m - 1, d + n)); };
const second = e => !["필기", "1차"].includes(e.stage);   // 실기·면접·2차·3차
const evClass = e => `ev ${second(e) ? "p" : ""} ${e.kind === "시험" ? "test" : e.kind === "발표" ? "pass" : ""}`;
const mmdd = s => `${+s.slice(5, 7)}.${+s.slice(8, 10)}`;
async function calendar() {
  let d = await api("/calendar"), groups = [];
  const c = calPick, mineCodes = new Set(exams.map(e => e.jm_cd.replace(/P$/, "")));
  c.month ||= d.today.slice(0, 7);
  if (c.scope && !mineCodes.size) c.scope = "";
  const fits = code => { const q = d.quals[code]; return (!c.scope || mineCodes.has(code)) && (!c.grade || q.grade === c.grade) && c.q.toLowerCase().split(/\s+/).every(w => q.name.toLowerCase().includes(w)); };
  const links = codes => `<div class="names-list">${codes.map(x => `<a href="#/qual/${esc(x)}">${esc(d.quals[x].name)}</a>`).join("")}</div>`;
  const shown = () => d.events.filter(e => (c.pass || e.kind !== "발표") && (c.always || !e.round.startsWith("상시"))).map(e => ({ ...e, codes: e.codes.filter(fits) })).filter(e => e.codes.length);
  const title = g => c.scope || c.q && g.codes.size <= 3 ? [...g.codes].map(x => d.quals[x].name).join(", ") : g.rounds.map(r => r.round).join(", ");
  function draw() {
    const [y, m] = c.month.split("-").map(Number), first = isoDay(new Date(y, m - 1, 1)), last = isoDay(new Date(y, m, 0));
    const from = shift(first, -new Date(y, m - 1, 1).getDay()), by = new Map();
    for (const e of shown()) {   // 단계와 날짜가 같은 회차는 막대 하나로
      const k = [e.start, e.end, e.stage, e.kind].join();
      if (!by.has(k)) by.set(k, { ...e, rounds: [], codes: new Set() });
      by.get(k).rounds.push(e); e.codes.forEach(x => by.get(k).codes.add(x));
    }
    groups = [...by.values()].sort((a, b) => a.start.localeCompare(b.start) || b.end.localeCompare(a.end));
    const star = g => !c.scope && [...g.codes].some(x => mineCodes.has(x)) ? "★ " : "";
    const text = g => `${star(g)}${g.stage} ${g.kind} · ${title(g)}`;
    const weeks = [];
    for (let w = from; w <= last; w = shift(w, 7)) {
      const end = shift(w, 6);
      weeks.push(`<div class="week">${[0, 1, 2, 3, 4, 5, 6].map(i => { const x = shift(w, i); return `<div class="d ${x < first || x > last ? "out" : ""} ${x === d.today ? "now" : ""}" style="grid-column:${i + 1}"><b>${+x.slice(8)}</b></div>`; }).join("")}${groups.map((g, i) => {
        if (g.start > end || g.end < w) return "";
        const a = Math.max(0, diff(w, g.start)), b = Math.min(6, diff(w, g.end));
        return `<button type="button" class="${evClass(g)} ${g.start < w ? "from" : ""} ${g.end > end ? "to" : ""} ${a === b ? "one" : ""}" style="grid-column:${a + 1}/${b + 2}" data-ev="${i}" title="${esc(`${text(g)} (${mmdd(g.start)}~${mmdd(g.end)}, ${g.codes.size}종목)`)}">${esc(text(g))}</button>`;
      }).join("")}</div>`);
    }
    const inMonth = groups.map((g, i) => [g, i]).filter(([g]) => g.start <= last && g.end >= first);
    const none = d.empty.filter(fits), count = new Set(inMonth.flatMap(([g]) => [...g.codes])).size;
    $("#cal").innerHTML = `<div class="bar between"><div class="bar cal-nav"><button type="button" class="secondary" data-move="-1" aria-label="이전 달">‹</button><h2 aria-live="polite">${y}년 ${m}월</h2><button type="button" class="secondary" data-move="1" aria-label="다음 달">›</button><button type="button" class="secondary" data-move="0">오늘</button></div><span class="muted">이 달에 일정이 있는 종목 ${count}개</span></div>
      <div class="legend" style="margin:16px 0 8px"><span class="chip ev">필기 접수</span><span class="chip ev test">필기 시험</span><span class="chip ev p">실기 접수</span><span class="chip ev p test">실기 시험</span><span>1차는 필기 색, 2차 · 3차 · 면접은 실기 색입니다${mineCodes.size && !c.scope ? ". ★ 내 시험이 들어 있는 일정" : ""}</span></div>
      ${inMonth.length ? "" : `<p class="note">이 달에는 조건에 맞는 일정이 없습니다.</p>`}
      <div class="cal"><div class="week names">${[..."일월화수목금토"].map(x => `<span>${x}</span>`).join("")}</div>${weeks.join("")}</div>
      <div class="agenda">${inMonth.map(([g, i]) => `<button type="button" data-ev="${i}"><span class="chip ${evClass(g)}">${esc(g.stage)} ${esc(g.kind)}</span><span>${g.start === g.end ? mmdd(g.start) : `${mmdd(g.start)} ~ ${mmdd(g.end)}`}<small>${star(g)}${esc(title(g))} · ${g.codes.size}종목</small></span></button>`).join("")}</div>
      ${none.length ? `<section><details ${c.q || c.scope ? "open" : ""}><summary>공단이 아직 일정을 공개하지 않은 종목 ${none.length}개</summary>${links(none)}</details></section>` : ""}`;
    $$("[data-move]", view).forEach(b => b.onclick = () => { const n = +b.dataset.move; c.month = n ? isoDay(new Date(y, m - 1 + n, 1)).slice(0, 7) : d.today.slice(0, 7); draw(); $(`[data-move="${n}"]`).focus(); });
    $$("[data-ev]", view).forEach(b => b.onclick = () => open(groups[+b.dataset.ev]));
  }
  const few = codes => esc(codes.length > 2 ? `${codes.length}종목만` : codes.map(x => d.quals[x].name).join(", "));
  function open(g) {
    const box = $("#cal-box");
    box.innerHTML = `<div class="bar between"><h2 style="margin:0"><span class="chip ${evClass(g)}">${esc(g.stage)} ${esc(g.kind)}</span> ${span(g)}</h2><button type="button" class="secondary" id="close">닫기</button></div>${g.rounds.map(r => {
      const all = d.events.filter(e => e.round === r.round && e.codes.some(x => r.codes.includes(x)));
      return `<section><h2>${esc(r.round)} · ${r.codes.length}종목</h2><div class="rows">${all.map(e => `<div><span class="chip ${evClass(e)}">${esc(e.stage)} ${esc(e.kind)}</span><span>${span(e)}${r.codes.every(x => e.codes.includes(x)) ? "" : ` <span class="muted">(${few(r.codes.filter(x => e.codes.includes(x)))})</span>`}</span></div>`).join("")}</div>${links(r.codes)}</section>`;
    }).join("")}`;
    $("#close").onclick = () => box.close();
    $$("a", box).forEach(a => a.onclick = () => box.close());
    box.showModal(); box.scrollTop = 0;
  }
  const grades = ["기술사", "기능장", "기사", "산업기사", "기능사", "서비스", "전문자격"];
  const sync = s => {
    if (!$("#sync")) return;
    $("#sync").innerHTML = s.running ? `<p class="note">전체 종목의 일정을 Q-net에서 받고 있습니다. ${s.total}건 가운데 ${s.done}건</p>` : d.waiting.length ? `<p class="note">${d.waiting.length}개 종목의 일정을 받지 못했습니다. 일정 갱신을 눌러 다시 받아 주세요.</p>` : s.failed ? `<p class="note">${s.failed}건은 새로 받지 못해 전에 받은 일정을 보여 줍니다.</p>` : "";
    $("#sync-now").disabled = s.running;
  };
  const watch = s => {
    sync(s); clearInterval(timer);
    if (!s.running) return;
    const my = viewNo;
    timer = setInterval(async () => {
      try {
        const now = await api("/calendar/sync");
        if (my !== viewNo) return;
        if (!now.running) { clearInterval(timer); const fresh = await api("/calendar"); if (my !== viewNo) return; d = fresh; draw(); }
        sync(now);
      } catch { /* 다음 차례에 다시 묻는다 */ }
    }, 2000);
  };
  return [head("시험 일정", `Q-net 전체 ${Object.keys(d.quals).length}개 종목의 접수 · 필기 · 실기 일정`, `<button class="secondary" id="sync-now">일정 갱신</button>`) + `<div id="sync" role="status"></div>
    <form class="bar cal-filter" id="f"><select name="scope" aria-label="범위"><option value="">전체 시험</option><option value="mine" ${c.scope ? "selected" : ""} ${mineCodes.size ? "" : "disabled"}>내 시험만</option></select>
      <select name="grade" aria-label="등급"><option value="">전체 등급</option>${grades.map(g => `<option ${g === c.grade ? "selected" : ""}>${g}</option>`).join("")}</select>
      <input type="search" name="q" value="${esc(c.q)}" placeholder="종목 이름" aria-label="종목 이름">
      <label><input type="checkbox" name="always" ${c.always ? "checked" : ""}> 상시 시험</label><label><input type="checkbox" name="pass" ${c.pass ? "checked" : ""}> 합격 발표</label></form>
    <div id="cal"></div><dialog id="cal-box" aria-label="일정 자세히"></dialog>`, () => {
    const pick = () => { const f = $("#f"); Object.assign(c, { scope: f.scope.value, grade: f.grade.value, q: f.q.value.trim(), always: f.always.checked, pass: f.pass.checked }); draw(); };
    $("#f").oninput = pick; $("#f").onsubmit = e => { e.preventDefault(); pick(); };
    $("#sync-now").onclick = async () => { try { watch(await api("/calendar/sync?everything=true", "POST")); } catch (x) { toast(x.message); } };
    $("#cal-box").onclick = e => { if (e.target.id === "cal-box") e.target.close(); };
    draw();
    const my = viewNo;
    api("/calendar/sync", "POST").then(s => { if (my === viewNo) watch(s); }).catch(x => toast(x.message));   // 없거나 일주일 지난 것만 받는다
  }];
}

/* ---------- 내 시험 설정 ---------- */
async function mine() {
  if (!current) return head("내 시험 설정") + noExam;
  const o = await api(`/exams/${current}/overview`), e = o.exam;
  const prac = current.endsWith("P"), tests = o.upcoming.filter(u => u.kind === "시험" && (prac || !o.has_practical || u.stage !== "실기"));
  const stages = prac ? ["실기"] : [...new Set(["필기", ...tests.map(t => t.stage), e.stage])];
  const other = prac || !o.has_practical ? "" : exams.some(x => x.jm_cd === current + "P") ? "" : `<p class="bar"><button class="secondary" id="practical">실기도 준비하기</button><span class="muted">필기와 따로 시험일과 계획을 둡니다</span></p>`;
  return [head(o.qual.name + (prac ? " 실기" : ""), "시험일을 정하면 학습 계획이 만들어집니다") + `<form id="f" class="card form">
    <div class="field"><label for="stage">준비하는 시험</label><select id="stage" name="stage">${stages.map(s => `<option ${s === e.stage ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></div>
    <div class="field"><label for="exam_date">시험일</label><input type="date" id="exam_date" name="exam_date" value="${esc(e.exam_date)}">
      ${tests.length ? `<div class="bar">${tests.slice(0, 5).map(t => `<button type="button" class="secondary pick" data-date="${t.start}" data-stage="${esc(t.stage)}">${esc(t.stage)} ${near(t, o.today)}</button>`).join("")}</div>` : `<small>공개된 다음 시험일이 없습니다. 예정일을 직접 넣어도 됩니다.</small>`}</div>
    <div class="pair"><div class="field"><label for="plan_start">계획 시작일</label><input type="date" id="plan_start" name="plan_start" value="${esc(e.plan_start)}"></div>
    <div class="field"><label for="daily">하루에 풀 문제 수</label><input type="number" id="daily" name="daily" min="5" max="200" value="${e.daily}" required></div></div>
    <div class="field"><label for="subjects">과목 (한 줄에 하나)</label><textarea id="subjects" name="subjects">${esc(e.subjects.join("\n"))}</textarea><small>문제 은행의 과목 이름과 같아야 계획과 문제가 이어집니다.</small></div>
    <div class="bar between"><button>저장</button><button type="button" class="link" id="remove">내 시험에서 빼기</button></div></form>${other}`, () => {
    on("#practical", async () => { await api(`/exams/${current}P`, "PUT", { daily: 5 }); current += "P"; localStorage.setItem("exam", current); toast("실기를 넣었습니다. 시험일을 정해 주세요"); render(); });
    on("[data-date]", b => { $("#exam_date").value = b.dataset.date; $("#stage").value = b.dataset.stage; });
    on("#f", async el => {
      const f = new FormData(el);
      await api("/exams/" + current, "PUT", { stage: f.get("stage"), exam_date: f.get("exam_date") || null, daily: +f.get("daily"), plan_start: f.get("plan_start") !== e.plan_start && f.get("plan_start") || null, subjects: f.get("subjects").split("\n") });
      toast("저장했습니다"); go(f.get("exam_date") ? "#/plan" : "#/today");
    }, "submit");
    on("#remove", async () => { await api("/exams/" + current, "DELETE"); toast("내 시험에서 뺐습니다. 푼 기록은 남아 있습니다"); go("#/find"); });
  }];
}

/* ---------- 학습 계획 ---------- */
async function plan() {
  if (!current) return head("학습 계획") + noExam;
  const o = await api(`/exams/${current}/overview`), p = o.plan;
  if (!p.length) return head("학습 계획") + `<div class="card empty"><p>${o.exam.exam_date ? "시험일이 오늘이거나 지났습니다. 다음 시험일을 정해 주세요." : "시험일을 정하면 그날까지의 계획을 날짜별로 짜 드립니다."}</p><a class="button" href="#/mine">시험일 정하기</a></div>`;
  const past = p.filter(x => x.day < o.today), next = p.filter(x => x.day >= o.today);
  const stages = list => list.reduce((out, x) => {   // 필답형과 도면은 번갈아 나오므로 한 단계로 본다
    const key = /학습|도면 연습/.test(x.phase) ? "학습" : x.phase, last = out.at(-1);
    last?.key === key ? last.days.push(x) : out.push({ key, days: [x] });
    return out;
  }, []);
  const row = x => `<label class="${x.day === o.today ? "today" : ""}"><input type="checkbox" class="fill" data-day="${x.day}" ${x.done ? "checked" : ""}><span class="when">${x.day === o.today ? "오늘" : day(x.day)} <small>${"일월화수목금토"[new Date(x.day + "T00:00").getDay()]}</small></span><span>${esc(x.subjects.join(", ") || x.task)}</span><small>${x.subjects.length ? esc(x.task) : ""}</small></label>`;
  const block = list => stages(list).map(g => `<section><div class="bar between stage"><h2>${esc([...new Set(g.days.map(x => x.phase))].join(" · "))}</h2><span class="muted">${g.days.length > 1 ? `${day(g.days[0].day)} ~ ${day(g.days.at(-1).day)}, ` : ""}${g.days.length}일</span></div><div class="rows plan">${g.days.map(row).join("")}</div></section>`).join("");
  return [head("학습 계획", `${esc(o.qual.name)} ${esc(o.exam.stage)}, ${fullDay(o.exam.exam_date)} 시험`, `<div class="dday"><b>${dday(diff(o.today, o.exam.exam_date))}</b><span id="plan-done"></span></div>`) +
    (past.length ? `<details><summary>지난 날 ${past.length}일</summary>${block(past)}</details>` : "") + block(next), () => {
    const count = () => { $("#plan-done").textContent = `${p.length}일 가운데 ${$$("[data-day]:checked", view).length}일 끝냄`; };
    count();
    on("[data-day]", async el => { try { await api(`/exams/${current}/plan-done`, "POST", { day: el.dataset.day, done: el.checked }); count(); } catch (x) { el.checked = !el.checked; throw x; } }, "change");
  }];
}

/* ---------- 문제 풀기 ---------- */
async function solveMenu() {
  if (!current) return head("문제 풀기") + noExam;
  const o = await api(`/exams/${current}/overview`);
  if (!o.questions) return head("문제 풀기", esc(o.qual.name + (o.practical ? " 실기" : ""))) + `<div class="card empty"><p>이 시험은 아직 문제가 없습니다.</p><a class="button" href="#/bank">문제 넣기</a></div>`;
  return [head("문제 풀기", esc(o.qual.name + (o.practical ? " 실기" : ""))) + `<h2>과목별 연습</h2><div class="rows">${[{ name: "", total: o.questions, solved: o.subjects.reduce((a, s) => a + s.solved, 0), right: o.subjects.reduce((a, s) => a + s.right, 0) }, ...o.subjects].map(s => `<div class="subject"><span>${esc(s.name || "전체 과목")}</span><span class="meter" aria-hidden="true"><i style="width:${s.total ? 100 * s.solved / s.total : 0}%"></i></span><small>${s.solved} / ${s.total} 풀이</small><small>${s.solved ? `정답률 ${Math.round(100 * s.right / s.solved)}%` : "기록 없음"}</small><button class="secondary" data-start="practice" data-count="${o.exam.daily}" data-subject="${esc(s.name)}">${o.practical?.drawing === s.name ? "과제 1개 그리기" : `${Math.min(o.exam.daily, s.total)}문제 풀기`}</button></div>`).join("")}</div>
    <section><h2>모의고사 기록</h2>${o.mocks.length ? `<div class="rows">${o.mocks.map(m => `<a class="row" href="#/session/${m.id}"><div>${m.score}점<small>${fullDay(m.at)}, ${m.total}문항 가운데 ${m.right}개 맞힘</small></div><span class="tag ${m.passed ? "ok" : "fail"}">${m.passed ? "합격선 통과" : "합격선 미달"}</span></a>`).join("")}</div>` : `<p class="muted">아직 본 모의고사가 없습니다.</p>`}<p><button data-start="mock">모의고사 응시</button></p></section>`, starters];
}
async function session([id]) {
  const s = await api("/sessions/" + encodeURIComponent(id));
  if (s.finished_at) return result(s);
  const essay = s.questions.some(q => q.model), box = draftKey(s);   // 필답형: 쓴 답은 이 브라우저에만 둔다
  const draft = { text: {}, ...JSON.parse(localStorage.getItem(box) || "{}") }, keep = () => localStorage.setItem(box, JSON.stringify(draft));
  if (essay && s.mode === "mock" && !s.seconds_left) draft.grading = true;
  const qs = s.questions, mock = s.mode === "mock", title = { practice: "연습", review: "오답 복습", mock: "모의고사" }[s.mode];
  let at = Math.max(0, qs.findIndex(q => !q.chosen)), busy = false, ended = false;
  const end = Date.now() + (s.seconds_left || 0) * 1000, my = viewNo;
  async function finish() {
    if (ended) return;
    ended = true;
    try { await api(`/sessions/${s.id}/finish`, "POST"); if (my === viewNo) render(); } catch (e) { ended = false; throw e; }
  }
  const shownModel = q => q.chosen || draft.grading || (!mock && draft.open?.[q.id]);
  const grade = () => { draft.grading = true; keep(); at = 0; draw(); };
  async function choose(n) {
    const q = qs[at];
    if (q.model && !shownModel(q)) return;
    if (busy || ended || n > q.choices.length || (!mock && q.chosen)) return;
    busy = true;
    try {
      const r = await api(`/sessions/${s.id}/answer`, "POST", { question_id: q.id, chosen: n });
      q.chosen = mock ? n : r.chosen;
      if (!mock) Object.assign(q, { answer: r.answer, explanation: r.explanation });
      if (my === viewNo) draw();
    } catch (e) { toast(e.message); } finally { busy = false; }
  }
  const move = n => { if (n >= 0 && n < qs.length) { at = n; draw(); } };
  function draw() {
    const q = qs[at], shown = !mock && q.chosen, writing = mock && essay && !draft.grading, blank = x => writing && x.model ? !draft.text[x.id]?.trim() : !x.chosen, left = qs.filter(blank).length;
    const scroll = $(".omr")?.scrollTop || 0;
    view.innerHTML = head(title, esc(s.name), s.minutes && !draft.grading ? `<div class="dday"><span>남은 시간</span><div class="timer" role="timer"></div></div>` : "") + `<div class="solve"><div>
      <div class="muted">${at + 1} / ${qs.length} · ${esc(q.subject)}</div><div class="stem">${stem(q.stem)}</div>
      ${q.model ? essayBox(q) : q.choices.map((c, i) => { const n = i + 1, cls = shown ? (n === q.answer ? "right" : n === q.chosen ? "wrong" : "") : ""; return `<button class="choice ${q.chosen === n ? "on" : ""} ${cls}" data-n="${n}" ${shown ? "disabled" : ""} aria-pressed="${q.chosen === n}"><span class="bub">${n}</span><span>${esc(c)}</span>${cls ? `<em>${cls === "right" ? "정답" : "내 답"}</em>` : ""}</button>`; }).join("")}
      ${shown && !q.model ? `<div class="explain" role="status"><b>${q.chosen === q.answer ? "맞았습니다" : `틀렸습니다. 정답은 ${q.answer}번입니다`}</b><div>${esc(q.explanation || "해설이 없는 문제입니다")}</div></div>` : ""}
      <div class="bar between"><button class="secondary" id="prev" ${at ? "" : "disabled"}>이전</button>${at < qs.length - 1 ? `<button id="next" class="${mock || shown ? "" : "secondary"}">다음</button>` : ""}</div></div>
      <aside class="omr" aria-label="답안지">${qs.map((x, i) => `<div class="${i === at ? "now" : ""}"><button class="num" data-go="${i}" aria-label="${i + 1}번 문제로">${i + 1}</button>${x.choices.map((_, k) => `<button class="${x.chosen === k + 1 ? "on" : ""}" data-go="${i}" tabindex="-1" aria-hidden="true">${x.model ? "OX"[k] : k + 1}</button>`).join("")}${x.model && draft.text[x.id]?.trim() ? `<span class="muted">씀</span>` : ""}</div>`).join("")}
      <div class="submit"><button id="finish">${mock ? (draft.grading ? "채점 마치기" : "답안 제출") : "마치기"}</button><p class="muted" id="left">${left ? `${draft.grading ? "채점 안 한" : writing ? "안 쓴" : "안 푼"} 문제 ${left}개` : draft.grading ? "모두 채점했습니다" : "모두 풀었습니다"}</p></div></aside></div>`;
    $(".omr").scrollTop = scroll;
    $$(".choice", view).forEach(b => b.onclick = () => choose(+b.dataset.n));
    $$(".grade button", view).forEach(b => b.onclick = () => choose(+b.dataset.n));
    if ($("#essay")) $("#essay").oninput = e => { draft.text[q.id] = e.target.value; keep(); };
    if ($("#open")) $("#open").onclick = () => { draft.open = { ...draft.open, [q.id]: 1 }; keep(); draw(); };
    $$("[data-go]", view).forEach(b => b.onclick = () => move(+b.dataset.go));
    $("#prev").onclick = () => move(at - 1); if ($("#next")) $("#next").onclick = () => move(at + 1);
    on("#finish", async b => {
      const left = qs.filter(blank).length;   // 글을 쓰는 동안 화면을 다시 그리지 않으므로 여기서 다시 센다
      if (mock && left && !b.dataset.sure) { b.dataset.sure = 1; b.textContent = "그래도 제출"; $("#left").textContent = writing ? `안 쓴 문제가 ${left}개 있습니다` : `${draft.grading ? "채점 안 한" : "안 푼"} ${left}문제는 틀린 것으로 채점합니다`; return; }
      if (writing) return grade();
      await finish();
    });
    tick();
  }
  function essayBox(q) {
    const open = shownModel(q);
    return `<div class="field"><label for="essay">내 답</label><textarea id="essay" ${open ? "readonly" : ""} placeholder="${q.subject === "작업형 도면" ? "도면은 종이에 그립니다. 면적 계산이나 설계 의도를 적어 두세요" : /```(c|java|python|bash)\n/.test(q.stem) ? "출력되는 모양 그대로 쓰세요" : "계산 문제는 식과 단위까지 쓰세요"}">${esc(draft.text[q.id])}</textarea></div>` +
      (open ? `<div class="explain"><b>${q.subject === "작업형 도면" ? "채점 항목" : "모범답안"}</b><div class="pre">${esc(q.model)}</div>${q.explanation ? `<p class="muted">${esc(q.explanation)}</p>` : ""}</div>
        <div class="bar grade"><span>스스로 채점</span>${["맞음", "틀림"].map((t, i) => `<button class="${q.chosen === i + 1 ? "" : "secondary"}" data-n="${i + 1}" aria-pressed="${q.chosen === i + 1}" ${!mock && q.chosen ? "disabled" : ""}>${t}</button>`).join("")}</div>`
      : mock ? "" : `<p><button id="open">모범답안 보기</button></p>`);
  }
  function tick() {
    if (!s.minutes || !$(".timer")) return;
    const sec = Math.max(0, Math.round((end - Date.now()) / 1000)), t = $(".timer");
    t.textContent = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; t.classList.toggle("low", sec < 300);
    if (!sec && mock && essay && !draft.grading) { toast("시간이 끝났습니다. 모범답안을 보고 채점하세요"); return grade(); }
    if (!sec && mock && !ended) { toast("시간이 끝나 답안을 제출합니다"); finish().catch(e => toast(e.message)); }
  }
  keyHandler = e => {
    if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
    if (/^[1-5]$/.test(e.key)) choose(+e.key); else if (e.key === "ArrowRight") move(at + 1); else if (e.key === "ArrowLeft") move(at - 1);
  };
  return ["", () => { draw(); if (s.minutes) timer = setInterval(tick, 1000); }];
}
function result(s) {
  const mine = JSON.parse(localStorage.getItem(draftKey(s)) || "{}").text || {};
  const r = s.result, mock = s.mode === "mock", list = s.questions.filter(q => mock || q.chosen);
  const item = q => `<details><summary>${q.chosen === q.answer ? `<span class="tag ok">맞힘</span>` : `<span class="tag fail">${q.chosen ? "틀림" : "안 풂"}</span>`} ${brief(q.stem)}</summary>${codeOnly(q.stem)}${q.model ? `${mine[q.id] ? `<p class="muted">내 답</p><p class="pre">${esc(mine[q.id])}</p>` : ""}<p class="muted">모범답안</p><p class="pre">${esc(q.model)}</p><p class="muted">${esc(q.explanation)}</p></details>` : `<ol>${q.choices.map((c, i) => `<li>${esc(c)}${i + 1 === q.answer ? " <b>(정답)</b>" : i + 1 === q.chosen ? " (내 답)" : ""}</li>`).join("")}</ol><p>${esc(q.explanation || "해설이 없는 문제입니다")}</p></details>`}`;
  const wrong = list.filter(q => q.chosen !== q.answer), right = list.filter(q => q.chosen === q.answer);
  return head(mock ? "모의고사 결과" : "풀이 결과", `${esc(s.name)}, ${r.total}문항 가운데 ${r.right}개 맞힘`, mock ? `<div class="dday"><b>${r.full ? `${r.points} / ${r.full}점` : `${r.score}점`}</b><span class="tag ${r.passed ? "ok" : "fail"}">${r.passed ? "합격선 통과" : "합격선 미달"}</span></div>` : "") +
    (mock && r.full ? `<p class="muted">필답형 ${r.full}점 가운데 60%인 ${r.full * .6}점을 합격선으로 봅니다${r.full < 100 ? ". 실제 합격은 작업형 점수를 더해 60점 이상입니다" : ""}</p>` : mock ? `<p class="muted">합격선: ${r.floor ? `과목당 ${r.floor}점 이상, ` : ""}평균 ${r.average}점 이상</p>` : "") +
    (r.subjects.length ? `<div class="sheet">${r.subjects.map(x => `<div><b>${esc(x.name)}</b><span class="marks" aria-hidden="true">${tens(list.filter(q => q.subject === x.name).map(q => q.chosen === q.answer ? "r" : q.chosen ? "w" : ""))}</span><span class="n">${x.score}점${x.failed ? ` <span class="tag fail">과락</span>` : ""}</span></div>`).join("")}</div>` : `<div class="card empty">푼 문제가 없습니다.</div>`) +
    `<p class="bar"><a class="button" href="#/today">오늘 화면으로</a><a class="button secondary" href="#/solve">다른 문제 풀기</a></p>` +
    (wrong.length ? `<section><h2>다시 볼 문제 ${wrong.length}개</h2>${wrong.map(item).join("")}</section>` : "") + (right.length ? `<section><h2>맞힌 문제 ${right.length}개</h2>${right.map(item).join("")}</section>` : "");
}

/* ---------- 문제 은행 ---------- */
async function bank(_, qs) {
  if (!current) return head("문제 은행") + noExam;
  const q = qs.get("q") || "", subject = qs.get("subject") || "", page = +qs.get("page") || 1, name = exams.find(e => e.jm_cd === current).name;
  const d = await api(`/bank/${current}?` + new URLSearchParams({ q, subject, page })), pages = Math.ceil(d.total / d.size);
  const link = p => "#/bank?" + new URLSearchParams({ q, subject, page: p });
  let text = "";
  return [head("문제 은행", esc(name)) + `<details ${d.total || q || subject ? "" : "open"}><summary>문제 넣기</summary>
      <p>엑셀에서 표를 복사해 붙이거나 CSV · JSON 파일을 고르세요. 첫 줄은 칸 이름입니다: <b>과목, 문제, 보기1, 보기2, 보기3, 보기4, 정답, 해설</b>. 필답형은 <b>과목, 문제, 모범답안, 해설</b></p>
      <div class="field"><label for="file">파일</label><input type="file" id="file" accept=".csv,.tsv,.txt,.json"></div>
      <div class="field"><label for="text">또는 붙여넣기</label><textarea id="text" spellcheck="false"></textarea></div>
      <div class="field"><label for="source">출처</label><input id="source" maxlength="200" placeholder="책 이름이나 만든 사람"><small>직접 만들었거나 이용 허락을 받은 문제만 넣으세요.</small></div>
      <div class="bar"><button class="secondary" id="check">내용 확인</button><button id="add" disabled>문제 추가</button></div><div id="report" role="status"></div></details>
    <form class="bar" id="f" style="margin-top:20px"><input type="search" name="q" value="${esc(q)}" placeholder="문제 내용" aria-label="문제 내용"><select name="subject" aria-label="과목"><option value="">전체 과목</option>${d.subjects.map(s => `<option ${s === subject ? "selected" : ""}>${esc(s)}</option>`).join("")}</select><button>찾기</button></form>
    <p class="muted">${d.total}문제</p>${d.items.map(x => `<details><summary>${brief(x.stem)}</summary>${codeOnly(x.stem)}${x.model ? `<p class="pre">${esc(x.model)}</p>` : `<ol>${x.choices.map((c, i) => `<li>${esc(c)}${i + 1 === x.answer ? " <b>(정답)</b>" : ""}</li>`).join("")}</ol>`}<p>${esc(x.explanation)}</p><div class="bar between"><span class="muted">${esc(x.subject)} · ${esc(x.source)}</span><button class="link" data-hide="${x.id}">이 문제 빼기</button></div></details>`).join("")}
    ${pages > 1 ? `<p class="bar">${page > 1 ? `<a class="button secondary" href="${esc(link(page - 1))}">이전</a>` : ""}<span class="muted">${page} / ${pages}</span>${page < pages ? `<a class="button secondary" href="${esc(link(page + 1))}">다음</a>` : ""}</p>` : ""}`, () => {
    on("#file", async el => {
      const buf = await el.files[0]?.arrayBuffer(); if (!buf) return;
      try { $("#text").value = new TextDecoder("utf-8", { fatal: true }).decode(buf); } catch { $("#text").value = new TextDecoder("euc-kr").decode(buf); }   // 한글 엑셀 CSV
      $("#add").disabled = true;
    }, "change");
    on("#text", () => { $("#add").disabled = true; }, "input");
    const report = r => $("#report").innerHTML = `<p>${r.valid}문제를 읽었습니다${r.error_count ? `. ${r.error_count}줄은 빼고 넣습니다` : ""}</p>${r.errors.map(e => `<div class="muted">${e.line}번째: ${esc(e.reason)}</div>`).join("")}${r.sample.map(x => `<div><b>${esc(x.subject)}</b> ${brief(x.stem)} <span class="muted">${x.model ? "필답형" : `정답 ${x.answer}번`}</span></div>`).join("")}`;
    on("#check", async () => { text = $("#text").value; const r = await api(`/bank/${current}/import`, "POST", { text }); report(r); setTimeout(() => { if ($("#add")) $("#add").disabled = !r.valid; }); });
    on("#add", async () => { const r = await api(`/bank/${current}/import`, "POST", { text, source: $("#source").value, dry_run: false }); toast(`${r.added}문제를 넣었습니다${r.valid > r.added ? `. ${r.valid - r.added}개는 이미 있습니다` : ""}`); render(); });
    on("#f", el => go("#/bank?" + new URLSearchParams(new FormData(el))), "submit");
    on("#f select", el => el.form.requestSubmit(), "change");
    on("[data-hide]", async b => { await api("/questions/" + b.dataset.hide, "DELETE"); toast("문제를 뺐습니다"); render(); });
  }];
}

/* ---------- 화면 이동 ---------- */
const routes = { today, calendar, find, qual, mine, plan, solve: solveMenu, session, bank };
async function render() {
  const my = ++viewNo;
  clearInterval(timer); keyHandler = null;
  const [path, query] = (location.hash.slice(2) || "today").split("?"), [name, ...args] = path.split("/");
  const tab = { qual: "find", session: "solve" }[name] || name;
  $$("#app-nav a").forEach(a => { a.classList.toggle("on", a.dataset.tab === tab); a.dataset.tab === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("#app-head").classList.remove("open"); $("#menu-btn").setAttribute("aria-expanded", "false");
  const wait = setTimeout(() => { if (my === viewNo) view.innerHTML = `<p class="muted">불러오는 중입니다</p>`; }, 600);
  try {
    await loadExams();
    const out = await (routes[name] || today)(args.map(decodeURIComponent), new URLSearchParams(query)), [html, after] = Array.isArray(out) ? out : [out];
    clearTimeout(wait);
    if (my !== viewNo) return;   // 기다리는 사이 다른 화면으로 옮겼다
    if (html) view.innerHTML = html;
    after?.();
    if (view.dataset.route !== location.hash) { scrollTo(0, 0); view.focus({ preventScroll: true }); }
    view.dataset.route = location.hash;
  } catch (e) { clearTimeout(wait); if (my === viewNo) view.innerHTML = `<div class="card empty"><p>${esc(e.message)}</p><button onclick="render()">다시 시도</button></div>`; }
}
/* ---------- 로그인 (테스트) ---------- */
const G = `<svg viewBox="0 0 48 48" width="18" height="18" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>`;
async function account() {
  const { user, mode } = await api("/auth/me"), box = $("#account");
  box.innerHTML = user ? `<div><b>${esc(user.name)}</b><small>${esc(user.email)}</small></div><button type="button" class="link" id="logout">로그아웃</button>`
    : mode === "google" ? `<a class="button secondary" href="/api/auth/google">${G}Google로 로그인</a>`
    : `<button type="button" class="secondary" id="test-login">테스트 로그인</button>`;
  const act = (id, path) => { if ($(id)) $(id).onclick = async () => { try { await api(path, "POST"); await account(); } catch (x) { toast(x.message); } }; };
  act("#logout", "/auth/logout"); act("#test-login", "/auth/test");
}
const loginError = { expired: "로그인 시간이 지났습니다. 다시 눌러 주세요", cancelled: "로그인을 취소했습니다", failed: "구글 로그인을 마치지 못했습니다", denied: "로그인이 허용된 이메일이 아닙니다" }[new URLSearchParams(location.search).get("login")];
if (loginError) { toast(loginError); history.replaceState(null, "", "/" + location.hash); }
account().catch(x => toast(x.message));
addEventListener("hashchange", render);
addEventListener("keydown", e => keyHandler?.(e));
$("#exam-select").onchange = e => { current = e.target.value; localStorage.setItem("exam", current); /^#\/(session|qual|find|calendar)/.test(location.hash) ? go("#/today") : render(); };
$("#menu-btn").onclick = e => e.target.setAttribute("aria-expanded", $("#app-head").classList.toggle("open"));
render();
