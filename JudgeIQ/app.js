const $ = (id) => document.getElementById(id);
const message = (text) => ($("status").textContent = text);
const apiUrl = (path) => (window.JUDGEIQ_BASE || "") + "/" + path;
const sid = (sessionStorage.judge ||= crypto.randomUUID());
const signed = (n) => (n > 0 ? "+" + n : String(n));
const node = (root, type, text) => {
  const e = document.createElement(type);
  e.textContent = text;
  root.append(e);
  return e;
};
let config,
  attempts = [],
  clip,
  recorder,
  interval,
  busy = false,
  coaching;
const players = new Map();
async function api(path, body = {}) {
  const res = await fetch(apiUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-JudgeIQ": sid },
    body: JSON.stringify(body),
  });
  if (res.status === 413) throw Error("Upload is too large.");
  const data = await res.json();
  if (!res.ok || data.error) throw Error(data.error || "Request failed.");
  return data;
}
function lock(value, recording = false) {
  busy = value;
  document
    .querySelectorAll("button,input,textarea,select")
    .forEach((el) => (el.disabled = value));
  if (config?.linked && !config.connected) {
    document.querySelectorAll("button,input,textarea,select").forEach((el) => (el.disabled = true));
    return;
  }
  if (recording) $("record").disabled = false;
  if (attempts.length) {
    document
      .querySelectorAll("#preset,#target,#custom input,#custom button")
      .forEach((el) => (el.disabled = true));
  }
  if (coaching?.status === "paused") $("evaluate").disabled = true;
  if (attempts.length >= config?.limit)
    $("evaluate").disabled = $("record").disabled = true;
}
async function work(label, fn) {
  if (busy) return;
  lock(true);
  message(label);
  try {
    await fn();
  } catch (err) {
    message(err.message);
    $("status").scrollIntoView({ block: "center" });
  } finally {
    lock(false);
  }
}
function criterion(c) {
  const row = node($("criteria"), "div", "");
  for (const k of ["id", "name", "weight", "audio_only"]) {
    const el = node(row, "input", "");
    el.setAttribute("aria-label", k);
    el.type =
      k === "weight" ? "number" : k === "audio_only" ? "checkbox" : "text";
    if (k === "audio_only") el.checked = !!c[k];
    else el.value = c[k] ?? "";
  }
  node(row, "button", "×").onclick = () => row.remove();
}
$("preset").onchange = () => ($("custom").hidden = !$("preset").selectedIndex);
$("add").onclick = () => criterion({});
function rubric() {
  if (!$("preset").selectedIndex) return config.criteria;
  return [...$("criteria").children].map((row) => {
    const [id, name, weight, audio] = row.children;
    return {
      id: id.value,
      name: name.value,
      weight: +weight.value,
      audio_only: audio.checked,
    };
  });
}
function timer(seconds) {
  $("timer").textContent = [Math.floor(seconds / 60), Math.floor(seconds % 60)]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
function setClip(blob) {
  if ($("player").src) URL.revokeObjectURL($("player").src);
  $("player").removeAttribute("src");
  $("player").load();
  $("preview").hidden = true;
  clip = null;
  $("file").value = "";
  if (!blob) return;
  if (!blob.size || blob.size > 1e7)
    return message("Choose a nonempty recording up to 10 MB.");
  clip = blob;
  $("player").src = URL.createObjectURL(blob);
  $("preview").hidden = false;
  message("Ready to review. Play or remove the clip before submitting.");
}
let captions;

function clearCaptions() {
  captions?.cancel();
  captions = undefined;
  $("captionText").textContent = "";
  $("captionStatus").textContent = "";
  $("captions").hidden = true;
}

function startCaptions(stream) {
  clearCaptions();
  if (!config?.live_captions || !$("captionEnabled").checked) return;
  $("captions").hidden = false;
  const status = $("captionStatus");
  const transcript = $("captionText");
  status.textContent =
    "Listening locally… first words appear after a few seconds.";
  const controller = new AbortController();
  const pending = [];
  let context,
    worklet,
    sending = false,
    finished = false,
    missed = false;
  const closeAudio = () => {
    if (context && context.state !== "closed") void context.close();
  };
  const complete = () => {
    if (finished && !sending && !pending.length && !controller.signal.aborted) {
      status.textContent = missed
        ? "Preview complete. Some audio could not be captioned."
        : "Local preview complete.";
    }
  };

  async function drain() {
    if (sending) return;
    sending = true;
    while (pending.length && !controller.signal.aborted) {
      try {
        const response = await fetch(apiUrl("caption"), {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
            "X-JudgeIQ": sid,
          },
          body: pending.shift(),
          signal: controller.signal,
        });
        if (!response.ok) throw Error("Caption request failed");
        const { text } = await response.json();
        if (text) {
          transcript.textContent += (transcript.textContent ? " " : "") + text;
          transcript.scrollTop = transcript.scrollHeight;
        }
        if (!finished && !missed) status.textContent = "Listening locally…";
      } catch {
        if (!controller.signal.aborted) {
          missed = true;
          status.textContent =
            "Some captions were unavailable. Recording continues.";
        }
      }
    }
    sending = false;
    complete();
  }

  captions = {
    stop() {
      if (worklet) worklet.port.postMessage("stop");
      else {
        finished = true;
        closeAudio();
        complete();
      }
    },
    cancel() {
      controller.abort();
      pending.length = 0;
      closeAudio();
    },
  };

  void (async () => {
    try {
      context = new AudioContext({ sampleRate: 16000 });
      if (context.sampleRate !== 16000) throw Error("Unsupported sample rate");
      await context.audioWorklet.addModule(apiUrl("caption-worklet.js"));
      if (finished || controller.signal.aborted) return;
      worklet = new AudioWorkletNode(context, "pitch-captions", {
        channelCount: 1,
      });
      worklet.port.onmessage = ({ data }) => {
        if (controller.signal.aborted) return;
        if (data === null) {
          finished = true;
          closeAudio();
          complete();
          return;
        }
        if (pending.length >= 3) {
          pending.shift();
          missed = true;
          status.textContent =
            "Captions fell behind. Some earlier words were skipped.";
        }
        pending.push(data);
        void drain();
      };
      context
        .createMediaStreamSource(stream)
        .connect(worklet)
        .connect(context.destination);
      await context.resume();
    } catch {
      closeAudio();
      if (!finished && !controller.signal.aborted) {
        status.textContent = "Live captions unavailable. Recording continues.";
      }
    }
  })();
}

