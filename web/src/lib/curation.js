/**
 * The curated tier.
 *
 * A tool that appears in two or more approved AI "awesome" lists has been
 * independently recommended by two maintainers who never talked to each other.
 * That is a real trust signal — but it is a *label*, not an eligibility rule:
 * the 500★ floor, the AI-relevance gate and the staleness policy still decide
 * what enters the catalog. Nothing here can add a row to the published index.
 *
 * Kept in one place so the card badge, the inspector badge and any future
 * surface agree on what "curated" means.
 */

export const CURATED_TIER_MIN_LISTS = 2;

/**
 * @param {string[]} lists — names of the curated lists featuring this tool
 * @returns {{count: number, curated: boolean, title: string}|null}
 */
export function curationOf(lists) {
  // Distinct names only: the provenance index has shipped the same list twice
  // for a repo, which would otherwise promote a one-list tool to the tier.
  const names = Array.isArray(lists) ? [...new Set(lists.filter(Boolean))] : [];
  if (names.length === 0) return null;
  return {
    count: names.length,
    curated: names.length >= CURATED_TIER_MIN_LISTS,
    title: `Featured in ${names.join(', ')}`,
  };
}
