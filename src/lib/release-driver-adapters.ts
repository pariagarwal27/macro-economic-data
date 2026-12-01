import { buildInflationContributions, contributionRate, previousContributionMonth, type ContributionConfig, type ContributionMetrics, type ContributionMode } from "./inflation-contributions";
import { calendarWindow, classifyCpiDriver, disjointNodes, type ReleaseDriverRow } from "./release-driver-model";
import { getOfficialRetailIndexWeight } from "./official-retail-weights";
import { retailDriverRate } from "./retail-driver-readings";
import { PCE_COMPONENT_EXPENDITURE } from "./pce-expenditure";

export type ReleaseMetric = { meta: { unit?: string; transform?: string; frequency?: string }; history: Array<{ date: string; value: number; rawValue?: number | null }> };
export type ReleaseMetrics = Record<string, ReleaseMetric | undefined>;
export type ReleaseNode = { id: string; label: string; metricId?: string; children?: ReleaseNode[] };
export function retailBasketComponents<T extends ReleaseNode>(nodes: T[], region: "US" | "UK" | "EA", seriesId: string): T[] {
  const prefix = region.toLowerCase();
  const excluded = new Set([
    "us-retail-sales-total", "us-retail-sales-control-group", "us-retail-total-ex-auto-gas",
    "uk-retail-sales-total-ex-fuel", "uk-retail-sales-ex-fuel",
    "ea-retail-sales-total-ex-motor-vehicles", "ea-retail-sales-ex-fuel",
  ]);
  if (region === "US" && seriesId === "us-retail-sales-control-group") ["us-retail-motor-vehicles", "us-retail-gasoline", "us-retail-food-services"].forEach(id => excluded.add(id));
  // The legacy UK headline ID itself ends in "total-ex-fuel", despite being
  // the including-fuel series. Only the exact ex-fuel basket excludes fuel.
  if (seriesId === `${prefix}-retail-sales-ex-fuel`) excluded.add(`${prefix}-retail-automotive-fuel`);
  return nodes.filter(node => !node.metricId || !excluded.has(node.metricId)).map(node => ({ ...node, children: node.children ? retailBasketComponents(node.children, region, seriesId) : undefined } as T));
}
export function releasePeriods(metrics: ReleaseMetrics, ...ids: string[]): string[] {
  return [...new Set(ids.flatMap(id => (metrics[id]?.history ?? []).filter(point => Number.isFinite(point.value)).map(point => point.date.slice(0, 7))))].sort().reverse();
}
export function includeReleasePeriod(periods: string[], releasePeriod?: string | null): string[] {
  return releasePeriod && /^\d{4}-\d{2}$/.test(releasePeriod) ? [...new Set([...periods, releasePeriod])].sort().reverse() : periods;
}
/** Compound three consecutive monthly price changes, then annualize. A missing
 * month must not silently shorten the comparison window. */
export function componentThreeMonthSaar(metric: ReleaseMetric | undefined, period: string): number | null {
  const rates = calendarWindow(period, 3).map(month => contributionRate(metric, month, "mom"));
  if (!rates.every((rate): rate is number => rate != null && Number.isFinite(rate) && rate > -100)) return null;
  const annualized = (rates.reduce((factor, rate) => factor * (1 + rate / 100), 1) ** 4 - 1) * 100;
  return Number.isFinite(annualized) ? annualized : null;
}
export function inflationReleaseRows(config: ContributionConfig, metrics: ContributionMetrics, period: string, core: boolean, mode: ContributionMode): ReleaseDriverRow[] {
  const result = buildInflationContributions(config, metrics, period, core, mode);
  const leaves = result.rows.filter(row => !row.subtotal);
  const effects = leaves.some(row => row.current != null);
  const history = calendarWindow(period).map(month => ({ month, result: buildInflationContributions(config, metrics, month, core, mode) }));
  // The first monthly comparison starts at t-3; its shares also provide the
  // comparison-base weights for the complete three-month CPI price change.
  const threeMonthBaseRows = config.headline === "us-cpi"
    ? buildInflationContributions(config, metrics, calendarWindow(period, 3)[0], core, "mom").rows
    : [];
  const componentRows = leaves.map(row => ({
    id: row.id, metricId: row.id, label: row.label,
    weight: row.weight && (row.weight.basis.includes("monthly relative importance") || (row.weight.year === Number(period.slice(0, 4)) && period >= row.weight.validFrom)) ? row.share : null,
    weightSource: row.weight?.source, weightNote: row.weight?.basis,
    rate: row.currentRate, current: row.current,
    previous: effects ? row.previous : history.at(-2)?.result.rows.find(point => point.id === row.id)?.currentRate ?? null,
    classification: classifyCpiDriver(row.id),
    history: history.map(item => { const value = item.result.rows.find(point => point.id === row.id); return { period: item.month, value: effects ? value?.current ?? null : value?.currentRate ?? null }; }),
    rateHistory: history.map(item => ({ period: item.month, value: item.result.rows.find(point => point.id === row.id)?.currentRate ?? null })),
    effectHistory: history.map(item => ({ period: item.month, value: item.result.rows.find(point => point.id === row.id)?.current ?? null })),
    ...(config.headline === "us-cpi" ? (() => {
      const threeMonthSaar = componentThreeMonthSaar(metrics[row.id], period);
      const share = threeMonthBaseRows.find(base => base.id === row.id)?.share ?? null;
      return { threeMonthSaar, threeMonthEffect: threeMonthSaar != null && share != null ? threeMonthSaar * share / 100 : null };
    })() : {}),
  }));
  if (!config.effectResidualLabel) return componentRows;
  const residualHistory = history.map(item => ({ period: item.month, value: item.result.residual }));
  return [...componentRows, {
    id: `${config.headline}-derived-core-residual`, label: config.effectResidualLabel,
    weight: null, weightNote: "Derived as the published core rate minus the estimated matched-division effects; not an official ONS component.",
    rate: null, current: result.residual, previous: history.at(-2)?.result.residual ?? null,
    classification: "unclassified" as const, effectOnly: true,
    history: residualHistory, rateHistory: residualHistory.map(point => ({ ...point, value: null })), effectHistory: residualHistory,
  }];
}
export function indexReleaseRows(nodes: ReleaseNode[], metrics: ReleaseMetrics, period: string, mode: ContributionMode): ReleaseDriverRow[] {
  const priorPeriod = previousContributionMonth(period);
  return disjointNodes(nodes).map(node => {
    const rateAt = (month: string) => contributionRate(metrics[node.metricId!], month, mode);
    return { id: node.id, metricId: node.metricId, label: node.label, weight: null,
      weightNote: "A matching expenditure weight is not mapped for this component.",
      rate: rateAt(period), current: null, previous: rateAt(priorPeriod), classification: "unclassified",
      history: calendarWindow(period).map(month => ({ period: month, value: rateAt(month) })),
      rateHistory: calendarWindow(period).map(month => ({ period: month, value: rateAt(month) })),
    };
  });
}

