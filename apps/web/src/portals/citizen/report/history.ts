// Past report chats, kept on this device (IndexedDB) so the citizen can look back at earlier conversations
// or pick an unfinished one up again. Newest first, at most MAX entries.
import { createStore, get, set } from 'idb-keyval';
import type { SessionSnapshot } from './useChatSession';

export interface ChatHistoryEntry {
  id: string;
  started_at: string;
  updated_at: string;
  /** First thing the citizen said (shortened). */
  title: string;
  status: 'open' | 'filed' | 'closed';
  grievance_ids: string[];
  snap: SessionSnapshot;
}

const store = createStore('jv-citizen', 'kv');
const KEY = 'report-history';
const MAX = 30;

export const newChatId = () => `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

export async function listChats(): Promise<ChatHistoryEntry[]> {
  try {
    return (await get<ChatHistoryEntry[]>(KEY, store)) ?? [];
  } catch {
    return [];
  }
}

/** Insert or update one chat. Messages are stored without animation flags or failed turns; photos as ids only. */
export async function saveChat(id: string, snap: SessionSnapshot, startedAt: string) {
  const user = snap.messages.find((m) => m.role === 'user' && m.text);
  if (!user) return;
  const res = snap.response;
  const grievance_ids = res?.submitted?.map((s) => s.grievance_id) ?? [];
  const status: ChatHistoryEntry['status'] =
    res?.stage === 'submitted' ? (grievance_ids.length ? 'filed' : 'closed') : res?.stage === 'answered' ? 'closed' : 'open';
  const entry: ChatHistoryEntry = {
    id,
    started_at: startedAt,
    updated_at: new Date().toISOString(),
    title: user.text.length > 80 ? `${user.text.slice(0, 77)}…` : user.text,
    status,
    grievance_ids,
    snap: { ...snap, messages: snap.messages.filter((m) => !m.error).map((m) => ({ ...m, fresh: false })), media: [] },
  };
  try {
    const all = (await get<ChatHistoryEntry[]>(KEY, store)) ?? [];
    const rest = all.filter((c) => c.id !== id);
    await set(KEY, [entry, ...rest].slice(0, MAX), store);
  } catch {
    /* storage unavailable: history is a convenience */
  }
}

export async function deleteChat(id: string) {
  try {
    const all = (await get<ChatHistoryEntry[]>(KEY, store)) ?? [];
    await set(KEY, all.filter((c) => c.id !== id), store);
  } catch {
    /* ignore */
  }
}
