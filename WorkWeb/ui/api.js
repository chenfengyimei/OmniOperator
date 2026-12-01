/** @typedef {{ id: string, title: string, at: string }} Session */
/** @typedef {{ id: string, name: string, version: number | null }} Artifact */
/** @typedef {{ id: string, role: "user" | "assistant", text: string, at: string, runId: string, artifacts: Artifact[] }} Message */
/** @typedef {{ kind: string, at: string, data: Record<string, unknown> }} RunEvent */
/** @typedef {{ id: string, inputId: string, label: string, state: string, at: string }} Run */
/** @typedef {{ id: string, name: string }} Agent */
/** @typedef {{ ready: boolean | null, name: string }} Model */

const root = "/api/v1";
const API_VERSION = 1;
const record = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const text = (value) => typeof value === "string" ? value : "";
const items = (value) => record(value) && Array.isArray(value.items) ? value.items.filter(record) : [];
const nullableText = (value) => value === undefined || value === null ? null : text(value);
const nullableInteger = (value) => Number.isInteger(value) ? value : null;
const nullableBoolean = (value) => typeof value === "boolean" ? value : null;

function artifacts(value) {
  if (!Array.isArray(value)) return [];
  return value.filter(record).flatMap((item) => {
    const id = text(item.artifact_id);
    if (!id) return [];
    return [{ id, name: text(item.name) || "产物", version: Number.isInteger(item.version) ? item.version : null }];
  });
}

/** The request reached the instance but was refused. */
export class RequestError extends Error {
  constructor(status) {
    super("请求未完成");
    this.status = status;
  }
}

/** The browser could not reach the instance at all. */
export class TransportError extends Error {
  constructor() {
    super("无法连接实例");
  }
}

/** The instance answered with a shape this build does not understand. */
export class ProtocolError extends Error {
  constructor(reason) {
    super("实例响应不符合预期");
    this.reason = reason;
  }
}

/** Local owner-token bootstrap is unavailable; the UI falls back to a manual token. */
export class BootstrapError extends Error {
  constructor(reason) {
    super("本机自动连接不可用");
    this.reason = reason;
  }
}

async function json(response) {
  try {
    return await response.json();
  } catch {
    throw new ProtocolError("json");
  }
}

async function reachable(url, options) {
  try {
    return await fetch(url, options);
  } catch (error) {
    if (options?.signal?.aborted) throw error;
    throw new TransportError();
  }
}

const loopback = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);

/**
 * Ask the same-origin instance for its local owner token.
 *
 * Mirrors the V2 entry: probe the public OpenAPI document first so an older
 * instance produces no failing request, then use the existing three-gate
 * bootstrap endpoint. The token is returned to the caller and never stored.
 */
export async function bootstrapLocalToken() {
  if (!loopback.has(location.hostname)) throw new BootstrapError("remote");
  const options = { signal: AbortSignal.timeout(15000) };
  let schema;
  try {
    schema = await reachable("/openapi.json", {
      cache: "no-store",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      ...options,
    });
  } catch {
    throw new BootstrapError("unreachable");
  }
  if (!schema.ok) throw new BootstrapError("unavailable");
  const spec = await json(schema).catch(() => null);
  if (!record(spec) || !record(spec.paths) || !spec.paths["/api/v1/owner-token/local"]) {
    throw new BootstrapError("absent");
  }
  let response;
  try {
    response = await reachable(root + "/owner-token/local", {
      cache: "no-store",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      redirect: "error",
      ...options,
    });
  } catch {
    throw new BootstrapError("unreachable");
  }
  if (response.status === 403) throw new BootstrapError("remote");
  if (!response.ok) throw new BootstrapError("unavailable");
  const payload = await json(response);
  const token = text(payload.token);
  if (!token) throw new BootstrapError("empty");
  return token;
}

export class WorkbenchClient {
  #token;
  #agent;
  #agentName;
  #mainId;
  #workflow;

  constructor(token) {
    this.#token = token;
  }

