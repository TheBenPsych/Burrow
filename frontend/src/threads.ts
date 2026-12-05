// v0.61.0 projects with a coordinator and threads.
import { req } from "./api";

export type Step = { text: string; done: boolean };
export type Thread = {
  id: string; project_id: string; conversation_id: string; goal_id: string; title: string; ask: string;
  state: string; state_label: string; plan: Step[]; done: number; total: number; last: string; summary: string; error: string;
  waiting: number; created_at: number; updated_at: number;
  after_id: string; aside_until: number; pair: string; way: string; line: number;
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
