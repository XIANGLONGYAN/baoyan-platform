import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { safeExternalUrl } from "../../shared/format";
import * as api from "./api";

// Reuse a command ID after an uncertain response; a retry cannot create a second
// task/event or return the newest version in place of the original saved result.
function useCommand<T, R>(
  run: (value: T, requestId: string) => Promise<R>,
  saved: (result: R) => void,
) {
  const cache = useQueryClient();
  const pending = useRef<{ signature: string; id: string } | null>(null);
  return useMutation({
    mutationFn: (value: T) => {
      const signature = JSON.stringify(value);
      if (pending.current?.signature !== signature)
        pending.current = { signature, id: crypto.randomUUID() };
      return run(value, pending.current.id);
    },
    retry: false,
    onSuccess: (result) => {
      pending.current = null;
      saved(result);
      void cache.invalidateQueries({ queryKey: ["application-progress"] });
      void cache.invalidateQueries({ queryKey: ["application-calendar"] });
      void cache.invalidateQueries({ queryKey: ["applications"] });
    },
  });
}

function Pager({
  offset,
  total,
  move,
}: {
  offset: number;
  total: number;
  move: (value: number) => void;
}) {
  return (
    <div className="application-pagination">
      <button
        className="text-link"
        disabled={!offset}
        onClick={() => move(Math.max(0, offset - 50))}
      >
        上一页
      </button>
      <span>
        共{total}条 · 第{Math.floor(offset / 50) + 1}页
      </span>
      <button
        className="text-link"
        disabled={offset + 50 >= total}
        onClick={() => move(offset + 50)}
      >
        下一页
      </button>
    </div>
  );
}

function RecordHistory({ kind, id }: { kind: "tasks" | "events"; id: string }) {
  const [before, setBefore] = useState<number>();
  const query = useQuery({
    queryKey: ["application-progress", "history", kind, id, before],
    queryFn: () => api.progressHistory(kind, id, before),
  });
  return (
    <section className="application-record-history">
      <h3>修改历史</h3>
      {query.isPending ? (
        <p role="status">正在读取历史…</p>
      ) : query.isError ? (
        <p role="alert">{api.message(query.error)}</p>
      ) : (
        <>
          <ul>
            {query.data.map((row) => (
              <li key={row.revision}>
                <strong>
                  v{row.revision} · {api.date(row.updated_at)}
                </strong>
                {"title" in row.data ? (
                  <p>
                    {row.data.title} ·{" "}
                    {api.taskStates[row.data.state || "open"]} ·{" "}
                    {row.data.due_day || "未设期限"} ·{" "}
                    {api.priorities[row.data.priority || "normal"]}
                  </p>
                ) : (
                  <p>
                    {category(row.data)} · {row.data.evidence}
                    {row.data.voided ? " · 已撤回" : ""}
                  </p>
                )}
                <p className="application-preserve-lines">{row.data.note}</p>
              </li>
            ))}
          </ul>
          {query.data.length === 50 && (
            <button
              className="text-link"
              onClick={() => setBefore(query.data.at(-1)!.revision)}
            >
              更早的50版
            </button>
          )}
          {before && (
            <button className="text-link" onClick={() => setBefore(undefined)}>
              最新历史
            </button>
          )}
        </>
      )}
    </section>
  );
}

export function PreferencePanel({ record }: { record: api.Project }) {
  const query = useQuery({
    queryKey: ["application-progress", "preferences", record.id],
    queryFn: () => api.preferences(record.id),
  });
  if (query.isPending) return <p role="status">正在读取排序与理由…</p>;
  if (!query.data)
    return (
      <div role="alert">
        <p>{api.message(query.error)}</p>
        <button className="text-link" onClick={() => void query.refetch()}>
          重新读取
        </button>
      </div>
    );
  return <PreferenceEditor key={record.id} initial={query.data} />;
}

