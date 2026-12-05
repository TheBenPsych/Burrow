// v0.61.0 projects with a coordinator and threads.
import { req } from "./api";

export type Step = { text: string; done: boolean };
export type Thread = {
  id: string; project_id: string; conversation_id: string; goal_id: string; title: string; ask: string;
  state: string; state_label: string; plan: Step[]; done: number; total: number; last: string; summary: string; error: string;
  waiting: number; created_at: number; updated_at: number;
};
export type Waiting = { id: string; title: string; body: string; options: string[]; thread_id: string; thread_title: string };

export const threadsApi = {
  list: (pid: string) => req<{ threads: Thread[]; waiting: Waiting[]; coordinator_id: string }>("GET", `/api/projects/${pid}/threads`),
  coordinator: (pid: string) => req<{ id: string }>("POST", `/api/projects/${pid}/coordinator`),
  start: (pid: string, ask: string, title = "", from_ref = "") => req<Thread>("POST", `/api/projects/${pid}/threads`, { ask, title, from_ref }),
  get: (tid: string) => req<Thread>("GET", `/api/threads/${tid}`),
  act: (tid: string, action: "pause" | "resume" | "stop" | "change" | "plan", text = "", steps?: string[]) =>
    req<Thread>("POST", `/api/threads/${tid}/act`, { action, text, steps }),
  answer: (iid: string, answer: string) => req<unknown>("POST", `/api/inbox/${iid}`, { answer }),
};

export const isActive = (t: Thread) => ["running", "queued", "planning"].includes(t.state);
