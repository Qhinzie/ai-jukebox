/* AI Jukebox — front-end logic.
 * Responsibilities:
 *   - library rendering + song creation (with job progress polling)
 *   - play queue with auto-advance: song -> DJ intro -> song -> ... (no overlap)
 *   - play/pause/skip controls, DJ voice upload
 * The browser talks ONLY to this server (no credentials, no class endpoints).
 */
"use strict";

const $ = (id) => document.getElementById(id);

// ---- tiny state -------------------------------------------------------------
const state = {
  songs: [],            // library records from the server
  queue: [],            // [songId, ...] session-scoped (not persisted)
  current: null,        // songId currently playing
  mode: "music",        // "music" | "intro"
  jobs: {},             // jobId -> last known job payload
  djVoiceActive: false,
  queueIndex: null,     // position in the queue during a DJ show (null = not in one)
  lastPlayed: null,     // last song that played (bar persistence + ⏮ replay)
  introToken: 0,        // guards stale intro responses after a skip
  introWaiting: false,  // #28: intro generated but playback deferred (autoplay)
  standalone: false,    // card ▶ = play just this song, no DJ, no auto-advance
  pulseArmed: false,    // #23 (the player lead): Play-queue pulses while songs wait for a show
};

// The queue is session-scoped: it lives for the life of the page and is never
// persisted, so a fresh load always starts empty (per the player lead: persist *within*
// a session, not across sessions). localStorage removed 10/28.

const player = $("player");

// ---- toasts -----------------------------------------------------------------
function toast(message, type = "") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), 6000);
}

// ---- API helpers ------------------------------------------------------------
async function api(path, options) {
  const resp = await fetch(path, options);
  let data = null;
  try { data = await resp.json(); } catch { /* non-JSON body */ }
  if (!resp.ok) {
    if (data && data.error && data.error.user_message) {
      throw new Error(data.error.user_message);
    }
    if (data && data.error && data.error.code) {
      throw new Error(data.error.code);
    }
    throw new Error((data && (data.message || data.error)) || `Request failed (${resp.status})`);
  }
  return data;
}

// ---- library ----------------------------------------------------------------
async function refreshLibrary() {
  try {
    const data = await api("/api/library");
    state.songs = data.songs || [];
    renderLibrary();
    scheduleCoverPoll();
  } catch (err) {
    toast("Could not load the library: " + err.message, "error");
  }
}