function PreferenceEditor({ initial }: { initial: api.Preference }) {
  const [base, setBase] = useState(initial),
    [data, setData] = useState(initial.data),
    [notice, setNotice] = useState("");
  const mutation = useCommand(
    (value: { data: api.PreferenceData; revision: number }, requestId) =>
      api.savePreferences(initial.project_id, {
        data: value.data,
        expected_revision: value.revision,
        request_id: requestId,
      }),
    (result) => {
      setBase(result);
      setData(result.data);
      setNotice("排序与理由已保存，原项目版本未改动。");
    },
  );
  const reload = useMutation({
    mutationFn: () => api.preferences(initial.project_id),
    onSuccess: (latest) => {
      setBase(latest);
      setData(latest.data);
      mutation.reset();
      setNotice("已读取最新排序与理由，请重新核对后保存。");
    },
  });
  return (
    <section className="application-progress-panel">
      <h2>优先级与选择理由</h2>
      <p className="application-muted">
        单独保存，可在左侧按优先级或自定顺序查看项目。
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate({ data, revision: base.revision });
        }}
      >
        <fieldset disabled={mutation.isPending || reload.isPending}>
          <div className="application-fields">
            <label>
              项目优先级
              <select
                value={data.priority || "normal"}
                onChange={(e) => {
                  setNotice("");
                  setData({
                    ...data,
                    priority: e.target.value as api.PreferenceData["priority"],
                  });
                }}
              >
                {Object.entries(api.priorities).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              自定顺序（较小的在前）
              <input
                type="number"
                min={0}
                max={1000000}
                required
                value={data.position ?? 100000}
                onChange={(e) => {
                  setNotice("");
                  setData({ ...data, position: Number(e.target.value) });
                }}
              />
            </label>
          </div>
          <label>
            选择理由与待补项
            <textarea
              rows={4}
              maxLength={3000}
              value={data.reason || ""}
              onChange={(e) => {
                setNotice("");
                setData({ ...data, reason: e.target.value });
              }}
            />
          </label>
          <button className="button button--primary" type="submit">
            {mutation.isPending ? "正在保存…" : "保存排序与理由"}
          </button>
          <button
            className="text-link application-inline-link"
            type="button"
            onClick={() => {
              if (window.confirm("读取最新排序会替换当前输入，请先复制备份。继续？")) reload.mutate();
            }}
          >
            取消编辑并读取最新排序
          </button>
        </fieldset>
      </form>
      {notice && <p role="status">{notice}</p>}
      {mutation.isError && <p role="alert">{api.message(mutation.error)}</p>}
      {reload.isError && <p role="alert">{api.message(reload.error)}</p>}
    </section>
  );
}

const taskBlank = (projectId?: string): api.TaskData => ({
  title: "",
  project_id: projectId || null,
  due_day: null,
  priority: "normal",
  state: "open",
  note: "",
  archived: false,
});

