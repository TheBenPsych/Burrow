// v0.61.0 projects with a coordinator and threads.
import { req } from "./api";

export type Step = { text: string; done: boolean };
export type Thread = {
  id: string; project_id: string; conversation_id: string; goal_id: string; title: string; ask: string;
  state: string; state_label: string; plan: Step[]; done: number; total: number; last: string; summary: string; error: string;
  waiting: number; created_at: number; updated_at: number;
  after_id: string; aside_until: number; pair: string; way: string; line: number; folded: boolean;
};
export type CardLine = { now: string; next: string[]; pictures: boolean };
export type LibItem = { kind: "writing" | "picture"; thread: string; conversation_id: string; message_id: string; image_id?: string; title: string; words?: number; at: number };
export type Waiting = { id: string; title: string; body: string; options: string[]; thread_id: string; thread_title: string };

export const threadsApi = {
  list: (pid: string) => req<{ threads: Thread[]; waiting: Waiting[]; coordinator_id: string; line: CardLine }>("GET", `/api/projects/${pid}/threads`),
  library: (pid: string) => req<{ items: LibItem[]; notes: { id: string; title: string }[] }>("GET", `/api/projects/${pid}/library`),
  ask: (pid: string, question: string, thread = "") => req<{ answer: string }>("POST", `/api/projects/${pid}/ask`, { question, thread }),
  twoWays: (pid: string, ask: string, way_a: string, way_b: string, title = "") =>
    req<{ threads: Thread[] }>("POST", `/api/projects/${pid}/threads/two-ways`, { ask, way_a, way_b, title }),
  coordinator: (pid: string) => req<{ id: string }>("POST", `/api/projects/${pid}/coordinator`),
  start: (pid: string, ask: string, title = "", from_ref = "", after = "") => req<Thread>("POST", `/api/projects/${pid}/threads`, { ask, title, from_ref, after }),
  get: (tid: string) => req<Thread>("GET", `/api/threads/${tid}`),
  act: (tid: string, action: "pause" | "resume" | "stop" | "change" | "plan" | "aside" | "keep", text = "", steps?: string[], days = 0) =>
    req<Thread>("POST", `/api/threads/${tid}/act`, { action, text, steps, days }),
  answer: (iid: string, answer: string) => req<unknown>("POST", `/api/inbox/${iid}`, { answer }),
};

export const isActive = (t: Thread) => ["running", "queued", "planning"].includes(t.state);

// v0.63.0 tidy
export type Decision = { id: string; at: number; text: string; source: string; thread_id: string };
export type Storage = { chats: number; text_bytes: number; pictures: number; picture_bytes: number; note_bytes: number; total_bytes: number };
export const tidyApi = {
  plan: (pid: string) => req<{ plan: string[]; last: { id: string; at: number; auto: boolean; done: string[] } | null; auto: boolean }>("GET", `/api/projects/${pid}/tidy`),
  apply: (pid: string) => req<{ id: string; done: string[] }>("POST", `/api/projects/${pid}/tidy`),
  undo: (pid: string) => req<{ undone: number }>("POST", `/api/projects/${pid}/tidy/undo`),
  auto: (on: boolean) => req<{ auto: boolean }>("PUT", "/api/tidy/auto", { on }),
  decisions: (pid: string) => req<{ decisions: Decision[] }>("GET", `/api/projects/${pid}/decisions`),
  addDecision: (pid: string, text: string) => req<{ decisions: Decision[] }>("POST", `/api/projects/${pid}/decisions`, { text }),
  storage: (pid: string) => req<Storage>("GET", `/api/projects/${pid}/storage`),
  zipUrl: (pid: string) => `/api/projects/${pid}/library.zip`,
  undoThread: (tid: string) => req<{ ok: boolean; notes: number }>("POST", `/api/threads/${tid}/undo`),
  redoThread: (tid: string) => req<unknown>("POST", `/api/threads/${tid}/redo`),
};
export type DupeGroup = { keep: string; items: { id: string; prompt: string; favorite: boolean; created_at: number; locked: boolean }[] };
export const dupesApi = {
  find: (models: boolean) => req<{ pictures: DupeGroup[]; models: { size: number; files: string[] }[] }>("GET", `/api/duplicates?models=${models}`),
  remove: (ids: string[]) => req<{ removed: number }>("POST", "/api/duplicates/remove", { ids, confirm: "delete" }),
  folderPlan: (path: string) => req<{ folder: string; moves: { name: string; to: string; bytes: number }[]; counts: Record<string, number>; can_undo: boolean }>("POST", "/api/tidy-folder/plan", { path }),
  folderApply: (path: string) => req<{ moved: number }>("POST", "/api/tidy-folder/apply", { path }),
  folderUndo: (path: string) => req<{ moved_back: number }>("POST", "/api/tidy-folder/undo", { path }),
};
