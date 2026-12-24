export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Account = { id: string; name: string; bank: string | null; owner_name: string | null };
export type Category = {
  code: string; label: string; direction: "in" | "out";
  group: "income" | "expense" | "review" | "excluded"; hmrc: string | null; note: string | null;
};
export type Transaction = {
  id: string; date: string; description: string; amount: string; balance: string | null;
  section: string; direction: string | null; category: string | null;
  category_source: "user" | "learned" | "rule" | "ai" | "review" | null;
  category_reason: string | null; category_confidence: number | null; subcategory: string | null;
};
export type Health = { ok: boolean; ai_available: boolean; ai_reason: string | null; ai_model: string };
export type ImportResult = {
  id: string; filename: string; detected_bank: string; rows_read: number; rows_added: number;
  rows_duplicate: number; errors: { line: number; message: string }[]; warnings: string[];
  period_start: string | null; period_end: string | null; period_label: string | null;
  opening_balance: string | null; closing_balance: string | null;
};
export type Coverage = {
  ok: boolean; covered_from: string | null; covered_to: string | null;
  statements: { import_id: string; filename: string; start: string; end: string; label: string;
    opening_balance: string | null; closing_balance: string | null }[];
  problems: { kind: string; message: string; start: string | null; end: string | null }[];
};
export type CategoryTotal = { code: string; label: string; group: string; hmrc: string | null; note: string | null; total: string; count: number };
export type Summary = {
  business_income: string; allowable_expenses: string; draft_profit: string; savings_interest: string;
  needs_review_count: number; needs_review_in: string; needs_review_out: string;
  money_in: CategoryTotal[]; money_out: CategoryTotal[];
};

export const BACKEND_DOWN = API.startsWith("/")
  // Hosted on Cloudflare: the backend container may still be starting up
  ? "Can't reach the backend right now. It may be starting up: wait a few seconds, then refresh this page."
  : `Can't reach the backend at ${API}. Start it with start-backend.bat and keep that window open, then refresh this page.`;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, init);
  } catch {
    throw new Error(BACKEND_DOWN);
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const body = await res.json(); if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail); } catch {}
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export const api = {
  health: () => call<Health>("/health"),
  accounts: () => call<Account[]>("/accounts"),
  createAccount: (name: string, owner_name?: string) => call<Account>("/accounts", json("POST", { name, owner_name: owner_name || null })),
  updateAccount: (id: string, patch: Partial<Account>) => call<Account>(`/accounts/${id}`, json("PATCH", patch)),
  categories: () => call<Category[]>("/categories"),
  upload: (id: string, file: File, ai = true) => {
    const fd = new FormData(); fd.append("file", file);
    return call<ImportResult>(`/accounts/${id}/imports?ai=${ai}`, { method: "POST", body: fd });
  },
  imports: (id: string) => call<ImportResult[]>(`/accounts/${id}/imports`),
  coverage: (id: string, taxYear?: string) => call<Coverage>(`/accounts/${id}/coverage${taxYear ? `?tax_year=${taxYear}` : ""}`),
  summary: (id: string, q: string) => call<Summary>(`/accounts/${id}/summary${q}`),
  transactions: (id: string, q: string) => call<Transaction[]>(`/accounts/${id}/transactions${q}`),
  categorise: (id: string, useAi: boolean, retryUnsure = true) =>
    call<{ user: number; learned: number; rule: number; ai: number; review: number; ai_available: boolean }>(
      `/accounts/${id}/categorise?use_ai=${useAi}&retry_unsure=${retryUnsure}`, { method: "POST" }),
  setCategory: (txId: string, category: string, apply_to_similar: boolean) =>
    call<{ transaction: Transaction; similar_updated: number }>(`/transactions/${txId}`, json("PATCH", { category, apply_to_similar })),
};

export const gbp = (v: string | number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(Number(v));

export const ukDate = (iso: string) => {
  const [y, m, d] = iso.split("-"); return `${d}/${m}/${y}`;
};

/** UK tax year runs 6 April to 5 April. */
export function taxYearRange(ty: string): { from: string; to: string } {
  const start = Number(ty.slice(0, 4));
  return { from: `${start}-04-06`, to: `${start + 1}-04-05` };
}