export function TasksPanel({ projectId }: { projectId?: string }) {
  const [params] = useSearchParams();
  const selected = params.get("task") || "";
  const [state, setState] = useState("open"),
    [archived, setArchived] = useState(false),
    [offset, setOffset] = useState(0);
  const [edit, setEdit] = useState<api.ProgressTask | null>(null),
    [form, setForm] = useState<api.TaskData | null>(null);
  const [history, setHistory] = useState(""),
    [notice, setNotice] = useState("");
  const picked = useRef("");
  const choices = useQuery({
    queryKey: ["applications", "progress-choices"],
    queryFn: api.allProjects,
  });
  const list = useQuery({
    queryKey: [
      "application-progress",
      "tasks",
      projectId,
      state,
      archived,
      offset,
    ],
    queryFn: () => api.progressTasks(projectId, state, offset, archived),
  });
  const target = useQuery({
    queryKey: ["application-progress", "task", selected],
    queryFn: () => api.progressTask(selected),
    enabled: !!selected,
    retry: false,
  });
  useEffect(() => {
    if (target.data && picked.current !== selected) {
      picked.current = selected;
      setEdit(target.data);
      setForm(target.data.data);
    }
  }, [target.data, selected]);
  const mutation = useCommand(
    (value: { data: api.TaskData; old: api.ProgressTask | null }, requestId) =>
      api.saveTask(value.data, requestId, value.old),
    () => {
      setForm(null);
      setEdit(null);
      setNotice("任务已保存。");
    },
  );
  const start = (old?: api.ProgressTask) => {
    mutation.reset();
    setNotice("");
    setEdit(old || null);
    setForm(old ? old.data : taskBlank(projectId));
  };
  return (
    <section className="application-progress-panel">
      <div className="application-section-heading">
        <h2>{projectId ? "项目待办" : "全部待办"}</h2>
        <button
          className="button button--secondary"
          disabled={mutation.isPending}
          onClick={() => {
            if (!form || window.confirm("放弃当前未保存的任务编辑？")) start();
          }}
        >
          添加待办
        </button>
      </div>
      <p className="application-muted">
        任务可独立保存，也可关联申请。有日期的任务会显示在申请日历；原日历标记继续保留。
      </p>
      <div className="application-inline">
        <label>
          任务状态
          <select
            value={state}
            onChange={(e) => {
              setState(e.target.value);
              setOffset(0);
            }}
          >
            <option value="all">全部状态</option>
            {Object.entries(api.taskStates).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="application-check">
          <input
            type="checkbox"
            checked={archived}
            onChange={(e) => {
              setArchived(e.target.checked);
              setOffset(0);
            }}
          />
          包括已归档任务
        </label>
        <button className="text-link" onClick={() => void list.refetch()}>
          刷新任务
        </button>
        <Link to="/calendar">查看申请日历</Link>
      </div>
      {target.isPending && selected && <p role="status">正在读取选中的待办…</p>}
      {target.isError && selected && (
        <p role="alert">{api.message(target.error)}</p>
      )}
      {form && (
        <form
          className="application-progress-form"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate({ data: form, old: edit });
          }}
        >
          <h3>{edit ? "编辑、延期或恢复任务" : "新待办"}</h3>
          <fieldset disabled={mutation.isPending}>
            <label>
              待办事项
              <input
                required
                maxLength={160}
                value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
              />
            </label>
            <div className="application-fields">
              <label>
                关联申请（可选）
                <select
                  value={form.project_id || ""}
                  onChange={(e) =>
                    setForm({ ...form, project_id: e.target.value || null })
                  }
                >
                  <option value="">独立任务</option>
                  {form.project_id &&
                    !choices.data?.some((p) => p.id === form.project_id) && (
                      <option value={form.project_id}>
                        当前关联项目（列表待读取）
                      </option>
                    )}
                  {choices.data?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.data.school} · {p.data.program || p.data.cycle}
                      {p.data.archived ? "（已归档）" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                任务期限（北京时间日期）
                <input
                  type="date"
                  min="2000-01-01"
                  max="2100-12-31"
                  value={form.due_day || ""}
                  onChange={(e) =>
                    setForm({ ...form, due_day: e.target.value || null })
                  }
                />
              </label>
              <label>
                任务优先级
                <select
                  value={form.priority || "normal"}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      priority: e.target.value as api.TaskData["priority"],
                    })
                  }
                >
                  {Object.entries(api.priorities).map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                任务进度
                <select
                  value={form.state || "open"}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      state: e.target.value as api.TaskData["state"],
                    })
                  }
                >
                  {Object.entries(api.taskStates).map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {choices.isError && (
              <p role="alert">
                申请列表读取失败，当前编辑保留。
                <button
                  type="button"
                  className="text-link"
                  onClick={() => void choices.refetch()}
                >
                  重新读取
                </button>
              </p>
            )}
            <label>
              任务备注
              <textarea
                rows={3}
                maxLength={3000}
                value={form.note || ""}
                onChange={(e) => setForm({ ...form, note: e.target.value })}
              />
            </label>
            <label className="application-check">
              <input
                type="checkbox"
                checked={!!form.archived}
                onChange={(e) =>
                  setForm({ ...form, archived: e.target.checked })
                }
              />
              归档任务（保存后生效）
            </label>
            <div className="application-inline">
              <button className="button button--primary" type="submit">
                {mutation.isPending ? "正在保存…" : "保存待办"}
              </button>
              <button
                className="text-link"
                type="button"
                onClick={() => {
                  if (window.confirm("放弃当前未保存的任务编辑？")) {
                    setForm(null);
                    setEdit(null);
                  }
                }}
              >
                取消编辑
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {mutation.isError && <p role="alert">{api.message(mutation.error)}</p>}
      {notice && <p role="status">{notice}</p>}
      {list.isPending ? (
        <p role="status">正在读取任务…</p>
      ) : list.isError ? (
        <p role="alert">{api.message(list.error)}</p>
      ) : (
        <>
          <ul className="application-progress-list">
            {list.data.items.map((task) => (
              <li key={task.id}>
                <div>
                  <strong
                    className={
                      task.data.state === "done"
                        ? "application-progress-done"
                        : ""
                    }
                  >
                    {task.data.title}
                  </strong>
                  <p>
                    {api.taskStates[task.data.state || "open"]} ·{" "}
                    {api.priorities[task.data.priority || "normal"]} ·{" "}
                    {task.data.due_day || "未设期限"}
                    {task.data.archived ? " · 已归档" : ""}
                  </p>
                  {task.data.project_id && (
                    <Link to={`?project=${task.data.project_id}&view=tasks`}>
                      查看关联申请
                    </Link>
                  )}
                  <p className="application-preserve-lines">{task.data.note}</p>
                </div>
                <div className="application-inline">
                  <button
                    className="text-link"
                    disabled={mutation.isPending || !!form}
                    onClick={() =>
                      mutation.mutate({
                        data: {
                          ...task.data,
                          state: task.data.state === "done" ? "open" : "done",
                        },
                        old: task,
                      })
                    }
                  >
                    {task.data.state === "done" ? "恢复待办" : "标记完成"}
                  </button>
                  <button
                    className="text-link"
                    disabled={mutation.isPending || !!form}
                    onClick={() => start(task)}
                  >
                    编辑／延期
                  </button>
                  <button
                    className="text-link"
                    onClick={() =>
                      setHistory(history === task.id ? "" : task.id)
                    }
                  >
                    修改历史
                  </button>
                </div>
                {history === task.id && (
                  <RecordHistory key={history} kind="tasks" id={history} />
                )}
              </li>
            ))}
          </ul>
          {!list.data.total && (
            <p className="application-muted">
              当前范围没有任务，可添加一条待办。
            </p>
          )}
          <Pager offset={offset} total={list.data.total} move={setOffset} />
        </>
      )}
    </section>
  );
}

