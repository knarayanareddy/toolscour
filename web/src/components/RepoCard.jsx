import React from 'react';
import { Star, GitFork, ExternalLink, Cpu, Lightbulb, Package } from 'lucide-react';
import { domainHue } from '../lib/domainColors.js';
import { curationOf } from '../lib/curation.js';

/**
 * One catalog card. Presentational only: it renders the Tier-1 row it is given
 * and reports the click upward — it never fetches, filters or sorts.
 */
export default function RepoCard({ repo, onOpen, curatedLists = [] }) {
  const curation = curationOf(curatedLists);
  return (
    <div
      onClick={() => onOpen(repo)}
      className="tick-card rise-in bg-paper-50 border border-paper-300 rounded-xl p-5 hover:border-star-500/40 hover:bg-paper-200 transition-all cursor-pointer flex flex-col justify-between group shadow-none relative overflow-hidden"
    >
      <div>
        <div className="flex items-start justify-between gap-2 mb-2">
          <div className="min-w-0">
            <span className="micro-label text-stone-400 block mb-1">OBJ&middot;{repo.id}</span>
            <h3 className="text-base font-semibold text-stone-800 group-hover:text-star-600 transition-colors break-all leading-snug">
              <span className="text-stone-500 font-normal">{repo.owner} / </span>
              {repo.name}
            </h3>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {curation?.curated && (
              <span
                className="text-[8px] font-mono font-bold tracking-[0.12em] px-1.5 py-0.5 rounded-sm border-[1.5px] border-ion-500/50 text-ion-400 bg-ion-500/10"
                title={`${curation.title} — curated tier: two or more independent lists`}
              >
                CURATED&middot;{curation.count}
              </span>
            )}
            {repo.isSkill && (
              <span
                className="-rotate-3 text-[8px] font-mono font-bold tracking-[0.14em] px-1.5 py-0.5 rounded-sm border-[1.5px] border-star-600/60 text-star-700 bg-star-500/10"
                title="Agent Skill Pack — ships SKILL.md capability packages (agentskills.io standard)"
              >
                SKILL
              </span>
            )}
            <ExternalLink className="w-4 h-4 text-stone-500 group-hover:text-stone-900 transition-colors" />
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5 mb-2.5">
          <span
            className="text-[10px] font-mono font-medium px-2 py-0.5 rounded-md border"
            style={{
              color: domainHue(repo.domain),
              borderColor: domainHue(repo.domain) + '45',
              background: domainHue(repo.domain) + '14'
            }}
          >
            {repo.domain}
          </span>
          <span className="text-[10px] font-medium px-2 py-0.5 rounded-md bg-paper-200 text-stone-600 border border-paper-400">
            {repo.subsystem}
          </span>
        </div>

        <div className="bg-paper-200 p-2.5 rounded-lg border border-paper-300 mb-3">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold text-star-700 uppercase tracking-wide mb-1">
            <Lightbulb className="w-3 h-3 text-star-700" />
            <span>The Simple Explanation</span>
          </div>
          <p className="text-xs text-stone-800 leading-relaxed line-clamp-2">
            {repo.hook || repo.description}
          </p>
        </div>

        <div className="space-y-1.5 mb-1">
          {repo.accelerators && repo.accelerators.length > 0 && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <Cpu className="w-3 h-3 text-emerald-600 shrink-0" />
              {repo.accelerators.slice(0, 3).map((acc) => (
                <span key={acc} className="text-[10px] px-1.5 py-0.2 rounded bg-emerald-100 text-emerald-700 border border-emerald-500/30">
                  {acc}
                </span>
              ))}
            </div>
          )}
          {repo.quantization && repo.quantization.length > 0 && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <Package className="w-3 h-3 text-star-700 shrink-0" />
              {repo.quantization.slice(0, 4).map((q) => (
                <span key={q} className="text-[10px] px-1.5 py-0.2 rounded bg-amber-100 text-star-600 border border-amber-500/30">
                  {q}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="pt-3 border-t border-paper-300 flex items-center justify-between text-xs text-stone-500">
        <div className="flex items-center space-x-3">
          <div className="flex items-center space-x-1 text-star-700 font-medium">
            <Star className="w-3.5 h-3.5 fill-star-500/30" />
            <span>{repo.stars.toLocaleString()}</span>
          </div>
          <div className="flex items-center space-x-1 text-stone-500">
            <GitFork className="w-3.5 h-3.5" />
            <span>{repo.forks.toLocaleString()}</span>
          </div>
          {repo.pushedDay >= 0 && repo.pushedDay <= 30 && (
            <span
              className="flex items-center gap-1 text-[10px] font-mono text-emerald-700"
              title={`Last push ${repo.pushedDay === 0 ? 'today' : `${repo.pushedDay} day${repo.pushedDay === 1 ? '' : 's'} ago`}`}
            >
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              {repo.pushedDay === 0 ? 'today' : `${repo.pushedDay}d`}
            </span>
          )}
        </div>

        <div className="flex items-center space-x-2">
          <span className="text-[11px] font-mono text-stone-600">{repo.language}</span>
          <span className="text-[10px] px-1.5 py-0.5 rounded font-medium bg-paper-200 text-stone-600 border border-paper-400">
            {repo.license}
          </span>
        </div>
      </div>
    </div>
  );
}
