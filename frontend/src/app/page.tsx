

"use client";

import { useState, useEffect } from "react";

const API = "http://localhost:8000";

// ── Types ──────────────────────────────────────────────────

type Provision = {
  id: string;
  title: string;
  number: string;
  paragraph: string | null;
  deontic_strength: string;
  normative_force: string;
  pattern_type: string;
  document: string;
};

type ProvisionDetail = Provision & {
  full_text: string;
  pattern: Record<string, any> | null;
};

type Candidate = {
  id: string;
  title: string;
  full_text: string;
  similarity: number;
  pattern_type: string;
};

type SlotComparison = {
  slot_name: string;
  uncac_value: string | string[] | null;
  national_value: string | string[] | null;
  uncac_conditions: string[];
  national_conditions: string[];
  result: string;
  reasoning: string | null;
};

type ComparisonResult = {
  uncac_id: string;
  national_id: string;
  mapping_notes: string | null;
  confidence: number;
  slot_comparisons: SlotComparison[];
};

// ── Helpers ────────────────────────────────────────────────

const RESULT_COLORS: Record<string, { bg: string; text: string; border: string }> = {
  match:              { bg: "bg-emerald-500/15", text: "text-emerald-300", border: "border-emerald-500/30" },
  national_broader:   { bg: "bg-cyan-500/15", text: "text-cyan-300", border: "border-cyan-500/30" },
  national_narrower:  { bg: "bg-amber-500/15", text: "text-amber-300", border: "border-amber-500/30" },
  different:          { bg: "bg-violet-500/15", text: "text-violet-300", border: "border-violet-500/30" },
  gap:                { bg: "bg-red-500/15", text: "text-red-300", border: "border-red-500/30" },
  elaboration:        { bg: "bg-sky-500/15", text: "text-sky-300", border: "border-sky-500/30" },
  not_applicable:     { bg: "bg-white/5", text: "text-white/30", border: "border-white/10" },
};

const RESULT_LABELS: Record<string, string> = {
  match: "Match", national_broader: "Broader", national_narrower: "Narrower",
  different: "Different", gap: "Gap", elaboration: "Elaboration", not_applicable: "N/A",
};

const DEONTIC: Record<string, string> = {
  mandatory: "border-emerald-400/50 text-emerald-300",
  recommended: "border-amber-400/50 text-amber-300",
  optional: "border-white/20 text-white/40",
};

function Val({ v }: { v: string | string[] | null }) {
  if (v === null || v === undefined) return <span className="text-white/20">—</span>;
  return <>{Array.isArray(v) ? v.join(", ") : v}</>;
}

function Tag({ text, className }: { text: string; className?: string }) {
  return (
    <span className={`inline-block px-2.5 py-0.5 text-[11px] font-medium rounded-full border ${className ?? "border-white/15 text-white/40"}`}>
      {text}
    </span>
  );
}

function ResultBadge({ result }: { result: string }) {
  const c = RESULT_COLORS[result] ?? RESULT_COLORS.not_applicable;
  return (
    <span className={`inline-block px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider rounded-lg border ${c.bg} ${c.text} ${c.border}`}>
      {RESULT_LABELS[result] ?? result}
    </span>
  );
}

// ── Glass card ─────────────────────────────────────────────

function Glass({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`rounded-2xl border border-white/10 bg-white/[0.03] backdrop-blur-xl shadow-2xl shadow-black/20 ${className}`}>
      {children}
    </div>
  );
}

// ── Main ───────────────────────────────────────────────────