function category(data: api.EventData) {
  const values: Record<string, string> = api.eventCategories[data.kind];
  return values[data.category] || data.category;
}

const eventBlank = (kind: "contact" | "result"): api.EventData => ({
  kind,
  category: kind === "contact" ? "sent" : "camp_admitted",
  person: "",
  contact_id: null,
  happened_at: null,
  basis: "user_confirmation",
  evidence: "",
  source_url: null,
  note: "",
  voided: false,
  confirmed: true,
});

export function EventsPanel({ record }: { record: api.Project }) {
  const [offset, setOffset] = useState(0),
    [edit, setEdit] = useState<api.ProgressEvent | null>(null),
    [form, setForm] = useState<api.EventData | null>(null);
  const [confirmed, setConfirmed] = useState(false),
    [history, setHistory] = useState(""),
    [notice, setNotice] = useState("");
  const list = useQuery({
    queryKey: ["application-progress", "events", record.id, offset],
    queryFn: () => api.progressEvents(record.id, offset),
  });
  const mutation = useCommand(
    (
      value: { data: api.EventData; old: api.ProgressEvent | null },
      requestId,
    ) => api.saveEvent(record.id, value.data, requestId, value.old),
    () => {
      setForm(null);
      setEdit(null);
      setNotice("依据记录已保存，申请阶段与Offer决定仍由本人维护。");
    },
  );
  const start = (kind: "contact" | "result", old?: api.ProgressEvent) => {
    mutation.reset();
    setNotice("");
    setEdit(old || null);
    setForm(old ? old.data : eventBlank(kind));
    setConfirmed(false);
  };
  return (
    <section className="application-progress-panel">
      <h2>联系依据与阶段结果</h2>
      <p className="application-muted">
        按本人确认或指定外部记录保存。入营、优营、导师回复与正式录取分别记录；保存这里不会自动修改申请阶段或Offer。
      </p>
      <div className="application-inline">
        <button
          className="button button--secondary"
          disabled={!!form || mutation.isPending}
          onClick={() => start("contact")}
        >
          添加联系依据
        </button>
        <button
          className="button button--secondary"
          disabled={!!form || mutation.isPending}
          onClick={() => start("result")}
        >
          添加阶段结果
        </button>
        <button className="text-link" onClick={() => void list.refetch()}>
          刷新依据记录
        </button>
      </div>
      {form && (
        <form
          className="application-progress-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (confirmed) mutation.mutate({ data: form, old: edit });
          }}
        >
          <h3>
            {edit
              ? "修订记录"
              : form.kind === "contact"
                ? "联系依据"
                : "阶段结果"}
          </h3>
          <fieldset disabled={mutation.isPending}>
            <div className="application-fields">
              <label>
                记录类别
                <select
                  value={form.category}
                  onChange={(e) =>
                    setForm({ ...form, category: e.target.value })
                  }
                >
                  {Object.entries(api.eventCategories[form.kind]).map(
                    ([v, label]) => (
                      <option key={v} value={v}>
                        {label}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <label>
                事实发生时间（北京时间，未知留空）
                <input
                  type="datetime-local"
                  value={api.localDate(form.happened_at)}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      happened_at: e.target.value
                        ? e.target.value + "+08:00"
                        : null,
                    })
                  }
                />
              </label>
              <label>
                相关对象
                <input
                  maxLength={160}
                  value={form.person || ""}
                  onChange={(e) => setForm({ ...form, person: e.target.value })}
                />
              </label>
              <label>
                依据类型
                <select
                  value={form.basis}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      basis: e.target.value as api.EventData["basis"],
                    })
                  }
                >
                  <option value="user_confirmation">本人确认</option>
                  <option value="external_record">指定外部记录</option>
                </select>
              </label>
            </div>
            {form.kind === "contact" && (
              <label>
                关联原联系条目（可选）
                <select
                  value={form.contact_id || ""}
                  onChange={(e) =>
                    setForm({ ...form, contact_id: e.target.value || null })
                  }
                >
                  <option value="">不关联</option>
                  {form.contact_id &&
                    !record.data.contacts?.some(
                      (c) => c.id === form.contact_id,
                    ) && (
                      <option value={form.contact_id}>
                        原条目已移除，保留历史关联
                      </option>
                    )}
                  {record.data.contacts?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.person || "未填对象"} ·{" "}
                      {api.contactKinds[c.kind || "note"]} ·{" "}
                      {c.note.slice(0, 45)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              事实依据说明
              <input
                required
                maxLength={160}
                value={form.evidence}
                placeholder="例如：本人在学校报名系统确认提交成功"
                onChange={(e) => setForm({ ...form, evidence: e.target.value })}
              />
            </label>
            <label>
              依据链接（可选）
              <input
                type="url"
                maxLength={2083}
                value={form.source_url || ""}
                onChange={(e) =>
                  setForm({ ...form, source_url: e.target.value || null })
                }
              />
            </label>
            <label>
              条件、回复摘要与下一步
              <textarea
                rows={4}
                maxLength={3000}
                value={form.note || ""}
                onChange={(e) => setForm({ ...form, note: e.target.value })}
              />
            </label>
            {edit && (
              <label className="application-check">
                <input
                  type="checkbox"
                  checked={!!form.voided}
                  onChange={(e) =>
                    setForm({ ...form, voided: e.target.checked })
                  }
                />
                撤回此记录（旧版本仍保留）
              </label>
            )}
            <label className="application-check">
              <input
                required
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              我已核对对象、事实和依据，材料准备完成不代表已经发送或提交
            </label>
            <div className="application-inline">
              <button
                className="button button--primary"
                type="submit"
                disabled={!confirmed}
              >
                {mutation.isPending ? "正在保存…" : "保存依据记录"}
              </button>
              <button
                className="text-link"
                type="button"
                onClick={() => {
                  if (window.confirm("放弃当前未保存的依据编辑？")) {
                    setForm(null);
                    setEdit(null);
                  }
                }}
              >
                取消编辑
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {mutation.isError && <p role="alert">{api.message(mutation.error)}</p>}
      {notice && <p role="status">{notice}</p>}
      {list.isPending ? (
        <p role="status">正在读取依据与结果…</p>
      ) : list.isError ? (
        <p role="alert">{api.message(list.error)}</p>
      ) : (
        <>
          <ul className="application-progress-list">
            {list.data.items.map((event) => (
              <li key={event.id}>
                <div>
                  <strong>
                    {category(event.data)}
                    {event.data.voided ? " · 已撤回" : ""}
                  </strong>
                  <p>
                    {event.data.person || "未填对象"} ·{" "}
                    {api.date(event.data.happened_at)} ·{" "}
                    {event.data.basis === "user_confirmation"
                      ? "本人确认"
                      : "指定外部记录"}
                  </p>
                  <p>{event.data.evidence}</p>
                  <p className="application-preserve-lines">
                    {event.data.note}
                  </p>
                  {safeExternalUrl(event.data.source_url || "") && (
                    <a
                      href={safeExternalUrl(event.data.source_url || "")}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      查看依据来源
                    </a>
                  )}
                </div>
                <div className="application-inline">
                  <button
                    className="text-link"
                    disabled={!!form || mutation.isPending}
                    onClick={() => start(event.data.kind, event)}
                  >
                    修订／撤回
                  </button>
                  <button
                    className="text-link"
                    onClick={() =>
                      setHistory(history === event.id ? "" : event.id)
                    }
                  >
                    修改历史
                  </button>
                </div>
                {history === event.id && (
                  <RecordHistory key={history} kind="events" id={history} />
                )}
              </li>
            ))}
          </ul>
          {!list.data.total && (
            <p className="application-muted">
              暂无依据记录；原有联系记录仍保存在项目编辑页。
            </p>
          )}
          <Pager offset={offset} total={list.data.total} move={setOffset} />
        </>
      )}
    </section>
  );
}

export function PersonalExport() {
  const query = useMutation({
    mutationFn: api.exportPersonal,
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob),
        anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "yanlu-applications.json";
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  });
  return (
    <details className="application-personal-export">
      <summary>导出我的申请数据</summary>
      <p className="application-muted">
        导出当前申请（含归档）、排序与理由、任务、依据及日历标记。材料仅含引用，不含正文、附件或全部历史版本。文件含个人记录，请妥善保存。
      </p>
      <button
        className="button button--secondary"
        disabled={query.isPending}
        onClick={() => query.mutate()}
      >
        {query.isPending ? "正在导出…" : "下载个人申请JSON"}
      </button>
      {query.isError && <p role="alert">{api.message(query.error)}</p>}
      {query.isSuccess && <p role="status">已生成个人申请数据文件。</p>}
    </details>
  );
}