$("discard").onclick = () => {
  clearCaptions();
  setClip(null);
  timer(0);
  message("");
};
$("file").onchange = (e) => {
  clearCaptions();
  timer(0);
  setClip(e.target.files[0]);
};
function textMode(on) {
  $("text").hidden = !on;
  for (const id of ["record", "timer", "upload"]) $(id).hidden = on;
  $("preview").hidden = on || !clip;
  $("captionOption").hidden = on || !config?.live_captions;
  $("textMode").textContent = on ? "Use audio" : "Text only";
}
$("textMode").onclick = () => textMode($("text").hidden);
$("record").onclick = async () => {
  if (recorder?.state === "recording") {
    recorder.stop();
    return;
  }
  if (busy) return;
  lock(true);
  message("Waiting for microphone permission…");
  let stream;
  try {
    if (!window.MediaRecorder || !navigator.mediaDevices)
      throw Error(
        "Recording unavailable. Use localhost, upload audio or paste text.",
      );
    const mimeType = [
      "audio/webm;codecs=opus",
      "audio/mp4",
      "audio/ogg;codecs=opus",
    ].find((t) => MediaRecorder.isTypeSupported(t));
    if (!mimeType)
      throw Error(
        "No supported microphone format. Upload or paste a transcript.",
      );
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const parts = [];
    recorder = new MediaRecorder(stream, { mimeType });
    let failed = false;
    recorder.ondataavailable = (e) => parts.push(e.data);
    recorder.onerror = () => {
      failed = true;
      stream.getTracks().forEach((t) => t.stop());
    };
    recorder.onstop = () => {
      captions?.stop();
      clearInterval(interval);
      stream.getTracks().forEach((t) => t.stop());
      $("record").textContent = "● Record";
      $("record").classList.remove("active");
      lock(false);
      if (failed) return message("Recording failed. Try uploading instead.");
      setClip(new Blob(parts, { type: mimeType.split(";")[0] }));
    };
    recorder.start();
    startCaptions(stream);
    $("record").classList.add("active");
    $("record").textContent = "■ Stop";
    lock(true, true);
    message("Recording locally…");
    const start = performance.now();
    interval = setInterval(() => {
      const t = (performance.now() - start) / 1000;
      timer(t);
      if (t >= 179.5 && recorder.state === "recording") recorder.stop();
    }, 150);
  } catch (e) {
    stream?.getTracks().forEach((t) => t.stop());
    lock(false);
    message(
      e.name === "NotAllowedError"
        ? "Microphone permission denied. Allow access, upload or paste text."
        : e.message,
    );
  }
};
function listen(root, r, kind, label) {
  const button = node(root, "button", label);
  const box = node(root, "div", "");
  const key = r.attempt_id + kind;
  if (players.has(key)) box.append(players.get(key));
  button.onclick = () =>
    work("Preparing synthetic narration…", async () => {
      button.textContent = "Preparing audio…";
      try {
        if (!players.has(key)) {
          const response = await api("example-audio", {
            attempt_id: r.attempt_id,
            kind,
          });
          const player = node(box, "audio", "");
          player.controls = true;
          player.src = response.audio;
          players.set(key, player);
        }
        const player = players.get(key);
        player.currentTime = 0;
        message("");
        await player.play();
      } finally {
        button.textContent = label;
      }
    });
}
function showCoaching(plan) {
  if (!plan) return;
  coaching = plan;
  $("coachGoal").value = plan.goal.target;
  const current = plan.current_score == null ? "Awaiting a score" : plan.current_score + "/100";
  $("coachProgress").textContent = current + " · Target " + plan.goal.target + " · " + plan.attempts_remaining + " attempts left";
  const advice = $("coachAdvice");
  advice.replaceChildren();
  if (plan.weakness && plan.status !== "goal_met") node(advice, "p", "Highest-impact gap · " + plan.weakness);
  if (plan.change) node(advice, "p", "Overall change · " + signed(plan.change.delta));
  if (plan.status === "goal_met") node(advice, "strong", "Goal met");
  if (plan.status === "paused") node(advice, "strong", "Paused");
  node(advice, "p", plan.reason);
  if (plan.status === "coaching") {
    node(advice, "p", plan.exercise);
    node(advice, "small", plan.success_condition);
    if (plan.evidence.length) node(advice, "blockquote", plan.evidence[0]);
  }
  $("coachPause").hidden = plan.status === "blocked" || plan.status === "goal_met";
  $("coachPause").textContent = plan.status === "paused" ? "Resume coaching" : "Pause coaching";
}