export default function Home() {
  const [provisions, setProvisions] = useState<Provision[]>([]);
  const [selected, setSelected] = useState<ProvisionDetail | null>(null);
  const [candidates, setCandidates] = useState<Candidate[] | null>(null);
  const [comparison, setComparison] = useState<ComparisonResult | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loadingSearch, setLoadingSearch] = useState(false);
  const [analysingId, setAnalysingId] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");

  useEffect(() => {
    fetch(`${API}/provisions?doc=UNCAC`).then(r => r.json()).then(setProvisions).catch(console.error);
  }, []);

  async function selectProvision(id: string) {
    setCandidates(null);
    setComparison(null);
    setLoadingDetail(true);
    try {
      const r = await fetch(`${API}/provision?id=${encodeURIComponent(id)}`);
      setSelected(await r.json());
    } catch (e) { console.error(e); }
    setLoadingDetail(false);
  }

  async function searchRelevant() {
    if (!selected) return;
    setComparison(null);
    setLoadingSearch(true);
    try {
      const r = await fetch(`${API}/candidates?uncac_id=${encodeURIComponent(selected.id)}&top_k=5`);
      setCandidates(await r.json());
    } catch (e) { console.error(e); }
    setLoadingSearch(false);
  }

  async function analyse(nid: string) {
    if (!selected) return;
    setAnalysingId(nid);
    try {
      const r = await fetch(
        `${API}/compare?uncac_id=${encodeURIComponent(selected.id)}&national_id=${encodeURIComponent(nid)}`,
        { method: "POST" },
      );
      setComparison(await r.json());
    } catch (e) { console.error(e); }
    setAnalysingId(null);
  }

  const patterns = [...new Set(provisions.map(p => p.pattern_type))];
  const visible = provisions
    .filter(p => p.normative_force !== "definition")
    .filter(p => filter === "all" || p.pattern_type === filter);

  return (
    <div className="min-h-screen bg-[#0a0f0d] text-white/90 relative overflow-hidden">
      {/* Background glow */}
      <div className="fixed inset-0 pointer-events-none">
        <div className="absolute top-[-20%] left-[-10%] w-[600px] h-[600px] bg-emerald-600/8 rounded-full blur-[120px]" />
        <div className="absolute bottom-[-20%] right-[-10%] w-[500px] h-[500px] bg-teal-600/6 rounded-full blur-[100px]" />
        <div className="absolute top-[40%] right-[20%] w-[300px] h-[300px] bg-green-500/4 rounded-full blur-[80px]" />
      </div>

      {/* Header */}
      <header className="relative z-10 border-b border-white/[0.06] bg-black/30 backdrop-blur-lg">
        <div className="max-w-[1800px] mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-emerald-400 to-teal-500 flex items-center justify-center text-black font-black text-sm">
              C
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight">ComplianceLens</h1>
              <p className="text-[11px] text-white/30">UNCAC vs UK Bribery Act 2010</p>
            </div>
          </div>
          <div className="text-[11px] text-white/20">
            {provisions.length} provisions loaded
          </div>
        </div>
      </header>

      {/* Layout */}
      <div className="relative z-10 max-w-[1800px] mx-auto flex h-[calc(100vh-65px)]">

        {/* ─── Sidebar ─── */}
        <div className="w-72 flex-shrink-0 border-r border-white/[0.06] bg-black/20 backdrop-blur-sm flex flex-col">
          <div className="p-3 border-b border-white/[0.06]">
            <select
              value={filter}
              onChange={e => setFilter(e.target.value)}
              className="w-full text-xs bg-white/[0.05] border border-white/10 rounded-lg px-3 py-2 text-white/70 focus:outline-none focus:border-emerald-500/40"
            >
              <option value="all">All patterns</option>
              {patterns.map(p => <option key={p} value={p}>{p}</option>)}
            </select>
          </div>
          <div className="overflow-y-auto flex-1 scrollbar-thin">
            {visible.map(p => (
              <button
                key={p.id}
                onClick={() => selectProvision(p.id)}
                className={`w-full text-left px-4 py-3 border-b border-white/[0.04] transition-all duration-200 hover:bg-white/[0.04] ${
                  selected?.id === p.id
                    ? "bg-emerald-500/10 border-l-2 border-l-emerald-400"
                    : "border-l-2 border-l-transparent"
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-white/80">
                    Art. {p.number}{p.paragraph ? `(${p.paragraph})` : ""}
                  </span>
                  <span className={`text-[9px] px-1.5 py-0.5 rounded border ${DEONTIC[p.deontic_strength] ?? DEONTIC.optional}`}>
                    {p.deontic_strength}
                  </span>
                </div>
                <p className="text-[11px] text-white/30 mt-0.5 line-clamp-1">{p.title}</p>
              </button>
            ))}
          </div>
        </div>

        {/* ─── Main area ─── */}
        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {!selected ? (
            <div className="flex items-center justify-center h-full">
              <p className="text-white/20 text-sm">Select a UNCAC provision to begin</p>
            </div>
          ) : (
            <>
              {/* Selected provision */}
              <Glass className="p-6">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1">
                    <h2 className="text-lg font-semibold tracking-tight text-white/90">
                      Article {selected.number}
                      {selected.paragraph ? `(${selected.paragraph})` : ""}
                      <span className="text-white/40 font-normal"> — {selected.title}</span>
                    </h2>
                    <div className="flex gap-2 mt-2">
                      <Tag text={selected.deontic_strength} className={DEONTIC[selected.deontic_strength]} />
                      <Tag text={selected.pattern_type} />
                      <Tag text={selected.normative_force} />
                    </div>
                  </div>
                  <button
                    onClick={searchRelevant}
                    disabled={loadingSearch}
                    className="px-5 py-2.5 bg-gradient-to-r from-emerald-500 to-teal-500 text-black text-sm font-semibold rounded-xl hover:from-emerald-400 hover:to-teal-400 disabled:opacity-40 transition-all duration-300 shadow-lg shadow-emerald-500/20"
                  >
                    {loadingSearch ? "Searching..." : "Search Relevant"}
                  </button>
                </div>

                <p className="mt-4 text-sm text-white/40 leading-relaxed max-h-32 overflow-y-auto">
                  {selected.full_text}
                </p>

                {selected.pattern && (
                  <div className="mt-4 pt-4 border-t border-white/[0.06]">
                    <h3 className="text-[10px] font-semibold text-emerald-400/60 uppercase tracking-widest mb-3">
                      Ontology Slots
                    </h3>
                    <div className="grid grid-cols-2 gap-x-8 gap-y-1.5">
                      {Object.entries(selected.pattern).map(([slot, val]) => (
                        <div key={slot} className="flex gap-3">
                          <span className="text-[11px] font-mono text-emerald-400/40 w-28 flex-shrink-0 pt-px">{slot}</span>
                          <span className="text-[11px] text-white/50">
                            {val === null ? "—"
                              : typeof val === "object" && val?.value
                                ? Array.isArray(val.value) ? val.value.join(", ") : val.value
                                : JSON.stringify(val)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </Glass>

              {/* Candidates */}
              {candidates !== null && (
                <Glass className="p-6">
                  <h3 className="text-sm font-semibold text-white/70 mb-4">
                    Matching Candidates
                    <span className="ml-2 text-white/20 font-normal">UK Bribery Act · {candidates.length} found</span>
                  </h3>

                  {candidates.length === 0 ? (
                    <p className="text-sm text-white/20 italic">
                      No matching provisions — this UNCAC requirement may not be covered.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {candidates.map(c => (
                        <div
                          key={c.id}
                          className="flex items-center justify-between p-4 rounded-xl border border-white/[0.06] bg-white/[0.02] hover:bg-white/[0.04] transition-all duration-200"
                        >
                          <div className="flex-1 mr-4">
                            <div className="flex items-center gap-3">
                              <span className="text-sm font-mono font-medium text-white/70">{c.id}</span>
                              <div className="flex items-center gap-2">
                                <div className="h-1.5 w-24 bg-white/[0.06] rounded-full overflow-hidden">
                                  <div
                                    className="h-full bg-gradient-to-r from-emerald-500 to-teal-400 rounded-full transition-all"
                                    style={{ width: `${c.similarity * 100}%` }}
                                  />
                                </div>
                                <span className="text-[11px] text-emerald-400/60 font-mono">
                                  {(c.similarity * 100).toFixed(1)}%
                                </span>
                              </div>
                            </div>
                            <p className="text-[11px] text-white/25 mt-1">{c.title}</p>
                          </div>
                          <button
                            onClick={() => analyse(c.id)}
                            disabled={analysingId !== null}
                            className="px-4 py-2 bg-white/[0.06] border border-white/10 text-white/60 text-xs font-medium rounded-lg hover:bg-white/[0.1] hover:text-white/80 disabled:opacity-30 transition-all duration-200"
                          >
                            {analysingId === c.id ? "Analysing..." : "Analyse"}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </Glass>
              )}

              {/* Comparison */}
              {comparison && (
                <Glass className="p-6">
                  <div className="flex items-center justify-between mb-4">
                    <h3 className="text-sm font-semibold text-white/70">
                      Slot-by-Slot Comparison
                      <span className="ml-2 text-white/20 font-normal font-mono">
                        {comparison.uncac_id} ↔ {comparison.national_id}
                      </span>
                    </h3>
                    <Tag
                      text={`${(comparison.confidence * 100).toFixed(0)}% confidence`}
                      className="border-emerald-500/30 text-emerald-300"
                    />
                  </div>

                  {comparison.mapping_notes && (
                    <p className="text-[11px] text-white/25 mb-4 leading-relaxed italic">
                      {comparison.mapping_notes}
                    </p>
                  )}

                  {/* Summary chips */}
                  <div className="flex gap-2 mb-5">
                    {Object.entries(
                      comparison.slot_comparisons.reduce((acc, s) => {
                        acc[s.result] = (acc[s.result] || 0) + 1;
                        return acc;
                      }, {} as Record<string, number>)
                    ).map(([result, count]) => {
                      const c = RESULT_COLORS[result] ?? RESULT_COLORS.not_applicable;
                      return (
                        <span key={result} className={`text-[11px] px-2.5 py-1 rounded-lg border ${c.bg} ${c.text} ${c.border}`}>
                          {RESULT_LABELS[result] ?? result}: {count}
                        </span>
                      );
                    })}
                  </div>

                  {/* Table */}
                  <div className="rounded-xl border border-white/[0.06] overflow-hidden">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="bg-white/[0.03] text-[10px] font-semibold text-white/25 uppercase tracking-widest">
                          <th className="px-4 py-3 text-left w-32">Slot</th>
                          <th className="px-4 py-3 text-left">UNCAC</th>
                          <th className="px-4 py-3 text-left">National</th>
                          <th className="px-4 py-3 text-center w-28">Result</th>
                        </tr>
                      </thead>
                      <tbody>
                        {comparison.slot_comparisons.map((s, i) => (
                          <tr
                            key={s.slot_name}
                            className={`border-t border-white/[0.04] ${i % 2 === 0 ? "" : "bg-white/[0.01]"} hover:bg-white/[0.03] transition-colors`}
                          >
                            <td className="px-4 py-3 font-mono text-[11px] text-emerald-400/50">
                              {s.slot_name}
                            </td>
                            <td className="px-4 py-3 text-[12px] text-white/50">
                              <Val v={s.uncac_value} />
                              {s.uncac_conditions.length > 0 && (
                                <p className="text-white/15 mt-1 text-[10px]">{s.uncac_conditions.join("; ")}</p>
                              )}
                            </td>
                            <td className="px-4 py-3 text-[12px] text-white/50">
                              <Val v={s.national_value} />
                              {s.national_conditions.length > 0 && (
                                <p className="text-white/15 mt-1 text-[10px]">{s.national_conditions.join("; ")}</p>
                              )}
                            </td>
                            <td className="px-4 py-3 text-center">
                              <ResultBadge result={s.result} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Reasoning */}
                  <div className="mt-5 space-y-2">
                    <h4 className="text-[10px] font-semibold text-white/20 uppercase tracking-widest mb-3">
                      Reasoning
                    </h4>
                    {comparison.slot_comparisons
                      .filter(s => s.reasoning && s.result !== "not_applicable")
                      .map(s => (
                        <div key={s.slot_name} className="flex gap-3 items-start text-[11px]">
                          <span className="font-mono text-emerald-400/30 w-24 flex-shrink-0 pt-0.5">{s.slot_name}</span>
                          <ResultBadge result={s.result} />
                          <span className="text-white/30 leading-relaxed">{s.reasoning}</span>
                        </div>
                      ))}
                  </div>
                </Glass>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}