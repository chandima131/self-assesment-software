"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api, gbp, taxYearRange, ukDate,
  type Account, type Category, type CategoryTotal, type Coverage, type Health, type ImportResult, type Summary, type Transaction,
} from "@/lib/api";

const TAX_YEARS = ["2024-25", "2025-26", "2026-27"];
const SOURCE_LABEL: Record<string, { text: string; cls: string; title: string }> = {
  user: { text: "You", cls: "info", title: "Set by you" },
  learned: { text: "Learned", cls: "info", title: "Copied from a correction you made for the same payee" },
  rule: { text: "Rule", cls: "grey", title: "Matched a keyword rule" },
  ai: { text: "AI", cls: "ok", title: "Suggested by AI" },
  review: { text: "Review", cls: "warn", title: "Needs a person to decide" },
};

export default function Home() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState<string>("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [taxYear, setTaxYear] = useState<string>("all");
  const [imports, setImports] = useState<ImportResult[]>([]);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [txs, setTxs] = useState<Transaction[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);

  const account = accounts.find((a) => a.id === accountId);
  const query = useMemo(() => {
    if (taxYear === "all") return "";
    const r = taxYearRange(taxYear);
    return `?date_from=${r.from}&date_to=${r.to}`;
  }, [taxYear]);

  const flash = (msg: string) => { setToast(msg); setTimeout(() => setToast(null), 3500); };
  const guard = async (fn: () => Promise<void>) => {
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  useEffect(() => {
    guard(async () => {
      setHealth(await api.health());
      const [accs, cats] = await Promise.all([api.accounts(), api.categories()]);
      setAccounts(accs); setCategories(cats);
      if (accs.length) setAccountId(accs[accs.length - 1].id);
    });
  }, []);

  const refresh = useCallback(async () => {
    if (!accountId) return;
    await guard(async () => {
      const [imp, cov, sum, t] = await Promise.all([
        api.imports(accountId),
        api.coverage(accountId, taxYear === "all" ? undefined : taxYear),
        api.summary(accountId, query),
        api.transactions(accountId, query),
      ]);
      setImports(imp); setCoverage(cov); setSummary(sum); setTxs(t);
    });
  }, [accountId, taxYear, query]);

  useEffect(() => { refresh(); }, [refresh]);

  const newAccount = () => guard(async () => {
    const name = prompt("Name for this account (e.g. Monzo personal)");
    if (!name) return;
    const owner = prompt("Account holder's full name (used to spot transfers between their own accounts). Optional.") ?? "";
    const acc = await api.createAccount(name, owner);
    setAccounts((a) => [...a, acc]); setAccountId(acc.id);
    if (!categories.length) setCategories(await api.categories());
  });

  const runAi = () => guard(async () => {
    setBusy(true);
    try {
      const r = await api.categorise(accountId, true);
      flash(r.ai_available
        ? `AI placed ${r.ai} transactions; ${r.review} still need review`
        : "AI is not set up on the server, so only keyword rules were used");
      await refresh();
    } finally { setBusy(false); }
  });

  return (
    <>
      <header className="top">
        <div className="wrap">
          <div>
            <h1>Self Assessment Tracker</h1>
            <div className="sub">Bank statements to HMRC categories, ready for review</div>
          </div>
          <div className="spacer" />
          <label className="sub">Account&nbsp;
            <select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
              {!accounts.length && <option value="">No accounts yet</option>}
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}{a.bank ? ` (${a.bank})` : ""}</option>)}
            </select>
          </label>
          <button className="btn" onClick={newAccount}>+ New account</button>
          <label className="sub">Tax year&nbsp;
            <select value={taxYear} onChange={(e) => setTaxYear(e.target.value)}>
              <option value="all">All dates</option>
              {TAX_YEARS.map((t) => <option key={t} value={t}>{t} (6 Apr to 5 Apr)</option>)}
            </select>
          </label>
        </div>
      </header>

      <main className="wrap">
        {error && <div className="err">{error}</div>}
        {!account ? (
          <div className="card empty">
            <p>Create an account to start, then upload its bank statements.</p>
            <button className="btn primary" onClick={newAccount}>Create account</button>
          </div>
        ) : (
          <>
            <div className="grid2">
              <UploadCard accountId={accountId} onDone={refresh} aiOn={!!health?.ai_available} />
              <CoverageCard imports={imports} coverage={coverage} taxYear={taxYear} account={account}
                onOwner={(owner) => guard(async () => {
                  const a = await api.updateAccount(accountId, { owner_name: owner });
                  setAccounts((list) => list.map((x) => (x.id === a.id ? a : x)));
                  await refresh();
                })} />
            </div>
            {summary && (
              <SummaryCard summary={summary} busy={busy} onAi={runAi} health={health} />
            )}
            {summary && (
              <CategoriesCard summary={summary} txs={txs} categories={categories}
                onChange={(tx, code, similar) => guard(async () => {
                  const r = await api.setCategory(tx.id, code, similar);
                  flash(r.similar_updated ? `Updated, plus ${r.similar_updated} similar transactions` : "Category updated");
                  await refresh();
                })} />
            )}
          </>
        )}
      </main>
      {busy && (
        <Loader title="AI is categorising transactions"
          detail={`Claude is reading ${summary?.needs_review_count ?? ""} transactions that still need a category`.replace("  ", " ")}
          hint="This usually takes under a minute. Please keep this page open." />
      )}
      {toast && <div className="toast">{toast}</div>}
    </>
  );
}