$("coachGoal").onchange = () => work("Updating coaching target…", async () => {
  showCoaching(await api("coach", {goal: $("coachGoal").valueAsNumber}));
  message("");
});
$("coachPause").onclick = () => work("Updating coaching…", async () => {
  showCoaching(await api("coach", {paused: coaching?.status !== "paused"}));
  message("");
});

function display(r) {
  const root = $("result");
  root.hidden = false;
  for (const player of players.values()) player.pause();
  root.replaceChildren();
  for (const name of ["marks", "history", "metrics"]) $(name).replaceChildren();
  const p = (tag, text) => node(root, tag, text);
  $("count").textContent =
    "Attempts · " + attempts.length + " / " + config.limit;
  attempts.forEach((a, i) => {
    const button = node(
      $("history"),
      "button",
      i + 1 + " · " + (a.overall_score ?? "—"),
    );
    if (a === r) button.className = "selected";
    button.onclick = () => display(a);
  });
  $("score").textContent = (r.overall_score ?? "—") + " / 100";
  const metric = (text) => node($("metrics"), "p", text);
  metric(
    r.assessed_weight_pct +
      "% assessed" +
      (r.provisional ? " · Provisional" : ""),
  );
  metric(r.mode + " · " + r.modality);
  const d = r.delivery;
  metric(
    d.word_count +
      " words · " +
      (d.duration_seconds
        ? d.duration_seconds.toFixed(1) +
          "s · " +
          d.wpm +
          " wpm · " +
          d.filler_count +
          " fillers"
        : "Timing unavailable"),
  );
  const diff = r.comparison;
  if (diff)
    metric("Previous " + diff.previous + " · Change " + signed(diff.delta));
  else if (attempts.indexOf(r) > 0)
    metric("Separate results · modality or assessed criteria differ.");
  const report = [
    r.mode +
      " · simulated score " +
      (r.overall_score ?? "—") +
      "/100 · " +
      r.assessed_weight_pct +
      "% assessed",
  ];
  if (diff) report.push("Change " + signed(diff.delta));
  for (const c of r.rubric.criteria) {
    const m = r.criteria.find((x) => x.id === c.id);
    const delta = diff?.changes[c.id];
    const label =
      c.name +
      " · " +
      (m.score ?? "Unverified") +
      (delta == null ? "" : " (" + signed(delta) + ")");
    report.push(label);
    node($("marks"), "h3", label);
    if (m.score != null)
      Object.assign(node($("marks"), "progress", ""), {
        max: 100,
        value: m.score,
      });
    node($("marks"), "small", c.weight + "% weight");
    m.evidence.forEach((q) => node($("marks"), "blockquote", "“" + q + "”"));
    node($("marks"), "p", m.feedback);
  }
  p("h2", "Original transcript");
  p("p", r.transcript);
  for (const [label, list] of [
    ["Strengths", r.strengths],
    ["Top fixes", r.improvements],
    ["Judge questions", r.follow_up_questions],
  ]) {
    if (list.length) p("h3", label);
    list.forEach((line) => p("p", "• " + line));
  }
  p("h2", "Improved script");
  p("p", r.improved_script);
  if (r.confirm.length) p("p", "Confirm · " + r.confirm.join(" "));
  p("small", r.warnings.join(" "));
  p("h3", "Synthetic voice · generated on demand");
  listen(root, r, "example", "Listen to improved pitch");
  listen(root, r, "comment", "Hear judge feedback");
  p("hr", "");
  p("button", "Copy report").onclick = async (e) => {
    await navigator.clipboard.writeText(
      [...report, ...r.improvements, ...r.follow_up_questions].join("\n"),
    );
    e.target.textContent = "Copied";
  };
  if (attempts.length < config.limit)
    p("button", "Record again").onclick = () => {
      textMode(false);
      $("discard").click();
      $("text").value = "";
      window.scrollTo(0, 0);
      $("record").focus();
    };
}
$("evaluate").onclick = () =>
  work("Evaluating your pitch…", async () => {
    const body = { rubric: rubric(), target_seconds: +$("target").value };
    if ($("text").hidden) {
      if (!clip) throw Error("Record or upload audio first.");
      body.audio = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(Error("Cannot read recording."));
        reader.readAsDataURL(clip);
      });
    } else body.text = $("text").value;
    $("coachProgress").textContent = "Evaluating this attempt…";
    let response;
    try {
      response = await api("evaluate", body);
    } catch (error) {
      showCoaching(coaching);
      throw error;
    }
    const { result } = response;
    showCoaching(response.coaching);
    const cached = attempts.find((a) => a.attempt_id === result.attempt_id);
    if (!cached) attempts.push(result);
    display(cached || result);
    message(
      cached
        ? "Identical submission · showing saved review."
        : attempts.length >= config.limit
          ? "Attempt limit reached. Delete session to start over."
          : config.linked ? "Review ready. Return to JudgeIQ in ASI:One and send your results command." : "Review ready.",
    );
  });
