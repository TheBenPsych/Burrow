import { req } from "./api";

// v0.46.0 The AI does the work: the Inbox, big goals, Burrow's own tools in chat, project goals.

export type InboxItem = { id: string; at: number; kind: "question" | "approval" | "suggestion"; title: string; body: string;
  options: string[]; state: "open" | "answered" | "closed"; answer: string; note: string };
export type GoalStep = { text: string; done: boolean };
export type Goal = { id: string; conversation_id: string; goal: string; plan: GoalStep[]; when_away: boolean;
  state: "queued" | "running" | "paused" | "done" | "stopped" | "error"; log: { at: number; text: string }[];
  parts: string[]; summary: string; error: string; created_at: number; updated_at: number };
export type MyTool = { name: string; description: string; code: string };
export type Assistant = { ask_level: "always" | "big" | "never"; on: boolean; tools: MyTool[];
  actions: { name: string; say: string; changes: boolean; big: boolean }[] };
export type ProjectGoal = { project_id?: string; goal?: string; progress?: string; next_step?: string };

export const work = {
  inbox: () => req<{ items: InboxItem[]; open: number }>("GET", "/api/inbox"),
  answer: (id: string, answer: string) => req<InboxItem>("POST", `/api/inbox/${encodeURIComponent(id)}`, { answer }),
  dismiss: (id: string) => req<{ ok: boolean }>("DELETE", `/api/inbox/${encodeURIComponent(id)}`),
  goals: () => req<{ goals: Goal[] }>("GET", "/api/goals"),
  newGoal: (goal: string, when_away: boolean, conversation_id = "") => req<Goal>("POST", "/api/goals", { goal, when_away, conversation_id }),
  stopGoal: (id: string) => req<Goal>("POST", `/api/goals/${encodeURIComponent(id)}/stop`),
  resumeGoal: (id: string) => req<Goal>("POST", `/api/goals/${encodeURIComponent(id)}/resume`),
  deleteGoal: (id: string) => req<{ ok: boolean }>("DELETE", `/api/goals/${encodeURIComponent(id)}`),
  assistant: () => req<Assistant>("GET", "/api/assistant"),
  setAssistant: (b: { ask_level?: string; on?: boolean }) => req<Assistant>("PUT", "/api/assistant", b),
  deleteTool: (name: string) => req<Assistant>("DELETE", `/api/assistant/tools/${encodeURIComponent(name)}`),
  runTool: (name: string, input: string) => req<{ output: string }>("POST", `/api/assistant/tools/${encodeURIComponent(name)}/run`, { input }),
  projectGoal: (pid: string) => req<ProjectGoal>("GET", `/api/projects/${encodeURIComponent(pid)}/goal`),
  setProjectGoal: (pid: string, goal: string) => req<ProjectGoal>("PUT", `/api/projects/${encodeURIComponent(pid)}/goal`, { goal }),
  doNext: (pid: string) => req<Goal>("POST", `/api/projects/${encodeURIComponent(pid)}/goal/do`),
};

export const GOAL_STATE: Record<Goal["state"], string> = {
  queued: "Waiting to start", running: "Working on it", paused: "Paused (carries on when you're away)",
  done: "Done", stopped: "Stopped", error: "Stopped by a problem",
};
