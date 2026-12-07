/** @typedef {{ id: string, title: string, at: string }} Session */
/** @typedef {{ id: string, name: string, version: number | null }} Artifact */
/** @typedef {{ id: string, role: "user" | "assistant", text: string, at: string, runId: string, artifacts: Artifact[] }} Message */
/** @typedef {{ kind: string, at: string, data: Record<string, unknown> }} RunEvent */
/** @typedef {{ id: string, inputId: string, label: string, state: string, errorCode: string, at: string }} Run */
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
const ownerPanelPaths = new Set([
  "/capabilities", "/owner-token/sessions", "/owner-token/rotate",
  "/system/logs", "/system/metrics", "/system/diagnostics", "/system/audit",
]);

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

export function imagePreview(blob, type) {
  return import("/assets/ui/image-data.js?v=1").then(({ imageDataUrl }) => imageDataUrl(blob, type));
}

export async function readReadiness(signal) {
  const [live, ready] = await Promise.all([
    reachable("/health/live", { signal, cache: "no-store" }),
    reachable("/health/ready", { signal, cache: "no-store" }),
  ]);
  const [heartbeat, receipt] = await Promise.all([json(live), json(ready)]);
  if (!live.ok || heartbeat.alive !== true || typeof receipt.ready !== "boolean") {
    throw new ProtocolError("health");
  }
  return receipt.ready === true && ready.ok;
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

  async #request(path, signal, body, method, { raw = false, actionErrors = false } = {}) {
    const headers = { Authorization: "Bearer " + this.#token, Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = raw ? body.type || "application/octet-stream" : "application/json";
    const response = await reachable(root + path, {
      method: method || (body === undefined ? "GET" : "POST"),
      body: raw || body === undefined ? body : JSON.stringify(body),
      headers,
      signal,
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
    });
    if (!response.ok) {
      const error = new RequestError(response.status);
      if (actionErrors) {
        const payload = await json(response).catch(() => null);
        error.code = /^[a-z0-9_]{1,100}$/.test(payload?.error?.code || "") ? payload.error.code : "";
        error.message = error.code === "revision_conflict" ? "内容已更新。请重新载入，核对草稿后再保存。" :
          error.code ? "请求未完成（" + error.code + "）。" : "请求未完成（" + response.status + "）。";
      }
      throw error;
    }
    return response;
  }

  #scope(path) {
    return "/agents/" + encodeURIComponent(this.#agent) + path;
  }

  async ownerPanelRequest(path, { method, body, signal, raw, binary } = {}) {
    const target = new URL(root + path, location.origin);
    const scopedPath = target.pathname.slice(root.length);
    const allowed = target.pathname.startsWith(root + this.#scope("/")) || ownerPanelPaths.has(scopedPath);
    if (target.origin !== location.origin || !allowed) {
      throw new ProtocolError("panel_scope");
    }
    const response = await this.#request(scopedPath + target.search,
      signal || AbortSignal.timeout(15000), body ?? undefined, method, { raw, actionErrors: true });
    if (response.status === 204) return null;
    return binary ? response.blob() : json(response);
  }

  withOwnerToken(token) {
    const next = new WorkbenchClient(token);
    next.#agent = this.#agent;
    next.#agentName = this.#agentName;
    next.#mainId = this.#mainId;
    next.#workflow = this.#workflow;
    return next;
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
    const updated = { id: text(row.id), name: text(row.name) || name, revision: row.revision };
    if (this.#agent === updated.id) this.#agentName = updated.name;
    return updated;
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
    return (await this.allModels(signal)).filter((row) => row.enabled);
  }

  /** 全部模型配置按游标读取，保留停用项与修订号，供选择/编辑/路由共同使用。 */
  async allModels(signal) {
    const rows = [];
    const seen = new Set();
    let after = "";
    while (true) {
      const query = new URLSearchParams({ kind: "model", limit: "200" });
      if (after) query.set("after", after);
      const payload = await json(await this.#request(this.#scope("/configurations?" + query), signal));
      const page = items(payload);
      rows.push(...page);
      if (page.length < 200) break;
      const next = text(payload.next_after);
      if (!next || seen.has(next)) throw new ProtocolError("model_cursor");
      seen.add(next);
      after = next;
    }
    return rows.filter((row) => row.kind === "model" && !row.deleted_at)
      .map((row) => ({
        id: text(row.id), name: text(row.name) || "未命名模型",
        enabled: row.enabled === true,
        revision: Number.isInteger(row.revision) ? row.revision : null,
      })).filter((row) => row.id);
  }

  async configurationsPage(kind, after, signal) {
    const query = new URLSearchParams({ kind, limit: "100" });
    if (after) query.set("after", after);
    const payload = await json(await this.#request(this.#scope("/configurations?" + query), signal));
    return { items: items(payload), nextAfter: text(payload.next_after) };
  }

  async configurationTemplate(kind, signal) {
    return json(await this.#request(this.#scope("/configurations/template?kind=" + encodeURIComponent(kind)), signal));
  }

  async configuration(identity, signal) {
    return json(await this.#request(this.#scope("/configurations/" + encodeURIComponent(identity)), signal));
  }

  async previewConfiguration(document, signal) {
    return json(await this.#request(this.#scope("/configurations/preview"), signal, document, "POST"));
  }

  async saveConfiguration(identity, body, signal) {
    const path = "/configurations" + (identity ? "/" + encodeURIComponent(identity) : "");
    return json(await this.#request(this.#scope(path), signal, body, identity ? "PUT" : "POST"));
  }

  async archiveConfiguration(identity, revision, signal) {
    await this.#request(this.#scope("/configurations/" + encodeURIComponent(identity) + "?revision=" + revision),
      signal, undefined, "DELETE");
  }

  async configurationHistory(identity, after, signal) {
    return json(await this.#request(this.#scope("/configurations/" + encodeURIComponent(identity) +
      "/revisions?limit=20&after=" + (after || 0)), signal));
  }

  async configurationDiagnosis(identity, signal) {
    return json(await this.#request(this.#scope("/configurations/" + encodeURIComponent(identity) + "/diagnosis"), signal));
  }

  async preset(identity, signal) {
    return json(await this.#request(this.#scope("/configurations/" + encodeURIComponent(identity) + "/preset"), signal));
  }

  async replaceSettings(value, revision, signal) {
    return json(await this.#request(this.#scope("/settings"), signal, { value, revision }, "PUT"));
  }

  async settingsHistory(after, signal) {
    return json(await this.#request(this.#scope("/settings/revisions?limit=20&after=" + (after || 0)), signal));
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

  /** 当前路由档位策略（revision 为乐观锁；value 是平铺字段 + kernel 嵌套）。 */
  async routePolicy(signal) {
    const row = await json(await this.#request(this.#scope("/routing"), signal));
    if (!record(row) || !Number.isInteger(row.revision)) throw new ProtocolError("routing");
    return row;
  }

  /** 保存路由档位策略：revision 不匹配实例返回 409 revision_conflict。 */
  async saveRoutePolicy(value, revision, signal) {
    const response = await this.#request(this.#scope("/routing"), signal, { value, revision }, "PUT");
    const row = await json(response);
    if (!record(row) || !Number.isInteger(row.revision)) throw new ProtocolError("routing");
    return row;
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
  async credentialHistory(identity, reviews, signal, after = "") {
    const path = reviews ? "/reviews" : "/operations";
    const payload = await json(await this.#request(
      "/credentials/" + encodeURIComponent(identity) + path + "?limit=50" + (after ? "&after=" + encodeURIComponent(after) : ""), signal,
    ));
    const rows = items(payload).map((row) => ({
      id: text(row.id),
      operation: text(row.operation),
      state: text(row.state),
      errorCode: text(row.error_code),
      decision: text(row.decision),
      evidence: text(row.evidence),
      at: text(row.created_at),
    }));
    return { items: rows, nextAfter: rows.length === 50 ? text(payload.next_after) : "" };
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

  /** 技能列表分页：after 为技能 id 游标；行含编辑修订、状态与当前头修订清单信息。 */
  async skillsPage(after, signal) {
    const query = "?limit=50" + (after ? "&after=" + encodeURIComponent(after) : "");
    const payload = await json(await this.#request(this.#scope("/skills" + query), signal));
    if (!Array.isArray(payload.items)) throw new ProtocolError("skill_page");
    return {
      items: payload.items.filter(record),
      nextAfter: payload.next_after === null || payload.next_after === undefined ? "" : String(payload.next_after),
    };
  }

  /** 技能详情：头修订的文件清单与 SKILL.md 正文；revision_id 未声明 404。 */
  async skillDetail(skillId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/skills/" + encodeURIComponent(skillId)), signal));
    if (!record(payload) || payload.id !== skillId) throw new ProtocolError("skill_detail");
    return payload;
  }

  /** 保存技能正文为新修订：新建 revision=0，更新绑定详情快照的编辑修订；修订不符或已归档 409。 */
  async saveSkill(content, skillId, revision, signal) {
    const payload = await json(await this.#request(this.#scope("/skills"), signal,
      { content: content, skill_id: skillId || null, revision: revision }, "POST"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("skill_save");
    return payload;
  }

  /** 技能修订历史分页：after 为修订号游标（仅满页给出）；行含修订号、时间与清单指纹，无正文。 */
  async skillHistory(skillId, after, signal) {
    const query = "?limit=50" + (after ? "&after=" + encodeURIComponent(after) : "");
    const payload = await json(await this.#request(
      this.#scope("/skills/" + encodeURIComponent(skillId) + "/history" + query), signal));
    if (!Array.isArray(payload.items)) throw new ProtocolError("skill_history");
    return {
      items: payload.items.filter(record),
      nextAfter: payload.next_after === null || payload.next_after === undefined ? 0 : Number(payload.next_after),
    };
  }

  /** 审阅状态决定：enabled/disabled/archived，绑定详情快照的编辑修订+修订 id+清单指纹；不符 409。 */
  async changeSkillState(skillId, revision, state, revisionId, manifestSha256, signal) {
    const payload = await json(await this.#request(
      this.#scope("/skills/" + encodeURIComponent(skillId) + "/state"), signal,
      { revision: revision, state: state, revision_id: revisionId, manifest_sha256: manifestSha256 }, "PUT"));
    if (!record(payload) || payload.id !== skillId || typeof payload.state !== "string") {
      throw new ProtocolError("skill_state");
    }
    return payload;
  }

  /** 复制历史修订为新停用修订：不改写历史；绑定详情快照编辑修订与所选历史修订 id。 */
  async rollbackSkill(skillId, revision, revisionId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/skills/" + encodeURIComponent(skillId) + "/rollback"), signal,
      { revision: revision, revision_id: revisionId }, "POST"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("skill_rollback");
    return payload;
  }

  /** 导入对象为技能停用修订：markdown 或 zip；更新时绑定编辑修订并替换完整文件集合。 */
  async importSkill(objectId, format, skillId, revision, signal) {
    const payload = await json(await this.#request(this.#scope("/skills/import"), signal,
      { object_id: objectId, format: format, skill_id: skillId || null, revision: revision }, "POST"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("skill_import");
    return payload;
  }

  /** 导出技能修订为 ZIP 对象：返回 object_id 与文件名，正文经对象内容接口下载。 */
  async exportSkill(skillId, revisionId, signal) {
    const query = revisionId ? "?revision_id=" + encodeURIComponent(revisionId) : "";
    const payload = await json(await this.#request(
      this.#scope("/skills/" + encodeURIComponent(skillId) + "/export" + query), signal, {}, "POST"));
    if (!record(payload) || !text(payload.object_id) || !text(payload.filename)) {
      throw new ProtocolError("skill_export");
    }
    return { objectId: text(payload.object_id), filename: text(payload.filename), sha256: text(payload.sha256) };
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
    return this.#projectMessages(await json(response));
  }

  async messagePage(session, { limit = 50, before, erasureCount } = {}, signal) {
    if (!session) return { items: [], nextBefore: null, erasureCount: 0 };
    const filters = new URLSearchParams({ limit: String(limit) });
    if (Number.isInteger(before)) filters.set("before", String(before));
    if (Number.isInteger(erasureCount)) filters.set("erasure_count", String(erasureCount));
    const path = "/sessions/" + encodeURIComponent(session) + "/messages";
    const payload = await json(await this.#request(this.#scope(path + "?" + filters), signal));
    return {
      items: this.#projectMessages(payload),
      nextBefore: nullableInteger(payload.next_before),
      erasureCount: nullableInteger(payload.erasure_count),
    };
  }

  #projectMessages(payload) {
    return items(payload).filter((row) => row.role === "user" || row.role === "assistant")
      .map((row) => {
        const delivery = record(row.omniweave_delivery) ? row.omniweave_delivery : null;
        return {
          id: text(row.id),
          sequence: nullableInteger(row.seq),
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

  /** 已登记插件分页：after 为 sequence 游标（仅满页给出）；行含版本、快照指纹、工具与授权状态。 */
  async extensionsPage(after, signal) {
    const query = "?limit=20" + (after ? "&after=" + encodeURIComponent(after) : "");
    const payload = await json(await this.#request(this.#scope("/extensions" + query), signal));
    if (!Array.isArray(payload.items)) throw new ProtocolError("extension_page");
    return {
      items: payload.items.filter(record),
      nextAfter: payload.next_after === null || payload.next_after === undefined ? 0 : Number(payload.next_after),
    };
  }

  /** 插件详情：版本、修订、包/清单指纹、来源与逐工具授权状态。 */
  /** 逐工具授权：绑定详情快照（修订+包/清单指纹+历史纪元），tools 为当前目录内的名称清单，trust 恒为 true。 */
  async authorizeExtension(extensionId, revision, packageSha256, catalogSha256, historyEpoch, tools, signal) {
    const payload = await json(await this.#request(
      this.#scope("/extensions/" + encodeURIComponent(extensionId) + "/authorization"), signal,
      { revision: revision, package_sha256: packageSha256, catalog_sha256: catalogSha256,
        history_epoch: historyEpoch, tools: tools, trust: true }, "PUT"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("extension_authorize");
    return payload;
  }

  /** 停用插件：绑定详情快照的编辑修订；已停用幂等返回，不新增修订或审计。 */
  async disableExtension(extensionId, revision, signal) {
    const payload = await json(await this.#request(
      this.#scope("/extensions/" + encodeURIComponent(extensionId) + "/disable"), signal,
      { revision: revision }, "POST"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("extension_disable");
    return payload;
  }

  async extensionDetail(extensionId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/extensions/" + encodeURIComponent(extensionId)), signal));
    if (!record(payload) || payload.id !== extensionId) throw new ProtocolError("extension_detail");
    return payload;
  }

  /** 插件调用记录：id 游标分页（仅满页给 next_after），行不含参数与自由文本，产物仅元数据（≤4 条）。 */
  async extensionActions(extensionId, after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) + "&limit=20" : "?limit=20";
    const payload = await json(await this.#request(
      this.#scope("/extensions/" + encodeURIComponent(extensionId) + "/actions" + query), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("extension_actions");
    return { items: payload.items.filter(record), nextAfter: text(payload.next_after) };
  }

  /** 登记插件：key 为本次登记的幂等标识；来源为本机插件目录。503 = 来源不可读。 */
  async registerExtension(key, source, extensionId, revision, signal) {
    const payload = await json(await this.#request(this.#scope("/extensions"), signal,
      { key: key, source: source, extension_id: extensionId || null, revision: revision }, "POST"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("extension_install");
    return payload;
  }

  /** 扫描本地市场目录：只读清单扫描；候选含已登记状态与可更新标记。 */
  async scanExtensionMarket(source, signal) {
    const payload = await json(await this.#request(this.#scope("/extensions/market"), signal,
      { source: source }, "POST"));
    if (!Array.isArray(payload.items)) throw new ProtocolError("extension_market");
    return { items: payload.items.filter(record), scanned: payload.scanned, source: text(payload.marketplace_source) };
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

  /** MCP 服务器概览：行含配置快照（修订）与运行状态（state/error_code/工具计数）。 */
  async mcpServersOverview(signal) {
    const payload = await json(await this.#request(this.#scope("/mcp/servers"), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("mcp_servers");
    return { items: payload.items.filter(record) };
  }

  /** 单个 MCP 服务器详情回读。 */
  async mcpServerDetail(configId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId)), signal));
    if (!record(payload) || !text(payload.config_id)) throw new ProtocolError("mcp_server");
    return payload;
  }

  /** 显式连接：绑定配置快照修订；连接失败是合同内回执（connected=false + error_code），不是异常。 */
  async mcpConnect(configId, revision, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/connect"), signal,
      { revision: revision }, "POST"));
    if (!record(payload) || payload.connected !== true && payload.connected !== false) {
      throw new ProtocolError("mcp_connect");
    }
    return payload;
  }

  /** 断开：停止传输并回 idle；幂等，重复提交不产生新状态。 */
  async mcpDisconnect(configId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/disconnect"), signal, {}, "POST"));
    if (!record(payload) || !text(payload.config_id)) throw new ProtocolError("mcp_disconnect");
    return payload;
  }

  /** 重置状态：回 idle 并清错误码；幂等。 */
  async mcpReset(configId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/reset"), signal, {}, "POST"));
    if (!record(payload) || !text(payload.config_id)) throw new ProtocolError("mcp_reset");
    return payload;
  }

  /** 工具目录分页：position 游标（空游标省略，服务端默认 -1），仅满页给 next_after。 */
  async mcpCatalog(configId, after, signal) {
    const query = after === null || after < 0 ? "?limit=20" : "?after=" + after + "&limit=20";
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/catalog" + query), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("mcp_catalog");
    return {
      items: payload.items.filter(record),
      catalog: record(payload.catalog) ? payload.catalog : null,
      nextAfter: Number.isInteger(payload.next_after) ? payload.next_after : null,
      authorized: Array.isArray(payload.authorized) ? payload.authorized.filter(text) : [],
    };
  }

  /** 逐工具授权决定：绑定目录指纹 + 只读标记 + 审查依据（1–200 字）；指纹不符 409。 */
  async mcpAuthorizeTool(configId, toolId, fingerprint, readOnly, authorized, evidence, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/tools/" +
        encodeURIComponent(toolId) + "/authorization"), signal,
      { catalog_fingerprint: fingerprint, read_only: readOnly, authorized: authorized, evidence: evidence }, "PUT"));
    if (!record(payload)) throw new ProtocolError("mcp_authorize_tool");
    return payload;
  }

  async mcpReplaceAuthorization(configId, fingerprint, tools, evidence, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/authorization"), signal,
      { catalog_fingerprint: fingerprint, tools, evidence }, "PUT"));
    if (!record(payload) || !Array.isArray(payload.authorized)) throw new ProtocolError("mcp_authorization");
    return payload;
  }

  /** 调用记录分页：id 游标（空游标省略），仅满页给 next_after；服务器从未连接时 404。 */
  async mcpCalls(configId, after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) + "&limit=50" : "?limit=50";
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/calls" + query), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("mcp_calls");
    return {
      items: payload.items.filter(record),
      nextAfter: text(payload.next_after) || null,
    };
  }

  /** 运行时健康快照：在途操作、常驻会话与传输状态；只读，不需要先连接。 */
  async mcpHealth(signal) {
    const payload = await json(await this.#request(this.#scope("/mcp/health"), signal));
    if (!record(payload)) throw new ProtocolError("mcp_health");
    return {
      closing: payload.closing === true,
      pending: Number.isInteger(payload.pending) ? payload.pending : null,
      maxPending: Number.isInteger(payload.max_pending) ? payload.max_pending : null,
      cleanupPending: payload.cleanup_pending === true,
      transports: record(payload.transports) ? payload.transports : null,
    };
  }

  /** 发起远程 OAuth 授权：返回提供方授权链接（新标签打开）；stdio/非 oauth 422，回环地址校验 422。 */
  async mcpOAuthStart(configId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/mcp/servers/" + encodeURIComponent(configId) + "/oauth/start"), signal,
      {}, "POST"));
    if (!record(payload) || !text(payload.authorization_url)) throw new ProtocolError("mcp_oauth_start");
    return {
      authorizationUrl: text(payload.authorization_url),
      expiresAt: text(payload.expires_at),
      redirectUri: text(payload.redirect_uri),
      scope: text(payload.scope),
      server: text(payload.server),
    };
  }

  async schedules(after, includeArchived, signal) {
    const query = new URLSearchParams({ limit: "20", include_archived: String(includeArchived) });
    if (after) query.set("after", after);
    const payload = await json(await this.#request(this.#scope("/schedules?" + query), signal));
    const rows = items(payload).map((row) => ({
      id: text(row.id),
      name: text(row.name) || "未命名计划",
      enabled: row.enabled === true,
      revision: Number.isInteger(row.revision) ? row.revision : null,
      value: record(row.value) ? row.value : {},
      deletedAt: text(row.deleted_at),
    })).filter((row) => row.id);
    return { items: rows, nextAfter: text(payload.next_after) || null };
  }

  async channels(signal) {
    const payload = await this.deliveryChannels(null, signal);
    return items(payload).map((row) => {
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

  async deliveryChannels(after, signal) {
    const query = new URLSearchParams({ limit: "100" });
    if (after) query.set("after", after);
    return json(await this.#request(this.#scope("/deliveries/channels?" + query), signal));
  }

  async deliveryCapabilities(signal) {
    return json(await this.#request(this.#scope("/deliveries/capabilities"), signal));
  }

  async deliveries(after, includeArchived, signal) {
    const query = new URLSearchParams({ limit: "20", after: String(after || 0), include_archived: String(includeArchived) });
    return json(await this.#request(this.#scope("/deliveries?" + query), signal));
  }

  async delivery(deliveryId, signal) {
    return json(await this.#request(this.#scope("/deliveries/" + encodeURIComponent(deliveryId)), signal));
  }

  async deliveryAttempts(deliveryId, after, signal) {
    const query = new URLSearchParams({ limit: "20", after: String(after || 0) });
    return json(await this.#request(
      this.#scope("/deliveries/" + encodeURIComponent(deliveryId) + "/attempts?" + query), signal));
  }

  async createDelivery(fields, signal) {
    return json(await this.#request(this.#scope("/deliveries"), signal, fields));
  }

  async decideDelivery(row, allowed, signal) {
    return json(await this.#request(
      this.#scope("/deliveries/" + encodeURIComponent(row.id) + "/decision"), signal,
      { allowed, revision: row.revision, fingerprint: row.fingerprint },
    ));
  }

  async cancelDelivery(deliveryId, signal) {
    return json(await this.#request(
      this.#scope("/deliveries/" + encodeURIComponent(deliveryId) + "/cancel"), signal, null, "POST"));
  }

  async reviewDelivery(row, decision, evidence, signal) {
    return json(await this.#request(
      this.#scope("/deliveries/" + encodeURIComponent(row.id) + "/review"), signal,
      { revision: row.revision, fingerprint: row.review_fingerprint, decision, evidence },
    ));
  }

  async archiveDelivery(row, signal) {
    return json(await this.#request(
      this.#scope("/deliveries/" + encodeURIComponent(row.id) + "?revision=" + encodeURIComponent(row.revision)),
      signal, null, "DELETE",
    ));
  }

  async createSchedule(name, value, signal) {
    const response = await this.#request(this.#scope("/schedules"), signal, { name, enabled: false, value });
    const row = await json(response);
    if (!text(row.id)) throw new ProtocolError("schedule");
    return row;
  }

  async schedule(scheduleId, signal) {
    const row = await json(await this.#request(this.#scope("/schedules/" + encodeURIComponent(scheduleId)), signal));
    if (text(row.id) !== scheduleId || !Number.isInteger(row.revision) || !record(row.value)) {
      throw new ProtocolError("schedule");
    }
    return row;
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

  async scheduleHistory(scheduleId, after, signal) {
    const query = new URLSearchParams({ limit: "20", after: String(after || 0) });
    return json(await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) + "/history?" + query), signal,
    ));
  }

  async scheduleOccurrences(scheduleId, after, signal) {
    const query = new URLSearchParams({ limit: "20", after: String(after || 0) });
    return json(await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) + "/occurrences?" + query), signal,
    ));
  }

  async cancelScheduleOccurrence(scheduleId, occurrenceId, signal) {
    const path = "/schedules/" + encodeURIComponent(scheduleId) + "/occurrences/" + encodeURIComponent(occurrenceId) + "/cancel";
    return json(await this.#request(this.#scope(path), signal, null, "POST"));
  }

  async reviewScheduleOccurrence(scheduleId, blocker, signal) {
    return json(await this.#request(
      this.#scope("/schedules/" + encodeURIComponent(scheduleId) + "/review"), signal,
      { occurrence_id: blocker.id, fingerprint: blocker.fingerprint },
    ));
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

  /** 记忆检索：items 之外还带召回模式与降级原因，由调用方如实显示。 */
  async searchMemories(query, signal) {
    const response = await this.#request(
      this.#scope("/memory?q=" + encodeURIComponent(query)), signal,
    );
    const payload = await json(response);
    return {
      mode: text(payload.mode),
      degradedReason: text(payload.degraded_reason),
      vectorCandidatesLimited: payload.vector_candidates_limited === true,
      items: items(payload).filter(record).map((row) => ({
        id: text(row.id),
        content: text(row.content),
        kind: text(row.kind) || "fact",
        at: text(row.created_at),
        revision: Number.isInteger(row.revision) ? row.revision : null,
        importance: Number.isInteger(row.importance) ? row.importance : null,
        pinned: row.pinned === true,
        matchedBy: Array.isArray(row.matched_by) ? row.matched_by.filter(text) : [],
        provenance: text(row.provenance),
      })).filter((row) => row.id && row.content),
    };
  }

  /** 语义批次列表：服务端 after 游标，vector 描述本地向量组件当前状态。 */
  async semanticBatches(after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) + "&limit=20" : "?limit=20";
    const response = await this.#request(this.#scope("/memory/semantics" + query), signal);
    const payload = await json(response);
    const vector = record(payload.vector) ? payload.vector : {};
    return {
      items: items(payload).filter(record).map((row) => ({
        id: text(row.id),
        at: text(row.created_at),
        sourceCount: Number.isInteger(row.source_count) ? row.source_count : null,
        candidateCount: Number.isInteger(row.candidate_count) ? row.candidate_count : null,
        version: text(row.version),
      })).filter((row) => row.id),
      nextAfter: text(payload.next_after),
      vectorAvailable: vector.available === true,
      vectorVersion: text(vector.version),
      vectorReason: text(vector.reason),
    };
  }

  /** 语义批次详情：valid 为假时来源正文不再下发，旧结论仅回看。 */
  async semanticDetail(batchId, signal) {
    const response = await this.#request(
      this.#scope("/memory/semantics/" + encodeURIComponent(batchId)), signal,
    );
    const payload = await json(response);
    const rows = Array.isArray(payload.sources) ? payload.sources : [];
    const sources = new Map(rows.filter(record).map((row) => {
      const id = text(row.id);
      return [id, {
        id,
        memoryId: text(row.memory_id),
        revision: Number.isInteger(row.revision) ? row.revision : null,
        content: row.content === null || row.content === undefined ? null : String(row.content),
      }];
    }).filter((row) => row[0] && row[1].memoryId && row[1].revision !== null));
    return {
      id: text(payload.id),
      valid: payload.valid === true,
      historyEpoch: text(payload.history_epoch),
      sourceCount: Number.isInteger(payload.source_count) ? payload.source_count : null,
      candidateCount: Number.isInteger(payload.candidate_count) ? payload.candidate_count : null,
      version: text(payload.version),
      sources: [...sources.values()],
      links: (Array.isArray(payload.links) ? payload.links : []).filter(record).map((row) => ({
        id: text(row.id),
        state: text(row.state),
        revision: Number.isInteger(row.revision) ? row.revision : null,
        fingerprint: text(row.fingerprint),
        similarityMicro: Number.isInteger(row.similarity_micro) ? row.similarity_micro : null,
        valid: row.valid === true,
        left: sources.get(text(row.left_source_id)) || null,
        right: sources.get(text(row.right_source_id)) || null,
      })).filter((row) => row.id && row.revision !== null && row.fingerprint && row.left && row.right),
    };
  }

  /** 生成相关候选：key 幂等，sources 为 2–32 条 {memoryId, revision}。 */
  async proposeSemantics(key, sources, signal) {
    const response = await this.#request(this.#scope("/memory/semantics"), signal, {
      key,
      sources: sources.map((row) => ({ memory_id: row.memoryId, revision: row.revision })),
    });
    const payload = await json(response);
    if (!text(payload.id)) throw new ProtocolError("memory_semantics");
    return text(payload.id);
  }

  /** 语义关联决定：revision/fingerprint/epoch 取自详情快照；返回空时由调用方重新 GET 回读。 */
  async decideSemanticLink(linkId, revision, fingerprint, epoch, decision, signal) {
    const response = await this.#request(
      this.#scope("/memory/semantic-links/" + encodeURIComponent(linkId) + "/decision"), signal,
      { revision, fingerprint, epoch, decision },
    );
    await json(response);
  }

  /** 逐页建立记忆向量索引：after 游标，单页最多 32 条。 */
  async buildMemoryIndex(after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) + "&limit=32" : "?limit=32";
    const response = await this.#request(this.#scope("/memory/index" + query), signal, {}, "POST");
    const payload = await json(response);
    return {
      items: items(payload).filter(record).map((row) => ({
        memoryId: text(row.memory_id) || text(row.id),
        state: text(row.state),
        error: text(row.error_code),
      })),
      nextAfter: text(payload.next_after),
    };
  }

  /** 衰减状态：从未执行时日期为空、计数为零，如实显示。 */
  async decayState(signal) {
    const payload = await json(await this.#request(this.#scope("/memory/decay"), signal));
    return this.#decayRecord(payload);
  }

  /** 执行衰减：今天已跑过时服务端返回 409，需显式 force 才重跑。 */
  async runDecay(force, signal) {
    const payload = await json(await this.#request(this.#scope("/memory/decay"), signal, { force: force === true }));
    return this.#decayRecord(payload);
  }

  #decayRecord(payload) {
    return {
      lastDecayDate: payload.last_decay_date === null || payload.last_decay_date === undefined ?
        null : String(payload.last_decay_date),
      lastDecayAt: payload.last_decay_at === null || payload.last_decay_at === undefined ?
        null : String(payload.last_decay_at),
      decayed: nullableInteger(payload.decayed) ?? 0,
      forgotten: nullableInteger(payload.forgotten) ?? 0,
    };
  }

  /** 整理批次分页：after 为上一页最后一批的 sequence；服务端满页时给出 next_after 游标。 */
  async organizationBatches(after, signal) {
    let path = "/memory/organizations?limit=20";
    if (Number.isInteger(after) && after > 0) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    const rows = items(payload).filter(record).map((row) => ({
      id: text(row.id),
      state: text(row.state),
      revision: nullableInteger(row.revision),
      sourceCount: nullableInteger(row.source_count),
      candidateCount: nullableInteger(row.candidate_count),
      historyEpoch: text(row.history_epoch),
      at: text(row.created_at),
      sequence: nullableInteger(row.sequence),
      valid: row.valid === true,
      errorCode: text(row.error_code),
    })).filter((row) => row.id && row.revision !== null);
    return { items: rows, nextAfter: nullableInteger(payload.next_after) };
  }

  /** 整理批次详情：valid 为假时来源正文不再下发，旧结论仅回看。 */
  async organizationDetail(batchId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/memory/organizations/" + encodeURIComponent(batchId)), signal,
    ));
    return this.#organizationRecord(payload);
  }

  /** 生成整理提案：key 幂等，sources 为 2–32 条 {memoryId, revision}；服务端受理后异步准备候选。 */
  async proposeOrganization(key, sources, signal) {
    const response = await this.#request(this.#scope("/memory/organizations"), signal, {
      key,
      sources: sources.map((row) => ({ memory_id: row.memoryId, revision: row.revision })),
    });
    return this.#organizationRecord(await json(response));
  }

  /** 整理候选决定：revision/fingerprint/epoch 取自详情快照；返回后由调用方重新 GET 回读。 */
  async decideOrganization(candidateId, revision, fingerprint, epoch, decision, signal) {
    const response = await this.#request(
      this.#scope("/memory/organizations/candidates/" + encodeURIComponent(candidateId) + "/decision"),
      signal,
      { revision, fingerprint, epoch, decision },
    );
    await json(response);
  }

  /** 取消整理批次：revision 取自批次快照；只有未完成的提案可取消。 */
  async cancelOrganization(batchId, revision, signal) {
    const response = await this.#request(
      this.#scope("/memory/organizations/" + encodeURIComponent(batchId) + "/cancel"),
      signal,
      { revision },
    );
    await json(response);
  }

  #organizationRecord(payload) {
    const rows = Array.isArray(payload.sources) ? payload.sources : [];
    const sources = new Map(rows.filter(record).map((row) => {
      const id = text(row.id);
      return [id, {
        id,
        memoryId: text(row.memory_id),
        revision: nullableInteger(row.revision),
        content: row.content === null || row.content === undefined ? null : String(row.content),
        valid: row.valid === true,
      }];
    }).filter((row) => row[0] && row[1].memoryId && row[1].revision !== null));
    return {
      id: text(payload.id),
      state: text(payload.state),
      revision: nullableInteger(payload.revision),
      valid: payload.valid === true,
      historyEpoch: text(payload.history_epoch),
      sourceCount: nullableInteger(payload.source_count),
      candidateCount: nullableInteger(payload.candidate_count),
      errorCode: text(payload.error_code),
      sources: [...sources.values()],
      candidates: (Array.isArray(payload.candidates) ? payload.candidates : []).filter(record).map((row) => ({
        id: text(row.id),
        state: text(row.state),
        revision: nullableInteger(row.revision),
        fingerprint: text(row.fingerprint),
        valid: row.valid === true,
        keep: sources.get(text(row.keep_source_id)) || null,
        duplicate: sources.get(text(row.duplicate_source_id)) || null,
      })).filter((row) => row.id && row.revision !== null && row.fingerprint && row.keep && row.duplicate),
    };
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

  /** 记忆修订历史分页：after 为上一页最后一条的修订号，nextAfter 为空表示没有更早修订。 */
  async memoryRevisionsPage(memoryId, after, signal) {
    let path = "/memory/" + encodeURIComponent(memoryId) + "/revisions?limit=50";
    if (after !== null && after !== undefined) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => ({
        revisionId: text(row.id),
        revision: nullableInteger(row.revision),
        content: text(row.content),
        erased: row.erased === true,
        sources: Array.isArray(row.sources)
          ? row.sources.filter(record).map((source) => ({
              messageId: text(source.message_id) || null,
              actionId: text(source.action_id) || null,
              objectId: text(source.object_id) || null,
              documentRevisionId: text(source.document_revision_id) || null,
              manualAuditId: text(source.manual_audit_id) || null,
              sourceHash: text(source.source_hash),
              quote: text(source.quote),
            })).filter((source) =>
              source.messageId || source.actionId || source.objectId
              || source.documentRevisionId || source.manualAuditId)
          : [],
        })).filter((row) => row.revisionId && row.revision !== null),
      nextAfter: nullableInteger(payload.next_after),
    };
  }

  /** 人物档案记录：owner 标记来自服务端 owner_id，普通人物没有。 */
  #personRecord(row) {
    return {
      id: text(row.id),
      name: text(row.name),
      revision: nullableInteger(row.revision),
      owner: Boolean(row.owner_id),
      at: text(row.created_at),
    };
  }

  #accountRecord(row) {
    return {
      id: text(row.id),
      channel: text(row.channel),
      externalId: text(row.external_id),
      revision: nullableInteger(row.revision),
      verification: text(row.verification) || "manual",
    };
  }

  /** 人物列表分页：after 为上一页最后一个人的 id；服务端满页时给出 next_after。 */
  async peoplePage(after, signal) {
    let path = "/people?limit=100";
    if (after) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => this.#personRecord(row))
        .filter((row) => row.id && row.revision !== null),
      nextAfter: text(payload.next_after),
    };
  }

  async ownerPerson(signal) {
    const person = this.#personRecord(await json(await this.#request(this.#scope("/people/owner"), signal)));
    if (!person.id || !person.owner) throw new ProtocolError("owner_person");
    return person;
  }

  /** 新建人物：服务端要求 1–100 个可打印字符，否则 422。 */
  async createPerson(name, signal) {
    const response = await this.#request(this.#scope("/people"), signal, { name }, "POST");
    const row = await json(response);
    const person = this.#personRecord(row);
    if (!person.id) throw new ProtocolError("person_create");
    return person;
  }

  async personDetail(personId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId)), signal,
    ));
    const person = this.#personRecord(payload);
    if (!person.id) throw new ProtocolError("person");
    return person;
  }

  /** 重命名人物：修订号不符时实例返回 409，调用方保留本地草稿等待核对。 */
  async renamePerson(personId, name, revision, signal) {
    const response = await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId)), signal, { name, revision }, "PUT",
    );
    const row = await json(response);
    const person = this.#personRecord(row);
    if (!person.id) throw new ProtocolError("person_rename");
    return person;
  }

  /** 人物账号列表分页：after 为上一页最后一条账号的 id。 */
  async accountsPage(personId, after, signal) {
    let path = "/people/" + encodeURIComponent(personId) + "/accounts?limit=100";
    if (after) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => this.#accountRecord(row))
        .filter((row) => row.id && row.channel && row.revision !== null),
      nextAfter: text(payload.next_after),
    };
  }

  /** 绑定账号：同一人物重复绑定返回既有记录；身份被别人绑定时实例返回 409。 */
  async bindAccount(personId, channel, externalId, signal) {
    const response = await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId) + "/accounts"), signal,
      { channel, external_id: externalId }, "POST",
    );
    const row = await json(response);
    const account = this.#accountRecord(row);
    if (!account.id) throw new ProtocolError("account_bind");
    return account;
  }

  /** 解除账号关联：修订号取自列表快照；不符时实例返回 409。 */
  async unbindAccount(personId, accountId, revision, signal) {
    const path = "/people/" + encodeURIComponent(personId) + "/accounts/" + encodeURIComponent(accountId) +
      "?revision=" + encodeURIComponent(revision);
    const response = await this.#request(this.#scope(path), signal, undefined, "DELETE");
    if ((await json(response)).unlinked !== true) throw new ProtocolError("account_unbind");
  }

  /** 已上传对象分页：导入人物文档时挑选 UTF-8 文本对象。 */
  async objectsPage(after, signal) {
    let path = "/objects?limit=100";
    if (after) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => ({
        id: text(row.id),
        bytes: nullableInteger(row.bytes),
        sha256: text(row.sha256),
        mediaType: text(row.media_type),
        pinned: row.pinned === true,
      })).filter((row) => row.id),
      nextAfter: text(payload.next_after),
    };
  }

  #documentRecord(row) {
    return {
      entryId: row.entry_id === null || row.entry_id === undefined ? null : text(row.entry_id),
      revision: nullableInteger(row.revision),
      content: row.content === null || row.content === undefined ? "" : String(row.content),
      kind: text(row.kind),
    };
  }

  /** 人物常驻文档：无文档时 entryId 为空、修订 0、正文空串，如实回读。 */
  async personalDocument(personId, kind, signal) {
    const payload = await json(await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId) + "/documents/" + encodeURIComponent(kind)), signal,
    ));
    const row = this.#documentRecord(payload);
    if (row.revision === null) throw new ProtocolError("personal_document");
    return row;
  }

  /** 保存人物文档：entryId/修订不符时实例返回 409，调用方保留本地草稿；空正文即清除文档。 */
  async savePersonalDocument(personId, kind, content, entryId, revision, signal) {
    const response = await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId) + "/documents/" + encodeURIComponent(kind)),
      signal,
      { content, entry_id: entryId, revision },
      "PUT",
    );
    return this.#documentRecord(await json(response));
  }

  /** 从已上传对象导入人物文档：服务端要求 UTF-8 文本且不超过 32000 字节，否则 422。 */
  async importPersonalDocument(personId, kind, objectId, entryId, revision, signal) {
    const response = await this.#request(
      this.#scope("/people/" + encodeURIComponent(personId) + "/documents/" + encodeURIComponent(kind) + "/import"),
      signal,
      { object_id: objectId, entry_id: entryId, revision },
      "POST",
    );
    return this.#documentRecord(await json(response));
  }

  /** 擦除人物：解除全部账号并遗忘其记忆；修订不符或所有者受保护时实例返回 409。 */
  async erasePerson(personId, revision, signal) {
    const path = "/people/" + encodeURIComponent(personId) + "?revision=" + encodeURIComponent(revision);
    const response = await this.#request(this.#scope(path), signal, undefined, "DELETE");
    if ((await json(response)).erased !== true) throw new ProtocolError("person_erase");
  }

  /** 反思信笺分页：after 为信笺 id 游标；approved 选择已批准列。返回条数达到上限才可能还有下一页。 */
  async reflectionsPage(after, approved, signal) {
    const query = "?after=" + encodeURIComponent(after) + "&limit=50&approved=" + (approved ? "true" : "false");
    const payload = await json(await this.#request(this.#scope("/reflections" + query), signal));
    if (!Array.isArray(payload.items)) throw new ProtocolError("reflection_page");
    return payload.items;
  }

  /** 信笺详情：八栏正文、来源锚点、当前候选与撤回状态；来源失效时实例返回 409。 */
  async reflectionDetail(journalId, signal) {
    return await json(await this.#request(
      this.#scope("/reflections/" + encodeURIComponent(journalId)), signal));
  }

  /** 编辑八栏正文：修订不符 409；正文变化会让既有候选失效（superseded）。 */
  async editReflection(journalId, revision, body, signal) {
    const payload = await json(await this.#request(
      this.#scope("/reflections/" + encodeURIComponent(journalId)), signal,
      { revision: revision, body: body }, "PUT"));
    if (payload.id !== journalId) throw new ProtocolError("reflection_edit");
    return payload;
  }

  /** 候选决定：approve/reject/retract；digest 或修订不符 409；同向重复决定幂等返回候选。 */
  async decideReflection(candidateId, revision, digest, decision, signal) {
    const payload = await json(await this.#request(
      this.#scope("/reflections/candidates/" + encodeURIComponent(candidateId) + "/decision"), signal,
      { decision: decision, revision: revision, digest: digest }, "POST"));
    if (payload.id !== candidateId || typeof payload.state !== "string") throw new ProtocolError("reflection_decide");
    return payload;
  }

  /** 记忆评审批次分页：after 为 sequence 游标；next_after 仅满页给出。 */
  async reviewBatchesPage(after, signal) {
    const query = (after === "" ? "" : "after=" + encodeURIComponent(after) + "&") + "limit=20";
    const payload = await json(await this.#request(this.#scope("/memory/reviews?" + query), signal));
    if (!Array.isArray(payload.items)) throw new ProtocolError("review_page");
    return { items: payload.items, nextAfter: payload.next_after === null || payload.next_after === undefined ? "" : payload.next_after };
  }

  /** 批次详情：状态/修订/历史纪元与候选列表（proposal 已展开，valid 标志随历史纪元判定）。 */
  async reviewBatchDetail(batchId, signal) {
    return await json(await this.#request(
      this.#scope("/memory/reviews/" + encodeURIComponent(batchId)), signal));
  }

  /** 提交评审批次：仅已完成回合；同回合幂等返回同一批次；共享维护队列满时 503。 */
  async submitReview(runId, signal) {
    const payload = await json(await this.#request(this.#scope("/memory/reviews"), signal,
      { run_id: runId }, "POST"));
    if (typeof payload.id !== "string") throw new ProtocolError("review_submit");
    return payload;
  }

  /** 取消批次：修订不符 409；已完成 422；已取消幂等返回。 */
  async cancelReviewBatch(batchId, revision, signal) {
    return await json(await this.#request(
      this.#scope("/memory/reviews/" + encodeURIComponent(batchId) + "/cancel"), signal,
      { revision: revision }, "POST"));
  }

  /** 候选决定：apply/reject/undo，绑定候选修订、不可变指纹与历史纪元。 */
  async decideReviewCandidate(candidateId, revision, fingerprint, epoch, decision, signal) {
    const payload = await json(await this.#request(
      this.#scope("/memory/reviews/candidates/" + encodeURIComponent(candidateId) + "/decision"), signal,
      { decision: decision, revision: revision, fingerprint: fingerprint, epoch: epoch }, "POST"));
    if (payload.candidate_id !== candidateId) throw new ProtocolError("review_decide");
    return payload;
  }

  /** 人格成长派生视图：缓存与当前渲染不一致时实例返回 409 persona_growth_stale，需显式重建。 */
  async personaGrowth(signal) {
    const payload = await json(await this.#request(this.#scope("/persona-growth"), signal));
    return {
      state: text(payload.state) || "ready",
      content: payload.content === null || payload.content === undefined ? "" : String(payload.content),
      sha256: text(payload.sha256),
      bytes: nullableInteger(payload.bytes),
      approvedCount: nullableInteger(payload.approved_count),
      includedCount: nullableInteger(payload.included_count),
      truncated: payload.truncated === true,
      builtAt: text(payload.built_at),
    };
  }

  /** 显式重建人格成长派生视图：以当前已批准反思重新渲染并替换缓存。 */
  async rebuildPersonaGrowth(signal) {
    const payload = await json(await this.#request(this.#scope("/persona-growth/rebuild"), signal, {}, "POST"));
    return {
      state: text(payload.state) || "ready",
      content: payload.content === null || payload.content === undefined ? "" : String(payload.content),
      sha256: text(payload.sha256),
      bytes: nullableInteger(payload.bytes),
      approvedCount: nullableInteger(payload.approved_count),
      includedCount: nullableInteger(payload.included_count),
      truncated: payload.truncated === true,
      builtAt: text(payload.built_at),
    };
  }

  /** 来源资料分页：服务端按 id 游标返回一页，nextAfter 为空表示已到末尾。 */
  async documentsPage(after, signal) {
    let path = "/documents?limit=100";
    if (after) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => ({
        id: text(row.id) || text(row.document_id),
        title: text(row.title),
        revision: nullableInteger(row.revision),
        at: text(row.created_at),
      })).filter((row) => row.id && row.title),
      nextAfter: text(payload.next_after),
    };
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
      unindexedDocuments: nullableInteger(payload.unindexed_documents) ?? 0,
      vectorCandidatesLimited: payload.vector_candidates_limited === true,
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

  /** 资料修订历史分页：after 为上一页最后一条的修订号，nextAfter 为空表示没有更早修订。 */
  async documentHistoryPage(documentId, after, signal) {
    let path = "/documents/" + encodeURIComponent(documentId) + "/revisions?limit=50";
    if (after !== null && after !== undefined) path += "&after=" + encodeURIComponent(after);
    const payload = await json(await this.#request(this.#scope(path), signal));
    return {
      items: items(payload).filter(record).map((row) => ({
        revisionId: text(row.id),
        revision: nullableInteger(row.revision),
        at: text(row.created_at),
      })).filter((row) => row.revisionId && row.revision !== null),
      nextAfter: nullableInteger(payload.next_after),
    };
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
      vectorState: text(vector.state),
      vectorReason: text(vector.reason),
      vectorVersion: text(vector.version),
      vectorModelId: text(vector.model_id),
      textIndexVersion: text(payload.text_index_version),
      builds: items(payload).filter(record).map((row) => ({
        kind: text(row.kind),
        state: text(row.state),
        version: text(row.version),
        errorCode: text(row.error_code),
        at: text(row.completed_at),
      })).filter((row) => row.kind),
      erasureJob: record(payload.erasure_job) ? {
        id: text(payload.erasure_job.id) || text(payload.erasure_job.job_id),
        state: text(payload.erasure_job.state),
      } : null,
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

  async contextConstants(signal) {
    return json(await this.#request(this.#scope("/context/constants"), signal));
  }

  /** W22–W25：发送前只读工具预览；lookup 精确查一项，snapshot 只读核对插件缓存。 */
  async runtimeTools(sessionId, mode, query, cursor, signal, options = {}) {
    const params = new URLSearchParams({ limit: "20" });
    if (sessionId) params.set("session_id", sessionId);
    if (mode) params.set("mode", mode);
    if (query) params.set("query", query);
    if (cursor) params.set("cursor", String(cursor));
    if (options.lookup) params.set("lookup", options.lookup);
    if (options.snapshot) params.set("snapshot", "true");
    const payload = await json(await this.#request(
      this.#scope("/runtime-tools?" + params.toString()), signal,
    ));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("runtime_tools");
    return payload;
  }

  /** 最近一次运行的上下文登记：快照与摘要引用（含摘要 id）。 */
  async runContext(runId, signal) {
    return json(await this.#request(
      this.#scope("/runs/" + encodeURIComponent(runId) + "/context"), signal,
    ));
  }

  async runLiveOutput(runId, signal) {
    return json(await this.#request(
      this.#scope("/runs/" + encodeURIComponent(runId) + "/live-output"), signal,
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
        errorCode: text(row.error_code), at: text(row.ended_at) || text(row.created_at),
      }));
  }

  /** DEV-09: read-only long-running queue snapshot (running/waiting/delivered metrics). */
  async devQueue(signal) {
    return json(await this.#request(this.#scope("/dev-queue"), signal));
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
    return text((await this.runRecord(runId, signal)).state);
  }

  async runRecord(runId, signal) {
    const response = await this.#request(this.#scope("/runs/" + encodeURIComponent(runId)), signal);
    return json(response);
  }

  async runConfiguration(runId, signal) {
    return json(await this.#request(this.#scope("/runs/" + encodeURIComponent(runId) + "/configuration"), signal));
  }

  async runSkills(runId, signal) {
    return json(await this.#request(this.#scope("/runs/" + encodeURIComponent(runId) + "/skills"), signal));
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

  /** 校验并登记一张既有对象为图像（会话截图等来源），返回登记记录。 */
  async prepareImage(objectId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/images/" + encodeURIComponent(objectId) + "/prepare"), signal, null, "POST"));
    if (!record(payload)) throw new ProtocolError("image_prepare");
    return payload;
  }

  /** Fetch one object's bytes as a blob (message image thumbnails). */
  async objectBlob(objectId, signal) {
    const path = "/objects/" + encodeURIComponent(objectId) + "/content";
    return (await this.#request(this.#scope(path), signal)).blob();
  }

  /** 对象列表分页：id 游标（空游标省略），limit 20，仅满页给 next_after。 */
  async objectsPage(after, signal) {
    const query = after ? "?after=" + encodeURIComponent(after) + "&limit=20" : "?limit=20";
    const payload = await json(await this.#request(this.#scope("/objects" + query), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("objects_page");
    return {
      items: payload.items.filter(record),
      nextAfter: text(payload.next_after) || null,
    };
  }

  /** 对象详情回读：元数据 + 引用计数；未知或交付物作用域对象 404。 */
  async objectDescribe(objectId, signal) {
    const payload = await json(await this.#request(
      this.#scope("/objects/" + encodeURIComponent(objectId)), signal));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("object_describe");
    return payload;
  }

  /** 固定/取消固定：绑定详情快照修订；不符 409 revision_conflict。 */
  async objectPin(objectId, pinned, revision, signal) {
    const payload = await json(await this.#request(
      this.#scope("/objects/" + encodeURIComponent(objectId) + "/pin"), signal,
      { pinned: pinned, revision: revision }, "PUT"));
    if (!record(payload) || !text(payload.id)) throw new ProtocolError("object_pin");
    return payload;
  }

  async mediaSources(after, signal) {
    const query = new URLSearchParams({ limit: "20" });
    if (after) query.set("after", after);
    return json(await this.#request(this.#scope("/media/sources?" + query), signal));
  }

  async mediaRegister(configId, target, signal) {
    return json(await this.#request(this.#scope("/media/sources"), signal, { config_id: configId, target }));
  }

  async mediaUpload(objectId, title, signal) {
    return json(await this.#request(this.#scope("/media/uploads"), signal, { object_id: objectId, title }));
  }

  async mediaSource(sourceId, signal) {
    return json(await this.#request(this.#scope("/media/sources/" + encodeURIComponent(sourceId)), signal));
  }

  async mediaDelete(sourceId, signal) {
    return json(await this.#request(
      this.#scope("/media/sources/" + encodeURIComponent(sourceId)), signal, null, "DELETE"));
  }

  async mediaJobs(sourceId, after, signal) {
    const query = new URLSearchParams({ limit: "20" });
    if (after) query.set("after", after);
    return json(await this.#request(
      this.#scope("/media/sources/" + encodeURIComponent(sourceId) + "/jobs?" + query), signal));
  }

  async mediaSubmit(sourceId, fields, signal) {
    return json(await this.#request(
      this.#scope("/media/sources/" + encodeURIComponent(sourceId) + "/jobs"), signal, fields));
  }

  async mediaJob(jobId, signal) {
    return json(await this.#request(this.#scope("/media/jobs/" + encodeURIComponent(jobId)), signal));
  }

  async mediaCancel(jobId, signal) {
    return json(await this.#request(
      this.#scope("/media/jobs/" + encodeURIComponent(jobId) + "/cancel"), signal, null, "POST"));
  }

  async mediaTranscript(transcriptId, signal) {
    return json(await this.#request(
      this.#scope("/media/transcripts/" + encodeURIComponent(transcriptId)), signal));
  }

  async mediaWindow(transcriptId, start, length, signal) {
    const query = new URLSearchParams({ start, length });
    return json(await this.#request(
      this.#scope("/media/transcripts/" + encodeURIComponent(transcriptId) + "/window?" + query), signal));
  }

  async mediaFrames(framesId, signal) {
    return json(await this.#request(this.#scope("/media/frames/" + encodeURIComponent(framesId)), signal));
  }

  async mediaProcessor(signal) {
    return json(await this.#request(this.#scope("/media/processor"), signal));
  }

  async mediaProbe(signal) {
    return json(await this.#request(this.#scope("/media/processor/probe"), signal, null, "POST"));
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

  async mainSession(signal) {
    return json(await this.#request(this.#scope("/omniweave/main-session"), signal));
  }

  async proactiveRules(signal) {
    const result = await json(await this.#request(this.#scope("/omniweave/rules"), signal));
    if (!record(result) || !Array.isArray(result.items)) throw new ProtocolError("proactive_rules");
    return result.items.filter((row) => record(row) && text(row.id) && text(row.source_key));
  }

  async setProactiveRule(rule, signal) {
    const result = await json(await this.#request(this.#scope("/omniweave/rules"), signal, rule, "PUT"));
    if (!record(result) || !text(result.rule_id) || !Number.isInteger(result.revision)) {
      throw new ProtocolError("proactive_rule");
    }
    return result;
  }

  async ticketOptions(session, signal) {
    const path = "/omniweave/sessions/" + encodeURIComponent(session) + "/ticket-options";
    const payload = await json(await this.#request(this.#scope(path), signal));
    if (!record(payload) || !Array.isArray(payload.items) || payload.items.some((row) =>
      !record(row) || !text(row.ticket_id) || !Number.isInteger(row.goal_version) || row.goal_version < 1 || typeof row.title !== "string")) {
      throw new ProtocolError("ticket_options");
    }
    if (new Set(payload.items.map((row) => row.ticket_id)).size !== payload.items.length) throw new ProtocolError("ticket_options_duplicate");
    return payload.items;
  }

  async publicTicket(session, { ticketId = "", runId = "" }, signal) {
    if (Boolean(ticketId) === Boolean(runId)) throw new ProtocolError("ticket_filter");
    const query = new URLSearchParams(ticketId ? { ticket_id: ticketId } : { run_id: runId });
    const path = "/omniweave/sessions/" + encodeURIComponent(session) + "/tickets?" + query;
    const row = await json(await this.#request(this.#scope(path), signal));
    if (!record(row) || !text(row.ticket_id) || !text(row.run_id) ||
      !Number.isInteger(row.goal_version) || row.goal_version < 1 ||
      !Array.isArray(row.tasks) || !Array.isArray(row.artifacts) ||
      (ticketId && row.ticket_id !== ticketId)) throw new ProtocolError("ticket");
    return row;
  }

  async jobDetail(jobId, signal) {
    const path = "/omniweave/jobs/" + encodeURIComponent(jobId);
    const row = await json(await this.#request(this.#scope(path), signal));
    if (!record(row) || !text(row.job_id) || row.job_id !== jobId ||
      !text(row.state) || !text(row.phase) || !Number.isInteger(row.goal_version)) {
      throw new ProtocolError("job");
    }
    return row;
  }

  async cancelJob(jobId, signal) {
    const path = "/omniweave/jobs/" + encodeURIComponent(jobId) + "/cancel";
    const row = await json(await this.#request(this.#scope(path), signal, undefined, "POST"));
    if (!record(row) || !text(row.job_id) || row.job_id !== jobId ||
      !text(row.state) || !text(row.phase)) throw new ProtocolError("job_cancel");
    return row;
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
      ...ticketTasks.map((task) => ({ label: text(task.key) || "协作任务", state: text(task.state), kind: "ticket" })),
      ...todos.map((todo) => ({ label: text(todo.content) || "待办事项", state: text(todo.status), kind: "todo" })),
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

  /** One durable review record; the evidence body only comes back while it exists. */
  async #reviewRecord(row) {
    const entry = {
      id: text(row.id),
      decision: text(row.decision),
      revision: nullableInteger(row.revision),
      evidenceSha256: text(row.evidence_sha256),
      evidenceAvailable: row.evidence_available === true,
      createdAt: text(row.created_at),
    };
    if (entry.evidenceAvailable) entry.evidence = text(row.evidence);
    return entry;
  }

  /** Page of unknown write actions that may accept an owner observation. */
  async actionReviews(after, signal) {
    const query = "?after=" + (Number.isInteger(after) && after > 0 ? after : 0) + "&limit=20";
    const payload = await json(await this.#request(this.#scope("/action-reviews" + query), signal));
    const rows = items(payload).filter((row) => text(row.action_id)).map((row) => ({
      actionId: text(row.action_id),
      runId: text(row.run_id),
      tool: text(row.tool),
      state: text(row.state),
      effect: text(row.effect),
      revision: nullableInteger(row.revision),
      eligible: row.eligible === true,
      reviewValid: row.review_valid === true,
      resolution: nullableText(row.resolution),
      requiresReview: row.requires_review === true,
      sequence: nullableInteger(row.sequence),
    }));
    return { rows, after: nullableInteger(payload.next_after) };
  }

  async #reviewDetail(payload, actionId) {
    if (!record(payload) || text(payload.action_id) !== actionId || !Number.isInteger(payload.revision) ||
      !Array.isArray(payload.history) || !text(payload.history_epoch)) {
      throw new ProtocolError("action_review");
    }
    return {
      actionId,
      runId: text(payload.run_id),
      runState: text(payload.run_state),
      tool: text(payload.tool),
      state: text(payload.state),
      effect: text(payload.effect),
      endedAt: nullableText(payload.ended_at),
      revision: payload.revision,
      policy: text(payload.policy),
      historyEpoch: text(payload.history_epoch),
      fingerprint: text(payload.fingerprint),
      eligible: payload.eligible === true,
      reviewValid: payload.review_valid === true,
      resolution: nullableText(payload.resolution),
      protectedReasons: Array.isArray(payload.protected_reasons)
        ? payload.protected_reasons.filter((reason) => typeof reason === "string") : [],
      proof: record(payload.proof) ? payload.proof : null,
      lastReview: record(payload.last_review) ? await this.#reviewRecord(payload.last_review) : null,
      history: await Promise.all(payload.history.filter(record).map((row) => this.#reviewRecord(row))),
      historyAfter: nullableInteger(payload.history_next_after),
      replayed: nullableBoolean(payload.replayed),
    };
  }

  /** Detail of one action with its fixed proof snapshot and first history page. */
  async actionReview(actionId, signal) {
    const path = "/actions/" + encodeURIComponent(actionId) + "/review";
    return this.#reviewDetail(await json(await this.#request(this.#scope(path), signal)), actionId);
  }

  async actionReviewHistory(actionId, after, signal) {
    const path = "/actions/" + encodeURIComponent(actionId) + "/reviews";
    const query = "?after=" + (Number.isInteger(after) && after > 0 ? after : 0) + "&limit=20";
    const payload = await json(await this.#request(this.#scope(path + query), signal));
    if (!record(payload) || !Array.isArray(payload.items)) throw new ProtocolError("action_review");
    const rows = await Promise.all(payload.items.filter(record).map((row) => this.#reviewRecord(row)));
    return { rows, after: nullableInteger(payload.next_after) };
  }

  /**
   * Record one owner observation. The body carries the client-generated
   * review_id plus the proof snapshot fields; the instance replays the exact
   * same request idempotently and refuses stale snapshots with 409.
   */
  async submitActionReview(actionId, body, signal) {
    const path = "/actions/" + encodeURIComponent(actionId) + "/review";
    const response = await this.#request(this.#scope(path), signal, body);
    return this.#reviewDetail(await json(response), actionId);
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