/** PCE has no BEA-published sticky/flexible flag. This is a display proxy based
 * on BEA's product type: goods are grouped as more flexible, services as
 * stickier. It must not be presented as an official Atlanta Fed PCE series. */
export function classifyPceProxy(id: string): "sticky" | "flexible" | "unclassified" {
  if (["us-pce-housing", "us-pce-housing-utilities", "us-pce-healthcare", "us-pce-transport-services", "us-pce-recreation-services", "us-pce-food-services", "us-pce-financial-services", "us-pce-other-services"].includes(id)) return "sticky";
  if (["us-pce-motor-vehicles", "us-pce-furnishings", "us-pce-recreational-goods", "us-pce-other-durable-goods", "us-pce-clothing", "us-pce-food", "us-pce-energy", "us-pce-other-nondurable-goods"].includes(id)) return "flexible";
  return "unclassified";
}
/** Approximate PCE effects using BEA expenditure shares and price-index changes.
 * These are not official Fisher-chain contributions, and require matching months. */
export function pceReleaseRows(nodes: ReleaseNode[], metrics: ReleaseMetrics, period: string, mode: ContributionMode, core: boolean): ReleaseDriverRow[] {
  const rows = indexReleaseRows(nodes, metrics, period, mode);
  const valueAt = (id: string, month: string) => (metrics[id]?.history ?? []).filter(point => point.date.slice(0, 7) === month && Number.isFinite(point.value)).at(-1)?.value ?? null;
  const expenditureShareAt = (id: string, month: string) => {
    const spendId = PCE_COMPONENT_EXPENDITURE[id];
    if (!spendId) return null;
    const numerator = valueAt(spendId, month), denominator = valueAt(core ? "us-pce-spend-core" : "us-pce-spend-total", month);
    return numerator != null && numerator >= 0 && denominator != null && denominator > 0 ? numerator / denominator * 100 : null;
  };
  // Use the BEA current-dollar expenditure share from the comparison-base
  // month. The current month’s expenditure table can lag the price release,
  // so requiring it would suppress otherwise valid component effects.
  // These are analytical weights, not BEA-published chain contributions.
  const weightAt = (id: string, month: string, comparisonMonth = previousContributionMonth(month)) => {
    return expenditureShareAt(id, comparisonMonth);
  };
  return rows.map(row => {
    const effectHistory = row.rateHistory!.map(point => { const weight = weightAt(row.metricId!, point.period); return { period: point.period, value: weight != null && point.value != null ? weight * point.value / 100 : null }; });
    const weight = weightAt(row.metricId!, period);
    const threeMonthSaar = componentThreeMonthSaar(metrics[row.metricId!], period);
    const threeMonthBaseMonth = previousContributionMonth(calendarWindow(period, 3)[0]);
    const threeMonthBaseShare = expenditureShareAt(row.metricId!, threeMonthBaseMonth);
    const threeMonthCurrentShare = expenditureShareAt(row.metricId!, period);
    const threeMonthWeight = threeMonthBaseShare != null && threeMonthCurrentShare != null
      ? (threeMonthBaseShare + threeMonthCurrentShare) / 2
      : null;
    const threeMonthEffect = threeMonthSaar != null && threeMonthWeight != null ? threeMonthWeight * threeMonthSaar / 100 : null;
    return { ...row, classification: classifyPceProxy(row.metricId!), weight, weightSource: "https://apps.bea.gov/iTable/?categories=survey&isuri=1&nipa_table_list=70&reqid=19&step=3", weightNote: "Monthly display weight = BEA Table 2.8.5 expenditure share in the comparison-base month. Three-month SAAR display effects average the shares at the start and end months. These are analytical estimates, not BEA-published fixed weights or contributions.", current: effectHistory.at(-1)?.value ?? null, previous: effectHistory.at(-2)?.value ?? null, effectHistory, threeMonthSaar, threeMonthEffect };
  });
}
export function retailReleaseRows(nodes: ReleaseNode[], metrics: ReleaseMetrics, period: string, mode: ContributionMode, basketMetricId?: string): ReleaseDriverRow[] {
  const priorPeriod = previousContributionMonth(period);
  const rows = disjointNodes(nodes).map(node => {
    const weight = getOfficialRetailIndexWeight(node.metricId);
    const rateAt = (month: string) => retailDriverRate(metrics, node.metricId!, mode, month);
    return { id: node.id, metricId: node.metricId, label: node.label, weight: weight?.value ?? null,
      weightSource: weight?.source, weightNote: weight ? `${weight.basis}. Reference weight only; not used to estimate this release's contribution.` : "A matching category weight is not mapped. No weighted effect is inferred.",
      rate: rateAt(period), current: null, previous: rateAt(priorPeriod), classification: "unclassified" as const,
      history: calendarWindow(period).map(month => ({ period: month, value: rateAt(month) })),
      rateHistory: calendarWindow(period).map(month => ({ period: month, value: rateAt(month) })),
    };
  });
  if (!basketMetricId) return rows;

  const comparisonMonth = (month: string) => mode === "mom"
    ? previousContributionMonth(month)
    : `${Number(month.slice(0, 4)) - 1}-${month.slice(5, 7)}`;
  const levelAt = (metricId: string, month: string) => {
    const point = metrics[metricId]?.history.find(item => item.date.slice(0, 7) === month);
    return point?.rawValue != null && Number.isFinite(point.rawValue) && point.rawValue > 0 ? point.rawValue : null;
  };
  const months = calendarWindow(period);
  const contributionValues = new Map(rows.map(row => [row.id, new Map<string, number | null>()]));
  const otherRateValues = new Map<string, number | null>();
  const otherContributionValues = new Map<string, number | null>();

  for (const month of months) {
    const baseMonth = comparisonMonth(month);
    const basketNow = levelAt(basketMetricId, month);
    const basketBase = levelAt(basketMetricId, baseMonth);
    const componentNow = rows.map(row => levelAt(row.metricId!, month));
    const componentBase = rows.map(row => levelAt(row.metricId!, baseMonth));
    const completeLevels = basketNow != null && basketBase != null &&
      componentNow.every(value => value != null) && componentBase.every(value => value != null);
    if (!completeLevels) {
      rows.forEach(row => contributionValues.get(row.id)!.set(month, null));
      otherRateValues.set(month, null);
      otherContributionValues.set(month, null);
      continue;
    }

    const nowValues = componentNow as number[];
    const baseValues = componentBase as number[];
    const otherNow = basketNow! - nowValues.reduce((sum, value) => sum + value, 0);
    const otherBase = basketBase! - baseValues.reduce((sum, value) => sum + value, 0);
    if (otherNow <= 0 || otherBase <= 0) {
      rows.forEach(row => contributionValues.get(row.id)!.set(month, null));
      otherRateValues.set(month, null);
      otherContributionValues.set(month, null);
      continue;
    }

    rows.forEach((row, index) => {
      contributionValues.get(row.id)!.set(month, (nowValues[index] - baseValues[index]) / basketBase! * 100);
    });
    otherContributionValues.set(month, (otherNow - otherBase) / basketBase! * 100);
    otherRateValues.set(month, (otherNow / otherBase - 1) * 100);
  }

  const withContributions: ReleaseDriverRow[] = rows.map(row => {
    const effectHistory = months.map(month => ({ period: month, value: contributionValues.get(row.id)!.get(month) ?? null }));
    return { ...row, current: effectHistory.at(-1)?.value ?? null, effectHistory };
  });
  const otherRateHistory = months.map(month => ({ period: month, value: otherRateValues.get(month) ?? null }));
  const otherEffectHistory = months.map(month => ({ period: month, value: otherContributionValues.get(month) ?? null }));
  withContributions.push({
    id: `${basketMetricId}-other-included-categories`,
    label: "Other included categories (derived)",
    weight: null,
    weightNote: "Derived as selected Census basket sales less the displayed categories.",
    rate: otherRateHistory.at(-1)?.value ?? null,
    current: otherEffectHistory.at(-1)?.value ?? null,
    previous: otherRateHistory.at(-2)?.value ?? null,
    classification: "unclassified",
    history: otherRateHistory,
    rateHistory: otherRateHistory,
    effectHistory: otherEffectHistory,
  });
  return withContributions;
}