// ---- cover art (Area 3) -------------------------------------------------------
// Covers are painted in the background after a song is added, so the library
// re-polls while any cover is still pending and stops once all have settled.
const PLACEHOLDER_COVER = "data:image/svg+xml," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect width="200" height="200" fill="#2a2345"/><text x="100" y="112" font-size="56" text-anchor="middle">🎵</text></svg>`);
let coverPollTimer = null;

function coverSrc(song) {
  return (song && song.cover_status === "ready" && song.cover_url) || PLACEHOLDER_COVER;
}

function scheduleCoverPoll() {
  clearTimeout(coverPollTimer);
  if (state.songs.some((s) => s.cover_status === "pending")) {
    coverPollTimer = setTimeout(refreshLibrary, 3000);
  }
  // a cover that just landed should also show in the player bar
  const shown = state.current || state.lastPlayed;
  const song = shown ? songById(shown) : null;
  if (song && $("npCover")) $("npCover").src = coverSrc(song);
}

async function regenerateCover(song) {
  try {
    await api(`/api/songs/${encodeURIComponent(song.id)}/cover/regenerate`, { method: "POST" });
    toast(`Painting a new cover for “${song.title}”…`);
  } catch (err) {
    toast("Could not restart the cover: " + err.message, "error");
  }
  refreshLibrary();
}

function renderLibrary() {
  const wrap = $("library");
  $("libraryCount").textContent = state.songs.length ? `— ${state.songs.length} song${state.songs.length > 1 ? "s" : ""}` : "";
  if (!state.songs.length) {
    wrap.innerHTML = `<div class="empty">No songs yet — generate your first one above. 🎶</div>`;
    return;
  }
  wrap.innerHTML = "";
  for (const song of state.songs) {
    const card = document.createElement("div");
    card.className = "song-card";

    const badges = `<div class="badges">
        <span class="chip">${escapeHtml(song.style) || "?"}</span>
        <span class="chip">${song.vocal ? "🎤 vocal" : "🎹 instrumental"} · ~${song.duration_s}s</span>
      </div>`;

    const lyricsBtn = song.lyrics
      ? `<button class="btn small" data-act="lyrics">📝 Lyrics</button>`
      : "";

    // placeholder + status overlay until the FLUX cover is ready
    let coverOverlay = "";
    if (song.cover_status === "pending") {
      coverOverlay = `<div class="cover-status"><span class="spinner"></span> Painting cover…</div>`;
    } else if (song.cover_status === "failed") {
      coverOverlay = `<div class="cover-status failed">
          <span>${escapeHtml(song.cover_error || "The cover could not be generated.")}</span>
          <button class="btn small" data-act="cover-retry">↻ Retry cover</button>
        </div>`;
    }

    card.innerHTML = `
      <div class="cover-wrap">${badges}
        <img class="cover" src="${coverSrc(song)}" alt="${escapeHtml(song.title)} cover"
             onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><rect width=%22100%22 height=%22100%22 fill=%22%232a2345%22/></svg>'">
        ${coverOverlay}
      </div>
      <div class="body">
        <div class="t">${escapeHtml(song.title)}</div>
        <div class="s">${escapeHtml(song.mood)}</div>
        <div class="actions">
          <button class="btn" data-act="play">▶ Play</button>
          <button class="btn" data-act="queue">+ Queue</button>
          ${lyricsBtn}
          ${song.source === "generated" ? `<button class="btn small danger" data-act="remove" title="Remove from library">🗑</button>` : ""}
        </div>
      </div>`;

    card.addEventListener("click", (ev) => {
      const act = ev.target.closest("button")?.dataset.act;
      if (!act) return;
      if (act === "play") playStandalone(song.id);
      else if (act === "queue") enqueue(song.id);
      else if (act === "remove") removeSong(song);
      else if (act === "cover-retry") regenerateCover(song);
      else if (act === "lyrics") {
        const body = card.querySelector(".body");
        const existing = body.querySelector(".lyrics");
        if (existing) { existing.remove(); return; }
        const pre = document.createElement("pre");
        pre.className = "lyrics";
        pre.textContent = song.lyrics;
        body.appendChild(pre);
      }
    });
    wrap.appendChild(card);
  }
}

function songById(id) {
  return state.songs.find((s) => s.id === id) || null;
}

// ---- song creation & job progress -------------------------------------------
async function createSong(ev) {
  ev.preventDefault();
  const payload = {
    title: $("title").value.trim(),
    // custom text wins over the preset when filled in
    style: $("styleCustom").value.trim() || $("stylePreset").value,
    mood: $("moodCustom").value.trim() || $("moodPreset").value,
    theme: $("theme").value.trim(),
    duration_s: Number($("duration").value),
    vocal: $("vocal").value === "true",
  };
  if (!payload.style || !payload.mood) {
    toast("Please pick a style and a mood (or type your own).", "error");
    return;
  }
  const btn = $("generateBtn");
  btn.disabled = true;
  btn.textContent = "⏳ Generating…";

  try {
    const data = await api("/api/songs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.jobs[data.job_id] = payload;
    pollJob(data.job_id);
  } catch (err) {
    toast("Could not start generation: " + err.message, "error");
    btn.disabled = false;
    btn.textContent = "🎛️ Generate song";
  }
}

async function pollJob(jobId) {
  const box = $("jobProgress");
  box.classList.remove("hidden", "error");
  box.innerHTML = `<div class="spinner"></div><div class="msg">Starting…</div>`;

  const tick = async () => {
    let job;
    try {
      job = await api(`/api/jobs/${jobId}`);
    } catch (err) {
      box.innerHTML = `<div class="msg">Lost contact with the server: ${escapeHtml(err.message)}</div>`;
      setTimeout(tick, 3000);
      return;
    }
    state.jobs[jobId] = job;

    if (job.status === "succeeded") {
      box.classList.add("hidden");
      const title = (job.result && job.result.title) || "New song";
      toast(`✅ “${title}” added to the library`, "ok");
      refreshLibrary();
      enableGenerate();
      return;
    }
    if (job.status === "failed") {
      box.classList.add("error");
      const errMsg = (job.error && job.error.user_message) || "Unknown error";
      const canRetry = !(job.error && job.error.retryable === false);
      box.innerHTML = `
        <div class="msg">Generation failed 😞
          <small>${escapeHtml(errMsg)}</small>
          ${canRetry ? `<button class="btn small" id="retryJob">↻ Retry</button>` : ""}
        </div>`;
      const retryBtn = $("retryJob");
      if (retryBtn) {
        retryBtn.addEventListener("click", () => retryJob(jobId));
      }
      enableGenerate();
      return;
    }
    // queued or running — show the stage label + progress note
    const stage = job.status === "queued" ? "Queued…" : (job.stage || "Working…");
    let note = job.note || "";
    // live elapsed time while the music is composing
    if (job.stage === "Composing music" && job.started_at) {
      const elapsed = Math.max(0, Math.round(Date.now() / 1000 - job.started_at));
      note = `${note}${note ? " — " : ""}${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, "0")} elapsed`;
    }
    box.innerHTML = `<div class="spinner"></div><div class="msg">${escapeHtml(stage)}<small>${escapeHtml(note)}</small></div>`;
    setTimeout(tick, 2200);
  };
  tick();
}

/** Retry a failed job through the real retry endpoint (re-queues the job). */
async function retryJob(jobId) {
  const box = $("jobProgress");
  box.classList.remove("error");
  try {
    await api(`/api/jobs/${jobId}/retry`, { method: "POST" });
  } catch (err) {
    box.classList.add("error");
    box.innerHTML = `<div class="msg">Retry failed: ${escapeHtml(err.message)}</div>`;
    return;
  }
  pollJob(jobId);
}

function enableGenerate() {
  const btn = $("generateBtn");
  btn.disabled = false;
  btn.textContent = "🎛️ Generate song";
}

/** Delete a generated song from the library (samples are protected server-side). */
async function removeSong(song) {
  if (!window.confirm(`Remove “${song.title}” from the library?`)) return;
  try {
    const data = await api(`/api/songs/${encodeURIComponent(song.id)}`, { method: "DELETE" });
    onSongRemoved(song.id);
    toast("🗑 " + (data.message || "Song removed"));
  } catch (err) {
    toast(err.message, "error");
  }
}

/** Keep player state consistent when a song disappears mid-session. */
function onSongRemoved(songId) {
  state.queue = state.queue.filter((id) => id !== songId);
  if (state.current === songId) {
    state.current = null;
    state.mode = "music";
    player.pause();
    player.removeAttribute("src");
    player.load();
    $("djBadge").classList.add("hidden");
  }
  if (state.lastPlayed === songId) state.lastPlayed = null;
  setDjStatus("", false);
  renderQueue();
  refreshLibrary();
  updateNowPlaying();
}

// ---- queue & player ----------------------------------------------------------
function enqueue(songId) {
  if (!songById(songId)) return;
  if (!state.queue.includes(songId)) {
    state.queue.push(songId);
    state.pulseArmed = true; // #23 (the player lead): songs are waiting — pulse the Play-queue button
    warmDj(songId); // pre-generate the DJ intro so playback is instant
    renderQueue();
    toast(`Added “${songById(songId).title}” to the queue`);
  }
}

/** Card ▶: play ONLY this song — no DJ intro, no auto-advance, queue untouched.
 * The standalone detour is fully isolated (the player lead's design from #23): it drops
 * any in-flight show intro, leaves the queue array alone, and dims the
 * in-show transport (#10) — the queue keeps its pulse, songs are still
 * waiting for the show. */
function playStandalone(songId) {
  const song = songById(songId);
  if (!song) return;
  state.standalone = true;
  state.queueIndex = null; // single-song detour; the show position is left alone
  state.introToken += 1;   // drop any in-flight show intro before detouring (#9)
  if (state.introWaiting) setIntroWait(false); // #28: no stale wait UI on the detour
  setTransport(false);     // no show while this plays (#10)
  playTrack(songId); // music only
  renderQueue();
}

/** Queue panel ▶: the full DJ show over the queued songs (intro -> song -> …). */
function playQueue() {
  if (!state.queue.length) {
    toast("The queue is empty — add songs first", "error");
    return;
  }
  state.pulseArmed = false; // the CTA did its job — the show is starting
  state.standalone = false;
  state.queueIndex = 0; // start the show at the top
  startNext();
  renderQueue();
}

function playTrack(songId, autoplay = true) {
  const song = songById(songId);
  if (!song) return;
  state.introToken += 1; // any new playback invalidates stale intro fetches
  if (state.introWaiting) setIntroWait(false); // #28: fresh playback clears the wait UI
  state.current = songId;
  state.lastPlayed = songId;
  state.mode = "music";
  updateNowPlaying();
  player.src = song.audio_url || `/api/songs/${encodeURIComponent(songId)}/audio`;
  $("djBadge").classList.add("hidden");
  warmNext(); // prefetch intros for the songs coming up while this one plays
  if (autoplay) player.play().catch((e) => console.debug("play() rejected:", e && e.message)); // #28: routine on auto-advance, not a toast
}

/** Begin the next track: its DJ intro first (cached or generated), then music. */
function startNext() {
  const i = state.queueIndex;
  if (i === null || !state.queue.length || i < 0 || i >= state.queue.length) {
    endOfPlayback();
    return;
  }
  setTransport(true); // a show is running — ⏮/↺ mean something again (#10)
  playIntro(state.queue[i]);
}

/** Playback is over: keep the bar on the last track and show what comes next.
 * the player lead's #23 design: standalone songs just end; if songs are still queued the
 * bar offers a live "▶ Play queue" CTA (never auto-promotion), otherwise it
 * reads "Playback ended" with no hint at a dead button. */
function endOfPlayback() {
  state.introToken += 1; // kill any in-flight intro fetch before stopping
  if (state.introWaiting) setIntroWait(false); // #28: no stale wait UI after the show ends
  state.current = null;
  state.mode = "music";
  state.standalone = false;
  state.queueIndex = null;
  player.pause(); // stop audio NOW — removeAttribute('src') alone does not halt playback
  player.removeAttribute("src");
  player.load();
  $("djBadge").classList.add("hidden");
  setDjStatus("", false);
  setTransport(false); // no show -> ⏮/↺ have nothing to step back inside (#10)
  const bar = $("nowPlaying");
  const last = state.lastPlayed ? songById(state.lastPlayed) : null;
  if (last && bar) {
    bar.classList.remove("hidden");
    $("npCover").src = coverSrc(last);
    $("npTitle").textContent = last.title;
    const cta = $("btnPlayQueueCta");
    if (state.queue.length > 0) {
      $("npSub").textContent =
        `${state.queue.length} song${state.queue.length > 1 ? "s" : ""} are queued — start the show:`;
      cta.classList.remove("hidden");
    } else {
      $("npSub").textContent = "Playback ended";
      cta.classList.add("hidden");
    }
    $("npQueue").textContent = "";
    $("btnPlayPause").textContent = "▶";
    renderQueuePanel();
    renderPulse();
    return;
  }
  bar.classList.add("hidden");
  renderPulse();
}

/** In-show only transport (the player lead's #10 resolution from #23): outside a running
 * show, Previous and Restart are disabled — one meaning, everywhere. */
function setTransport(enabled) {
  $("btnPrev").disabled = !enabled;
  $("btnRestart").disabled = !enabled;
}

/** #23 (the player lead): make the queued show impossible to miss. While songs are
 * waiting and no show is running, the Play-queue button pulses and its
 * count is emphasized. After a show ends the pulse stays off until the next
 * queue change. */
function renderPulse() {
  const btn = $("btnPlayQueue");
  const active = state.pulseArmed && state.queue.length > 0 && state.queueIndex === null;
  btn.classList.toggle("pulse", active);
  btn.textContent = active ? `▶ Play queue (${state.queue.length})` : "▶ Play queue";
}

/** Play the DJ intro for `songId`, then hand off to its music. */
function playIntro(songId) {
  const song = songById(songId);
  if (!song) {
    state.queue = state.queue.filter((id) => id !== songId);
    startNext();
    return;
  }
  state.current = songId;
  state.mode = "intro";
  const token = (state.introToken += 1); // invalidate any stale in-flight intro
  $("djBadge").classList.remove("hidden");
  setDjStatus("🎙️ Qwen is writing the intro…", true);
  updateNowPlaying();
  api("/api/dj/script", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ song_id: songId }),
  })
    .then((data) => {
      if (token !== state.introToken) return; // skipped while generating
      if (data.note) toast("🎙️ " + data.note);
      setDjStatus("", false);
      player.src = data.url;
      // #28: a slow uncached generation can outlast Chrome's user-activation
      // window — play() then gets DEFERRED (promise never settles, media load
      // withheld) instead of rejecting, so a .catch() fallback can never fire
      // and the show deadlocks silently. Play optimistically, swallow routine
      // rejections, and let the watchdog turn a stall into a visible choice.
      const tone = player.play();
      if (tone && tone.catch) tone.catch(() => {});
      armIntroWatchdog(token);
      updateNowPlaying();
    })
    .catch((err) => {
      if (token !== state.introToken) return; // skipped while generating
      setIntroWait(false);
      toast("DJ intro unavailable for now — starting the music", "error");
      // the show must go on — play the song without commentary
      state.mode = "music";
      playTrack(songId);
    });
}

/** #28: true once media is actually progressing (load started, or playing).
 * NB: do NOT count `!player.paused` as progress: with a DEFERRED play()
 * (autoplay policy, #28) Chrome reports paused=false while holding the media
 * at readyState 0 — that would make the watchdog see "progress" instantly and
 * the show would deadlock silently again. Real progress = the load started
 * (readyState >= 2 — HAVE_METADATA) or the clock moved. */
function djProgress() {
  return player.readyState >= 2 || player.currentTime > 0;
}

/** #28: waiting state — the intro audio exists but Chrome withholds playback.
 * The status line explains why, and the CTA button lets the user decide. */
function setIntroWait(waiting) {
  state.introWaiting = waiting;
  const btn = $("btnIntroSkip");
  if (btn) btn.classList.toggle("hidden", !waiting);
  if (waiting) setDjStatus("🎙️ The DJ intro is still generating…", true);
  else setDjStatus("", false);
}

/** #28: watchdog for a deferred play(). At 4s with no progress, surface the
 * wait (status + button) instead of deadlocking; at the 30s ceiling, skip the
 * intro and start the music — the queue must keep auto-advancing per the brief.
 * Both timers stop the moment the intro token is superseded. */
function armIntroWatchdog(token) {
  setTimeout(() => {
    if (token !== state.introToken) return; // superseded (skip/detour/stop)
    if (state.introWaiting || djProgress()) return; // handled, or actually playing
    setIntroWait(true); // explain + offer "▶ Start the music now"
  }, 4000);
  setTimeout(() => {
    if (token !== state.introToken) return; // superseded
    if (djProgress()) { setIntroWait(false); return; } // it started after all
    if (!state.introWaiting) return; // recovered some other way
    setIntroWait(false);
    toast("🎙️ Intro still generating — starting the music (it's saved for later)");
    state.mode = "music";
    playTrack(state.current);
  }, 30000);
}

// #28: the button click is a fresh user gesture — Chrome usually fulfils the
// deferred play() with it; if media still doesn't start, skip the intro.
const introSkipBtn = $("btnIntroSkip");
if (introSkipBtn) {
  introSkipBtn.addEventListener("click", () => {
    const songId = state.current;
    if (!songId || !state.introWaiting) return;
    const t = state.introToken;
    const tone = player.play();
    if (tone && tone.catch) tone.catch(() => {});
    setTimeout(() => {
      if (t !== state.introToken) return; // superseded
      if (djProgress()) { setIntroWait(false); return; } // intro started — great
      setIntroWait(false);
      toast("🎙️ Intro still generating — starting the music (it's saved for later)");
      state.mode = "music";
      playTrack(songId);
    }, 1200);
  });
}

/** Move past the current track and start the next one (queue stays intact). */
function advance() {
  state.queueIndex = state.queueIndex === null ? 0 : state.queueIndex + 1;
  startNext();
}

/** Pre-generate the intro for a song so playback never waits on it. */
function warmDj(songId) {
  api("/api/dj/script", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ song_id: songId }),
  }).catch(() => {});
}

/** Warm the intros for the two songs coming right after the current one. */
function warmNext() {
  const i = state.queueIndex;
  if (i === null || i < 0) return;
  [state.queue[i + 1], state.queue[i + 2]].filter(Boolean).forEach(warmDj);
}

function setDjStatus(text, busy) {
  const el = $("djStatus");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("busy", busy);
}

// ---- player events -----------------------------------------------------------
player.addEventListener("ended", () => {
  if (state.mode === "intro") {
    playTrack(state.current); // intro done -> its song
  } else if (state.mode === "music") {
    if (state.standalone) {
      endOfPlayback(); // the player lead's #23: standalone just ends — the bar offers the CTA
    } else {
      advance(); // song done -> next intro
    }
  }
});

$("btnPlayPause").addEventListener("click", () => {
  if (!state.current) return;
  if (player.paused) player.play().catch(() => {});
  else player.pause();
});

$("btnNext").addEventListener("click", () => {
  if (!state.current) return;
  if (state.standalone) {
    // the player lead's #23 design: a standalone song just ends — the bar offers the
    // queued-show CTA instead of promoting automatically
    endOfPlayback();
    return;
  }
  advance(); // one press per track — the DJ intro and song are one unit (#11, the player lead's decision)
});

$("btnPrev").addEventListener("click", () => {
  // 1) one track back in the show — intro-first, same as forward navigation
  //    (the intro is already cached from when it played, so it's instant)
  if (state.queueIndex !== null && state.queueIndex > 0) {
    state.queueIndex -= 1;
    startNext();
    renderQueue();
    return;
  }
  // 2) at the top of the show — restart the current track
  if (state.current) {
    player.currentTime = 0;
    player.play().catch(() => {});
    return;
  }
  // (idle replay of the last song is REMOVED per the player lead's #10 resolution:
  //  ⏮ only ever steps back inside a running show; the button is disabled
  //  when no show is running, so this code is unreachable by design)
});

$("btnRestart").addEventListener("click", () => {
  // explicit restart: never navigates. When no show is running the button is
  // disabled — the idle replay fallback is removed (#10, the player lead's resolution)
  if (state.current) {
    player.currentTime = 0;
    player.play().catch(() => {});
    return;
  }
});

const voiceSelect = $("djVoiceSelect");
const voiceFile = $("djVoiceFile");

/** Keep the selector in sync with the server's voice state. */
function syncVoiceSelector() {
  if (!voiceSelect) return;
  voiceSelect.value = state.djVoiceActive ? "custom" : "default";
}

/** Ask the server which voice is active (survives reloads). */
async function refreshVoiceState() {
  try {
    const data = await api("/api/dj/voice"); // GET -> {mode: "default"|"custom"}
    state.djVoiceActive = data && data.mode === "custom";
  } catch { /* server unreachable — leave as-is */ }
  syncVoiceSelector();
}

voiceSelect.addEventListener("change", async () => {
  if (voiceSelect.value === "default") {
    try {
      const data = await api("/api/dj/voice/reset", { method: "POST" });
      state.djVoiceActive = false;
      syncVoiceSelector();
      toast("🎙️ " + (data.message || "Back to the default DJ voice"));
    } catch (err) {
      toast(err.message, "error");
      syncVoiceSelector();
    }
  } else {
    voiceFile.click(); // pick a reference — the upload handler flips the mode
  }
});

voiceFile.addEventListener("change", async () => {
  const file = voiceFile.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const data = await api("/api/dj/voice", { method: "POST", body: fd });
    state.djVoiceActive = true;
    syncVoiceSelector();
    toast("🎙️ " + (data.message || "DJ voice loaded"));
  } catch (err) {
    toast(err.message, "error");
    syncVoiceSelector(); // reflect what the server actually has
  } finally {
    voiceFile.value = "";
  }
});

// ---- now-playing bar ----------------------------------------------------------
function updateNowPlaying() {
  const song = songById(state.current);
  const bar = $("nowPlaying");
  if (!song) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  $("npCover").src = coverSrc(song);
  $("npTitle").textContent = state.mode === "intro" ? `🎙️ DJ intro — ${song.title}` : song.title;
  $("npSub").textContent = `${song.style} · ${song.mood}${song.vocal ? " · vocal" : ""}`;
  $("btnPlayPause").textContent = player.paused && !player.ended ? "▶" : "⏸";
  renderQueue();
}

function renderQueue() {
  const upcoming = state.queueIndex === null
    ? [...state.queue]
    : state.queue.slice(state.queueIndex + 1);
  const names = upcoming
    .map((id) => songById(id))
    .filter(Boolean)
    .map((s) => s.title)
    .slice(0, 3)
    .join(" → ");
  $("npQueue").textContent = names ? "Up next: " + names : "";
  renderQueuePanel();
  renderPulse();
}

/** Always-visible queue panel — works before playback ever starts. */
function renderQueuePanel() {
  const panel = $("queuePanel");
  if (!panel) return;
  const count = $("queueCount");
  const list = $("queueList");
  if (!state.queue.length) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");
  count.textContent = `${state.queue.length} track${state.queue.length > 1 ? "s" : ""}`;
  list.innerHTML = "";
  const cur = state.queueIndex !== null ? state.queue[state.queueIndex] : null;
  for (const id of state.queue) {
    const song = songById(id);
    if (!song) continue;
    const chip = document.createElement("span");
    chip.className = "q-item" + (id === cur ? " q-cur" : "");
    const mark = id === cur ? (state.mode === "intro" ? "🎙️ " : "▶ ") : "";
    chip.textContent = mark + song.title;
    list.appendChild(chip);
  }
}

const playQueueBtn = $("btnPlayQueue");
if (playQueueBtn) {
  playQueueBtn.addEventListener("click", () => playQueue());
}

const playQueueCta = $("btnPlayQueueCta");
if (playQueueCta) {
  // the player lead's #23: the player-bar CTA starts the queued show — nothing else
  playQueueCta.addEventListener("click", () => {
    playQueue();
    playQueueCta.classList.add("hidden"); // the show is starting; bar copy returns
  });
}

const clearQueueBtn = $("btnClearQueue");
if (clearQueueBtn) {
  clearQueueBtn.addEventListener("click", () => {
    state.queue = [];
    state.queueIndex = null;
    setTransport(false); // no show anymore — ⏮/↺ have nothing to step back inside
    renderQueue();
    toast("Queue cleared");
  });
}

// ---- service status ------------------------------------------------------------
async function refreshHealth() {
  try {
    const h = await api("/api/services/status");
    const services = h.services || h;
    for (const [key, info] of Object.entries(services)) {
      const el = $(`h-${key}`);
      if (el) el.className = "dot " + (info && info.ok ? "ok" : "bad");
    }
  } catch { /* server itself down — leave dots gray */ }
}

// ---- boot ----------------------------------------------------------------------
function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

$("createForm").addEventListener("submit", createSong);
$("duration").addEventListener("input", () => {
  $("durationLabel").textContent = $("duration").value;
});
player.addEventListener("play", () => $("btnPlayPause").textContent = "⏸");
player.addEventListener("pause", () => $("btnPlayPause").textContent = "▶");

renderQueue(); // panel only appears once songs are added (session-scoped queue)
refreshHealth();
refreshLibrary();
setInterval(refreshHealth, 30000);
refreshVoiceState();
setTransport(false); // no show on a fresh page — ⏮/↺ are disabled until one runs (#10)
reattachJobs();

// #17: refresh control — the library also re-polls on demand
async function reattachJobs() {
  // After a reload, re-attach any still-running generation so its progress
  // panel comes back and the finished song appears without another reload.
  try {
    const data = await api("/api/jobs");
    const active = (data.jobs || []).filter(
      (j) => j.status === "queued" || j.status === "running");
    active.forEach((j) => pollJob(j.id));
  } catch (err) {
    console.debug("job re-attach unavailable:", err.message);
  }
}

const refreshBtn = $("refreshLibraryBtn");
if (refreshBtn) {
  refreshBtn.addEventListener("click", () => {
    refreshLibrary();
    toast("Library refreshed", "ok");
  });
}