function Loader({ title, detail, percent, hint }: { title: string; detail?: string; percent?: number; hint?: string }) {
  return (
    <div className="loader-backdrop" role="alertdialog" aria-busy="true" aria-live="polite">
      <div className="loader-box">
        <div className="spinner" />
        <div className="loader-title">{title}</div>
        {detail && <div className="loader-detail">{detail}</div>}
        {percent !== undefined && (
          <div className="bar"><div className="bar-fill" style={{ width: `${Math.max(4, percent)}%` }} /></div>
        )}
        {hint && <div className="loader-hint">{hint}</div>}
      </div>
    </div>
  );
}

function UploadCard({ accountId, onDone, aiOn }: { accountId: string; onDone: () => Promise<void>; aiOn: boolean }) {
  const [over, setOver] = useState(false);
  const [results, setResults] = useState<{ name: string; ok: boolean; text: string }[]>([]);
  const [progress, setProgress] = useState<{ done: number; total: number; name: string } | null>(null);
  const uploading = progress !== null;
  const input = useRef<HTMLInputElement>(null);

  const upload = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    const out: typeof results = [];
    let added = 0;
    for (const [i, f] of list.entries()) {
      setProgress({ done: i, total: list.length, name: f.name });
      try {
        // AI runs once for all files below, not once per file
        const r = await api.upload(accountId, f, false);
        added += r.rows_added;
        const parts = [`${r.rows_added} added`];
        if (r.rows_duplicate) parts.push(`${r.rows_duplicate} already imported`);
        if (r.errors.length) parts.push(`${r.errors.length} rows unreadable`);
        out.push({ name: f.name, ok: !r.warnings.length, text: `${r.period_label ?? r.detected_bank}: ${parts.join(", ")}${r.warnings.length ? ". " + r.warnings.join(" ") : ""}` });
      } catch (e) {
        out.push({ name: f.name, ok: false, text: e instanceof Error ? e.message : String(e) });
      }
    }
    if (aiOn && added > 0) {
      setProgress({ done: list.length, total: list.length, name: "Categorising new transactions with AI" });
      try { await api.categorise(accountId, true, false); } catch { /* rows stay in review; the AI button can retry */ }
    }
    setProgress({ done: list.length, total: list.length, name: "Updating totals" });
    setResults(out);
    try { await onDone(); } finally { setProgress(null); }
  };

  return (
    <div className="card">
      {progress && (
        <Loader
          title={progress.total > 1 ? `Uploading statement ${Math.min(progress.done + 1, progress.total)} of ${progress.total}` : "Uploading statement"}
          detail={progress.done < progress.total ? `${progress.name}: reading transactions` : progress.name}
          percent={Math.round((progress.done / progress.total) * 100)}
          hint={aiOn ? "AI categorisation can take up to a minute for a large statement." : undefined}
        />
      )}
      <h2><span className="step">1</span> Upload bank statements</h2>
      <div
        className={`drop ${over ? "over" : ""}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
      >
        {uploading ? "Working..." : <>Drop PDF or CSV statements here, or <u>choose files</u><br />
          <span className="small">You can add several months at once, in any order</span></>}
      </div>
      <input ref={input} type="file" accept=".pdf,.csv,.txt" multiple hidden
        onChange={(e) => { if (e.target.files) upload(e.target.files); e.target.value = ""; }} />
      {!!results.length && (
        <ul className="list">
          {results.length > 4 && (
            <li><span className={`pill ${results.every((r) => r.ok) ? "ok" : "warn"}`}>{results.filter((r) => r.ok).length} of {results.length} read</span>
              <div className="small muted">Showing files that need a look first</div></li>
          )}
          {[...results].sort((a, b) => Number(a.ok) - Number(b.ok)).slice(0, results.length > 4 ? 3 : 4).map((r, i) => (
            <li key={i}><span className={`pill ${r.ok ? "ok" : "bad"}`}>{r.ok ? "Read" : "Check"}</span>
              <div><b>{r.name}</b><div className="small muted">{r.text}</div></div></li>
          ))}
        </ul>
      )}
      <p className="small muted" style={{ marginBottom: 0 }}>
        PDF statements and CSV exports from most UK banks. Uploading the same statement twice will not double count.
      </p>
    </div>
  );
}

function CoverageCard({ imports, coverage, taxYear, account, onOwner }: {
  imports: ImportResult[]; coverage: Coverage | null; taxYear: string; account: Account; onOwner: (o: string) => void;
}) {
  return (
    <div className="card">
      <h2><span className="step">2</span> Statements in date order
        {coverage && imports.length > 0 && (coverage.ok
          ? <span className="pill ok">Complete{taxYear !== "all" ? ` for ${taxYear}` : ""}</span>
          : <span className="pill warn">{coverage.problems.length} to check</span>)}
      </h2>
      {!imports.length ? <p className="muted">No statements uploaded yet.</p> : (
        <ul className="list">
          {imports.map((i) => (
            <li key={i.id}>
              <span className="pill grey" style={{ minWidth: 118, textAlign: "center" }}>{i.period_label ?? "Unknown period"}</span>
              <div style={{ flex: 1 }}>
                <div>{i.filename}</div>
                <div className="small muted">
                  {i.period_start && i.period_end ? `${ukDate(i.period_start)} to ${ukDate(i.period_end)}` : ""}
                  {i.opening_balance != null && i.closing_balance != null ? ` · opens ${gbp(i.opening_balance)}, closes ${gbp(i.closing_balance)}` : ""}
                  {` · ${i.rows_added} transactions`}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {coverage?.problems.map((p, i) => (
        <div key={i} className="small" style={{ marginTop: 8 }}>
          <span className={`pill ${p.kind === "overlap" ? "warn" : "bad"}`}>{p.kind.replaceAll("_", " ")}</span> {p.message}
        </div>
      ))}
      <div className="row small muted" style={{ marginTop: 12 }}>
        Account holder: <b>{account.owner_name ?? "not set"}</b>
        <button className="btn small" onClick={() => {
          const v = prompt("Account holder's full name", account.owner_name ?? "");
          if (v !== null) onOwner(v);
        }}>Edit</button>
        <span>Payments to and from this name are treated as transfers, not income or expenses.</span>
      </div>
    </div>
  );
}

function SummaryCard({ summary, busy, onAi, health }: { summary: Summary; busy: boolean; onAi: () => void; health: Health | null }) {
  const aiOn = !!health?.ai_available;
  return (
    <div className="card">
      <h2><span className="step">3</span> Summary
        <span style={{ flex: 1 }} />
        {health && (aiOn
          ? <span className="pill ok" title="New uploads are categorised by AI automatically">AI on: {modelName(health.ai_model)}</span>
          : <span className="pill warn" title={health.ai_reason ?? ""}>AI off: {health.ai_reason ?? "not available"}</span>)}
        <button className="btn primary" disabled={busy || !aiOn} onClick={onAi}
          title={aiOn ? "" : health?.ai_reason ?? ""}>
          {busy ? "AI is categorising..." : "Categorise the rest with AI"}</button>
      </h2>
      <div className="kpis">
        <div className="kpi in"><div className="label">Business income</div><div className="value">{gbp(summary.business_income)}</div>
          <div className="hint">Turnover and other business income</div></div>
        <div className="kpi out"><div className="label">Allowable expenses</div><div className="value">{gbp(summary.allowable_expenses)}</div>
          <div className="hint">SA103 expense headings</div></div>
        <div className="kpi"><div className="label">Draft profit</div><div className="value">{gbp(summary.draft_profit)}</div>
          <div className="hint">Preview only; tax is worked out at the next stage</div></div>
        <div className={`kpi ${summary.needs_review_count ? "warn" : ""}`}><div className="label">Needs review</div>
          <div className="value">{summary.needs_review_count}</div>
          <div className="hint">{gbp(summary.needs_review_in)} in · {gbp(summary.needs_review_out)} out</div></div>
      </div>
      {Number(summary.savings_interest) > 0 && (
        <p className="small muted" style={{ marginBottom: 0 }}>
          Bank and savings interest of {gbp(summary.savings_interest)} is reported separately on the main return, not as business income.
        </p>
      )}
    </div>
  );
}

function CategoriesCard({ summary, txs, categories, onChange }: {
  summary: Summary; txs: Transaction[]; categories: Category[];
  onChange: (tx: Transaction, code: string, similar: boolean) => void;
}) {
  const [tab, setTab] = useState<"in" | "out">("in");
  const [similar, setSimilar] = useState(true);
  const rows = tab === "in" ? summary.money_in : summary.money_out;
  const byCat = useMemo(() => {
    const m: Record<string, Transaction[]> = {};
    for (const t of txs) (m[t.category ?? ""] ??= []).push(t);
    return m;
  }, [txs]);
  const options = categories.filter((c) => c.direction === tab);
  const sum = (list: CategoryTotal[]) => list.reduce((a, r) => a + Number(r.total), 0);
  const groups: { title: string; filter: (r: CategoryTotal) => boolean }[] = [
    { title: tab === "in" ? "Counts as income" : "Allowable business expenses", filter: (r) => r.group === "income" || r.group === "expense" },
    { title: "Needs review", filter: (r) => r.group === "review" },
    { title: tab === "in" ? "Not income (transfers, refunds, loans)" : "Not allowable (personal, transfers, tax, loan repayments)", filter: (r) => r.group === "excluded" },
  ];

  return (
    <div className="card">
      <h2><span className="step">4</span> Categories</h2>
      <div className="tabs">
        <button className={`tab ${tab === "in" ? "active" : ""}`} onClick={() => setTab("in")}>
          Income (money in)<span className="pill ok count">{gbp(sum(summary.money_in))}</span></button>
        <button className={`tab ${tab === "out" ? "active" : ""}`} onClick={() => setTab("out")}>
          Expenses (money out)<span className="pill bad count">{gbp(sum(summary.money_out))}</span></button>
        <span style={{ flex: 1 }} />
        <label className="small muted row" style={{ gap: 6 }}>
          <input type="checkbox" checked={similar} onChange={(e) => setSimilar(e.target.checked)} />
          When I change a category, apply it to the same payee
        </label>
      </div>
      {!rows.length && <p className="empty">No transactions in this period.</p>}
      {groups.map((g) => {
        const list = rows.filter(g.filter);
        if (!list.length) return null;
        return (
          <div key={g.title}>
            <div className="section-title"><span>{g.title}</span><span>{gbp(sum(list))}</span></div>
            {list.map((r) => (
              <CategoryRow key={r.code} row={r} txs={byCat[r.code] ?? []} options={options}
                onChange={(t, code) => onChange(t, code, similar)} />
            ))}
          </div>
        );
      })}
    </div>
  );
}

function modelName(id: string) {
  const m = id.match(/^claude-(\w+)-(\d+)-(\d+)$/);
  return m ? `Claude ${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id;
}

/** Same kind of transaction together: the subcategory if there is one, otherwise the payee. */
function groupKey(t: Transaction): string {
  if (t.subcategory) return t.subcategory;
  const payee = t.description.toUpperCase().replace(/\(.*?\)|REFERENCE:.*$|\bGBR\b|[^A-Z& ]/g, " ").trim().split(/\s+/).slice(0, 3).join(" ");
  return payee ? `Payee: ${payee.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}` : "Other";
}

function CategoryRow({ row, txs, options, onChange }: {
  row: CategoryTotal; txs: Transaction[]; options: Category[]; onChange: (t: Transaction, code: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const groups = useMemo(() => {
    const m = new Map<string, Transaction[]>();
    for (const t of txs) {
      const k = groupKey(t);
      if (!m.has(k)) m.set(k, []);
      m.get(k)!.push(t);
    }
    return [...m.entries()]
      .map(([name, list]) => ({ name, list: list.sort((a, b) => b.date.localeCompare(a.date)), total: list.reduce((a, t) => a + Math.abs(Number(t.amount)), 0) }))
      .sort((a, b) => b.total - a.total);
  }, [txs]);
  return (
    <div className={`cat ${row.group}`}>
      <div className="head" onClick={() => setOpen(!open)} role="button" aria-expanded={open}>
        <div>
          <div className="name">{row.label}</div>
          <div className="ref">{[row.hmrc, row.note].filter(Boolean).join(" · ")}</div>
        </div>
        <span className="pill grey">{groups.length} {groups.length === 1 ? "group" : "groups"} · {row.count} transactions</span>
        <div className="total">{gbp(row.total)}</div>
        <span className="toggle">{open ? "Hide ▾" : "Show ▸"}</span>
      </div>
      {open && (
        <div className="subs">
          {groups.map((g) => (
            <SubGroup key={g.name} name={g.name} txs={g.list} total={g.total} options={options} onChange={onChange}
              startOpen={groups.length === 1} />
          ))}
        </div>
      )}
    </div>
  );
}

function SubGroup({ name, txs, total, options, onChange, startOpen }: {
  name: string; txs: Transaction[]; total: number; options: Category[];
  onChange: (t: Transaction, code: string) => void; startOpen: boolean;
}) {
  const [open, setOpen] = useState(startOpen);
  const sources = [...new Set(txs.map((t) => t.category_source ?? "review"))];
  return (
    <div className="sub">
      <div className="subhead" onClick={() => setOpen(!open)} role="button" aria-expanded={open}>
        <span className="toggle">{open ? "▾" : "▸"}</span>
        <span className="subname">{name}</span>
        <span className="row" style={{ gap: 4 }}>
          {sources.map((s) => <span key={s} className={`pill ${SOURCE_LABEL[s].cls}`} title={SOURCE_LABEL[s].title}>{SOURCE_LABEL[s].text}</span>)}
        </span>
        <span className="muted small">{txs.length} transactions</span>
        <span className="total">{gbp(total)}</span>
      </div>
      {open && (
        <table className="tx">
          <thead><tr><th>Date</th><th>Description and reason</th><th style={{ textAlign: "right" }}>Amount</th><th>How</th><th>Category</th></tr></thead>
          <tbody>
            {txs.map((t) => {
              const src = SOURCE_LABEL[t.category_source ?? "review"];
              return (
                <tr key={t.id}>
                  <td className="date">{ukDate(t.date)}</td>
                  <td>{t.description}{t.section !== "account" && <span className="pill grey" style={{ marginLeft: 6 }}>Savings pot</span>}
                    <div className="reason">{t.category_reason}
                      {t.category_confidence != null && ` (confidence ${Math.round(t.category_confidence * 100)}%)`}</div></td>
                  <td className={`amt ${Number(t.amount) > 0 ? "in" : ""}`}>{gbp(t.amount)}</td>
                  <td><span className={`pill ${src.cls}`} title={src.title}>{src.text}</span></td>
                  <td>
                    <select value={t.category ?? ""} onChange={(e) => onChange(t, e.target.value)}>
                      {options.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
                    </select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
