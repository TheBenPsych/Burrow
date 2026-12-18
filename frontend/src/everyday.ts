/** v0.65.0 Everyday helpers: calendar and to-dos, spending, and the writers (meals, letters, trips, shopping, jobs, email). */
import { req } from "./api";

export type DayEvent = { id: string; title: string; start: string; end: string; all_day: boolean; notes: string; remind_min: number };
export type Todo = { id: string; text: string; list: string; due: string; done: boolean };
export type Spend = { id: string; day: string; shop: string; total: number; category: string; items: { name: string; price: number }[]; note: string };
export type SpendMonth = { month: string; rows: Spend[]; total: number; by_category: Record<string, number>; months: string[]; categories: string[] };
export type HelperDoc = { id: string; kind: string; title: string; text: string; extra: Record<string, any>; at: number };
export type Sub = { key: string; name: string; amount: number; every: string; times: number; first: string; last: string; next: string; per_year: number; price_up: number; stopped: boolean; kept: boolean };
export type Receipt = { shop: string; date: string; total: number; category: string; items: { name: string; price: number }[] };

export const everydayApi = {
  calendar: (month = "") => req<{ month: string; events: DayEvent[]; todos: Todo[]; today: { now: string; events: DayEvent[] } }>("GET", `/api/everyday/calendar?month=${month}`),
  addEvent: (e: { title: string; start: string; all_day?: boolean; notes?: string; remind_min?: number }) => req<DayEvent>("POST", "/api/everyday/events", e),
  delEvent: (id: string) => req<unknown>("DELETE", `/api/everyday/events/${id}`),
  addTodo: (text: string, list: string, due = "") => req<Todo>("POST", "/api/everyday/todos", { text, list, due }),
  tick: (id: string, done: boolean) => req<unknown>("PUT", `/api/everyday/todos/${id}`, { done }),
  delTodo: (id: string) => req<unknown>("DELETE", `/api/everyday/todos/${id}`),
  clearDone: () => req<unknown>("POST", "/api/everyday/todos/clear-done"),
  importIcs: (text: string) => req<{ added: number }>("POST", "/api/everyday/calendar/import", { text }),
  spending: (month = "") => req<SpendMonth>("GET", `/api/everyday/spending?month=${month}`),
  addSpend: (s: Partial<Spend> & { total: number }) => req<Spend>("POST", "/api/everyday/spending", s),
  delSpend: (id: string) => req<unknown>("DELETE", `/api/everyday/spending/${id}`),
  subs: () => req<{ subs: Sub[]; per_year: number }>("GET", "/api/everyday/subscriptions"),
  statement: (text: string) => req<{ read: number; added: number }>("POST", "/api/everyday/statement", { text }),
  keepSub: (key: string, keep: boolean) => req<unknown>("POST", "/api/everyday/subscriptions/keep", { key, keep }),
  remindSub: (key: string) => req<{ note: string }>("POST", "/api/everyday/subscriptions/remind", { key }),
  write: (kind: string, fields: Record<string, unknown>) => req<HelperDoc>("POST", `/api/everyday/write/${kind}`, { fields }),
  readReceipt: (fields: Record<string, unknown>) => req<{ extra: { receipt: Receipt } }>("POST", "/api/everyday/write/receipt", { fields }),
  docs: (kind = "") => req<HelperDoc[]>("GET", `/api/everyday/docs?kind=${kind}`),
  delDoc: (id: string) => req<unknown>("DELETE", `/api/everyday/docs/${id}`),
  tripToCalendar: (id: string, start: string) => req<{ added: number }>("POST", "/api/everyday/trip-to-calendar", { id, start }),
};
