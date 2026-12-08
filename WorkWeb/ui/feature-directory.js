// The public WorkWeb feature catalog.
//
// Static data only. It carries no instance identifiers, no credentials and no
// user objects: every instance object and permission comes from a real request
// at call time. The Python guard in agent/tests/v2/ui/test_workweb_feature_directory.py
// reads the same JSON file, so the catalog cannot drift away from its checks.

import directory from "./feature-directory.json?v=41" with { type: "json" };

/** The whole catalog as published. */
export const featureDirectory = directory;

/** The eight navigation groups, in display order. */
export const featureGroups = directory.groups;

/** Every registered feature, one entry per user intent or protocol consumer. */
export const features = directory.features;

/** The published reach states. */
export const reachValues = directory.reach_values;

/** The off-page user domains that have no dedicated V2 page. */
export const offPageDomains = directory.off_page_domains;

const byId = new Map(features.map((feature) => [feature.id, feature]));
const bookmarks = new Map(directory.legacy_pages.map(({ id, feature }) => [id, feature]));

export function featureForBookmark(page) {
  return bookmarks.get(page);
}

/**
 * Look up one feature by its stable id.
 * @param {string} id
 * @returns {object | undefined}
 */
export function featureById(id) {
  return byId.get(id);
}

/**
 * Every feature that declares the given source.
 * @param {"v2_page" | "v2_domain" | "off_page"} kind
 * @param {string} ref
 * @returns {object[]}
 */
export function featuresForSource(kind, ref) {
  return features.filter((feature) =>
    feature.sources.some((source) => source.kind === kind && source.ref === ref),
  );
}

/**
 * The features of one V2 page, in catalog order.
 * @param {string} pageId
 * @returns {object[]}
 */
export function featuresForPage(pageId) {
  return featuresForSource("v2_page", pageId);
}

/**
 * The stable page anchor of a V2 page, used by the navigation to link a
 * directory row to the business page that owns it.
 * @param {string} pageId
 * @returns {string | undefined}
 */
export function pageAnchor(pageId) {
  const owner = featuresForSource("v2_page", pageId).find((feature) => feature.page_anchor);
  return owner ? owner.page_anchor : undefined;
}

/**
 * The eight groups with their features attached, empty groups included.
 * @returns {{ id: string, name: string, order: number, features: object[] }[]}
 */
export function groupedFeatures() {
  return featureGroups
    .slice()
    .sort((left, right) => left.order - right.order)
    .map((group) => ({
      ...group,
      features: features.filter((feature) => feature.group === group.id),
    }));
}

/**
 * Match a feature by its Chinese name, its search aliases or its stable id.
 * An empty query returns the whole catalog.
 * @param {string} query
 * @returns {object[]}
 */
export function searchFeatures(query) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return features.slice();
  return features.filter((feature) => {
    if (feature.id.toLowerCase().includes(needle)) return true;
    if (feature.name.toLowerCase().includes(needle)) return true;
    return feature.aliases.some((alias) => String(alias).toLowerCase().includes(needle));
  });
}

/**
 * The Chinese label of a reach state.
 * @param {string} reach
 * @returns {string}
 */
export function reachLabel(reach) {
  const found = reachValues.find((value) => value.id === reach);
  return found ? found.name : reach;
}