  async #request(path, signal, body, method) {
    const headers = { Authorization: "Bearer " + this.#token, Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const response = await reachable(root + path, {
      method: method || (body === undefined ? "GET" : "POST"),
      body: body === undefined ? undefined : JSON.stringify(body),
      headers,
      signal,
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
    });
    if (!response.ok) throw new RequestError(response.status);
    return response;
  }

  #scope(path) {
    return "/agents/" + encodeURIComponent(this.#agent) + path;
  }

  async version(signal) {
    const payload = await json(await this.#request("/version", signal));
    if (!record(payload) || payload.api_version !== API_VERSION) throw new ProtocolError("api_version");
    return { apiVersion: payload.api_version, build: text(payload.build_id) };
  }

  /** @returns {Promise<Agent[]>} */
  async agents(signal) {
    const payload = await json(await this.#request("/agents", signal));
    return items(payload).filter((row) => text(row.id)).map((row) => ({
      id: text(row.id),
      name: text(row.name) || "未命名 Agent",
    }));
  }

  /** 读取单个空间的当前名称与修订号；重命名对话框据此预填并防御并发。 */
  async agent(id, signal) {
    const payload = await json(await this.#request("/agents/" + encodeURIComponent(id), signal));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("agent");
    return { id: text(payload.id), name: text(payload.name) || "未命名 Agent", revision: payload.revision };
  }

  /** 新建独立空间：全新默认配置，不复制当前空间的消息、记忆、模型凭据或权限。 */
  async createAgent(name, signal) {
    const response = await this.#request("/agents", signal, { name }, "POST");
    const row = await json(response);
    if (!record(row) || !text(row.id)) throw new ProtocolError("agent");
    return { id: text(row.id), name: text(row.name) || name, revision: row.revision };
  }

  /** 重命名空间；修订号不符时实例返回 409，调用方保留本地草稿等待核对。 */
  async renameAgent(id, name, revision, signal) {
    const response = await this.#request(
      "/agents/" + encodeURIComponent(id), signal, { name, revision }, "PUT",
    );
    const row = await json(response);
    if (!record(row) || !text(row.id)) throw new ProtocolError("agent");
    return { id: text(row.id), name: text(row.name) || name, revision: row.revision };
  }

  select(agent) {
    this.#agent = text(agent?.id);
    this.#agentName = text(agent?.name) || "我的 Agent";
    this.#mainId = "";
    this.#workflow = false;
  }

  /** Read one model profile to decide whether a turn can run. */
  async #model(signal) {
    try {
      const settings = await json(await this.#request(this.#scope("/settings"), signal));
      const profileId = record(settings.value) ? text(settings.value.model_profile_id) : "";
      if (!profileId) return { ready: false, name: "" };
      const profile = await json(await this.#request(
        this.#scope("/configurations/" + encodeURIComponent(profileId)), signal,
      ));
      const name = text(profile.name);
      const model = record(profile.value) ? text(profile.value.model) : "";
      return { ready: profile.enabled === true && Boolean(model), name };
    } catch (error) {
      if (signal?.aborted) throw error;
      if (error instanceof RequestError && (error.status === 401 || error.status === 403)) throw error;
      // Older instances may not expose settings here. Keep the state unknown
      // instead of blocking a workspace that can still run a turn.
      return { ready: null, name: "" };
    }
  }

  async workspace(signal) {
    const [sessions, binding, model] = await Promise.all([
      this.sessions(signal),
      this.#request(this.#scope("/omniweave/main-session"), signal).then(json).catch((error) => {
        if (signal?.aborted || error instanceof TransportError) throw error;
        if (error instanceof RequestError && error.status === 401) throw error;
        return {};
      }),
      this.#model(signal),
    ]);
    const bound = record(binding) ? binding : {};
    const mainId = this.#mainId = text(bound.session_id);
    this.#workflow = bound.enabled === true;
    return {
      name: this.#agentName,
      sessions,
      mainId: mainId || (bound.enabled === true ? "" : sessions[0]?.id || ""),
      canStart: bound.enabled !== true,
      workflow: { enabled: bound.enabled === true, bound: Boolean(mainId) },
      model,
    };
  }

  async settings(signal) {
    return json(await this.#request(this.#scope("/settings"), signal));
  }

  async saveSettings(patch, signal) {
    const settings = await this.settings(signal);
    if (!record(settings.value)) throw new ProtocolError("settings");
    const value = { ...settings.value, ...patch };
    const response = await this.#request(
      this.#scope("/settings"), signal, { revision: settings.revision, value }, "PUT",
    );
    return json(response);
  }

  async models(signal) {
    const response = await this.#request(this.#scope("/configurations"), signal);
    return items(await json(response)).filter((row) => record(row) &&
      row.kind === "model" && row.enabled === true && !row.deleted_at)
      .map((row) => ({
        id: text(row.id),
        name: text(row.name) || "未命名模型",
        revision: Number.isInteger(row.revision) ? row.revision : null,
      })).filter((row) => row.id);
  }

  async modelProfile(profileId, signal) {
    const response = await this.#request(
      this.#scope("/configurations/" + encodeURIComponent(profileId)), signal,
    );
    const row = await json(response);
    return {
      id: text(row.id),
      name: text(row.name),
      enabled: row.enabled === true,
      revision: Number.isInteger(row.revision) ? row.revision : null,
      value: record(row.value) ? row.value : {},
    };
  }

  async createModel({ name, model, baseUrl, credentialRef }, signal) {
    const settings = await this.settings(signal);
    const currentId = settings.value && typeof settings.value === "object" ?
      text(settings.value.model_profile_id) : "";
    if (!currentId) throw new ProtocolError("settings");
    const profile = await this.modelProfile(currentId, signal);
    const response = await this.#request(this.#scope("/configurations"), signal, {
      kind: "model",
      name,
      enabled: true,
      value: { ...profile.value, model, base_url: baseUrl || "", credential_ref: credentialRef || "" },
    });
    const row = await json(response);
    const id = text(row.id);
    if (!id) throw new ProtocolError("model");
    return { id, name: text(row.name) || name };
  }

  async archiveModel(profileId, revision, signal) {
    const response = await this.#request(
      this.#scope("/configurations/" + encodeURIComponent(profileId) +
        "?revision=" + encodeURIComponent(revision)),
      signal, undefined, "DELETE",
    );
    const row = await json(response);
    if (row.archived !== true) throw new ProtocolError("model");
    return true;
  }

  async saveModel(profileId, { name, model, baseUrl, credentialRef, revision }, signal) {
    const profile = await this.modelProfile(profileId, signal);
    // 修订号以打开表单时读到的为准：并发保存在此期间推进修订时如实返回 409，
    // 调用方保留草稿等核对；不能用提交时的最新值吞掉并发改动。
    const base = Number.isInteger(revision) ? revision :
      Number.isInteger(profile.revision) ? profile.revision : null;
    if (!base) throw new ProtocolError("model");
    const response = await this.#request(
      this.#scope("/configurations/" + encodeURIComponent(profileId)), signal,
      {
        name,
        enabled: profile.enabled,
        revision: base,
        value: { ...profile.value, model, base_url: baseUrl || "", credential_ref: credentialRef || "" },
      },
      "PUT",
    );
    const row = await json(response);
    return { id: profileId, name: text(row.name) || name, revision: row.revision ?? null };
  }

  /** 连接测试：用所存配置发起一次最小真实调用（输出上限 16 token），不创建运行。 */
  async probeModel(profileId, signal) {
    const response = await this.#request(
      this.#scope("/configurations/" + encodeURIComponent(profileId) + "/probe"), signal, {}, "POST",
    );
    const row = await json(response);
    if (row.ok !== true) throw new ProtocolError("model");
    return { model: text(row.model), content: text(row.content) };
  }

  /** 凭据引用列表（实例所有者级，含状态与授权代次；不回显密钥）。 */
  async credentialsPage(after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) : "";
    const payload = await json(await this.#request("/credentials" + query, signal));
    return {
      items: items(payload).filter((row) => text(row.id)).map((row) => ({
        id: text(row.id),
        reference: text(row.reference),
        referenceSha: text(row.reference_sha256),
        state: text(row.state),
        revision: Number.isInteger(row.revision) ? row.revision : null,
        authorityEpoch: Number.isInteger(row.authority_epoch) ? row.authority_epoch : null,
      })),
      nextAfter: text(payload.next_after),
    };
  }

  /** 单条凭据详情（含核查策略、指纹与进行中操作；不含密钥值）。 */
  async credential(identity, signal) {
    const row = await json(await this.#request("/credentials/" + encodeURIComponent(identity), signal));
    if (!record(row) || !text(row.id)) throw new ProtocolError("credential");
    return {
      id: text(row.id),
      reference: text(row.reference),
      referenceSha: text(row.reference_sha256),
      state: text(row.state),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      authorityEpoch: Number.isInteger(row.authority_epoch) ? row.authority_epoch : null,
      policy: text(row.policy),
      fingerprint: text(row.fingerprint),
      currentOperation: record(row.current_operation) ? text(row.current_operation.state) || "进行中" : "",
    };
  }

  /** 操作与核查历史；reviews=true 时取核查记录。 */
  async credentialHistory(identity, reviews, signal) {
    const path = reviews ? "/reviews" : "/operations";
    const payload = await json(await this.#request(
      "/credentials/" + encodeURIComponent(identity) + path + "?limit=50", signal,
    ));
    return items(payload).map((row) => ({
      id: text(row.id),
      operation: text(row.operation),
      state: text(row.state),
      errorCode: text(row.error_code),
      decision: text(row.decision),
      evidence: text(row.evidence),
      at: text(row.created_at),
    }));
  }

  /** 登记引用：允许未来尝试使用；不读取密钥。 */
  async registerCredential(reference, signal) {
    const response = await this.#request("/credentials/register", signal, { reference }, "POST");
    const row = await json(response);
    if (!record(row) || !text(row.id)) throw new ProtocolError("credential");
    return { id: text(row.id), state: text(row.state) || "ready" };
  }

  /** 写入/轮换密钥值；实例只留审计记录，不回显。 */
  async saveCredential(reference, value, signal) {
    await this.#request(
      "/credentials?reference=" + encodeURIComponent(reference), signal, { value }, "PUT",
    );
    return true;
  }

  /** 删除密钥并撤销未来使用（投递授权同时撤销）。 */
  async deleteCredential(reference, signal) {
    await this.#request(
      "/credentials?reference=" + encodeURIComponent(reference), signal, undefined, "DELETE",
    );
    return true;
  }

  /** 提交人工核查：用详情快照的修订/代次/指纹/策略 + 结论与依据。 */
  async reviewCredential(identity, body, signal) {
    const response = await this.#request(
      "/credentials/" + encodeURIComponent(identity) + "/review", signal, body, "POST",
    );
    const row = await json(response);
    if (!record(row)) throw new ProtocolError("credential");
    return { state: text(row.state) };
  }

  async switchModel(profileId, signal) {
    const saved = await this.saveSettings({ model_profile_id: profileId }, signal);
    const model = await this.#model(signal);
    return { model, revision: saved.revision, value: saved.value };
  }

  /** @returns {Promise<Session[]>} */
  async sessions(signal) {
    const response = await this.#request(this.#scope("/sessions"), signal);
    return items(await json(response)).filter((row) => text(row.id))
      .map((row) => ({
        id: row.id,
        title: text(row.title) || "未命名会话",
        at: text(row.created_at) || text(row.updated_at),
        seq: Number.isInteger(row.next_seq) ? row.next_seq : null,
      }));
  }

  /** Skills usable in this turn; the instance filters by platform and enabled state. */
  async availableSkills(signal) {
    const payload = await json(await this.#request(this.#scope("/skills/available"), signal));
    return items(payload).filter((row) => text(row.id)).map((row) => ({
      id: text(row.id),
      name: text(row.name) || "未命名技能",
      description: text(row.description),
    }));
  }

  async renameSession(session, title, signal) {
    const response = await this.#request(
      this.#scope("/sessions/" + encodeURIComponent(session)), signal, { title }, "PUT",
    );
    const row = await json(response);
    if (!text(row.id)) throw new ProtocolError("session");
    return { id: text(row.id), title: text(row.title) || title };
  }

  /** @returns {Promise<Message[]>} */
  async messages(session, signal) {
    if (!session) return [];
    const response = await this.#request(this.#scope("/sessions/" + encodeURIComponent(session) + "/messages"), signal);
    return items(await json(response)).filter((row) => row.role === "user" || row.role === "assistant")
      .map((row) => {
        const delivery = record(row.omniweave_delivery) ? row.omniweave_delivery : null;
        return {
          id: text(row.id),
          role: row.role,
          text: text(row.content),
          at: text(row.created_at),
          // 回复要挂上自己那次运行的调用链；run_id 由会话消息投影直接给出。
          runId: text(row.run_id),
          images: Array.isArray(row.images) ? row.images : [],
          artifacts: delivery ? artifacts(delivery.artifacts) : [],
          delivery: delivery !== null,
          deliveryVersion: delivery && Number.isInteger(delivery.goal_version) ? delivery.goal_version : null,
        };
      });
  }

  async artifactShares(session, artifactId, signal) {
    const path = "/omniweave/sessions/" + encodeURIComponent(session) +
      "/artifacts/" + encodeURIComponent(artifactId) + "/shares";
    const response = await this.#request(this.#scope(path), signal);
    const payload = await json(response);
    const rows = record(payload) && Array.isArray(payload.items) ? payload.items : [];
    return rows.map((row) => text(row)).filter(Boolean);
  }

  async revokeArtifactShare(session, artifactId, readerKey, signal) {
    const path = "/omniweave/sessions/" + encodeURIComponent(session) +
      "/artifacts/" + encodeURIComponent(artifactId) + "/shares/" + encodeURIComponent(readerKey);
    await this.#request(this.#scope(path), signal, undefined, "DELETE");
  }

  async artifact(session, artifactId, signal) {
    const path = "/omniweave/sessions/" + encodeURIComponent(session) + "/artifacts/" + encodeURIComponent(artifactId) + "/content";
    return (await this.#request(this.#scope(path), signal)).text();
  }

  /** @returns {Promise<Memory[]>} */
  async extensions(signal) {
    const response = await this.#request(this.#scope("/extensions"), signal);
    return items(await json(response)).filter(record).map((row) => ({
      id: text(row.id),
      name: text(row.name) || text(row.title) || "未命名扩展",
      version: text(row.version),
      enabled: row.enabled !== false,
    })).filter((row) => row.id);
  }

  async mcpServers(signal) {
    const response = await this.#request(this.#scope("/mcp/servers"), signal);
    const payload = await json(response);
    const runtime = record(payload.runtime) ? payload.runtime : {};
    return {
      items: items(payload).filter(record).map((row) => ({
        id: text(row.id) || text(row.config_id),
        name: text(row.name) || text(row.config_name) || "未命名服务器",
        state: text(row.state) || "unknown",
        tools: Number.isInteger(row.tool_count) ? row.tool_count : null,
        error: text(row.error_code),
      })).filter((row) => row.id || row.name),
      runtime: {
        resident: Number.isInteger(runtime.resident) ? runtime.resident : null,
        pending: Number.isInteger(runtime.pending) ? runtime.pending : null,
        maxSessions: Number.isInteger(runtime.max_sessions) ? runtime.max_sessions : null,
      },
    };
  }

  async schedules(signal) {
    const response = await this.#request(this.#scope("/schedules"), signal);
    return items(await json(response)).filter(record).map((row) => ({
      id: text(row.id),
      name: text(row.name) || "未命名计划",
      enabled: row.enabled === true,
      revision: Number.isInteger(row.revision) ? row.revision : null,
      value: record(row.value) ? row.value : {},
      nextDue: text(row.next_due) || text(row.next_run_at),
    })).filter((row) => row.id);
  }

  async channels(signal) {
    const response = await this.#request(this.#scope("/deliveries/channels"), signal);
    return items(await json(response)).filter(record).map((row) => {
      const value = record(row.value) ? row.value : {};
      return {
        id: text(row.id),
        name: text(row.name) || "未命名渠道",
        driver: text(row.driver) || text(value.driver),
        available: row.available === true,
        error: text(row.error_code),
      };
    }).filter((row) => row.id);
  }

  async createSchedule({ name, prompt, time, timezone }, signal) {
    const [hour, minute] = time.split(":").map((value) => Number(value));
    const expression = `${minute} ${hour} * * *`;
    const response = await this.#request(this.#scope("/schedules"), signal, {
      name,
      enabled: false,
      value: { kind: "cron", expression, timezone, prompt },
    });
    const row = await json(response);
    const id = text(row.id);
    if (!id) throw new ProtocolError("schedule");
    return { id, name: text(row.name) || name, expression };
  }

  async saveSchedule(row, enabled, signal) {
    const response = await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(row.id)), signal,
      { name: row.name, enabled, revision: row.revision, value: row.value },
      "PUT",
    );
    return json(response);
  }

  async archiveSchedule(scheduleId, revision, signal) {
    const response = await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) +
        "?revision=" + encodeURIComponent(revision)),
      signal, undefined, "DELETE",
    );
    const row = await json(response);
    if (row.archived !== true) throw new ProtocolError("schedule");
    return true;
  }

  async scheduleHistory(scheduleId, signal) {
    const response = await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) + "/history"), signal,
    );
    return items(await json(response)).filter(record).map((row) => ({
      revision: Number.isInteger(row.revision) ? row.revision : null,
      name: text(row.name) || "未命名计划",
      enabled: row.enabled === true,
      value: record(row.value) ? row.value : row,
      at: text(row.created_at),
    })).filter((row) => row.revision !== null);
  }

  async scheduleOccurrences(scheduleId, signal) {
    const response = await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) + "/occurrences"), signal,
    );
    return items(await json(response)).filter(record).map((row) => ({
      sequence: Number.isInteger(row.sequence) ? row.sequence : null,
      localTime: text(row.local_time),
      state: text(row.state) || "unknown",
      runState: text(row.run_state),
      error: text(row.error_code),
    })).filter((row) => row.sequence !== null);
  }

  async memories(signal) {    const response = await this.#request(this.#scope("/memory"), signal);
    return items(await json(response)).filter(record).map((row) => ({
      id: text(row.id),
      content: text(row.content),
      kind: text(row.kind) || "fact",
      at: text(row.created_at),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      importance: Number.isInteger(row.importance) ? row.importance : null,
      pinned: row.pinned === true,
    })).filter((row) => row.id && row.content);
  }

  async searchMemories(query, signal) {
    const response = await this.#request(
      this.#scope("/memory?q=" + encodeURIComponent(query)), signal,
    );
    return items(await json(response)).filter(record).map((row) => ({
      id: text(row.id),
      content: text(row.content),
      kind: text(row.kind) || "fact",
      at: text(row.created_at),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      importance: Number.isInteger(row.importance) ? row.importance : null,
      pinned: row.pinned === true,
    })).filter((row) => row.id && row.content);
  }

  async remember(content, signal) {
    const response = await this.#request(this.#scope("/memory"), signal, { content });
    const item = await json(response);
    if (!text(item.id)) throw new ProtocolError("memory");
    return text(item.id);
  }

  async forgetMemory(memoryId, revision, signal) {
    const path = "/memory/" + encodeURIComponent(memoryId) + "?revision=" + encodeURIComponent(revision);
    const response = await this.#request(this.#scope(path), signal, undefined, "DELETE");
    if ((await json(response)).deleted !== true) throw new ProtocolError("memory_forget");
  }

  /** @returns {Promise<Document[]>} */
  async documents(signal) {
    const response = await this.#request(this.#scope("/documents"), signal);
    return items(await json(response)).filter(record).map((row) => ({
      id: text(row.id) || text(row.document_id),
      title: text(row.title),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      at: text(row.created_at),
    })).filter((row) => row.id && row.title);
  }

  async searchDocuments(query, signal) {
    const path = "/documents/search?q=" + encodeURIComponent(query);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => ({
        documentId: text(row.document_id),
        title: text(row.title),
        content: text(row.content),
        revision: Number.isInteger(row.revision) ? row.revision : null,
      })).filter((row) => row.documentId && row.title),
      mode: text(payload.mode),
      degradedReason: text(payload.degraded_reason),
    };
  }

  async document(documentId, signal, revisionId) {
    let path = "/documents/" + encodeURIComponent(documentId);
    if (revisionId) path += "?revision_id=" + encodeURIComponent(revisionId);
    const response = await this.#request(this.#scope(path), signal);
    const row = await json(response);
    const id = text(row.id) || text(row.document_id);
    if (!id) throw new ProtocolError("document");
    return {
      id,
      title: text(row.title),
      content: text(row.content),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      at: text(row.created_at),
    };
  }

  async documentHistory(documentId, signal) {
    const response = await this.#request(
      this.#scope("/documents/" + encodeURIComponent(documentId) + "/revisions"), signal,
    );
    return items(await json(response)).filter(record).map((row) => ({
      revisionId: text(row.id),
      revision: Number.isInteger(row.revision) ? row.revision : null,
      at: text(row.created_at),
    })).filter((row) => row.revisionId && row.revision !== null);
  }

  async documentIndexes(documentId, signal) {
    const response = await this.#request(
      this.#scope("/documents/" + encodeURIComponent(documentId) + "/indexes"), signal,
    );
    const payload = await json(response);
    const full = items(payload).filter(record).find((row) => text(row.kind) === "full_text");
    const vector = record(payload.vector) ? payload.vector : {};
    return {
      fullText: full ? {
        state: text(full.state),
        version: text(full.version),
        at: text(full.completed_at),
      } : null,
      vectorAvailable: vector.available === true,
      vectorReason: text(vector.reason),
    };
  }

  async rebuildDocumentIndex(documentId, signal) {
    const response = await this.#request(
      this.#scope("/documents/" + encodeURIComponent(documentId) + "/indexes"), signal,
      { kind: "full_text" },
    );
    const row = await json(response);
    return { state: text(row.state), version: text(row.version) };
  }

  async saveDocument(document, signal) {
    const path = document.id ? "/documents/" + encodeURIComponent(document.id) : "/documents";
    const body = {
      title: document.title,
      content: document.content,
      revision: document.revision || 0,
    };
    const response = await this.#request(this.#scope(path), signal, body, document.id ? "PUT" : "POST");
    const row = await json(response);
    const id = text(row.id) || text(row.document_id);
    if (!id) throw new ProtocolError("document");
    return text(row.id) || text(row.document_id);
  }

  async forgetDocument(documentId, revision, signal) {
    const path = "/documents/" + encodeURIComponent(documentId) + "?revision=" + encodeURIComponent(revision);
    const response = await this.#request(this.#scope(path), signal, undefined, "DELETE");
    if ((await json(response)).erased !== true) throw new ProtocolError("document_erase");
  }

  /** 遗忘一条消息及其派生内容：原文删除会连带清除关联记忆与摘要并停用已有历史上下文。 */
  async forgetMessage(messageId, signal) {
    const path = "/messages/" + encodeURIComponent(messageId);
    const response = await this.#request(this.#scope(path), signal, undefined, "DELETE");
    if ((await json(response)).erased !== true) throw new ProtocolError("message_erase");
  }

  /** 会话级上下文总览（只读）：窗口估算/保留历史/回合快照/持久摘要，全部数字来自已落库事实。 */
  async contextOverview(sessionId, signal) {
    return json(await this.#request(
      this.#scope("/sessions/" + encodeURIComponent(sessionId) + "/context-overview"), signal,
    ));
  }

  /** 最近一次运行的上下文登记：快照与摘要引用（含摘要 id）。 */
  async runContext(runId, signal) {
    return json(await this.#request(
      this.#scope("/runs/" + encodeURIComponent(runId) + "/context"), signal,
    ));
  }

  /** 持久摘要回执：state=ready 时带正文；来源被擦除后显示失效原因。 */
  async summary(summaryId, signal) {
    return json(await this.#request(
      this.#scope("/summaries/" + encodeURIComponent(summaryId)), signal,
    ));
  }

  /**
   * 实时事件流（SSE）。帧只携带失效通知（count/run_ids/has_more）与状态信号
   * （reset/unauthenticated/closing/end），内容仍走常规查询。
   * 逐帧回调 onEvent({event, id, data})；单帧 8 KiB、单块 64 KiB 上限，
   * 解析失败按 ProtocolError 结束。正常读到流结束（Lifetime 续期前）返回。
   */
  async eventStream({ cursor, signal, onEvent, onActivity }) {
    const headers = {
      Authorization: "Bearer " + this.#token,
      Accept: "text/event-stream",
      ...(cursor ? { "Last-Event-ID": cursor } : {}),
    };
    const response = await reachable(root + this.#scope("/events/stream"), {
      headers,
      signal,
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
    });
    if (!response.ok) throw new RequestError(response.status);
    const kind = (response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
    if (kind !== "text/event-stream" || !response.body) throw new ProtocolError("event_stream_type");
    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8", { fatal: true });
    let pending = "";
    let frameBytes = 0;
    let event = "";
    let id = "";
    const data = [];
    const flush = async () => {
      if (!data.length) return;
      let payload;
      try {
        payload = JSON.parse(data.join("\n"));
      } catch {
        throw new ProtocolError("event_stream_invalid");
      }
      data.length = 0;
      await onEvent({ event, id, data: payload });
      event = "";
      id = "";
    };
    try {
      while (!signal.aborted) {
        const { value, done } = await reader.read();
        if (done) return;
        if (onActivity) onActivity();
        if (value.byteLength > 65536) throw new ProtocolError("event_stream_chunk_limit");
        pending += decoder.decode(value, { stream: true });
        let newline;
        while ((newline = pending.indexOf("\n")) >= 0) {
          let line = pending.slice(0, newline);
          pending = pending.slice(newline + 1);
          if (line.endsWith("\r")) line = line.slice(0, -1);
          frameBytes += line.length + 1;
          if (frameBytes > 8192) throw new ProtocolError("event_stream_frame_limit");
          if (!line) {
            await flush();
            frameBytes = 0;
            if (signal.aborted) return;
          } else if (!line.startsWith(":")) {
            const colon = line.indexOf(":");
            const field = colon < 0 ? line : line.slice(0, colon);
            let text2 = colon < 0 ? "" : line.slice(colon + 1);
            if (text2.startsWith(" ")) text2 = text2.slice(1);
            if (field === "event") event = text2;
            if (field === "id") id = text2;
            if (field === "data") data.push(text2);
          }
        }
      }
    } finally {
      // cancel 不等待：EOF 后的 reader.cancel 在个别响应上会悬挂，拖住整个返回路径。
      // 流的底层连接由 signal 的 abort 负责回收，这里只做尽力取消。
      try {
        reader.cancel().catch(() => {});
      } catch {
        // 连接已断开。
      }
      try {
        reader.releaseLock();
      } catch {
        // 读取仍在途。
      }
    }
  }

  async uploadObject(content, mediaType, signal) {
    const response = await reachable(root + this.#scope("/objects"), {
      method: "POST",
      body: content,
      headers: {
        Authorization: "Bearer " + this.#token,
        "Content-Type": mediaType || "text/plain",
        Accept: "application/json",
      },
      signal,
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
    });
    if (!response.ok) throw new RequestError(response.status);
    const objectId = text((await json(response)).id);
    if (!objectId) throw new ProtocolError("object");
    return objectId;
  }

  async importDocument(title, objectId, signal) {
    const response = await this.#request(this.#scope("/documents/import"), signal, {
      title,
      object_id: objectId,
      revision: 0,
    });
    const row = await json(response);
    const id = text(row.id) || text(row.document_id);
    if (!id) throw new ProtocolError("document");
    return id;
  }

  /** @returns {Promise<Run[]>} */
  async runs(session, signal) {
    if (!session) return [];
    const response = await this.#request(this.#scope("/runs"), signal);
    return items(await json(response)).filter((row) => row.session_id === session && text(row.id))
      .map((row) => ({
        id: row.id, inputId: text(row.input_message_id), label: text(row.title), state: text(row.state),
        at: text(row.ended_at) || text(row.created_at),
      }));
  }

  async send(session, message, key, signal, goalUpdate, picks) {
    const body = { session_id: session || null, key, message };
    if (picks?.mode) body.mode = picks.mode;
    if (picks?.skillIds?.length) body.skill_ids = picks.skillIds.slice(0, 4);
    if (picks?.imageIds?.length) body.image_ids = picks.imageIds.slice(0, 4);
    if (goalUpdate) {
      body.goal_update = {
        ticket_id: goalUpdate.ticketId,
        expected_goal_version: goalUpdate.version,
      };
    }
    const response = await this.#request(this.#scope("/turns"), signal, body);
    const receipt = await json(response);
    if (!text(receipt.session_id) || !text(receipt.run_id)) throw new ProtocolError("receipt");
    return { sessionId: receipt.session_id, runId: receipt.run_id };
  }

  async run(runId, signal) {
    const response = await this.#request(this.#scope("/runs/" + encodeURIComponent(runId)), signal);
    return text((await json(response)).state);
  }

  /** Per-run tier decision and provider-reported token usage. */
  async routingReport(runId, signal) {
    return json(await this.#request(this.#scope("/runs/" + encodeURIComponent(runId) + "/routing"), signal));
  }

  /** Per-run image admission report (budget usage and attach states). */
  async runImages(runId, signal) {
    return json(await this.#request(this.#scope("/runs/" + encodeURIComponent(runId) + "/images"), signal));
  }

  /** Upload one image (raw body, ≤16 MiB) and return its registration record. */
  async uploadImage(file, signal) {
    const headers = { Authorization: "Bearer " + this.#token };
    const response = await reachable(root + this.#scope("/images"), {
      method: "POST",
      body: file,
      headers,
      signal,
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
    });
    if (!response.ok) throw new RequestError(response.status);
    return json(response);
  }

  /** Fetch one object's bytes as a blob (message image thumbnails). */
  async objectBlob(objectId, signal) {
    const path = "/objects/" + encodeURIComponent(objectId) + "/content";
    return (await this.#request(this.#scope(path), signal)).blob();
  }

  async #ticket(session, signal) {
    if (!session || !this.#workflow || session !== this.#mainId) return null;
    const path = "/omniweave/sessions/" + encodeURIComponent(session) + "/tickets";
    try {
      const response = await this.#request(this.#scope(path), signal);
      return await json(response);
    } catch (error) {
      if (error instanceof RequestError && error.status === 404) return null;
      throw error;
    }
  }

  async #workers(ticket, run, signal) {
    if (Array.isArray(ticket?.tasks) && ticket.tasks.length) {
      return ticket.tasks.filter(record).map((task) => ({
        label: text(task.profile) || "协作角色",
        state: text(task.state),
        detail: text(task.key),
        kind: "ticket",
        id: text(task.key),
        parentId: null,
        profile: nullableText(task.profile),
        profileVersion: nullableInteger(task.profile_version),
        goalVersion: nullableInteger(task.goal_version),
        reusedFromVersion: nullableInteger(task.reused_from_version),
        summary: null,
        summaryTruncated: null,
        summaryRedacted: null,
        errorCode: nullableText(task.error_code),
        unknownEffect: nullableBoolean(task.unknown_effect),
        unknownModelCalls: nullableInteger(task.unknown_model_calls),
      }));
    }
    const parent = await run();
    if (!parent) return [];
    const path = "/runs/" + encodeURIComponent(parent.id) + "/delegations";
    const response = await this.#request(this.#scope(path), signal);
    return items(await json(response)).map((row, index) => ({
      label: "协作 Worker " + (index + 1),
      state: text(row.state),
      detail: row.summary_redacted === true ? "" : text(row.summary),
      kind: "delegation",
      id: text(row.child_run_id),
      parentId: text(parent.id),
      profile: null,
      profileVersion: null,
      goalVersion: null,
      reusedFromVersion: null,
      summary: row.summary_redacted === true ? null : nullableText(row.summary),
      summaryTruncated: nullableBoolean(row.summary_truncated),
      summaryRedacted: nullableBoolean(row.summary_redacted),
      errorCode: nullableText(row.error_code),
      unknownEffect: nullableBoolean(row.unknown_effect),
      unknownModelCalls: nullableInteger(row.unknown_model_calls),
    }));
  }

  async workers(session, signal) {
    const ticket = await this.#ticket(session, signal);
    return this.#workers(ticket, async () => (await this.runs(session, signal)).at(-1), signal);
  }

  async #detail(read, signal) {
    try {
      return await read();
    } catch (error) {
      if (signal?.aborted) throw error;
      return null;
    }
  }

  async workerDetail(worker, signal) {
    const empty = () => ({ messages: null, events: null, tools: null });
    if (!record(worker) || worker.kind !== "delegation" || worker.summaryRedacted === true) return empty();
    const childId = text(worker.id);
    const parentId = text(worker.parentId);
    if (!childId || !parentId) return empty();
    let child;
    try {
      child = await json(await this.#request(this.#scope("/runs/" + encodeURIComponent(childId)), signal));
    } catch (error) {
      if (signal?.aborted) throw error;
      return empty();
    }
    if (!record(child) || text(child.id) !== childId || text(child.parent_id) !== parentId) return empty();
    const session = text(child.session_id);
    const [messages, events, tools] = await Promise.all([
      session
        ? this.#detail(async () => (await this.messages(session, signal)).map(({ role, text: body, at }) => ({ role, text: body, at })), signal)
        : Promise.resolve(null),
      this.#detail(async () => items(await json(await this.#request(
        this.#scope("/runs/" + encodeURIComponent(childId) + "/events?limit=100"), signal,
      ))).map((event) => ({ kind: text(event.kind), at: text(event.created_at) })), signal),
      this.#detail(async () => {
        const report = await json(await this.#request(
          this.#scope("/runs/" + encodeURIComponent(childId) + "/routing"), signal,
        ));
        const names = new Set();
        for (const call of Array.isArray(report?.calls) ? report.calls.filter(record) : []) {
          for (const tool of Array.isArray(call.tools) ? call.tools.filter(record) : []) {
            const name = text(tool.name);
            if (name) names.add(name);
          }
        }
        return [...names];
      }, signal),
    ]);
    return { messages, events, tools };
  }

  async #tasks(session, ticket, signal) {
    const response = await this.#request(this.#scope("/sessions/" + encodeURIComponent(session) + "/todos"), signal);
    const snapshot = await json(response);
    const todos = Array.isArray(snapshot.todos) ? snapshot.todos.filter(record) : [];
    const ticketTasks = Array.isArray(ticket?.tasks) ? ticket.tasks.filter(record) : [];
    return [
      ...ticketTasks.map((task) => ({ label: text(task.key) || "协作任务", state: text(task.state) })),
      ...todos.map((todo) => ({ label: text(todo.content) || "待办事项", state: text(todo.status) })),
    ];
  }

  async tasks(session, signal) {
    if (!session) return [];
    return this.#tasks(session, await this.#ticket(session, signal), signal);
  }

  async coordination(session, latest, signal) {
    if (!session) return { ticket: null, workers: [], tasks: [] };
    const ticket = await this.#ticket(session, signal);
    const [workers, tasks] = await Promise.allSettled([
      this.#workers(ticket, () => latest, signal),
      this.#tasks(session, ticket, signal),
    ]);
    return {
      ticket: ticket ? { id: text(ticket.ticket_id), version: ticket.goal_version } : null,
      workers: workers.status === "fulfilled" ? workers.value : null,
      tasks: tasks.status === "fulfilled" ? tasks.value : null,
    };
  }

  async approvals(signal) {
    const response = await this.#request(this.#scope("/approvals"), signal);
    return items(await json(response)).filter((row) => text(row.id) && Number.isInteger(row.policy_revision))
      .map((row) => ({
        id: row.id,
        runId: text(row.run_id),
        tool: text(row.tool),
        arguments: record(row.arguments) ? row.arguments : null,
        version: row.policy_revision,
        state: text(row.state),
        createdAt: text(row.created_at),
        expiresAt: text(row.expires_at),
      }));
  }

  async decide(request, allowed, signal) {
    const path = "/approvals/" + encodeURIComponent(request.id);
    const response = await this.#request(this.#scope(path), signal, {
      allowed, policy_revision: request.version,
    });
    if (!(await json(response)).resolved) throw new ProtocolError("approval");
  }

  async clarifications(signal) {
    const response = await this.#request(this.#scope("/clarifications"), signal);
    return items(await json(response))
      .filter((row) => text(row.id) && Array.isArray(row.questions) && Number.isInteger(row.revision))
      .map((row) => ({
        id: text(row.id),
        runId: text(row.run_id),
        state: text(row.state),
        revision: row.revision,
        policyRevision: Number.isInteger(row.policy_revision) ? row.policy_revision : row.revision,
        expiresAt: text(row.expires_at),
        questions: row.questions.filter(record).map((question) => ({
          qid: text(question.qid),
          question: text(question.question),
          choices: Array.isArray(question.choices) ? question.choices.filter((item) => typeof item === "string") : null,
          multiSelect: question.multi_select === true,
        })),
      }));
  }

  async respondClarification(request, answers, signal) {
    const path = "/clarifications/" + encodeURIComponent(request.id) + "/respond";
    const response = await this.#request(this.#scope(path), signal, {
      answers, revision: request.revision, policy_revision: request.policyRevision,
    });
    if (!(await json(response)).resolved) throw new ProtocolError("clarification");
  }

  async cancelClarification(request, notice, signal) {
    const path = "/clarifications/" + encodeURIComponent(request.id) + "/cancel";
    const response = await this.#request(this.#scope(path), signal, { revision: request.revision, notice });
    if (!(await json(response)).resolved) throw new ProtocolError("clarification");
  }

  async cancel(runId, signal) {
    const path = "/runs/" + encodeURIComponent(runId) + "/cancel";
    const response = await this.#request(this.#scope(path), signal, {});
    if ((await json(response)).accepted !== true) throw new ProtocolError("cancel");
  }

  async bindMainSession(sessionId, signal) {
    const response = await this.#request(
      this.#scope("/omniweave/main-session"), signal, { session_id: sessionId || null }, "PUT",
    );
    const payload = await json(response);
    const bound = text(payload.session_id);
    if (payload.enabled !== true || !bound) throw new ProtocolError("main_session");
    this.#mainId = bound;
    this.#workflow = true;
    return bound;
  }

  /** @returns {Promise<RunEvent[]>} */
  async events(runId, signal, { all = false } = {}) {
    const path = "/runs/" + encodeURIComponent(runId) + "/events";
    const query = new URLSearchParams({ limit: "100" });
    const rows = [];
    while (true) {
      const response = await this.#request(this.#scope(path + "?" + query), signal);
      const page = await json(response);
      rows.push(...items(page));
      if (!all || !page.has_more) break;
      const cursor = text(page.next_cursor);
      if (!cursor || cursor === query.get("cursor")) throw new ProtocolError("events_cursor");
      query.set("cursor", cursor);
    }
    return rows.map((event) => ({
      kind: text(event.kind),
      at: text(event.created_at),
      data: record(event.data) ? event.data : {},
    }));
  }

  async capabilities(signal) {
    const response = await this.#request("/capabilities", signal);
    const value = await json(response);
    if (!Array.isArray(value.areas)) return [];
    return value.areas.filter(record).filter((area) => text(area.name))
      .map((area) => ({ label: area.name, state: text(area.state) }));
  }
}
