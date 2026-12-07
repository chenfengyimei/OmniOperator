import { RequestError, imagePreview } from "./api.js?v=20261208dev09";

const MIME_TYPES = new Set([
  "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp4", "audio/aac", "audio/ogg",
  "audio/flac", "audio/webm", "video/mp4", "video/webm", "video/ogg", "video/x-matroska",
]);
const FILE_LIMIT = 16 * 1024 * 1024;
const OPERATIONS = { subtitle: "在线字幕", transcribe: "语音转写", frames: "抽帧" };
const JOB_STATES = { queued: "排队", running: "运行中", done: "已完成", failed: "失败", cancelled: "已取消" };
const node = (id) => document.getElementById(id);

export function mountMediaPage({ getClient, onUnauthorized }) {
  let owner = null;
  let generation = 0;
  let busy = false;
  let loaded = false;
  let sources = [];
  let sourceCursor = null;
  let source = null;
  let jobs = [];
  let jobCursor = null;
  let job = null;
  let uploadedId = "";
  let transcript = null;
  let deleteTarget = null;
  const dialog = node("media-delete-dialog");
  const status = (message) => { node("media-status").textContent = message; };

  function options(id, rows, placeholder, selected, label) {
    const select = node(id);
    select.replaceChildren(new Option(placeholder, ""), ...rows.map((row) => new Option(label(row), row.id)));
    select.value = selected || "";
  }

  function controls() {
    node("media-refresh").disabled = !owner || busy;
    node("media-controls").disabled = !owner || busy;
    node("media-source-more").hidden = !sourceCursor;
    node("media-jobs-more").hidden = !jobCursor;
    node("media-delete").disabled = !source;
    node("media-source-actions").hidden = !source;
    node("media-cancel").disabled = !job || !["queued", "running"].includes(job.state);
    node("media-window-prev").disabled = !transcript || transcript.start <= 0;
    node("media-window-next").disabled = !transcript || transcript.end >= transcript.total_chars;
    const operation = node("media-operation");
    for (const item of operation.options) {
      item.disabled = (source?.kind?.startsWith("object_") && item.value === "subtitle") ||
        (source?.kind === "object_audio" && item.value === "frames");
    }
    if (operation.selectedOptions[0]?.disabled) operation.value = "transcribe";
    node("media-asr").hidden = node("media-asr").disabled = operation.value !== "transcribe";
    node("media-frame-options").hidden = node("media-frame-options").disabled = operation.value !== "frames";
  }

  function clearArtifacts() {
    transcript = null;
    node("media-window").hidden = true;
    node("media-window-text").textContent = "";
    node("media-frame-image").removeAttribute("src");
    node("media-frame-description").textContent = "";
    node("media-frame-preview").hidden = true;
  }

  function renderSource() {
    const detail = node("media-source-detail");
    detail.hidden = !source;
    detail.textContent = source ? [
      source.title,
      source.bvid ? "视频 " + source.bvid : "对象 " + source.object_id,
      "活跃作业 " + source.active_jobs,
    ].join("\n") : "";
    const rows = source && !sources.some((row) => row.id === source.id) ? [source, ...sources] : sources;
    options("media-source-list", rows, "选择媒体来源", source?.id, (row) => row.title || row.bvid || row.id);
  }

  function renderJobs() {
    const detail = node("media-job-detail");
    detail.hidden = !job;
    detail.textContent = job ? [
      `${OPERATIONS[job.operation] || job.operation} · ${JOB_STATES[job.state] || job.state}`,
      job.id, job.error_code, job.finished_at,
    ].filter(Boolean).join("\n") : "";
    const rows = job && !jobs.some((row) => row.id === job.id) ? [job, ...jobs] : jobs;
    options("media-job-list", rows, "选择作业", job?.id,
      (row) => `${OPERATIONS[row.operation] || row.operation} · ${JOB_STATES[row.state] || row.state}`);
  }

  function reset() {
    generation += 1;
    owner = null;
    loaded = busy = false;
    source = job = null;
    sources = [];
    jobs = [];
    sourceCursor = jobCursor = null;
    uploadedId = "";
    deleteTarget = null;
    if (dialog.open) dialog.close();
    for (const id of ["media-upload-form", "media-register-form", "media-job-form"]) node(id).reset();
    node("media-window-length").value = "4000";
    options("media-config", [], "选择 B 站配置", "", () => "");
    clearArtifacts();
    renderSource();
    renderJobs();
    node("media-processor-status").textContent = "";
    status("");
    controls();
  }

  async function run(message, action, failure = "暂时无法读取媒体状态，可以刷新重试。") {
    const api = getClient();
    if (!api || api !== owner || busy) return;
    const token = generation;
    const current = () => getClient() === api && token === generation;
    busy = true;
    controls();
    status(message);
    try {
      await action(api, current, AbortSignal.timeout(35000));
    } catch (error) {
      if (!current()) return;
      if (error instanceof RequestError && error.status === 401) {
        onUnauthorized();
        return;
      }
      const hint = error instanceof RequestError && ({
        404: "找不到此对象、来源或作业。请刷新当前 Agent 的媒体列表。",
        409: "媒体状态已变化，请刷新核对后再操作。",
        413: "文件超过实例接受的大小。",
        422: "实例未接受当前媒体来源或参数。请核对格式、配置与可用处理方式。",
        503: "实例暂时无法处理媒体请求。请刷新查看状态后再操作。",
      })[error.status];
      status(hint || failure);
    } finally {
      if (current()) {
        busy = false;
        controls();
      }
    }
  }

  function merged(previous, rows) {
    return [...new Map([...previous, ...rows].map((row) => [row.id, row])).values()];
  }

  async function readSources(api, current, signal, more = false) {
    const result = await api.mediaSources(more ? sourceCursor : null, signal);
    if (!current()) return;
    sources = merged(more ? sources : [], result.items);
    sourceCursor = result.next_after;
    renderSource();
  }

  async function readJobs(api, current, signal, more = false) {
    const result = await api.mediaJobs(source.id, more ? jobCursor : null, signal);
    if (!current()) return;
    jobs = merged(more ? jobs : [], result.items);
    jobCursor = result.next_after;
    if (job) {
      const selected = await api.mediaJob(job.id, signal);
      if (!current()) return;
      job = selected;
    }
    renderJobs();
  }

  async function selectSource(id, api, current, signal) {
    source = job = null;
    jobs = [];
    jobCursor = null;
    clearArtifacts();
    renderSource();
    renderJobs();
    const row = id ? await api.mediaSource(id, signal) : null;
    if (!current()) return;
    source = row;
    renderSource();
    if (source) await readJobs(api, current, signal);
  }

  function processor(row) {
    const missing = Object.entries(row.components || {}).filter(([, ready]) => !ready).map(([name]) => name);
    node("media-processor-status").textContent = missing.length
      ? "缺少组件 " + missing.join("、")
      : Object.keys(row.components || {}).length ? "组件齐备" : "可检查本机转写和抽帧组件";
  }

  function refresh() {
    return run("正在读取媒体来源…", async (api, current, signal) => {
      await readSources(api, current, signal);
      if (!current()) return;
      if (source) await selectSource(source.id, api, current, signal);
      const [configurations, health] = await Promise.allSettled([
        api.configurationsPage("channel", "", signal), api.mediaProcessor(signal),
      ]);
      if (!current()) return;
      if (configurations.status === "fulfilled") {
        const selected = node("media-config").value;
        const configs = configurations.value.items.filter((row) => row.enabled !== false);
        options("media-config", configs, "选择 B 站配置", selected, (row) => row.name);
      }
      if (health.status === "fulfilled") processor(health.value);
      else node("media-processor-status").textContent = "暂时无法读取处理器。";
      loaded = true;
      status(sources.length ? "已读取媒体来源。" : "还没有媒体来源。可以上传音视频或登记 B 站视频。");
    });
  }

  function show() {
    if (owner !== getClient()) {
      reset();
      owner = getClient();
    }
    if (!loaded) void refresh();
  }

  async function registered(row, api, current, signal) {
    await readSources(api, current, signal);
    if (!current()) return;
    await selectSource(row.id, api, current, signal);
    if (current()) status("已登记来源「" + row.title + "」。");
  }

  function submit(id, callback) {
    node(id).addEventListener("submit", (event) => {
      event.preventDefault();
      callback();
    });
  }

  node("media-refresh").addEventListener("click", refresh);
  node("media-upload-file").addEventListener("change", () => {
    uploadedId = "";
    const file = node("media-upload-file").files[0];
    if (file && !node("media-upload-title").value) {
      node("media-upload-title").value = file.name.replace(/\.[^.]+$/, "").slice(0, 300);
    }
  });
  submit("media-upload-form", () => {
    const file = node("media-upload-file").files[0];
    const title = node("media-upload-title").value.trim();
    if (!file || !file.size || file.size > FILE_LIMIT || !MIME_TYPES.has(file.type) || !title) {
      status("请选择不超过 16 MiB 的受支持音视频，并填写标题。");
      return;
    }
    void run("正在上传并登记媒体…", async (api, current, signal) => {
      if (!uploadedId) {
        const id = await api.uploadObject(file, file.type, signal);
        if (!current()) return;
        uploadedId = id;
      }
      status("文件已保存，正在登记来源…");
      const row = await api.mediaUpload(uploadedId, title, signal);
      if (!current()) return;
      uploadedId = "";
      node("media-upload-form").reset();
      await registered(row, api, current, signal);
    }, "暂时无法完成登记。请刷新核对已有来源，上传内容可继续用于登记。");
  });
  submit("media-register-form", () => {
    const config = node("media-config").value;
    const target = node("media-target").value.trim();
    if (!config || !/^BV[0-9A-Za-z]{10}$/.test(target)) {
      status("请选择 B 站配置并填写有效的 BV 号。");
      return;
    }
    void run("正在核对视频并登记来源…", async (api, current, signal) => {
      const row = await api.mediaRegister(config, target, signal);
      if (current()) await registered(row, api, current, signal);
    });
  });
  node("media-source-list").addEventListener("change", (event) => {
    const id = event.currentTarget.value;
    void run("正在读取所选来源…", async (api, current, signal) => {
      await selectSource(id, api, current, signal);
      if (current()) status(source ? "已读取所选来源。" : "");
    });
  });
  node("media-source-more").addEventListener("click", () => {
    void run("正在读取更多来源…", async (api, current, signal) => {
      await readSources(api, current, signal, true);
      if (current()) status("已读取更多来源。");
    });
  });
  node("media-operation").addEventListener("change", controls);

  submit("media-job-form", () => {
    if (!source) return;
    const operation = node("media-operation").value;
    const fields = { operation };
    if (operation === "transcribe") {
      fields.model = node("media-model").value.trim();
      fields.device = node("media-device").value;
      fields.compute_type = node("media-compute").value;
    }
    if (operation === "frames") {
      fields.count = Number(node("media-frame-count").value);
      fields.width = Number(node("media-frame-width").value);
      fields.select = node("media-frame-mode").value;
      const raw = node("media-frame-times").value.trim();
      if (raw) {
        const times = raw.split(/[,，]/).map((item) => item.trim());
        if (fields.select === "scenes" || times.length > 12 || times.some((time) => !/^\d+(?:\.\d+)?$/.test(time))) {
          status("指定时间点时使用等距模式，并填写最多 12 个非负秒数。");
          return;
        }
        fields.timestamps = times.map(Number);
      }
    }
    void run("正在提交作业…", async (api, current, signal) => {
      const receipt = await api.mediaSubmit(source.id, fields, signal);
      if (!current()) return;
      job = receipt;
      renderJobs();
      await readJobs(api, current, signal);
      if (current()) status("作业已受理。可刷新读取处理结果。");
    }, "作业受理结果待核对。请先刷新作业列表。");
  });
  for (const [id, more] of [["media-jobs-refresh", false], ["media-jobs-more", true]]) {
    node(id).addEventListener("click", () => {
      if (!source) return;
      void run("正在读取作业…", async (api, current, signal) => {
        await readJobs(api, current, signal, more);
        if (current()) status(jobs.length ? "已读取作业。" : "此来源还没有作业。");
      });
    });
  }
  node("media-job-list").addEventListener("change", (event) => {
    const id = event.currentTarget.value;
    void run("正在读取作业详情…", async (api, current, signal) => {
      const row = id ? await api.mediaJob(id, signal) : null;
      if (!current()) return;
      job = row;
      renderJobs();
      status(row ? "已读取作业详情。" : "");
    });
  });
  node("media-cancel").addEventListener("click", () => {
    if (!job || !["queued", "running"].includes(job.state)) return;
    void run("正在提交取消请求…", async (api, current, signal) => {
      const receipt = await api.mediaCancel(job.id, signal);
      if (!current()) return;
      job = receipt;
      renderJobs();
      await readJobs(api, current, signal);
      if (current()) status("当前作业状态为「" + (JOB_STATES[job.state] || job.state) + "」。");
    }, "取消结果待核对。请刷新所选作业。");
  });

  async function readWindow(id, start, api, current, signal) {
    const length = Math.min(12000, Math.max(1, Math.floor(Number(node("media-window-length").value) || 4000)));
    const data = await api.mediaWindow(id, start, length, signal);
    if (!current()) return;
    transcript = data;
    node("media-window-text").textContent =
      `${data.language || "语言未标注"} · ${data.start}–${data.end} / ${data.total_chars} 字符\n\n${data.text}`;
    node("media-window").hidden = false;
    status("已读取转写窗口。");
  }

  node("media-transcript").addEventListener("click", () => {
    if (!source) return;
    void run("正在读取转写…", async (api, current, signal) => {
      const latest = await api.mediaSource(source.id, signal);
      if (!current()) return;
      transcript = null;
      node("media-window").hidden = true;
      if (!latest.latest_transcript_id) {
        status("此来源还没有完成的字幕或转写。");
        return;
      }
      await api.mediaTranscript(latest.latest_transcript_id, signal);
      if (current()) await readWindow(latest.latest_transcript_id, 0, api, current, signal);
    });
  });
  for (const [id, next] of [["media-window-prev", false], ["media-window-next", true]]) {
    node(id).addEventListener("click", () => {
      if (!transcript) return;
      const start = next ? transcript.end : Math.max(0, transcript.start - (transcript.end - transcript.start));
      void run("正在读取转写窗口…", (api, current, signal) =>
        readWindow(transcript.transcript_id, start, api, current, signal));
    });
  }
  node("media-frames").addEventListener("click", () => {
    if (!source) return;
    void run("正在读取帧拼图…", async (api, current, signal) => {
      const latest = await api.mediaSource(source.id, signal);
      if (!current()) return;
      node("media-frame-image").removeAttribute("src");
      node("media-frame-preview").hidden = true;
      if (!latest.latest_frames_id) {
        status("此来源还没有完成的帧拼图。");
        return;
      }
      const frames = await api.mediaFrames(latest.latest_frames_id, signal);
      if (!current()) return;
      const blob = await api.objectBlob(frames.object_id, signal);
      const preview = await imagePreview(blob, "image/png");
      if (!current()) return;
      node("media-frame-image").src = preview;
      node("media-frame-description").textContent = `${frames.frame_count} 帧 · ${frames.width} × ${frames.height}`;
      node("media-frame-preview").hidden = false;
      status("已读取帧拼图。");
    });
  });
  node("media-probe").addEventListener("click", () => {
    void run("正在检查本地组件…", async (api, current, signal) => {
      const result = await api.mediaProbe(signal);
      if (!current()) return;
      processor(result);
      status("已读取本地组件检查结果。");
    });
  });
  node("media-delete").addEventListener("click", () => {
    if (!source) return;
    deleteTarget = source.id;
    dialog.returnValue = "";
    node("media-delete-title").textContent = "删除「" + source.title + "」？";
    dialog.showModal();
  });
  dialog.addEventListener("close", () => {
    const id = deleteTarget;
    deleteTarget = null;
    if (dialog.returnValue !== "delete" || !id || source?.id !== id) return;
    void run("正在删除媒体来源…", async (api, current, signal) => {
      await api.mediaDelete(id, signal);
      if (!current()) return;
      await selectSource("", api, current, signal);
      if (!current()) return;
      await readSources(api, current, signal);
      if (current()) status("来源已删除。");
    }, "删除结果待核对。请先刷新媒体来源。");
  });

  return { show, reset };
}