$("delete").onclick = () =>
  work("Deleting…", async () => {
    await api("delete");
    sessionStorage.removeItem("judge");
    location.reload();
  });
work("Loading…", async () => {
  config = await fetch(apiUrl("health")).then((r) => r.json());
  if (config.error) throw Error(config.error);
  if (config.linked) {
    const token = new URLSearchParams(location.hash.slice(1)).get("practice");
    if (token) {
      window.history.replaceState(null, "", location.pathname + location.search);
      config.connected = false;
      await api("exchange", {token});
      config.connected = true;
    }
    if (!config.connected) throw Error("Ask @judgeiq in ASI:One to Start practice, then open your private link.");
  }
  $("captionOption").hidden = !config.live_captions;
  $("mode").textContent =
    config.mode === "offline"
      ? "Offline · local only"
      : "Runware · billable " + config.mode;
  const history = await api("history");
  attempts = history.attempts;
  showCoaching(history.coaching);
  const saved = attempts[0]?.rubric;
  (saved?.criteria || config.criteria).forEach(criterion);
  if (saved) {
    $("target").value = saved.target_seconds;
    $("preset").selectedIndex =
      JSON.stringify(saved.criteria) === JSON.stringify(config.criteria)
        ? 0
        : 1;
    $("preset").onchange();
    display(attempts.at(-1));
  }
  message("");
});
