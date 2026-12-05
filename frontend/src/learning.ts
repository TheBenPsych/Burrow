/** v0.66.0 Learning and reading: tutor, teach me, flashcards, read with me, scan to text, watch or listen, PC help. */
import { Conversation, req } from "./api";

export type Deck = { deck: string; cards: number; due: number; known: number };
export type Card = { id: string; deck: string; front: string; back: string; box: number };
export type ListenJob = { id: string; name: string; state: string; status: string; error?: string; summary: string; transcript: string; at: number };
type Started = { conversation: Conversation; first?: string };

export const learnApi = {
  tutor: (language: string, level: string, native: string, focus: string) => req<Started>("POST", "/api/learn/tutor", { language, level, native, focus }),
  teach: (topic: string, level: string, goal: string) => req<Started>("POST", "/api/learn/teach", { topic, level, goal }),
  decks: () => req<Deck[]>("GET", "/api/learn/decks"),
  addCards: (deck: string, text: string) => req<{ added: number }>("POST", "/api/learn/cards", { deck, text }),
  cardsFromChat: (cid: string) => req<{ deck: string; added: number }>("POST", `/api/learn/cards/from-chat/${cid}`),
  review: (deck = "") => req<Card[]>("GET", `/api/learn/review?deck=${encodeURIComponent(deck)}`),
  grade: (id: string, knew: boolean) => req<unknown>("POST", `/api/learn/cards/${id}/grade`, { knew }),
  delDeck: (deck: string) => req<unknown>("DELETE", `/api/learn/decks/${encodeURIComponent(deck)}`),
  readInfo: (rid: string) => req<{ id: string; name: string; pages: number; scanned: boolean }>("GET", `/api/learn/read/${rid}`),
  scanPdf: (rid: string) => req<{ pages_read: number }>("POST", `/api/learn/read/${rid}/scan`),
  scan: (images: string[]) => req<{ text: string }>("POST", "/api/learn/scan", { images }),
  listenJob: (id: string) => req<ListenJob>("GET", `/api/learn/listen/${id}`),
  listenCancel: (id: string) => req<unknown>("POST", `/api/learn/listen/${id}/cancel`),
  listened: () => req<{ id: string; name: string; at: number }[]>("GET", "/api/learn/listened"),
  pcHelp: (problem: string, error: string) => req<Started & { facts: string }>("POST", "/api/learn/pc-help", { problem, error }),
};

/** Big files go as the raw request body (not JSON). */
export async function sendFile<T>(url: string, file: File): Promise<T> {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j as { detail?: string }).detail || `Failed (${r.status})`);
  return j as T;
}
