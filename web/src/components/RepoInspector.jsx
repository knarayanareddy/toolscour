import React from 'react';
import { Star, GitFork, ExternalLink, ShieldAlert, Cpu, CheckCircle2, X, Copy, Check, Flame, Compass, Zap, GitCompare, Play, BookOpen, Lightbulb, Loader2, Package, BookMarked } from 'lucide-react';
import { domainHue } from '../lib/domainColors.js';
import { curationOf } from '../lib/curation.js';

/**
 * The model inspector: a Tier-2 detail record opened from a catalog card.
 *
 * Lifted out of App.jsx so the page shell stays readable. It owns no state —
 * the open record, the active tab, the copy feedback and the shard-loading flag
 * all come from the page, which is what keeps deep links and the back button
 * working.
 */
export default function RepoInspector({
  details,
  tab,
  onTabChange,
  similarTools = [],
  curatedFor,
  loadingShard,
  copiedText,
  onCopyClipboard,
  onCopyEntryMarkdown,
  onOpenTool,
  onClose,
}) {
  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-paper-50 border border-paper-300 rounded-2xl max-w-3xl w-full max-h-[90vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Modal Header */}
        <div className="p-6 border-b border-paper-300 bg-[#1b212b] flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1.5 flex-wrap">
              <span
                className="text-xs px-2.5 py-0.5 rounded-full border font-mono font-medium"
                style={{
                  color: domainHue(details.domain),
                  borderColor: domainHue(details.domain) + '45',
                  background: domainHue(details.domain) + '14'
                }}
              >
                {details.domain}
              </span>
              <span className="text-xs text-stone-500">&bull;</span>
              <span className="text-xs text-stone-600 font-medium">
                {details.subsystem}
              </span>
              {details.weights_available && (
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-ion-500/10 text-ion-600 border border-ion-500/30 font-semibold">
                  Weights Available
                </span>
              )}
              {(() => {
                const curation = curationOf(curatedFor(details.id));
                if (!curation) return null;
                return (
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full border font-medium inline-flex items-center gap-1 ${
                      curation.curated
                        ? 'bg-ion-500/10 text-ion-400 border-ion-500/40 font-semibold'
                        : 'bg-paper-200/60 text-stone-700 border-paper-400/70'
                    }`}
                    title={curation.title}
                  >
                    <BookMarked className="w-3 h-3" />
                    {curation.curated ? `Curated ×${curation.count}` : 'Featured in 1 list'}
                  </span>
                );
              })()}
              {details.isSkill && (
                <span
                  className="text-[10px] px-2 py-0.5 rounded-full bg-star-500/15 text-star-500 border border-star-500/40 font-mono font-semibold tracking-wide"
                  title="Agent Skill Pack — ships SKILL.md capability packages (agentskills.io standard)"
                >
                  SKILL PACK
                </span>
              )}
              {loadingShard && (
                <span className="text-[10px] text-star-700 flex items-center gap-1 animate-pulse">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Loading deep shard...
                </span>
              )}
            </div>
            <h2 className="font-display text-2xl font-bold text-stone-900 tracking-tight flex items-center gap-2">
              <span className="text-stone-500 font-sans text-lg font-medium">{details.owner} /</span> {details.name}
            </h2>
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={onCopyEntryMarkdown}
              className="text-stone-500 hover:text-stone-900 p-1 rounded-lg hover:bg-paper-200 transition-colors"
              title="Copy this entry as a Markdown citation"
            >
              {copiedText === 'entry-md' ? (
                <Check className="w-5 h-5 text-emerald-600" />
              ) : (
                <Copy className="w-5 h-5" />
              )}
            </button>
            <button
              onClick={() => onClose()}
              className="text-stone-500 hover:text-stone-900 p-1 rounded-lg hover:bg-paper-200 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Neighborhood: closest tools in the same subsystem */}
        {similarTools.length > 0 && (
          <div className="px-6 py-2.5 border-b border-paper-300 bg-paper-100 flex items-center gap-2 overflow-x-auto">
            <span className="micro-label text-stone-400 shrink-0">SAME NEIGHBORHOOD</span>
            {similarTools.map((s) => (
              <button
                key={s.id}
                onClick={() => onOpenTool(s)}
                className="shrink-0 flex items-center gap-1.5 px-2 py-1 rounded-md border border-paper-400 bg-paper-200 hover:border-star-500/50 hover:bg-star-500/10 text-[10px] font-medium text-stone-700 transition-colors"
                title={`${s.owner}/${s.name} — ${s.subsystem}`}
              >
                <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: domainHue(s.domain) }} />
                {s.name}
                <span className="text-stone-400 font-mono">
                  {s.stars >= 1000 ? `${Math.round(s.stars / 1000)}k★` : `${s.stars}★`}
                </span>
              </button>
            ))}
          </div>
        )}

        {/* Modal Tabs */}
        <div className="flex items-center border-b border-paper-300 bg-paper-200 px-6 gap-6 text-xs font-semibold overflow-x-auto">
          <button
            onClick={() => onTabChange('overview')}
            className={`py-3 border-b-2 transition-colors flex items-center gap-2 whitespace-nowrap ${
              tab === 'overview'
                ? 'border-star-500 text-star-700'
                : 'border-transparent text-stone-500 hover:text-stone-800'
            }`}
          >
            <BookOpen className="w-4 h-4" />
            <span>The Story &amp; Purpose</span>
          </button>
          <button
            onClick={() => onTabChange('hardware')}
            className={`py-3 border-b-2 transition-colors flex items-center gap-2 whitespace-nowrap ${
              tab === 'hardware'
                ? 'border-star-500 text-star-700'
                : 'border-transparent text-stone-500 hover:text-stone-800'
            }`}
          >
            <Cpu className="w-4 h-4" />
            <span>Hardware &amp; Quantization</span>
          </button>
          <button
            onClick={() => onTabChange('quickstart')}
            className={`py-3 border-b-2 transition-colors flex items-center gap-2 whitespace-nowrap ${
              tab === 'quickstart'
                ? 'border-star-500 text-star-700'
                : 'border-transparent text-stone-500 hover:text-stone-800'
            }`}
          >
            <Play className="w-4 h-4" />
            <span>Quickstart &amp; Alternatives</span>
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto space-y-6 text-xs flex-1">
          {tab === 'overview' && (
            <div className="space-y-6">
              <div className="bg-star-500/10 p-4 rounded-xl border border-star-500/30 space-y-3">
                <div className="flex items-center gap-2 text-star-600 font-bold uppercase tracking-wider text-[11px]">
                  <Lightbulb className="w-4 h-4 text-star-700" />
                  <span>What does this tool actually do?</span>
                </div>
                <p className="text-stone-800 text-sm leading-relaxed font-medium">
                  {details.beginner_intel?.what_it_does || details.hook || details.description}
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-paper-200 p-4 rounded-xl border border-paper-300 space-y-2">
                  <div className="flex items-center gap-1.5 text-star-700 font-semibold text-xs">
                    <Flame className="w-3.5 h-3.5" />
                    <span>Why does it matter?</span>
                  </div>
                  <p className="text-stone-600 leading-relaxed text-[11px]">
                    {details.beginner_intel?.why_it_matters || 'It solves hard AI engineering problems so teams can ship faster.'}
                  </p>
                </div>

                <div className="bg-paper-200 p-4 rounded-xl border border-paper-300 space-y-2">
                  <div className="flex items-center gap-1.5 text-emerald-600 font-semibold text-xs">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>When should you use it?</span>
                  </div>
                  <p className="text-stone-600 leading-relaxed text-[11px]">
                    {details.beginner_intel?.when_to_use || 'Best suited for production AI stacks requiring high performance.'}
                  </p>
                </div>
              </div>

              {/* Vital Stats */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-paper-200 p-3 rounded-xl border border-paper-300">
                <div>
                  <span className="text-stone-500 block text-[10px]">Community Stars</span>
                  <span className="text-sm font-semibold text-star-700 flex items-center gap-1 mt-0.5">
                    <Star className="w-3.5 h-3.5 fill-star-600" />
                    {details.stars.toLocaleString()}
                  </span>
                </div>
                <div>
                  <span className="text-stone-500 block text-[10px]">Fork Count</span>
                  <span className="text-sm font-semibold text-stone-800 flex items-center gap-1 mt-0.5">
                    <GitFork className="w-3.5 h-3.5" />
                    {details.forks.toLocaleString()}
                  </span>
                </div>
                <div>
                  <span className="text-stone-500 block text-[10px]">Primary Language</span>
                  <span className="text-sm font-semibold text-star-600 mt-0.5 block">
                    {details.language}
                  </span>
                </div>
                <div>
                  <span className="text-stone-500 block text-[10px]">Maturity Rating</span>
                  <span className="text-xs font-semibold text-emerald-600 mt-0.5 block truncate" title={details.maturity?.rating}>
                    {details.maturity?.rating || 'Production Tested'}
                  </span>
                </div>
              </div>

              {/* License Risk */}
              <div className="bg-paper-200 p-4 rounded-xl border border-paper-300 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4 text-star-700" />
                    <span className="font-semibold text-stone-800">Commercial Usability &amp; License Risk</span>
                  </div>
                  <span className="font-mono text-star-600 bg-star-500/10 px-2 py-0.5 rounded border border-star-500/20">
                    {details.license}
                  </span>
                </div>
                <div className="text-stone-500 leading-relaxed text-[11px]">
                  <strong>Status:</strong> {details.license_intel?.commercial || 'Permissive Open Source'} &mdash; {details.license_intel?.desc || 'Review repository license for details.'}
                </div>
                <div className="text-stone-500 text-[10px]">
                  Risk tier: <span className={
                    (details.license_intel?.risk || 'Low') === 'Low' ? 'text-emerald-600' :
                    (details.license_intel?.risk === 'High' ? 'text-rose-400' : 'text-star-700')
                  }>{details.license_intel?.risk || 'Low'}</span>
                </div>
              </div>
            </div>
          )}

          {tab === 'hardware' && (
            <div className="space-y-6">
              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-3 flex items-center gap-1.5">
                  <Cpu className="w-4 h-4 text-emerald-600" />
                  Detected Hardware Accelerators
                </label>
                <div className="flex flex-wrap gap-2">
                  {(details.accelerators || []).length === 0 ? (
                    <span className="text-stone-500 text-[11px] italic">No accelerator primitives detected in metadata — likely CPU-portable or accelerator-agnostic.</span>
                  ) : (
                    details.accelerators.map((acc) => (
                      <span key={acc} className="px-3 py-1.5 rounded-lg bg-emerald-100 text-emerald-700 border border-emerald-500/30 font-medium text-xs flex items-center gap-1.5">
                        <Zap className="w-3 h-3" />
                        {acc}
                      </span>
                    ))
                  )}
                </div>
              </div>

              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-3 flex items-center gap-1.5">
                  <Package className="w-4 h-4 text-star-700" />
                  Quantization Formats
                </label>
                <div className="flex flex-wrap gap-2">
                  {(details.quantization || []).length === 0 ? (
                    <span className="text-stone-500 text-[11px] italic">No quantization formats detected.</span>
                  ) : (
                    details.quantization.map((q) => (
                      <span key={q} className="px-3 py-1.5 rounded-lg bg-amber-100 text-star-600 border border-amber-500/30 font-medium text-xs">
                        {q}
                      </span>
                    ))
                  )}
                </div>
              </div>

              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-3 flex items-center gap-1.5">
                  <Zap className="w-4 h-4 text-star-700" />
                  Engineering Primitives
                </label>
                <div className="space-y-2">
                  {(details.primitives || []).length === 0 ? (
                    <span className="text-stone-500 text-[11px] italic">No architectural primitives detected.</span>
                  ) : (
                    details.primitives.map((p) => (
                      <div key={p} className="flex items-center gap-2.5 bg-paper-200 p-3 rounded-xl border border-paper-300 text-stone-800 text-xs">
                        <Check className="w-4 h-4 text-star-700 shrink-0" />
                        <span>{p}</span>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {(details.usecases || []).length > 0 && (
                <div>
                  <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-3 flex items-center gap-1.5">
                    <Compass className="w-4 h-4 text-cyan-400" />
                    Matched Use-Case Scenarios
                  </label>
                  <div className="flex flex-wrap gap-2">
                    {details.usecases.map((u) => (
                      <span key={u} className="px-3 py-1.5 rounded-lg bg-cyan-950/40 text-cyan-300 border border-cyan-500/30 text-xs">
                        {u}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === 'quickstart' && (
            <div className="space-y-6">
              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-2 flex items-center gap-1.5">
                  <Play className="w-4 h-4 text-emerald-600" />
                  Immediate Run / Installation Snippet
                </label>
                <div className="relative bg-[#101317] border border-stone-800 rounded-xl p-3 font-mono text-emerald-400 text-xs">
                  <pre className="overflow-x-auto whitespace-pre-wrap">{details.quickstart_code}</pre>
                  <button
                    onClick={() => onCopyClipboard(details.quickstart_code, 'quickstart')}
                    className="absolute top-3 right-3 p-1.5 text-stone-500 hover:text-stone-900 rounded bg-paper-200 border border-paper-400 transition-colors"
                    title="Copy command"
                  >
                    {copiedText === 'quickstart' ? (
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              </div>

              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-3 flex items-center gap-1.5">
                  <GitCompare className="w-4 h-4 text-cyan-400" />
                  Notable Alternatives
                </label>
                <div className="flex flex-wrap gap-2">
                  {(details.beginner_intel?.alternatives || ['Comparable open-source engines', 'Managed cloud APIs']).map((alt, idx) => (
                    <span key={idx} className="px-3 py-1.5 rounded-lg bg-paper-200 text-stone-800 border border-paper-400 font-medium text-xs">
                      {alt}
                    </span>
                  ))}
                </div>
              </div>

              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-stone-600 block mb-2">
                  Git Clone Command
                </label>
                <div className="flex items-center justify-between bg-[#101317] border border-stone-800 rounded-lg p-2.5 font-mono text-stone-300">
                  <span className="truncate mr-2">git clone {details.url}.git</span>
                  <button
                    onClick={() => onCopyClipboard(`git clone ${details.url}.git`, 'clone')}
                    className="p-1 text-stone-500 hover:text-stone-900 rounded hover:bg-paper-200 transition-colors shrink-0"
                    title="Copy command"
                  >
                    {copiedText === 'clone' ? (
                      <Check className="w-4 h-4 text-emerald-600" />
                    ) : (
                      <Copy className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="p-4 border-t border-paper-300 bg-[#1b212b] flex items-center justify-between">
          <span className="text-[11px] text-stone-500">
            {details.pushed_at
              ? `Pushed: ${new Date(details.pushed_at).toLocaleDateString()}`
              : 'Active open-source project'}
          </span>
          <a
            href={details.url}
            target="_blank"
            rel="noreferrer"
            className="px-4 py-2 bg-star-500 hover:bg-star-400 text-[#171204] rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5"
          >
            <span>View Source</span>
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>
    </div>
  );
}
